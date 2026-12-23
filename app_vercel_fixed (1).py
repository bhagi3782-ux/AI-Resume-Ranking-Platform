"""
TalentRank AI - AI-Based Resume Ranking and Candidate Filtering Platform
Single-file Flask backend supporting:
  - AWS Mode: Amazon DynamoDB (3 tables) + Amazon SNS via Boto3 default credential chain (IAM Role / Instance Profile).
  - Local Demo Mode: Persistent JSON storage (instance/demo_data.json) + simulated SNS notification logging.

SECURITY NOTE:
  Never hardcode AWS_ACCESS_KEY_ID or AWS_SECRET_ACCESS_KEY.
  On Amazon EC2, attach an IAM Instance Profile with least-privilege DynamoDB & SNS permissions.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import threading
import uuid
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError, EndpointConnectionError, NoCredentialsError
from flask import (
    Flask,
    Response,
    abort,
    jsonify,
    render_template,
    request,
    send_from_directory,
)
from werkzeug.utils import secure_filename

# Optional document parsers (graceful fallback if unavailable)
try:
    from pypdf import PdfReader  # type: ignore
except ImportError:
    PdfReader = None

try:
    import docx  # type: ignore
except ImportError:
    docx = None


# ---------------------------------------------------------------------------
# Configuration & Constants (Non-secret environment variables only)
# ---------------------------------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent

# Vercel's deployed application directory (/var/task) is read-only.
# Use /tmp for runtime files on Vercel; keep the project-local instance
# directory for normal local development.
IS_VERCEL = os.environ.get("VERCEL", "").lower() == "1"
if IS_VERCEL:
    RUNTIME_DIR = Path(os.environ.get("TMPDIR", "/tmp")) / "talentrank"
else:
    RUNTIME_DIR = BASE_DIR / "instance"

INSTANCE_DIR = RUNTIME_DIR
UPLOAD_DIR = RUNTIME_DIR / "uploads"
DEMO_DATA_PATH = RUNTIME_DIR / "demo_data.json"

# Create only writable runtime directories. Never mkdir under /var/task on Vercel.
INSTANCE_DIR.mkdir(parents=True, exist_ok=True)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

APP_MODE_REQUESTED = os.environ.get("APP_MODE", "auto").strip().lower()
AWS_REGION = os.environ.get("AWS_REGION", "ap-south-1").strip()
JOBS_TABLE_NAME = os.environ.get("JOBS_TABLE_NAME", "ResumeRank_Jobs").strip()
CANDIDATES_TABLE_NAME = os.environ.get("CANDIDATES_TABLE_NAME", "ResumeRank_Candidates").strip()
ACTIVITY_TABLE_NAME = os.environ.get("ACTIVITY_TABLE_NAME", "ResumeRank_ActivityLogs").strip()
SNS_TOPIC_ARN = os.environ.get("SNS_TOPIC_ARN", "").strip()

ALLOWED_EXTENSIONS = {"txt", "pdf", "docx", "md"}
VALID_STATUSES = ["New", "Shortlisted", "Interview", "Hired", "Rejected"]
STATUS_SNS_EVENTS = {
    "Shortlisted": "CANDIDATE_SHORTLISTED",
    "Interview": "INTERVIEW_SCHEDULED",
    "Hired": "CANDIDATE_HIRED",
    "Rejected": "CANDIDATE_REJECTED",
    "New": "CANDIDATE_STATUS_UPDATED",
}

EDUCATION_RANK = {
    "none": 0,
    "diploma": 1,
    "associate": 1,
    "bachelor": 2,
    "b.tech": 2,
    "b.e": 2,
    "b.sc": 2,
    "bca": 2,
    "master": 3,
    "m.tech": 3,
    "m.sc": 3,
    "mba": 3,
    "mca": 3,
    "phd": 4,
    "doctorate": 4,
}

# Curated recruiting skills taxonomy: canonical name -> aliases
SKILL_TAXONOMY: dict[str, list[str]] = {
    "Python": ["python", "python3", "py"],
    "Flask": ["flask"],
    "Django": ["django"],
    "FastAPI": ["fastapi", "fast api"],
    "Java": ["java"],
    "Spring Boot": ["spring boot", "springboot"],
    "Node.js": ["node.js", "nodejs", "node js"],
    "JavaScript": ["javascript", "es6", "vanilla js"],
    "TypeScript": ["typescript", "ts"],
    "React": ["react", "reactjs", "react.js"],
    "Next.js": ["next.js", "nextjs"],
    "Angular": ["angular"],
    "Vue.js": ["vue.js", "vuejs", "vue"],
    "HTML5": ["html5", "html"],
    "CSS3": ["css3", "css"],
    "SQL": ["sql"],
    "PostgreSQL": ["postgresql", "postgres"],
    "MySQL": ["mysql"],
    "MongoDB": ["mongodb", "mongo"],
    "Redis": ["redis"],
    "AWS": ["aws", "amazon web services"],
    "Amazon EC2": ["ec2", "amazon ec2"],
    "Amazon S3": ["s3", "amazon s3"],
    "Amazon DynamoDB": ["dynamodb", "dynamo db", "amazon dynamodb"],
    "Amazon SNS": ["sns", "amazon sns"],
    "Amazon SQS": ["sqs", "amazon sqs"],
    "AWS Lambda": ["lambda", "aws lambda"],
    "AWS IAM": ["iam", "aws iam", "instance profile"],
    "CloudFormation": ["cloudformation"],
    "Terraform": ["terraform", "iac"],
    "Docker": ["docker", "containerization"],
    "Kubernetes": ["kubernetes", "k8s", "eks"],
    "CI/CD": ["ci/cd", "cicd", "github actions", "jenkins", "gitlab ci"],
    "Linux": ["linux", "ubuntu", "bash", "shell scripting"],
    "Git": ["git", "github", "gitlab"],
    "REST APIs": ["rest api", "rest apis", "restful", "openapi"],
    "GraphQL": ["graphql"],
    "Microservices": ["microservices", "micro-services"],
    "Serverless": ["serverless"],
    "Boto3": ["boto3"],
    "Machine Learning": ["machine learning", "ml"],
    "Deep Learning": ["deep learning", "neural networks"],
    "NLP": ["nlp", "natural language processing", "text mining"],
    "LLMs": ["llm", "llms", "large language model", "rag", "langchain"],
    "PyTorch": ["pytorch"],
    "TensorFlow": ["tensorflow"],
    "Scikit-learn": ["scikit-learn", "sklearn"],
    "Pandas": ["pandas"],
    "NumPy": ["numpy"],
    "Data Engineering": ["data engineering", "etl", "data pipeline"],
    "Apache Spark": ["spark", "pyspark", "apache spark"],
    "Kafka": ["kafka", "apache kafka"],
    "Power BI": ["power bi", "powerbi"],
    "Tableau": ["tableau"],
    "Airflow": ["airflow", "apache airflow"],
    "Snowflake": ["snowflake"],
    "Cybersecurity": ["cybersecurity", "owasp", "penetration testing", "iam security"],
    "Agile": ["agile", "scrum", "kanban"],
    "System Design": ["system design", "distributed systems", "scalability"],
    "Product Management": ["product management", "roadmap", "stakeholder management"],
    "UI/UX Design": ["ui/ux", "figma", "wireframing", "user research"],
    "Testing": ["pytest", "unit testing", "integration testing", "selenium", "playwright"],
    "Monitoring": ["cloudwatch", "prometheus", "grafana", "datadog"],
    "Communication": ["communication", "mentoring", "leadership", "collaboration"],
}

CERTIFICATION_PATTERNS = [
    ("AWS Certified Solutions Architect", r"aws\s+certified\s+solutions\s+architect"),
    ("AWS Certified Developer", r"aws\s+certified\s+developer"),
    ("AWS Certified Cloud Practitioner", r"aws\s+certified\s+cloud\s+practitioner"),
    ("AWS Certified DevOps Engineer", r"aws\s+certified\s+devops"),
    ("AWS Certified Machine Learning", r"aws\s+certified\s+machine\s+learning"),
    ("Certified Kubernetes Administrator (CKA)", r"\bcka\b|certified\s+kubernetes\s+administrator"),
    ("CKAD", r"\bckad\b"),
    ("Google Cloud Certified", r"google\s+cloud\s+certified|gcp\s+certified"),
    ("Microsoft Azure Certified", r"azure\s+certified|az-\d{3}"),
    ("HashiCorp Terraform Associate", r"terraform\s+associate"),
    ("PMP", r"\bpmp\b|project\s+management\s+professional"),
    ("Scrum Master (CSM)", r"\bcsm\b|certified\s+scrum\s+master"),
]

INDIAN_CITIES_AND_HUBS = [
    "Bengaluru", "Bangalore", "Hyderabad", "Pune", "Mumbai", "Chennai",
    "Gurugram", "Gurgaon", "Noida", "New Delhi", "Delhi", "Kolkata",
    "Ahmedabad", "Kochi", "Jaipur", "Remote", "London", "Singapore",
    "San Francisco", "New York", "Toronto", "Berlin", "Seattle",
]

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "will", "have", "your",
    "about", "into", "their", "our", "are", "you", "who", "all", "can", "but",
    "role", "team", "work", "experience", "required", "preferred", "strong",
    "years", "year", "build", "using", "across", "including", "skills", "knowledge",
    "looking", "join", "must", "good", "excellent", "ability", "working", "design",
}


# ---------------------------------------------------------------------------
# Utility Helpers
# ---------------------------------------------------------------------------

def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def make_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8].upper()}"


def normalize_skill_list(raw: Any) -> list[str]:
    """Accepts a list or comma-separated string and returns deduplicated clean skill names."""
    if isinstance(raw, list):
        items = [str(x).strip() for x in raw]
    elif isinstance(raw, str):
        items = [x.strip() for x in re.split(r"[,;\n]+", raw)]
    else:
        items = []
    seen = set()
    cleaned = []
    for item in items:
        if not item:
            continue
        key = item.lower()
        if key not in seen:
            seen.add(key)
            cleaned.append(item)
    return cleaned


def decimal_to_native(obj: Any) -> Any:
    """Recursively converts DynamoDB Decimal objects to int/float for JSON serialization."""
    if isinstance(obj, list):
        return [decimal_to_native(i) for i in obj]
    if isinstance(obj, dict):
        return {k: decimal_to_native(v) for k, v in obj.items()}
    if isinstance(obj, Decimal):
        return int(obj) if obj % 1 == 0 else float(obj)
    return obj


def native_to_decimal(obj: Any) -> Any:
    """Recursively converts Python float values to Decimal for DynamoDB compatibility."""
    if isinstance(obj, list):
        return [native_to_decimal(i) for i in obj]
    if isinstance(obj, dict):
        return {k: native_to_decimal(v) for k, v in obj.items()}
    if isinstance(obj, float):
        return Decimal(str(round(obj, 4)))
    return obj


def allowed_file(filename: str) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


# ---------------------------------------------------------------------------
# Realistic Seed Data for Local Demo Mode (TalentRank AI Domain)
# ---------------------------------------------------------------------------

def build_seed_data() -> dict[str, Any]:
    """Generates domain-authentic recruiting jobs, ranked candidates, and SNS activity logs."""
    jobs = [
        {
            "job_id": "JOB-1001",
            "title": "Senior Python Cloud Engineer",
            "department": "Platform Engineering",
            "location": "Bengaluru (Hybrid)",
            "employment_type": "Full-time",
            "required_skills": ["Python", "Flask", "AWS", "Amazon DynamoDB", "REST APIs", "Docker", "Linux"],
            "preferred_skills": ["Boto3", "Amazon SNS", "AWS IAM", "Terraform", "CI/CD", "PostgreSQL"],
            "min_experience": 4,
            "education_level": "Bachelor's",
            "description": (
                "Architect and build scalable AWS-backed Python APIs, DynamoDB data pipelines, "
                "event-driven SNS notifications, and secure EC2/containerized microservices."
            ),
            "status": "Open",
            "created_at": "2026-11-28T09:00:00Z",
            "updated_at": "2026-12-12T11:30:00Z",
        },
        {
            "job_id": "JOB-1002",
            "title": "Applied ML & NLP Engineer",
            "department": "AI Systems",
            "location": "Hyderabad (Hybrid)",
            "employment_type": "Full-time",
            "required_skills": ["Python", "Machine Learning", "NLP", "PyTorch", "Scikit-learn", "SQL"],
            "preferred_skills": ["LLMs", "Deep Learning", "FastAPI", "AWS", "Docker", "Pandas"],
            "min_experience": 3,
            "education_level": "Master's",
            "description": (
                "Develop resume parsing, semantic matching, and intelligent ranking pipelines "
                "using modern NLP, embeddings, and production ML serving on cloud infrastructure."
            ),
            "status": "Open",
            "created_at": "2026-12-01T10:15:00Z",
            "updated_at": "2026-12-14T14:20:00Z",
        },
        {
            "job_id": "JOB-1003",
            "title": "Full-Stack Product Engineer",
            "department": "Recruiting SaaS",
            "location": "Pune (Remote OK)",
            "employment_type": "Full-time",
            "required_skills": ["JavaScript", "HTML5", "CSS3", "React", "Python", "REST APIs", "Git"],
            "preferred_skills": ["TypeScript", "Flask", "PostgreSQL", "AWS", "Testing", "UI/UX Design"],
            "min_experience": 2,
            "education_level": "Bachelor's",
            "description": (
                "Own responsive recruiter dashboards, interactive filtering interfaces, real-time "
                "candidate timelines, and accessible workflow experiences from API to browser."
            ),
            "status": "Open",
            "created_at": "2026-12-04T08:45:00Z",
            "updated_at": "2026-12-16T09:10:00Z",
        },
        {
            "job_id": "JOB-1004",
            "title": "DevOps & AWS Security Specialist",
            "department": "Cloud Infrastructure",
            "location": "Mumbai (On-site)",
            "employment_type": "Full-time",
            "required_skills": ["AWS", "AWS IAM", "Amazon EC2", "Docker", "Kubernetes", "CI/CD", "Linux", "Terraform"],
            "preferred_skills": ["Cybersecurity", "Monitoring", "Python", "Amazon S3", "Amazon SNS"],
            "min_experience": 5,
            "education_level": "Bachelor's",
            "description": (
                "Enforce least-privilege IAM instance profiles, harden EC2 deployments, automate "
                "infrastructure via Terraform, and maintain reliable observability stacks."
            ),
            "status": "Open",
            "created_at": "2026-12-06T12:00:00Z",
            "updated_at": "2026-12-18T15:05:00Z",
        },
    ]

    raw_candidates = [
        {
            "candidate_id": "CND-1001",
            "job_id": "JOB-1001",
            "status": "Shortlisted",
            "source": "Portal Upload",
            "notes": "Strong AWS IAM and DynamoDB production experience. Recommended for technical round.",
            "resume_filename": "aisha_patel_cloud_resume.txt",
            "created_at": "2026-12-15T10:12:00Z",
            "resume_text": (
                "Aisha Patel\n"
                "Bengaluru, India | aisha.patel@example.com | +91 98450 11234\n"
                "Senior Backend & AWS Engineer with 6+ years of experience building scalable REST APIs "
                "and event-driven cloud systems.\n"
                "Education: M.Tech in Computer Science, IIIT Bangalore (2019)\n"
                "Certifications: AWS Certified Solutions Architect, AWS Certified Developer\n"
                "Skills: Python, Flask, FastAPI, Boto3, AWS, Amazon EC2, Amazon DynamoDB, Amazon SNS, "
                "AWS IAM, Docker, Terraform, Linux, CI/CD, PostgreSQL, REST APIs, Git, Microservices, System Design\n"
                "Experience: Designed multi-region DynamoDB tables and SNS alert pipelines on EC2 using "
                "least-privilege IAM instance profiles processing 40k+ documents daily."
            ),
        },
        {
            "candidate_id": "CND-1002",
            "job_id": "JOB-1001",
            "status": "Interview",
            "source": "Referral",
            "notes": "System design interview scheduled for Friday 11:00 AM IST.",
            "resume_filename": "rohan_kulkarni_backend.txt",
            "created_at": "2026-12-16T07:40:00Z",
            "resume_text": (
                "Rohan Kulkarni\n"
                "Pune, India | rohan.kulkarni@example.com | +91 97650 88421\n"
                "Cloud Python Developer with 5 years experience delivering production Flask microservices "
                "and AWS serverless workflows.\n"
                "Education: B.E. in Information Technology, Pune University (2020)\n"
                "Certifications: AWS Certified Cloud Practitioner\n"
                "Skills: Python, Flask, AWS, Boto3, Amazon DynamoDB, Amazon S3, Docker, Linux, "
                "REST APIs, PostgreSQL, Redis, Git, CI/CD, Testing, Agile\n"
                "Experience: Migrated legacy monoliths to containerized Flask apps on EC2, cutting latency by 42%."
            ),
        },
        {
            "candidate_id": "CND-1003",
            "job_id": "JOB-1001",
            "status": "New",
            "source": "Direct Upload",
            "notes": "Solid Python fundamentals; needs deeper DynamoDB & IAM verification.",
            "resume_filename": "karthik_nair_python.txt",
            "created_at": "2026-12-19T14:22:00Z",
            "resume_text": (
                "Karthik Nair\n"
                "Kochi, India | karthik.nair@example.com | +91 94470 55312\n"
                "Software Engineer with 3 years of experience building web applications and REST APIs in Python.\n"
                "Education: B.Tech in Computer Science, NIT Calicut (2022)\n"
                "Skills: Python, Django, Flask, MySQL, PostgreSQL, Docker, Linux, REST APIs, Git, HTML5, CSS3, AWS\n"
                "Experience: Developed internal HR analytics endpoints and automated batch CSV processing jobs."
            ),
        },
        {
            "candidate_id": "CND-1004",
            "job_id": "JOB-1002",
            "status": "Shortlisted",
            "source": "Portal Upload",
            "notes": "Published NLP work on resume entity extraction; strong match for ranking engine.",
            "resume_filename": "priya_sharma_ml_nlp.txt",
            "created_at": "2026-12-15T16:05:00Z",
            "resume_text": (
                "Priya Sharma\n"
                "Hyderabad, India | priya.sharma@example.com | +91 99890 22109\n"
                "Applied ML & NLP Engineer with 4.5 years experience designing information extraction, "
                "document classification, and LLM/RAG ranking systems.\n"
                "Education: Master's in Data Science, University of Hyderabad (2021)\n"
                "Certifications: AWS Certified Machine Learning\n"
                "Skills: Python, Machine Learning, Deep Learning, NLP, LLMs, PyTorch, Scikit-learn, "
                "Pandas, NumPy, SQL, FastAPI, Docker, AWS, REST APIs, Git\n"
                "Experience: Built automated resume parsing models achieving 94% skill extraction F1 score "
                "deployed on AWS with sub-300ms inference."
            ),
        },
        {
            "candidate_id": "CND-1005",
            "job_id": "JOB-1002",
            "status": "Interview",
            "source": "LinkedIn Import",
            "notes": "Strong PyTorch and RAG background; checking production SQL depth.",
            "resume_filename": "vikram_desai_ai.txt",
            "created_at": "2026-12-17T09:50:00Z",
            "resume_text": (
                "Vikram Desai\n"
                "Bengaluru, India | vikram.desai@example.com | +91 98800 44329\n"
                "Machine Learning Engineer with 4 years of experience in NLP pipelines and recommendation engines.\n"
                "Education: M.Sc in Artificial Intelligence (2021)\n"
                "Skills: Python, Machine Learning, NLP, PyTorch, TensorFlow, Scikit-learn, LLMs, Pandas, "
                "SQL, Docker, AWS, Amazon S3, Airflow\n"
                "Experience: Engineered candidate-job similarity ranking pipelines reducing manual recruiter screening by 60%."
            ),
        },
        {
            "candidate_id": "CND-1006",
            "job_id": "JOB-1003",
            "status": "Shortlisted",
            "source": "Direct Upload",
            "notes": "Excellent portfolio of recruiting dashboards and accessible responsive UI.",
            "resume_filename": "neha_verma_fullstack.txt",
            "created_at": "2026-12-18T11:15:00Z",
            "resume_text": (
                "Neha Verma\n"
                "Pune, India | neha.verma@example.com | +91 98220 77810\n"
                "Full-Stack Engineer with 4 years of experience crafting responsive web interfaces and Flask APIs.\n"
                "Education: B.Tech in Software Engineering, VIT Vellore (2021)\n"
                "Skills: JavaScript, TypeScript, React, HTML5, CSS3, Python, Flask, PostgreSQL, "
                "REST APIs, Git, Testing, UI/UX Design, AWS, Docker, Agile\n"
                "Experience: Led frontend architecture for a SaaS analytics dashboard serving 12,000 weekly recruiters."
            ),
        },
        {
            "candidate_id": "CND-1007",
            "job_id": "JOB-1003",
            "status": "Hired",
            "source": "Referral",
            "notes": "Offer accepted. Onboarding scheduled for January 2027.",
            "resume_filename": "arjun_mehta_product_eng.txt",
            "created_at": "2026-12-10T13:30:00Z",
            "resume_text": (
                "Arjun Mehta\n"
                "Mumbai, India | arjun.mehta@example.com | +91 98200 66543\n"
                "Product-minded Full-Stack Developer with 5 years experience shipping React, Python, and AWS apps.\n"
                "Education: B.E. in Computer Engineering (2020)\n"
                "Skills: JavaScript, TypeScript, React, Next.js, HTML5, CSS3, Python, Flask, PostgreSQL, "
                "REST APIs, Git, Testing, AWS, Communication, Agile\n"
                "Experience: Owned end-to-end applicant tracking workflows, filter panels, and audit logs."
            ),
        },
        {
            "candidate_id": "CND-1008",
            "job_id": "JOB-1004",
            "status": "Shortlisted",
            "source": "Portal Upload",
            "notes": "CKA + AWS SA certified with hands-on IAM least-privilege hardening.",
            "resume_filename": "siddharth_rao_devops.txt",
            "created_at": "2026-12-17T18:10:00Z",
            "resume_text": (
                "Siddharth Rao\n"
                "Mumbai, India | siddharth.rao@example.com | +91 98190 33118\n"
                "Senior DevOps & Cloud Security Engineer with 7 years of AWS infrastructure experience.\n"
                "Education: B.Tech in Electronics & Communication (2018)\n"
                "Certifications: AWS Certified Solutions Architect, Certified Kubernetes Administrator (CKA), "
                "HashiCorp Terraform Associate\n"
                "Skills: AWS, AWS IAM, Amazon EC2, Amazon S3, Amazon SNS, Docker, Kubernetes, Terraform, "
                "CI/CD, Linux, Cybersecurity, Monitoring, Python, Bash, Git\n"
                "Experience: Hardened production AWS accounts with strict IAM instance profiles, VPC policies, "
                "and automated CloudWatch/SNS incident alerting."
            ),
        },
        {
            "candidate_id": "CND-1009",
            "job_id": "JOB-1004",
            "status": "Rejected",
            "source": "Portal Upload",
            "notes": "Primarily frontend experience; lacks required Kubernetes, IAM, and Terraform depth.",
            "resume_filename": "devika_joshi_resume.txt",
            "created_at": "2026-12-20T09:05:00Z",
            "resume_text": (
                "Devika Joshi\n"
                "Delhi, India | devika.joshi@example.com | +91 98110 99204\n"
                "Web Developer with 2 years experience in UI development and static websites.\n"
                "Education: BCA, Delhi University (2023)\n"
                "Skills: HTML5, CSS3, JavaScript, React, Git, UI/UX Design\n"
                "Experience: Built responsive marketing pages and landing templates for small businesses."
            ),
        },
        {
            "candidate_id": "CND-1010",
            "job_id": "JOB-1002",
            "status": "New",
            "source": "Direct Upload",
            "notes": "Promising data science foundation; strong Pandas and SQL profile.",
            "resume_filename": "meera_iyer_data_ml.txt",
            "created_at": "2026-12-21T06:50:00Z",
            "resume_text": (
                "Meera Iyer\n"
                "Chennai, India | meera.iyer@example.com | +91 98400 71290\n"
                "Data Scientist with 3 years experience in classification models, SQL analytics, and Python.\n"
                "Education: M.Sc in Applied Statistics, IIT Madras (2022)\n"
                "Skills: Python, Machine Learning, Scikit-learn, Pandas, NumPy, SQL, NLP, Tableau, AWS, Git\n"
                "Experience: Built churn prediction and text-tagging pipelines for enterprise support teams."
            ),
        },
    ]

    jobs_by_id = {j["job_id"]: j for j in jobs}
    candidates = []
    activity_logs = []

    for rc in raw_candidates:
        job = jobs_by_id[rc["job_id"]]
        parsed = parse_resume_text(rc["resume_text"], rc["resume_filename"])
        scoring = score_candidate_against_job(parsed, job)
        resume_hash = hashlib.sha256(rc["resume_text"].encode("utf-8")).hexdigest()[:16]
        candidate = {
            "candidate_id": rc["candidate_id"],
            "full_name": parsed["full_name"],
            "email": parsed["email"],
            "phone": parsed["phone"],
            "location": parsed["location"],
            "job_id": job["job_id"],
            "job_title": job["title"],
            "status": rc["status"],
            "match_score": scoring["match_score"],
            "score_breakdown": scoring["score_breakdown"],
            "matched_skills": scoring["matched_skills"],
            "missing_skills": scoring["missing_skills"],
            "preferred_matched": scoring["preferred_matched"],
            "extracted_skills": parsed["extracted_skills"],
            "experience_years": parsed["experience_years"],
            "education": parsed["education"],
            "certifications": parsed["certifications"],
            "summary": scoring["summary"],
            "strengths": scoring["strengths"],
            "gaps": scoring["gaps"],
            "resume_filename": rc["resume_filename"],
            "stored_filename": "",
            "resume_hash": resume_hash,
            "resume_text": rc["resume_text"],
            "notes": rc["notes"],
            "source": rc["source"],
            "created_at": rc["created_at"],
            "updated_at": rc["created_at"],
        }
        candidates.append(candidate)

        activity_logs.append({
            "log_id": make_id("LOG"),
            "entity_id": candidate["candidate_id"],
            "entity_type": "candidate",
            "event_type": "RESUME_UPLOADED_AND_RANKED",
            "event_timestamp": rc["created_at"],
            "actor": "AI Resume Engine",
            "message": (
                f"Parsed & ranked {candidate['full_name']} for {job['title']} "
                f"— Match Score: {candidate['match_score']}%"
            ),
            "metadata": {
                "candidate_name": candidate["full_name"],
                "job_id": job["job_id"],
                "job_title": job["title"],
                "match_score": candidate["match_score"],
            },
            "sns_message_id": f"sim-{uuid.uuid4().hex[:12]}",
            "delivery_mode": "SIMULATED_LOCAL",
            "topic_arn": SNS_TOPIC_ARN or "arn:aws:sns:ap-south-1:LOCAL-DEMO:TalentRank-Alerts",
        })

        if rc["status"] in ("Shortlisted", "Interview", "Hired"):
            activity_logs.append({
                "log_id": make_id("LOG"),
                "entity_id": candidate["candidate_id"],
                "entity_type": "sns",
                "event_type": STATUS_SNS_EVENTS[rc["status"]],
                "event_timestamp": rc["created_at"][:18] + "5Z",
                "actor": "Hiring Team",
                "message": (
                    f"SNS Alert: {candidate['full_name']} moved to '{rc['status']}' "
                    f"for {job['title']} ({candidate['match_score']}% match)."
                ),
                "metadata": {
                    "candidate_name": candidate["full_name"],
                    "status": rc["status"],
                    "job_title": job["title"],
                },
                "sns_message_id": f"sim-{uuid.uuid4().hex[:12]}",
                "delivery_mode": "SIMULATED_LOCAL",
                "topic_arn": SNS_TOPIC_ARN or "arn:aws:sns:ap-south-1:LOCAL-DEMO:TalentRank-Alerts",
            })

    # Seed one job-level activity log
    activity_logs.append({
        "log_id": make_id("LOG"),
        "entity_id": "SYSTEM",
        "entity_type": "job",
        "event_type": "JOB_CREATED",
        "event_timestamp": "2026-12-06T12:00:05Z",
        "actor": "Recruiter Admin",
        "message": "Published 4 active job requisitions to TalentRank AI screening queue.",
        "metadata": {"jobs_count": len(jobs)},
        "sns_message_id": f"sim-{uuid.uuid4().hex[:12]}",
        "delivery_mode": "SIMULATED_LOCAL",
        "topic_arn": SNS_TOPIC_ARN or "arn:aws:sns:ap-south-1:LOCAL-DEMO:TalentRank-Alerts",
    })

    activity_logs.sort(key=lambda x: x["event_timestamp"], reverse=True)
    return {"jobs": jobs, "candidates": candidates, "activity_logs": activity_logs}


# ---------------------------------------------------------------------------
# Resume Text Extraction, Parsing & AI Match Scoring Engine
# ---------------------------------------------------------------------------

def extract_text_from_upload(file_storage) -> str:
    """Safely extracts plain text from .txt, .md, .pdf, or .docx uploaded resumes."""
    filename = secure_filename(file_storage.filename or "")
    ext = filename.rsplit(".", 1)[1].lower() if "." in filename else ""
    raw_bytes = file_storage.read()
    file_storage.seek(0)

    if ext in ("txt", "md"):
        return raw_bytes.decode("utf-8", errors="replace").strip()

    if ext == "pdf":
        if PdfReader is None:
            raise ValueError("PDF parsing library (pypdf) is not installed on the server.")
        reader = PdfReader(io.BytesIO(raw_bytes))
        pages = [page.extract_text() or "" for page in reader.pages]
        text = "\n".join(pages).strip()
        if not text:
            raise ValueError("Could not extract readable text from this PDF (it may be scanned/image-only).")
        return text

    if ext == "docx":
        if docx is None:
            raise ValueError("DOCX parsing library (python-docx) is not installed on the server.")
        document = docx.Document(io.BytesIO(raw_bytes))
        lines = [p.text for p in document.paragraphs if p.text.strip()]
        for table in document.tables:
            for row in table.rows:
                row_text = " | ".join(cell.text.strip() for cell in row.cells if cell.text.strip())
                if row_text:
                    lines.append(row_text)
        text = "\n".join(lines).strip()
        if not text:
            raise ValueError("Could not extract readable text from this DOCX file.")
        return text

    raise ValueError(f"Unsupported file format '.{ext}'. Upload PDF, DOCX, TXT, or MD.")


def extract_skills(text: str) -> list[str]:
    text_lower = text.lower()
    found = []
    for canonical, aliases in SKILL_TAXONOMY.items():
        for alias in aliases:
            pattern = r"(?<![a-zA-Z0-9])" + re.escape(alias) + r"(?![a-zA-Z0-9])"
            if re.search(pattern, text_lower):
                found.append(canonical)
                break
    return found


def extract_experience_years(text: str) -> float:
    text_lower = text.lower()
    matches = re.findall(r"(\d+(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)\s*(?:of\s+)?(?:experience|exp)?", text_lower)
    explicit = [float(m) for m in matches if 0 <= float(m) <= 40]
    if explicit:
        return round(max(explicit), 1)

    # Fallback: infer from year ranges like 2020 - 2024 or 2021 - Present
    current_year = datetime.now(timezone.utc).year
    ranges = re.findall(r"\b(20\d{2}|199\d)\s*[-–—to]+\s*(present|current|now|20\d{2}|199\d)\b", text_lower)
    spans = []
    for start_s, end_s in ranges:
        start_y = int(start_s)
        end_y = current_year if end_s in ("present", "current", "now") else int(end_s)
        if 0 < end_y - start_y <= 35:
            spans.append(end_y - start_y)
    if spans:
        return round(float(max(spans)), 1)
    return 0.0


def extract_education(text: str) -> str:
    text_lower = text.lower()
    patterns = [
        ("PhD / Doctorate", r"\bph\.?d\b|\bdoctorate\b"),
        ("Master's (M.Tech)", r"\bm\.?\s*tech\b"),
        ("Master's (M.Sc)", r"\bm\.?\s*sc\b"),
        ("Master's (MBA)", r"\bmba\b"),
        ("Master's (MCA)", r"\bmca\b"),
        ("Master's Degree", r"\bmaster'?s\b|\bm\.s\.?\b"),
        ("Bachelor's (B.Tech)", r"\bb\.?\s*tech\b"),
        ("Bachelor's (B.E.)", r"\bb\.?\s*e\b\.?\s+in\b|\bbachelor\s+of\s+engineering\b"),
        ("Bachelor's (B.Sc)", r"\bb\.?\s*sc\b"),
        ("Bachelor's (BCA)", r"\bbca\b"),
        ("Bachelor's Degree", r"\bbachelor'?s\b|\bb\.s\.?\b"),
        ("Diploma", r"\bdiploma\b"),
    ]
    for label, pat in patterns:
        if re.search(pat, text_lower):
            return label
    return "Not Specified"


def education_to_rank(edu_label: str) -> int:
    low = (edu_label or "").lower()
    for key, rank in sorted(EDUCATION_RANK.items(), key=lambda kv: -kv[1]):
        if key in low:
            return rank
    return 0


def parse_resume_text(text: str, filename: str = "", override_name: str = "") -> dict[str, Any]:
    """Parses structured candidate details from raw resume text using deterministic NLP rules."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]

    # Email
    email_match = re.search(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}", text)
    email = email_match.group(0).lower() if email_match else ""

    # Phone (international and Indian mobile friendly)
    phone_match = re.search(r"(\+?\d{1,3}[\s\-]?)?(?:\(?\d{3,5}\)?[\s\-]?)?\d{4,5}[\s\-]?\d{4,5}", text)
    phone = phone_match.group(0).strip() if phone_match and len(re.sub(r"\D", "", phone_match.group(0))) >= 10 else ""

    # Candidate Name
    full_name = override_name.strip()
    if not full_name:
        for line in lines[:5]:
            clean = re.sub(r"[|,•].*$", "", line).strip()
            if (
                2 <= len(clean.split()) <= 4
                and not re.search(r"[@\d]|resume|curriculum|vitae|profile|summary|engineer|developer", clean, re.I)
                and re.match(r"^[A-Za-z.\s'-]+$", clean)
            ):
                full_name = clean.title()
                break
    if not full_name and filename:
        stem = Path(filename).stem
        stem = re.sub(r"[_.\-]+", " ", stem)
        stem = re.sub(r"\b(resume|cv|final|updated|cloud|ml|backend|frontend|fullstack|python|devops|ai)\b", "", stem, flags=re.I)
        stem = " ".join(stem.split())
        full_name = stem.title() if stem else "Unnamed Candidate"
    if not full_name:
        full_name = "Unnamed Candidate"

    # Location
    location = "Not Specified"
    for hub in INDIAN_CITIES_AND_HUBS:
        if re.search(r"\b" + re.escape(hub) + r"\b", text, re.I):
            location = "Bengaluru" if hub.lower() == "bangalore" else hub
            break

    skills = extract_skills(text)
    experience_years = extract_experience_years(text)
    education = extract_education(text)
    certifications = [
        label for label, pat in CERTIFICATION_PATTERNS if re.search(pat, text, re.I)
    ]

    return {
        "full_name": full_name,
        "email": email,
        "phone": phone,
        "location": location,
        "extracted_skills": skills,
        "experience_years": experience_years,
        "education": education,
        "certifications": certifications,
    }


def _skill_present(target: str, candidate_skills_lower: set[str], text_lower: str) -> bool:
    t_low = target.lower().strip()
    if t_low in candidate_skills_lower:
        return True
    # Also check canonical aliases
    for canonical, aliases in SKILL_TAXONOMY.items():
        if canonical.lower() == t_low or t_low in aliases:
            if canonical.lower() in candidate_skills_lower:
                return True
            for alias in aliases:
                if re.search(r"(?<![a-zA-Z0-9])" + re.escape(alias) + r"(?![a-zA-Z0-9])", text_lower):
                    return True
    return bool(re.search(r"(?<![a-zA-Z0-9])" + re.escape(t_low) + r"(?![a-zA-Z0-9])", text_lower))


def score_candidate_against_job(parsed: dict[str, Any], job: dict[str, Any], resume_text: str = "") -> dict[str, Any]:
    """
    Transparent weighted AI Match Scoring:
      - Skills Fit: 50% (Required 75% weight, Preferred 25% weight)
      - Experience Alignment: 25%
      - Education Level Fit: 15%
      - Role Keyword Relevance & Certifications: 10%
    """
    req_skills = normalize_skill_list(job.get("required_skills", []))
    pref_skills = normalize_skill_list(job.get("preferred_skills", []))
    candidate_skills = normalize_skill_list(parsed.get("extracted_skills", []))
    cand_lower = {s.lower() for s in candidate_skills}
    raw_lower = (resume_text or parsed.get("resume_text", "")).lower()

    matched_req = [s for s in req_skills if _skill_present(s, cand_lower, raw_lower)]
    missing_req = [s for s in req_skills if s not in matched_req]
    matched_pref = [s for s in pref_skills if _skill_present(s, cand_lower, raw_lower)]

    req_ratio = (len(matched_req) / len(req_skills)) if req_skills else 1.0
    pref_ratio = (len(matched_pref) / len(pref_skills)) if pref_skills else 0.7
    skills_score = round((req_ratio * 0.75 + pref_ratio * 0.25) * 100, 1)

    # Experience score
    exp_years = float(parsed.get("experience_years", 0) or 0)
    min_exp = float(job.get("min_experience", 0) or 0)
    if min_exp <= 0:
        exp_score = 92.0
    elif exp_years >= min_exp:
        # Full credit plus slight bonus capped at 100
        exp_score = min(100.0, round(88.0 + (exp_years - min_exp) * 4.0, 1))
    else:
        exp_score = round(max(20.0, (exp_years / min_exp) * 85.0), 1)

    # Education score
    cand_edu_rank = education_to_rank(parsed.get("education", ""))
    req_edu_rank = education_to_rank(job.get("education_level", "Bachelor's"))
    if req_edu_rank == 0:
        edu_score = 90.0
    elif cand_edu_rank >= req_edu_rank:
        edu_score = 100.0 if cand_edu_rank > req_edu_rank else 92.0
    elif cand_edu_rank == req_edu_rank - 1 and cand_edu_rank > 0:
        edu_score = 72.0
    elif cand_edu_rank == 0:
        edu_score = 60.0
    else:
        edu_score = 48.0

    # Role Keyword & Certification bonus
    role_text = f"{job.get('title', '')} {job.get('description', '')}".lower()
    role_tokens = {
        tok for tok in re.findall(r"[a-z]{4,}", role_text) if tok not in STOPWORDS
    }
    search_corpus = f"{raw_lower} {' '.join(cand_lower)}"
    if role_tokens:
        hits = sum(1 for tok in role_tokens if tok in search_corpus)
        kw_ratio = min(1.0, hits / max(4, min(len(role_tokens), 12)))
    else:
        kw_ratio = 0.65
    certs = parsed.get("certifications", [])
    cert_bonus = min(18.0, len(certs) * 9.0)
    keyword_score = min(100.0, round(kw_ratio * 82.0 + cert_bonus, 1))

    total_score = round(
        skills_score * 0.50 + exp_score * 0.25 + edu_score * 0.15 + keyword_score * 0.10,
        1,
    )

    strengths = []
    if len(matched_req) == len(req_skills) and req_skills:
        strengths.append(f"Matches 100% of required core skills ({len(matched_req)}/{len(req_skills)}).")
    elif matched_req:
        strengths.append(f"Matches {len(matched_req)}/{len(req_skills)} required skills: {', '.join(matched_req[:5])}.")
    if matched_pref:
        strengths.append(f"Bonus preferred skills: {', '.join(matched_pref[:4])}.")
    if exp_years >= min_exp and min_exp > 0:
        strengths.append(f"Exceeds or meets experience bar ({exp_years} yrs vs {min_exp:g} yrs required).")
    if certs:
        strengths.append(f"Holds verified certifications: {', '.join(certs[:2])}.")
    if not strengths:
        strengths.append("Resume parsed cleanly and added to centralized talent pool.")

    gaps = []
    if missing_req:
        gaps.append(f"Missing required skills: {', '.join(missing_req[:5])}.")
    if exp_years < min_exp:
        gaps.append(f"Below minimum experience ({exp_years} yrs vs {min_exp:g} yrs required).")
    if cand_edu_rank < req_edu_rank:
        gaps.append(f"Education ({parsed.get('education', 'Not Specified')}) is below preferred {job.get('education_level')}.")
    if not gaps:
        gaps.append("No major gaps identified against this job requisition.")

    tier = (
        "Strong Match" if total_score >= 82
        else "Good Fit" if total_score >= 68
        else "Partial Fit" if total_score >= 50
        else "Low Match"
    )
    summary = (
        f"{tier} ({total_score}%) for {job.get('title', 'role')}. "
        f"{parsed.get('full_name', 'Candidate')} brings {exp_years:g} yrs experience, "
        f"{parsed.get('education', 'unspecified education')}, and {len(matched_req)}/{len(req_skills)} required skills."
    )

    return {
        "match_score": total_score,
        "score_breakdown": {
            "skills": skills_score,
            "experience": exp_score,
            "education": edu_score,
            "keywords": keyword_score,
        },
        "matched_skills": matched_req,
        "missing_skills": missing_req,
        "preferred_matched": matched_pref,
        "strengths": strengths,
        "gaps": gaps,
        "summary": summary,
    }


# ---------------------------------------------------------------------------
# Storage & Notification Layer (Strict Separation: Local Mode vs. AWS Mode)
# ---------------------------------------------------------------------------

class LocalDataStore:
    """Thread-safe persistent JSON datastore stored under instance/demo_data.json."""

    mode = "local"

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.RLock()
        if not self.path.exists():
            self._write_unsafe(build_seed_data())

    def _read_unsafe(self) -> dict[str, Any]:
        if not self.path.exists():
            data = build_seed_data()
            self._write_unsafe(data)
            return data
        with self.path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        data.setdefault("jobs", [])
        data.setdefault("candidates", [])
        data.setdefault("activity_logs", [])
        return data

    def _write_unsafe(self, data: dict[str, Any]) -> None:
        tmp_path = self.path.with_suffix(".tmp")
        with tmp_path.open("w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, ensure_ascii=False)
        tmp_path.replace(self.path)

    def reset_seed(self) -> dict[str, Any]:
        with self._lock:
            seed = build_seed_data()
            self._write_unsafe(seed)
            return seed

    # Jobs CRUD
    def list_jobs(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._read_unsafe()["jobs"])

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            for job in self._read_unsafe()["jobs"]:
                if job["job_id"] == job_id:
                    return dict(job)
            return None

    def put_job(self, job: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            data = self._read_unsafe()
            jobs = [j for j in data["jobs"] if j["job_id"] != job["job_id"]]
            jobs.insert(0, job)
            data["jobs"] = jobs
            self._write_unsafe(data)
            return job

    def delete_job(self, job_id: str) -> bool:
        with self._lock:
            data = self._read_unsafe()
            before = len(data["jobs"])
            data["jobs"] = [j for j in data["jobs"] if j["job_id"] != job_id]
            if len(data["jobs"]) == before:
                return False
            self._write_unsafe(data)
            return True

    # Candidates CRUD
    def list_candidates(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._read_unsafe()["candidates"])

    def get_candidate(self, candidate_id: str) -> dict[str, Any] | None:
        with self._lock:
            for cand in self._read_unsafe()["candidates"]:
                if cand["candidate_id"] == candidate_id:
                    return dict(cand)
            return None

    def put_candidate(self, candidate: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            data = self._read_unsafe()
            cands = [c for c in data["candidates"] if c["candidate_id"] != candidate["candidate_id"]]
            cands.insert(0, candidate)
            data["candidates"] = cands
            self._write_unsafe(data)
            return candidate

    def delete_candidate(self, candidate_id: str) -> bool:
        with self._lock:
            data = self._read_unsafe()
            before = len(data["candidates"])
            data["candidates"] = [c for c in data["candidates"] if c["candidate_id"] != candidate_id]
            if len(data["candidates"]) == before:
                return False
            self._write_unsafe(data)
            return True

    # Activity / SNS Logs
    def list_logs(self, entity_id: str | None = None, event_type: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            logs = list(self._read_unsafe()["activity_logs"])
        if entity_id:
            logs = [lg for lg in logs if lg.get("entity_id") == entity_id]
        if event_type:
            logs = [lg for lg in logs if lg.get("event_type") == event_type]
        logs.sort(key=lambda x: x.get("event_timestamp", ""), reverse=True)
        return logs[:limit]

    def put_log(self, log_entry: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            data = self._read_unsafe()
            data["activity_logs"].insert(0, log_entry)
            # Keep local file bounded cleanly
            data["activity_logs"] = data["activity_logs"][:500]
            self._write_unsafe(data)
            return log_entry


class DynamoDBStore:
    """
    Production AWS data store backed by Amazon DynamoDB.
    Uses Boto3's default credential provider chain (IAM Role / EC2 Instance Profile).
    Never accepts or stores static AWS keys.
    """

    mode = "aws"

    def __init__(
        self,
        region: str,
        jobs_table: str,
        candidates_table: str,
        activity_table: str,
    ) -> None:
        self.region = region
        self.dynamodb = boto3.resource("dynamodb", region_name=region)
        self.jobs_table = self.dynamodb.Table(jobs_table)
        self.candidates_table = self.dynamodb.Table(candidates_table)
        self.activity_table = self.dynamodb.Table(activity_table)
        self.table_names = {
            "jobs": jobs_table,
            "candidates": candidates_table,
            "activity": activity_table,
        }

    def health_check(self) -> None:
        """Verifies tables exist and credentials are authorized."""
        for tbl in (self.jobs_table, self.candidates_table, self.activity_table):
            tbl.load()

    def _scan_all(self, table) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        resp = table.scan()
        items.extend(resp.get("Items", []))
        while "LastEvaluatedKey" in resp:
            resp = table.scan(ExclusiveStartKey=resp["LastEvaluatedKey"])
            items.extend(resp.get("Items", []))
        return [decimal_to_native(it) for it in items]

    # Jobs CRUD
    def list_jobs(self) -> list[dict[str, Any]]:
        jobs = self._scan_all(self.jobs_table)
        jobs.sort(key=lambda x: x.get("created_at", ""), reverse=True)
        return jobs

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        resp = self.jobs_table.get_item(Key={"job_id": job_id})
        item = resp.get("Item")
        return decimal_to_native(item) if item else None

    def put_job(self, job: dict[str, Any]) -> dict[str, Any]:
        self.jobs_table.put_item(Item=native_to_decimal(job))
        return job

    def delete_job(self, job_id: str) -> bool:
        existing = self.get_job(job_id)
        if not existing:
            return False
        self.jobs_table.delete_item(Key={"job_id": job_id})
        return True

    # Candidates CRUD
    def list_candidates(self) -> list[dict[str, Any]]:
        cands = self._scan_all(self.candidates_table)
        cands.sort(key=lambda x: x.get("created_at", ""), reverse=True)
        return cands

    def get_candidate(self, candidate_id: str) -> dict[str, Any] | None:
        resp = self.candidates_table.get_item(Key={"candidate_id": candidate_id})
        item = resp.get("Item")
        return decimal_to_native(item) if item else None

    def put_candidate(self, candidate: dict[str, Any]) -> dict[str, Any]:
        self.candidates_table.put_item(Item=native_to_decimal(candidate))
        return candidate

    def delete_candidate(self, candidate_id: str) -> bool:
        existing = self.get_candidate(candidate_id)
        if not existing:
            return False
        self.candidates_table.delete_item(Key={"candidate_id": candidate_id})
        return True

    # Activity / SNS Logs
    def list_logs(self, entity_id: str | None = None, event_type: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        if entity_id:
            resp = self.activity_table.query(
                KeyConditionExpression=boto3.dynamodb.conditions.Key("entity_id").eq(entity_id),
                ScanIndexForward=False,
                Limit=limit,
            )
            logs = [decimal_to_native(it) for it in resp.get("Items", [])]
        else:
            logs = self._scan_all(self.activity_table)
            logs.sort(key=lambda x: x.get("event_timestamp", ""), reverse=True)
        if event_type:
            logs = [lg for lg in logs if lg.get("event_type") == event_type]
        return logs[:limit]

    def put_log(self, log_entry: dict[str, Any]) -> dict[str, Any]:
        self.activity_table.put_item(Item=native_to_decimal(log_entry))
        return log_entry


class NotificationService:
    """Publishes real Amazon SNS alerts in AWS mode or simulates & logs them in Local Demo Mode."""

    def __init__(self, mode: str, region: str, topic_arn: str, store) -> None:
        self.mode = mode
        self.region = region
        self.topic_arn = topic_arn
        self.store = store
        self.sns_client = None
        if mode == "aws" and topic_arn:
            self.sns_client = boto3.client("sns", region_name=region)

    def publish_event(
        self,
        entity_id: str,
        entity_type: str,
        event_type: str,
        subject: str,
        message: str,
        actor: str = "TalentRank AI",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        timestamp = f"{utc_now_iso()}-{uuid.uuid4().hex[:4]}"
        payload = {
            "event_type": event_type,
            "entity_id": entity_id,
            "subject": subject,
            "message": message,
            "actor": actor,
            "timestamp": timestamp,
            "metadata": metadata or {},
        }

        delivery_mode = "SIMULATED_LOCAL"
        sns_message_id = f"sim-{uuid.uuid4().hex[:12]}"
        topic_used = self.topic_arn or f"arn:aws:sns:{self.region}:LOCAL-DEMO:TalentRank-Alerts"
        error_note = ""

        if self.mode == "aws" and self.sns_client and self.topic_arn:
            try:
                resp = self.sns_client.publish(
                    TopicArn=self.topic_arn,
                    Subject=subject[:100],
                    Message=json.dumps(payload, indent=2),
                    MessageAttributes={
                        "event_type": {"DataType": "String", "StringValue": event_type}
                    },
                )
                sns_message_id = resp.get("MessageId", "")
                delivery_mode = "AWS_SNS"
            except (ClientError, BotoCoreError, NoCredentialsError) as exc:
                delivery_mode = "AWS_SNS_ERROR"
                sns_message_id = ""
                error_note = str(exc)

        log_entry = {
            "log_id": make_id("LOG"),
            "entity_id": entity_id,
            "entity_type": entity_type,
            "event_type": event_type,
            "event_timestamp": timestamp,
            "actor": actor,
            "message": message,
            "metadata": {**(metadata or {}), **({"error": error_note} if error_note else {})},
            "sns_message_id": sns_message_id,
            "delivery_mode": delivery_mode,
            "topic_arn": topic_used,
        }
        try:
            self.store.put_log(log_entry)
        except Exception:
            # Do not break main user flow if audit write encounters transient error
            pass
        return log_entry


def initialize_platform():
    """Selects AWS Mode vs Local Demo Mode safely without ever exposing or requesting keys."""
    if APP_MODE_REQUESTED == "local":
        store = LocalDataStore(DEMO_DATA_PATH)
        reason = "Explicitly running in Local Demo Mode (APP_MODE=local)."
        notifier = NotificationService("local", AWS_REGION, SNS_TOPIC_ARN, store)
        return store, notifier, "local", reason

    try:
        dynamo_store = DynamoDBStore(
            region=AWS_REGION,
            jobs_table=JOBS_TABLE_NAME,
            candidates_table=CANDIDATES_TABLE_NAME,
            activity_table=ACTIVITY_TABLE_NAME,
        )
        dynamo_store.health_check()
        notifier = NotificationService("aws", AWS_REGION, SNS_TOPIC_ARN, dynamo_store)
        reason = "Connected to Amazon DynamoDB via Boto3 default credential chain (IAM Role / Instance Profile)."
        return dynamo_store, notifier, "aws", reason
    except (NoCredentialsError, EndpointConnectionError, ClientError, BotoCoreError, Exception) as exc:
        if APP_MODE_REQUESTED == "aws":
            raise RuntimeError(
                f"APP_MODE=aws requested, but AWS DynamoDB initialization failed: {exc}"
            ) from exc
        store = LocalDataStore(DEMO_DATA_PATH)
        short_err = type(exc).__name__
        reason = (
            f"AWS resources unavailable locally ({short_err}). "
            "Automatically running in persistent Local Demo Mode using instance/demo_data.json."
        )
        notifier = NotificationService("local", AWS_REGION, SNS_TOPIC_ARN, store)
        return store, notifier, "local", reason


# ---------------------------------------------------------------------------
# AI Recruiter Assistant Chatbot (Grounded in Live Candidate & Job Records)
# ---------------------------------------------------------------------------

def answer_recruiter_query(query: str, jobs: list[dict[str, Any]], candidates: list[dict[str, Any]]) -> dict[str, Any]:
    q = (query or "").strip()
    ql = q.lower()
    if not q:
        return {
            "intent": "empty",
            "reply": "Ask me anything about your candidates, skill matches, comparisons, or hiring pipeline.",
            "candidates": [],
            "suggestions": [
                "Top 3 candidates for Senior Python Cloud Engineer",
                "Find candidates with AWS and DynamoDB",
                "What skills are missing across applicants?",
                "Give me a pipeline summary",
            ],
        }

    # Helper: detect referenced job
    matched_job = None
    for job in jobs:
        title_l = job["title"].lower()
        if job["job_id"].lower() in ql or title_l in ql:
            matched_job = job
            break
    if not matched_job:
        best_hits = 0
        for job in jobs:
            tokens = [t for t in re.findall(r"[a-z]{3,}", job["title"].lower()) if t not in {"senior", "engineer", "and"}]
            hits = sum(1 for tok in tokens if tok in ql)
            if hits > best_hits:
                best_hits = hits
                matched_job = job

    # Helper: detect referenced candidate names
    mentioned_candidates = []
    for c in candidates:
        name_l = c["full_name"].lower()
        first_name = name_l.split()[0] if name_l.split() else ""
        if name_l in ql or (len(first_name) >= 4 and re.search(r"\b" + re.escape(first_name) + r"\b", ql)):
            mentioned_candidates.append(c)

    # Helper: compact candidate card
    def card(c: dict[str, Any]) -> dict[str, Any]:
        return {
            "candidate_id": c["candidate_id"],
            "full_name": c["full_name"],
            "job_title": c["job_title"],
            "match_score": c["match_score"],
            "status": c["status"],
            "experience_years": c["experience_years"],
            "matched_skills": c.get("matched_skills", [])[:5],
            "location": c.get("location", ""),
        }

    # 1. Draft interview invite / outreach email
    if any(w in ql for w in ("draft", "email", "invite", "outreach", "message")) and mentioned_candidates:
        target = mentioned_candidates[0]
        top_skills = ", ".join(target.get("matched_skills", [])[:3]) or "your technical background"
        reply = (
            f"Here is a ready-to-send interview invitation draft for {target['full_name']}:\n\n"
            f"Subject: Interview Invitation — {target['job_title']} at TalentRank AI\n\n"
            f"Hi {target['full_name'].split()[0]},\n\n"
            f"Thank you for applying for the {target['job_title']} role. Our team was impressed by "
            f"your {target['experience_years']:g} years of experience and strong fit in {top_skills} "
            f"(AI match score: {target['match_score']}%).\n\n"
            f"We would love to invite you for a 45-minute technical interview this week. "
            f"Please reply with two preferred time slots.\n\n"
            f"Best regards,\nHiring Team"
        )
        return {
            "intent": "draft_invite",
            "reply": reply,
            "candidates": [card(target)],
            "suggestions": [
                f"Compare {target['full_name']} with top candidate",
                "Show all shortlisted candidates",
                "Give me a pipeline summary",
            ],
        }

    # 2. Compare two candidates
    if "compare" in ql and len(mentioned_candidates) >= 2:
        a, b = mentioned_candidates[0], mentioned_candidates[1]
        winner = a if a["match_score"] >= b["match_score"] else b
        shared = sorted(set(a.get("extracted_skills", [])) & set(b.get("extracted_skills", [])))
        only_a = sorted(set(a.get("extracted_skills", [])) - set(b.get("extracted_skills", [])))[:5]
        only_b = sorted(set(b.get("extracted_skills", [])) - set(a.get("extracted_skills", [])))[:5]
        reply = (
            f"Head-to-head comparison: {a['full_name']} vs. {b['full_name']}\n\n"
            f"• Match Score: {a['full_name']} {a['match_score']}% vs {b['full_name']} {b['match_score']}%\n"
            f"• Experience: {a['experience_years']:g} yrs vs {b['experience_years']:g} yrs\n"
            f"• Stage: {a['status']} vs {b['status']}\n"
            f"• Shared Skills: {', '.join(shared[:6]) or 'None'}\n"
            f"• Unique to {a['full_name'].split()[0]}: {', '.join(only_a) or 'None'}\n"
            f"• Unique to {b['full_name'].split()[0]}: {', '.join(only_b) or 'None'}\n\n"
            f"Recommendation: {winner['full_name']} leads overall by "
            f"{abs(round(a['match_score'] - b['match_score'], 1))} percentage points."
        )
        return {
            "intent": "compare",
            "reply": reply,
            "candidates": [card(a), card(b)],
            "suggestions": [
                f"Draft an interview invite for {winner['full_name']}",
                "What skills are missing across applicants?",
                "Who are the top 3 candidates overall?",
            ],
        }

    # 3. Missing skills / gap analysis
    if any(w in ql for w in ("missing", "gap", "weak", "lack")):
        pool = [c for c in candidates if not matched_job or c["job_id"] == matched_job["job_id"]]
        counter: Counter[str] = Counter()
        for c in pool:
            for sk in c.get("missing_skills", []):
                counter[sk] += 1
        scope_label = matched_job["title"] if matched_job else "all open roles"
        if not counter:
            reply = f"No recurring required skill gaps found across candidates for {scope_label}."
        else:
            top_gaps = ", ".join(f"{sk} ({cnt} candidate{'s' if cnt != 1 else ''})" for sk, cnt in counter.most_common(6))
            reply = (
                f"Most frequently missing required skills for {scope_label}:\n"
                f"{top_gaps}\n\n"
                f"Tip: Consider broadening sourcing channels or adjusting required vs. preferred skills on the Jobs page."
            )
        return {
            "intent": "skill_gaps",
            "reply": reply,
            "candidates": [card(c) for c in sorted(pool, key=lambda x: x["match_score"], reverse=True)[:3]],
            "suggestions": [
                f"Top 3 candidates for {matched_job['title']}" if matched_job else "Top 3 candidates overall",
                "Show shortlisted candidates",
                "Give me a pipeline summary",
            ],
        }

    # 4. Pipeline / overview summary
    if any(w in ql for w in ("summary", "overview", "pipeline", "stats", "how many", "status report")):
        by_status = Counter(c["status"] for c in candidates)
        avg_score = round(sum(c["match_score"] for c in candidates) / len(candidates), 1) if candidates else 0
        top_c = max(candidates, key=lambda x: x["match_score"]) if candidates else None
        status_lines = " | ".join(f"{s}: {by_status.get(s, 0)}" for s in VALID_STATUSES)
        reply = (
            f"Live Hiring Pipeline Summary ({len(candidates)} candidates across {len(jobs)} jobs)\n\n"
            f"• Stages: {status_lines}\n"
            f"• Average AI Match Score: {avg_score}%\n"
            + (f"• Highest-Ranked Candidate: {top_c['full_name']} ({top_c['match_score']}% for {top_c['job_title']})\n" if top_c else "")
        )
        return {
            "intent": "summary",
            "reply": reply,
            "candidates": [card(top_c)] if top_c else [],
            "suggestions": [
                "Show shortlisted candidates",
                "Top 3 candidates for Senior Python Cloud Engineer",
                "What skills are missing across applicants?",
            ],
        }

    # 5. Filtered search (skills, experience, status, job)
    skill_query_text = q
    if matched_job:
        skill_query_text = re.sub(re.escape(matched_job["title"]), " ", skill_query_text, flags=re.I)
    queried_skills = extract_skills(skill_query_text)
    exp_match = re.search(r"(?:over|above|at least|>=?|more than)\s*(\d+(?:\.\d+)?)\s*(?:years?|yrs?)?", ql)
    min_exp_filter = float(exp_match.group(1)) if exp_match else 0.0
    status_filter = next((s for s in VALID_STATUSES if s.lower() in ql), None)
    num_match = re.search(r"\btop\s+(\d+)\b", ql)
    limit = min(10, int(num_match.group(1))) if num_match else 5

    filtered = list(candidates)
    if matched_job and any(w in ql for w in ("for", "role", "job", "top", "best", "rank")):
        filtered = [c for c in filtered if c["job_id"] == matched_job["job_id"]]
    if status_filter:
        filtered = [c for c in filtered if c["status"] == status_filter]
    if min_exp_filter > 0:
        filtered = [c for c in filtered if float(c.get("experience_years", 0)) >= min_exp_filter]
    if queried_skills:
        q_lower = {s.lower() for s in queried_skills}
        filtered = [
            c for c in filtered
            if all(sk in {x.lower() for x in c.get("extracted_skills", [])} for sk in q_lower)
        ]

    # Relax skill filter from AND -> OR if zero results
    relaxed_note = ""
    if not filtered and queried_skills:
        q_lower = {s.lower() for s in queried_skills}
        filtered = [
            c for c in candidates
            if any(sk in {x.lower() for x in c.get("extracted_skills", [])} for sk in q_lower)
        ]
        if filtered:
            relaxed_note = f"No candidate matched all of {', '.join(queried_skills)}, so here are partial matches:\n"

    filtered.sort(key=lambda x: x["match_score"], reverse=True)
    results = filtered[:limit]

    if not results:
        reply = (
            "I couldn't find any candidates matching those exact criteria. "
            "Try asking for a broader skill set, a different job role, or request a pipeline summary."
        )
    else:
        criteria = []
        if status_filter:
            criteria.append(f"stage '{status_filter}'")
        if queried_skills:
            criteria.append(f"skills [{', '.join(queried_skills)}]")
        if min_exp_filter > 0:
            criteria.append(f"experience >= {min_exp_filter:g} yrs")
        if matched_job and not queried_skills and any(w in ql for w in ("for", "role", "job", "top", "best")):
            criteria.append(f"role '{matched_job['title']}'")
        label = f" matching {' and '.join(criteria)}" if criteria else " ranked by AI match score"
        lines = [
            f"{i}. {c['full_name']} — {c['match_score']}% ({c['job_title']}, {c['experience_years']:g} yrs, {c['status']})"
            for i, c in enumerate(results, start=1)
        ]
        reply = f"{relaxed_note}Found {len(filtered)} candidate{'s' if len(filtered) != 1 else ''}{label}:\n\n" + "\n".join(lines)

    suggestions = ["Give me a pipeline summary", "What skills are missing across applicants?"]
    if len(results) >= 2:
        suggestions.insert(0, f"Compare {results[0]['full_name']} and {results[1]['full_name']}")
    elif len(results) == 1:
        suggestions.insert(0, f"Draft an interview invite for {results[0]['full_name']}")

    return {
        "intent": "search",
        "reply": reply,
        "candidates": [card(c) for c in results],
        "suggestions": suggestions[:3],
    }


# ---------------------------------------------------------------------------
# Initialize Flask App, Store & Notification Service
# ---------------------------------------------------------------------------

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "talentrank-local-dev-secret")
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024  # 5 MB upload limit

STORE, NOTIFIER, ACTIVE_MODE, MODE_REASON = initialize_platform()


def handle_aws_error(exc: Exception):
    """Consistent, safe error payload without leaking credentials or internal traces."""
    app.logger.exception("AWS or data operation error: %s", exc)
    if isinstance(exc, ClientError):
        code = exc.response.get("Error", {}).get("Code", "ClientError")
        return jsonify({"error": f"AWS service error ({code}). Check IAM permissions and resource configuration."}), 502
    if isinstance(exc, NoCredentialsError):
        return jsonify({"error": "AWS credentials not found. Attach an IAM Instance Profile on EC2 or use APP_MODE=local."}), 503
    return jsonify({"error": "An internal storage error occurred. Please retry."}), 500


# ---------------------------------------------------------------------------
# Frontend Page Routes
# ---------------------------------------------------------------------------

@app.route("/")
def page_dashboard():
    return render_template("index.html", active_page="dashboard")


@app.route("/upload")
def page_upload():
    return render_template("upload.html", active_page="upload")


@app.route("/candidates")
def page_candidates():
    return render_template("candidates.html", active_page="candidates")


@app.route("/candidates/<candidate_id>")
def page_candidate_detail(candidate_id: str):
    return render_template("candidate_detail.html", active_page="candidates", candidate_id=candidate_id)


@app.route("/jobs")
def page_jobs():
    return render_template("jobs.html", active_page="jobs")


@app.route("/assistant")
def page_assistant():
    return render_template("assistant.html", active_page="assistant")


@app.route("/notifications")
def page_notifications():
    return render_template("notifications.html", active_page="notifications")


# ---------------------------------------------------------------------------
# System & Dashboard APIs
# ---------------------------------------------------------------------------

@app.route("/api/system/status", methods=["GET"])
def api_system_status():
    try:
        jobs = STORE.list_jobs()
        cands = STORE.list_candidates()
        logs = STORE.list_logs(limit=500)
        return jsonify({
            "app_name": "TalentRank AI",
            "mode": ACTIVE_MODE,
            "mode_label": "AWS Mode (DynamoDB + SNS)" if ACTIVE_MODE == "aws" else "Local Demo Mode",
            "mode_reason": MODE_REASON,
            "requested_mode": APP_MODE_REQUESTED,
            "aws_region": AWS_REGION,
            "tables": {
                "jobs": JOBS_TABLE_NAME,
                "candidates": CANDIDATES_TABLE_NAME,
                "activity_logs": ACTIVITY_TABLE_NAME,
            },
            "sns_topic_arn": SNS_TOPIC_ARN or "Not configured (simulated locally)",
            "auth_method": "Boto3 default credential chain (IAM Role / Instance Profile)",
            "credentials_hardcoded": False,
            "parsers_available": {
                "pdf": PdfReader is not None,
                "docx": docx is not None,
                "txt": True,
            },
            "counts": {
                "jobs": len(jobs),
                "candidates": len(cands),
                "logs": len(logs),
            },
        })
    except Exception as exc:
        return handle_aws_error(exc)


@app.route("/api/dashboard", methods=["GET"])
def api_dashboard():
    try:
        jobs = STORE.list_jobs()
        cands = STORE.list_candidates()
        logs = STORE.list_logs(limit=8)

        total_cands = len(cands)
        open_jobs = sum(1 for j in jobs if j.get("status", "Open") == "Open")
        shortlisted = sum(1 for c in cands if c.get("status") in ("Shortlisted", "Interview", "Hired"))
        avg_score = round(sum(float(c.get("match_score", 0)) for c in cands) / total_cands, 1) if total_cands else 0.0

        # Score buckets for histogram
        buckets = [
            {"label": "0–49%", "count": sum(1 for c in cands if c["match_score"] < 50)},
            {"label": "50–69%", "count": sum(1 for c in cands if 50 <= c["match_score"] < 70)},
            {"label": "70–84%", "count": sum(1 for c in cands if 70 <= c["match_score"] < 85)},
            {"label": "85–100%", "count": sum(1 for c in cands if c["match_score"] >= 85)},
        ]

        # Pipeline stages
        stage_counts = Counter(c.get("status", "New") for c in cands)
        pipeline = [{"status": s, "count": stage_counts.get(s, 0)} for s in VALID_STATUSES]

        # Job breakdown
        job_stats = []
        for j in jobs:
            jc = [c for c in cands if c.get("job_id") == j["job_id"]]
            job_stats.append({
                "job_id": j["job_id"],
                "title": j["title"],
                "department": j.get("department", ""),
                "status": j.get("status", "Open"),
                "applicant_count": len(jc),
                "avg_score": round(sum(c["match_score"] for c in jc) / len(jc), 1) if jc else 0.0,
                "top_score": max((c["match_score"] for c in jc), default=0.0),
            })

        top_candidates = sorted(cands, key=lambda x: x.get("match_score", 0), reverse=True)[:6]
        top_clean = [{k: v for k, v in c.items() if k != "resume_text"} for c in top_candidates]

        return jsonify({
            "mode": ACTIVE_MODE,
            "kpis": {
                "total_candidates": total_cands,
                "active_jobs": open_jobs,
                "shortlisted_pipeline": shortlisted,
                "avg_match_score": avg_score,
            },
            "score_distribution": buckets,
            "pipeline": pipeline,
            "job_stats": job_stats,
            "top_candidates": top_clean,
            "recent_notifications": logs,
        })
    except Exception as exc:
        return handle_aws_error(exc)


# ---------------------------------------------------------------------------
# Jobs Requisition CRUD & Re-Rank APIs
# ---------------------------------------------------------------------------

@app.route("/api/jobs", methods=["GET"])
def api_list_jobs():
    try:
        jobs = STORE.list_jobs()
        cands = STORE.list_candidates()
        for j in jobs:
            jc = [c for c in cands if c.get("job_id") == j["job_id"]]
            j["applicant_count"] = len(jc)
            j["avg_score"] = round(sum(c["match_score"] for c in jc) / len(jc), 1) if jc else 0.0
            j["shortlisted_count"] = sum(1 for c in jc if c.get("status") in ("Shortlisted", "Interview", "Hired"))
        return jsonify({"jobs": jobs, "count": len(jobs)})
    except Exception as exc:
        return handle_aws_error(exc)


@app.route("/api/jobs/<job_id>", methods=["GET"])
def api_get_job(job_id: str):
    try:
        job = STORE.get_job(job_id)
        if not job:
            return jsonify({"error": "Job requisition not found."}), 404
        return jsonify({"job": job})
    except Exception as exc:
        return handle_aws_error(exc)


@app.route("/api/jobs", methods=["POST"])
def api_create_job():
    payload = request.get_json(silent=True) or {}
    title = str(payload.get("title", "")).strip()
    if len(title) < 3:
        return jsonify({"error": "Job title must be at least 3 characters."}), 400

    req_skills = normalize_skill_list(payload.get("required_skills", []))
    if not req_skills:
        return jsonify({"error": "Please specify at least one required skill."}), 400

    try:
        min_exp = max(0.0, float(payload.get("min_experience", 0) or 0))
    except (ValueError, TypeError):
        return jsonify({"error": "Minimum experience must be a valid number."}), 400

    now = utc_now_iso()
    job = {
        "job_id": make_id("JOB"),
        "title": title,
        "department": str(payload.get("department", "Engineering")).strip() or "Engineering",
        "location": str(payload.get("location", "Remote")).strip() or "Remote",
        "employment_type": str(payload.get("employment_type", "Full-time")).strip() or "Full-time",
        "required_skills": req_skills,
        "preferred_skills": normalize_skill_list(payload.get("preferred_skills", [])),
        "min_experience": min_exp,
        "education_level": str(payload.get("education_level", "Bachelor's")).strip() or "Bachelor's",
        "description": str(payload.get("description", "")).strip(),
        "status": "Open" if payload.get("status", "Open") not in ("Open", "Closed") else payload.get("status", "Open"),
        "created_at": now,
        "updated_at": now,
    }

    try:
        STORE.put_job(job)
        notif = NOTIFIER.publish_event(
            entity_id=job["job_id"],
            entity_type="job",
            event_type="JOB_CREATED",
            subject=f"New Job Opening: {job['title']}",
            message=f"Opened job requisition {job['job_id']} — {job['title']} ({len(req_skills)} required skills).",
            actor="Recruiter",
            metadata={"job_id": job["job_id"], "title": job["title"]},
        )
        return jsonify({"job": job, "notification": notif}), 201
    except Exception as exc:
        return handle_aws_error(exc)


@app.route("/api/jobs/<job_id>", methods=["PUT"])
def api_update_job(job_id: str):
    try:
        existing = STORE.get_job(job_id)
        if not existing:
            return jsonify({"error": "Job requisition not found."}), 404

        payload = request.get_json(silent=True) or {}
        if "title" in payload:
            t = str(payload["title"]).strip()
            if len(t) < 3:
                return jsonify({"error": "Job title must be at least 3 characters."}), 400
            existing["title"] = t
        if "department" in payload:
            existing["department"] = str(payload["department"]).strip() or existing["department"]
        if "location" in payload:
            existing["location"] = str(payload["location"]).strip() or existing["location"]
        if "employment_type" in payload:
            existing["employment_type"] = str(payload["employment_type"]).strip() or existing["employment_type"]
        if "required_skills" in payload:
            skills = normalize_skill_list(payload["required_skills"])
            if not skills:
                return jsonify({"error": "At least one required skill is needed."}), 400
            existing["required_skills"] = skills
        if "preferred_skills" in payload:
            existing["preferred_skills"] = normalize_skill_list(payload["preferred_skills"])
        if "min_experience" in payload:
            existing["min_experience"] = max(0.0, float(payload["min_experience"]))
        if "education_level" in payload:
            existing["education_level"] = str(payload["education_level"]).strip()
        if "description" in payload:
            existing["description"] = str(payload["description"]).strip()
        if "status" in payload and payload["status"] in ("Open", "Closed"):
            existing["status"] = payload["status"]

        existing["updated_at"] = utc_now_iso()
        STORE.put_job(existing)
        return jsonify({"job": existing})
    except (ValueError, TypeError):
        return jsonify({"error": "Invalid numeric value in job payload."}), 400
    except Exception as exc:
        return handle_aws_error(exc)


@app.route("/api/jobs/<job_id>", methods=["DELETE"])
def api_delete_job(job_id: str):
    try:
        deleted = STORE.delete_job(job_id)
        if not deleted:
            return jsonify({"error": "Job requisition not found."}), 404
        return jsonify({"deleted": True, "job_id": job_id})
    except Exception as exc:
        return handle_aws_error(exc)


@app.route("/api/jobs/<job_id>/rerank", methods=["POST"])
def api_rerank_job(job_id: str):
    try:
        job = STORE.get_job(job_id)
        if not job:
            return jsonify({"error": "Job requisition not found."}), 404
        cands = [c for c in STORE.list_candidates() if c.get("job_id") == job_id]
        updated_count = 0
        for c in cands:
            scoring = score_candidate_against_job(c, job, c.get("resume_text", ""))
            c.update({
                "job_title": job["title"],
                "match_score": scoring["match_score"],
                "score_breakdown": scoring["score_breakdown"],
                "matched_skills": scoring["matched_skills"],
                "missing_skills": scoring["missing_skills"],
                "preferred_matched": scoring["preferred_matched"],
                "strengths": scoring["strengths"],
                "gaps": scoring["gaps"],
                "summary": scoring["summary"],
                "updated_at": utc_now_iso(),
            })
            STORE.put_candidate(c)
            updated_count += 1

        notif = NOTIFIER.publish_event(
            entity_id=job_id,
            entity_type="job",
            event_type="CANDIDATES_RERANKED",
            subject=f"Re-Ranked {updated_count} Candidates",
            message=f"Recalculated AI match scores for {updated_count} candidate(s) under {job['title']}.",
            actor="AI Ranking Engine",
            metadata={"job_id": job_id, "reranked_count": updated_count},
        )
        return jsonify({"job_id": job_id, "reranked_count": updated_count, "notification": notif})
    except Exception as exc:
        return handle_aws_error(exc)


# ---------------------------------------------------------------------------
# Resume Upload, Parsing & Candidates CRUD APIs
# ---------------------------------------------------------------------------

@app.route("/api/resumes/upload", methods=["POST"])
def api_upload_resume():
    try:
        job_id = str(request.form.get("job_id") or (request.get_json(silent=True) or {}).get("job_id") or "").strip()
        if not job_id:
            return jsonify({"error": "Please select a target job requisition."}), 400
        job = STORE.get_job(job_id)
        if not job:
            return jsonify({"error": "Selected job requisition was not found."}), 404

        override_name = str(request.form.get("candidate_name", "")).strip()
        source = str(request.form.get("source", "Direct Upload")).strip() or "Direct Upload"
        pasted_text = str(request.form.get("resume_text", "")).strip()

        stored_filename = ""
        resume_filename = "pasted_resume.txt"
        resume_text = ""

        if "resume" in request.files and request.files["resume"].filename:
            f = request.files["resume"]
            if not allowed_file(f.filename):
                return jsonify({"error": "Unsupported file type. Allowed: PDF, DOCX, TXT, MD."}), 400
            resume_filename = secure_filename(f.filename)
            resume_text = extract_text_from_upload(f)
            # Save securely inside instance/uploads/ with unique ID prefix
            stored_filename = f"{make_id('RES')}_{resume_filename}"
            f.save(UPLOAD_DIR / stored_filename)
        elif pasted_text:
            resume_text = pasted_text
            if request.form.get("candidate_name"):
                resume_filename = secure_filename(f"{override_name.lower().replace(' ', '_')}_resume.txt") or "pasted_resume.txt"
        else:
            json_body = request.get_json(silent=True) or {}
            resume_text = str(json_body.get("resume_text", "")).strip()
            override_name = str(json_body.get("candidate_name", override_name)).strip()
            source = str(json_body.get("source", source)).strip()
            if not resume_text:
                return jsonify({"error": "Upload a resume file or paste resume text to analyze."}), 400

        if len(resume_text) < 25:
            return jsonify({"error": "Resume content is too short to analyze (minimum 25 characters)."}), 400

        parsed = parse_resume_text(resume_text, resume_filename, override_name)
        if request.form.get("email"):
            parsed["email"] = request.form["email"].strip().lower()
        scoring = score_candidate_against_job(parsed, job, resume_text)
        now = utc_now_iso()
        resume_hash = hashlib.sha256(resume_text.encode("utf-8")).hexdigest()[:16]

        candidate = {
            "candidate_id": make_id("CND"),
            "full_name": parsed["full_name"],
            "email": parsed["email"],
            "phone": parsed["phone"],
            "location": parsed["location"],
            "job_id": job["job_id"],
            "job_title": job["title"],
            "status": "New",
            "match_score": scoring["match_score"],
            "score_breakdown": scoring["score_breakdown"],
            "matched_skills": scoring["matched_skills"],
            "missing_skills": scoring["missing_skills"],
            "preferred_matched": scoring["preferred_matched"],
            "extracted_skills": parsed["extracted_skills"],
            "experience_years": parsed["experience_years"],
            "education": parsed["education"],
            "certifications": parsed["certifications"],
            "summary": scoring["summary"],
            "strengths": scoring["strengths"],
            "gaps": scoring["gaps"],
            "resume_filename": resume_filename,
            "stored_filename": stored_filename,
            "resume_hash": resume_hash,
            "resume_text": resume_text[:15000],  # Bounded for DynamoDB item size safety
            "notes": "",
            "source": source,
            "created_at": now,
            "updated_at": now,
        }

        STORE.put_candidate(candidate)

        notif = NOTIFIER.publish_event(
            entity_id=candidate["candidate_id"],
            entity_type="candidate",
            event_type="RESUME_UPLOADED_AND_RANKED",
            subject=f"New Candidate Ranked: {candidate['full_name']} ({candidate['match_score']}%)",
            message=(
                f"Parsed & ranked {candidate['full_name']} for {job['title']} — "
                f"Match Score: {candidate['match_score']}% ({len(candidate['matched_skills'])}/{len(job['required_skills'])} required skills)."
            ),
            actor="AI Resume Engine",
            metadata={
                "candidate_id": candidate["candidate_id"],
                "candidate_name": candidate["full_name"],
                "job_id": job["job_id"],
                "job_title": job["title"],
                "match_score": candidate["match_score"],
            },
        )

        return jsonify({"candidate": candidate, "notification": notif}), 201
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:
        return handle_aws_error(exc)


@app.route("/api/candidates", methods=["GET"])
def api_list_candidates():
    try:
        cands = STORE.list_candidates()
        q = request.args.get("q", "").strip().lower()
        job_id = request.args.get("job_id", "").strip()
        status = request.args.get("status", "").strip()
        skill = request.args.get("skill", "").strip().lower()
        sort_by = request.args.get("sort", "score_desc").strip()

        try:
            min_score = float(request.args.get("min_score", 0) or 0)
        except ValueError:
            min_score = 0.0
        try:
            min_exp = float(request.args.get("min_exp", 0) or 0)
        except ValueError:
            min_exp = 0.0

        if job_id:
            cands = [c for c in cands if c.get("job_id") == job_id]
        if status and status != "All":
            cands = [c for c in cands if c.get("status") == status]
        if min_score > 0:
            cands = [c for c in cands if float(c.get("match_score", 0)) >= min_score]
        if min_exp > 0:
            cands = [c for c in cands if float(c.get("experience_years", 0)) >= min_exp]
        if skill:
            cands = [
                c for c in cands
                if any(skill in s.lower() for s in c.get("extracted_skills", []))
            ]
        if q:
            cands = [
                c for c in cands
                if q in c.get("full_name", "").lower()
                or q in c.get("email", "").lower()
                or q in c.get("job_title", "").lower()
                or q in c.get("location", "").lower()
                or any(q in s.lower() for s in c.get("extracted_skills", []))
            ]

        if sort_by == "score_asc":
            cands.sort(key=lambda x: float(x.get("match_score", 0)))
        elif sort_by == "exp_desc":
            cands.sort(key=lambda x: float(x.get("experience_years", 0)), reverse=True)
        elif sort_by == "newest":
            cands.sort(key=lambda x: x.get("created_at", ""), reverse=True)
        elif sort_by == "name_asc":
            cands.sort(key=lambda x: x.get("full_name", "").lower())
        else:
            cands.sort(key=lambda x: float(x.get("match_score", 0)), reverse=True)

        # Strip full resume_text in list view for crisp response speed
        lite = [{k: v for k, v in c.items() if k != "resume_text"} for c in cands]
        return jsonify({"candidates": lite, "count": len(lite)})
    except Exception as exc:
        return handle_aws_error(exc)


@app.route("/api/candidates/<candidate_id>", methods=["GET"])
def api_get_candidate(candidate_id: str):
    try:
        cand = STORE.get_candidate(candidate_id)
        if not cand:
            return jsonify({"error": "Candidate not found."}), 404
        history = STORE.list_logs(entity_id=candidate_id, limit=50)
        job = STORE.get_job(cand.get("job_id", ""))
        return jsonify({"candidate": cand, "job": job, "history": history})
    except Exception as exc:
        return handle_aws_error(exc)


@app.route("/api/candidates/<candidate_id>", methods=["PUT"])
def api_update_candidate(candidate_id: str):
    try:
        cand = STORE.get_candidate(candidate_id)
        if not cand:
            return jsonify({"error": "Candidate not found."}), 404

        payload = request.get_json(silent=True) or {}
        old_status = cand.get("status")
        if "notes" in payload:
            cand["notes"] = str(payload["notes"]).strip()
        if "phone" in payload:
            cand["phone"] = str(payload["phone"]).strip()
        if "email" in payload:
            cand["email"] = str(payload["email"]).strip().lower()
        if "location" in payload:
            cand["location"] = str(payload["location"]).strip()
        if "status" in payload:
            if payload["status"] not in VALID_STATUSES:
                return jsonify({"error": f"Invalid status. Allowed: {', '.join(VALID_STATUSES)}"}), 400
            cand["status"] = payload["status"]

        cand["updated_at"] = utc_now_iso()
        STORE.put_candidate(cand)

        notif = None
        if cand["status"] != old_status:
            notif = NOTIFIER.publish_event(
                entity_id=candidate_id,
                entity_type="sns",
                event_type=STATUS_SNS_EVENTS.get(cand["status"], "CANDIDATE_STATUS_UPDATED"),
                subject=f"Candidate Status: {cand['full_name']} → {cand['status']}",
                message=(
                    f"SNS Alert: {cand['full_name']} moved from '{old_status}' to '{cand['status']}' "
                    f"for {cand['job_title']} ({cand['match_score']}% match)."
                ),
                actor="Recruiter",
                metadata={"old_status": old_status, "new_status": cand["status"], "job_title": cand["job_title"]},
            )
        elif "notes" in payload:
            NOTIFIER.publish_event(
                entity_id=candidate_id,
                entity_type="candidate",
                event_type="NOTE_UPDATED",
                subject=f"Recruiter Note Added: {cand['full_name']}",
                message=f"Updated evaluation notes for {cand['full_name']}.",
                actor="Recruiter",
                metadata={"candidate_name": cand["full_name"]},
            )

        return jsonify({"candidate": cand, "notification": notif})
    except Exception as exc:
        return handle_aws_error(exc)


@app.route("/api/candidates/<candidate_id>/status", methods=["PATCH"])
def api_patch_candidate_status(candidate_id: str):
    try:
        cand = STORE.get_candidate(candidate_id)
        if not cand:
            return jsonify({"error": "Candidate not found."}), 404
        payload = request.get_json(silent=True) or {}
        new_status = str(payload.get("status", "")).strip()
        if new_status not in VALID_STATUSES:
            return jsonify({"error": f"Invalid status. Allowed: {', '.join(VALID_STATUSES)}"}), 400
        old_status = cand.get("status")
        cand["status"] = new_status
        cand["updated_at"] = utc_now_iso()
        STORE.put_candidate(cand)

        notif = NOTIFIER.publish_event(
            entity_id=candidate_id,
            entity_type="sns",
            event_type=STATUS_SNS_EVENTS.get(new_status, "CANDIDATE_STATUS_UPDATED"),
            subject=f"Candidate {new_status}: {cand['full_name']}",
            message=(
                f"SNS Alert: {cand['full_name']} moved from '{old_status}' to '{new_status}' "
                f"for {cand['job_title']} ({cand['match_score']}% match)."
            ),
            actor="Recruiter",
            metadata={"old_status": old_status, "new_status": new_status, "match_score": cand["match_score"]},
        )
        return jsonify({"candidate": cand, "notification": notif})
    except Exception as exc:
        return handle_aws_error(exc)


@app.route("/api/candidates/<candidate_id>", methods=["DELETE"])
def api_delete_candidate(candidate_id: str):
    try:
        cand = STORE.get_candidate(candidate_id)
        if not cand:
            return jsonify({"error": "Candidate not found."}), 404
        # Remove stored file safely if present
        stored = cand.get("stored_filename", "")
        if stored:
            file_path = (UPLOAD_DIR / secure_filename(stored)).resolve()
            if file_path.parent == UPLOAD_DIR.resolve() and file_path.exists():
                file_path.unlink(missing_ok=True)
        STORE.delete_candidate(candidate_id)
        NOTIFIER.publish_event(
            entity_id="SYSTEM",
            entity_type="candidate",
            event_type="CANDIDATE_DELETED",
            subject=f"Candidate Removed: {cand['full_name']}",
            message=f"Deleted candidate profile {candidate_id} ({cand['full_name']}) from talent pool.",
            actor="Recruiter",
            metadata={"candidate_id": candidate_id},
        )
        return jsonify({"deleted": True, "candidate_id": candidate_id})
    except Exception as exc:
        return handle_aws_error(exc)


@app.route("/api/candidates/compare", methods=["POST"])
def api_compare_candidates():
    payload = request.get_json(silent=True) or {}
    ids = payload.get("candidate_ids", [])
    if not isinstance(ids, list) or len(ids) < 2:
        return jsonify({"error": "Select at least 2 candidates to compare."}), 400
    try:
        selected = []
        for cid in ids[:4]:
            c = STORE.get_candidate(str(cid))
            if c:
                selected.append({k: v for k, v in c.items() if k != "resume_text"})
        if len(selected) < 2:
            return jsonify({"error": "Could not load enough valid candidates for comparison."}), 404
        return jsonify({"candidates": selected})
    except Exception as exc:
        return handle_aws_error(exc)


@app.route("/api/candidates/export", methods=["GET"])
def api_export_candidates_csv():
    try:
        cands = STORE.list_candidates()
        job_id = request.args.get("job_id", "").strip()
        if job_id:
            cands = [c for c in cands if c.get("job_id") == job_id]
        cands.sort(key=lambda x: float(x.get("match_score", 0)), reverse=True)

        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow([
            "Candidate ID", "Full Name", "Email", "Location", "Job Title",
            "Status", "Match Score (%)", "Experience (Yrs)", "Education",
            "Matched Skills", "Missing Skills", "Source", "Uploaded At",
        ])
        for c in cands:
            writer.writerow([
                c.get("candidate_id", ""),
                c.get("full_name", ""),
                c.get("email", ""),
                c.get("location", ""),
                c.get("job_title", ""),
                c.get("status", ""),
                c.get("match_score", ""),
                c.get("experience_years", ""),
                c.get("education", ""),
                "; ".join(c.get("matched_skills", [])),
                "; ".join(c.get("missing_skills", [])),
                c.get("source", ""),
                c.get("created_at", ""),
            ])

        return Response(
            buf.getvalue(),
            mimetype="text/csv",
            headers={"Content-Disposition": "attachment; filename=talentrank_candidates.csv"},
        )
    except Exception as exc:
        return handle_aws_error(exc)


@app.route("/api/candidates/<candidate_id>/resume", methods=["GET"])
def api_download_resume(candidate_id: str):
    try:
        cand = STORE.get_candidate(candidate_id)
        if not cand:
            abort(404)
        stored = cand.get("stored_filename", "")
        if stored:
            safe_name = secure_filename(stored)
            target = (UPLOAD_DIR / safe_name).resolve()
            if target.parent == UPLOAD_DIR.resolve() and target.exists():
                return send_from_directory(
                    UPLOAD_DIR,
                    safe_name,
                    as_attachment=True,
                    download_name=cand.get("resume_filename") or safe_name,
                )
        # Fallback: serve parsed resume text
        text = cand.get("resume_text", "")
        dl_name = secure_filename(cand.get("resume_filename") or f"{candidate_id}.txt")
        if not dl_name.endswith(".txt"):
            dl_name += ".txt"
        return Response(
            text,
            mimetype="text/plain; charset=utf-8",
            headers={"Content-Disposition": f"attachment; filename={dl_name}"},
        )
    except Exception as exc:
        return handle_aws_error(exc)


# ---------------------------------------------------------------------------
# AI Recruiter Assistant Chatbot API
# ---------------------------------------------------------------------------

@app.route("/api/chat", methods=["POST"])
def api_chat():
    payload = request.get_json(silent=True) or {}
    message = str(payload.get("message", "")).strip()
    if not message:
        return jsonify({"error": "Please enter a question for the AI Assistant."}), 400
    try:
        jobs = STORE.list_jobs()
        cands = STORE.list_candidates()
        result = answer_recruiter_query(message, jobs, cands)
        return jsonify(result)
    except Exception as exc:
        return handle_aws_error(exc)


# ---------------------------------------------------------------------------
# Notifications (Amazon SNS / Local Simulation) APIs
# ---------------------------------------------------------------------------

@app.route("/api/notifications", methods=["GET"])
def api_list_notifications():
    try:
        entity_id = request.args.get("entity_id", "").strip() or None
        event_type = request.args.get("event_type", "").strip() or None
        limit = min(200, int(request.args.get("limit", 100) or 100))
        logs = STORE.list_logs(entity_id=entity_id, event_type=event_type, limit=limit)
        return jsonify({
            "mode": ACTIVE_MODE,
            "topic_arn": SNS_TOPIC_ARN or f"arn:aws:sns:{AWS_REGION}:LOCAL-DEMO:TalentRank-Alerts",
            "notifications": logs,
            "count": len(logs),
        })
    except Exception as exc:
        return handle_aws_error(exc)


@app.route("/api/notifications/test", methods=["POST"])
def api_send_test_notification():
    payload = request.get_json(silent=True) or {}
    custom_msg = str(payload.get("message", "")).strip() or (
        "Manual health check notification dispatched from TalentRank AI platform."
    )
    try:
        log = NOTIFIER.publish_event(
            entity_id="SYSTEM",
            entity_type="sns",
            event_type="TEST_ALERT",
            subject="TalentRank AI — SNS Test Notification",
            message=custom_msg,
            actor="Recruiter Admin",
            metadata={"mode": ACTIVE_MODE},
        )
        return jsonify({"notification": log}), 201
    except Exception as exc:
        return handle_aws_error(exc)


@app.route("/api/admin/reset-demo", methods=["POST"])
def api_reset_demo():
    if ACTIVE_MODE != "local":
        return jsonify({"error": "Demo reset is disabled in AWS mode."}), 403
    try:
        data = STORE.reset_seed()
        return jsonify({
            "reset": True,
            "jobs": len(data["jobs"]),
            "candidates": len(data["candidates"]),
            "logs": len(data["activity_logs"]),
        })
    except Exception as exc:
        return handle_aws_error(exc)


# ---------------------------------------------------------------------------
# Error Handlers
# ---------------------------------------------------------------------------

@app.errorhandler(404)
def err_404(_err):
    if request.path.startswith("/api/"):
        return jsonify({"error": "API endpoint not found."}), 404
    return render_template("index.html", active_page="dashboard"), 404


@app.errorhandler(413)
def err_413(_err):
    return jsonify({"error": "Uploaded file exceeds the 5 MB size limit."}), 413


@app.errorhandler(500)
def err_500(_err):
    if request.path.startswith("/api/"):
        return jsonify({"error": "Internal server error."}), 500
    return "Internal Server Error", 500


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    debug = os.environ.get("FLASK_DEBUG", "0") == "1"
    print(f"[TalentRank AI] Mode: {ACTIVE_MODE.upper()} | {MODE_REASON}")
    print(f"[TalentRank AI] Starting server at http://127.0.0.1:{port}")
    app.run(host="0.0.0.0", port=port, debug=debug)
