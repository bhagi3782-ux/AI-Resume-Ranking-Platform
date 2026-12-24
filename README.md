# TalentRank AI — AI-Based Resume Ranking and Candidate Filtering Platform

A full-stack, AWS-integrated recruiting platform built with **Python (Flask)**, **Boto3**, **Amazon DynamoDB**, **Amazon SNS**, **AWS IAM Roles / Instance Profiles**, and **Amazon EC2**.
https://github.com/bhagi3782-ux/AI-Resume-Ranking-Platform/raw/refs/heads/main/AI-Resume.mp4
---

## 1. Project Overview

**TalentRank AI** automates resume ingestion, text parsing, skill extraction, explainable match scoring, candidate filtering, pipeline tracking, and recruiter Q&A. It ships with a clean **dual-mode architecture**:

- **AWS Mode:** Connects to **Amazon DynamoDB** and **Amazon SNS** using Boto3's default credential provider chain (IAM Role / EC2 Instance Profile — zero hardcoded keys).
- **Local Demo Mode:** Automatically activates when AWS credentials or tables are unavailable locally, persisting all data in `instance/demo_data.json` and simulating SNS notifications with full audit logging.

---

## 2. Problem Statement

Recruiters receive thousands of resumes, and screening them by hand is slow, repetitive, and prone to human error. Many hiring systems lack real-time processing, secure document storage, centralized candidate history, and intelligent assistance. TalentRank AI provides a scalable, secure platform that uploads, parses, and ranks resumes automatically, stores candidate records safely, and delivers instant insights via an interactive dashboard and grounded AI chatbot.

---

## 3. Key Features

- **Recruiter Dashboard (`/`)**: Live KPIs, AI match score distribution histogram, hiring pipeline stage breakdown, top-ranked candidates table, and recent SNS event stream.
- **Automated Resume Upload & Parsing (`/upload`)**: Drag-and-drop file upload (`.pdf`, `.docx`, `.txt`, `.md` up to 5 MB) or direct text paste. Extracts candidate name, email, phone, location, 60+ canonical tech/cloud/ML skills, years of experience, education level, and certifications.
- **Explainable Weighted AI Scoring Engine**: Transparent scoring breakdown across **Required/Preferred Skills (50%)**, **Experience Alignment (25%)**, **Education Level Fit (15%)**, and **Role Keyword & Certification Relevance (10%)** with human-readable strengths and gaps.
- **Ranked Candidate Filtering & Comparison (`/candidates`)**: Search by keyword/skill/location, filter by job role, pipeline stage, and minimum score, sort dynamically, update stages inline (auto-triggers SNS alert), export CSV, and compare up to 4 candidates side-by-side.
- **Centralized Candidate Profile (`/candidates/<id>`)**: Full score ring & breakdown, matched/missing skill chips, parsed resume preview, secure download, recruiter evaluation notes, and centralized candidate event timeline.
- **Job Requisitions Management (`/jobs`)**: Create, edit, view, close, and delete job requisitions. Includes one-click **Re-Rank Candidates** to recalculate all applicant scores after updating job criteria.
- **AI Recruiter Assistant Chatbot (`/assistant`)**: Natural-language query engine grounded in live candidate & job records — finds top candidates, filters by skills/experience/stage, compares applicants, identifies missing skill gaps, summarizes pipeline metrics, and drafts interview invitations.
- **SNS Notifications & Cloud Monitor (`/notifications`)**: Real-time log of all hiring events, manual test alert publisher, runtime mode indicator, and EC2/IAM readiness panel.

---

## 4. Technology Stack

| Layer | Technology |
| :--- | :--- |
| **Backend** | Python 3.12, Flask 3.1 (single-file `app.py`), Gunicorn |
| **AWS SDK** | Boto3 1.37 (default credential provider chain) |
| **Document Parsing** | `pypdf` (PDF), `python-docx` (DOCX), UTF-8 text (TXT/MD) |
| **Frontend** | HTML5, Vanilla CSS3, Vanilla JavaScript (Fetch API) |
| **Database** | **Amazon DynamoDB** (AWS Mode) / `instance/demo_data.json` (Local Demo Mode) |
| **Notifications** | **Amazon SNS** (AWS Mode) / Simulated SNS Log (Local Demo Mode) |
| **Access Management** | **AWS IAM Role & EC2 Instance Profile** (`iam_policy.json`, least privilege) |
| **Cloud Hosting** | **Amazon EC2** (Ubuntu 22.04/24.04 + systemd + Nginx) |

---

## 5. Project Folder Structure

```text
.
├── app.py                  # Complete single-file Flask backend (routes, Boto3, parser, AI ranker, chatbot)
├── requirements.txt        # Python dependencies
├── README.md               # Architecture & AWS deployment guide
├── .gitignore              # Git ignore rules
├── .env.example            # Non-secret environment variable template
├── iam_policy.json         # Least-privilege IAM policy for EC2 Instance Profile
├── deploy_ec2.sh           # Automated EC2 deployment script (systemd + Gunicorn)
├── templates/
│   ├── base.html           # Shared responsive shell, sidebar & topbar
│   ├── index.html          # Recruiter dashboard
│   ├── upload.html         # Resume upload & instant AI scorecard
│   ├── candidates.html     # Filterable ranked pool & comparison modal
│   ├── candidate_detail.html # Candidate profile, notes & centralized timeline
│   ├── jobs.html           # Job requisition CRUD & re-ranking
│   ├── assistant.html      # AI Recruiter Chatbot workspace
│   └── notifications.html  # SNS notification log & AWS mode monitor
├── static/
│   ├── css/
│   │   └── style.css       # Executive light-mode responsive design system
│   ├── js/
│   │   └── script.js       # API client & interactive page controllers
│   └── images/
│       └── recruiting_hero.jpg # Editorial dashboard illustration
└── instance/
    ├── demo_data.json      # Persistent local demo dataset (auto-created & preserved)
    └── uploads/            # Secure local resume file storage
```

---

## 6. Application Architecture

```mermaid
flowchart LR
    Recruiter["Recruiter Browser"] -->|"HTTPS / HTTP"| Nginx["Nginx Reverse Proxy (EC2)"]
    Nginx --> Gunicorn["Gunicorn + Flask (app.py)"]
    Gunicorn -->|"IAM Instance Profile (No Keys)"| Boto3["Boto3 SDK"]
    Boto3 --> DDB1["DynamoDB: ResumeRank_Jobs"]
    Boto3 --> DDB2["DynamoDB: ResumeRank_Candidates"]
    Boto3 --> DDB3["DynamoDB: ResumeRank_ActivityLogs"]
    Boto3 --> SNS["Amazon SNS Topic: TalentRank-Alerts"]
    SNS --> Email["Recruiter Email / Slack / SQS Subscribers"]
```

In **Local Demo Mode**, Boto3 calls are bypassed cleanly in favor of `LocalDataStore` (`instance/demo_data.json`) and simulated SNS notification logging.

---

## 7. DynamoDB Table Design

Create these 3 tables in your target AWS region (default `ap-south-1`):

### Table 1: `ResumeRank_Jobs`
- **Partition Key:** `job_id` (`String`)
- **Attributes:** `title`, `department`, `location`, `employment_type`, `required_skills` (List), `preferred_skills` (List), `min_experience` (Number), `education_level`, `description`, `status`, `created_at`, `updated_at`

### Table 2: `ResumeRank_Candidates`
- **Partition Key:** `candidate_id` (`String`)
- **Attributes:** `full_name`, `email`, `phone`, `location`, `job_id`, `job_title`, `status`, `match_score` (Number), `score_breakdown` (Map), `matched_skills` (List), `missing_skills` (List), `preferred_matched` (List), `extracted_skills` (List), `experience_years` (Number), `education`, `certifications` (List), `summary`, `strengths` (List), `gaps` (List), `resume_filename`, `resume_hash`, `resume_text`, `notes`, `source`, `created_at`, `updated_at`

### Table 3: `ResumeRank_ActivityLogs`
- **Partition Key:** `entity_id` (`String`, e.g., `CND-1001` or `SYSTEM`)
- **Sort Key:** `event_timestamp` (`String`, ISO-8601 UTC + unique suffix)
- **Attributes:** `log_id`, `entity_type`, `event_type`, `message`, `actor`, `metadata` (Map), `sns_message_id`, `delivery_mode`, `topic_arn`

### AWS CLI Commands to Create Tables

```bash
export AWS_REGION=ap-south-1

aws dynamodb create-table \
  --region "$AWS_REGION" \
  --table-name ResumeRank_Jobs \
  --attribute-definitions AttributeName=job_id,AttributeType=S \
  --key-schema AttributeName=job_id,KeyType=HASH \
  --billing-mode PAY_PER_REQUEST

aws dynamodb create-table \
  --region "$AWS_REGION" \
  --table-name ResumeRank_Candidates \
  --attribute-definitions AttributeName=candidate_id,AttributeType=S \
  --key-schema AttributeName=candidate_id,KeyType=HASH \
  --billing-mode PAY_PER_REQUEST

aws dynamodb create-table \
  --region "$AWS_REGION" \
  --table-name ResumeRank_ActivityLogs \
  --attribute-definitions \
      AttributeName=entity_id,AttributeType=S \
      AttributeName=event_timestamp,AttributeType=S \
  --key-schema \
      AttributeName=entity_id,KeyType=HASH \
      AttributeName=event_timestamp,KeyType=RANGE \
  --billing-mode PAY_PER_REQUEST
```

---

## 8. IAM Role & Permission Requirements

**Never hardcode AWS access keys or secret keys.** Attach an **IAM Role** via an **EC2 Instance Profile** using the least-privilege policy included in [`iam_policy.json`](./iam_policy.json):

1. Open **AWS Console → IAM → Policies → Create policy → JSON**.
2. Paste `iam_policy.json` and replace `ACCOUNT_ID` (and region if different from `ap-south-1`).
3. Name it `TalentRankLeastPrivilegePolicy`.
4. Open **IAM → Roles → Create role → AWS Service → EC2**.
5. Attach `TalentRankLeastPrivilegePolicy` and name the role `TalentRankEC2Role`.
6. Attach `TalentRankEC2Role` to your EC2 instance (**Actions → Security → Modify IAM role**).

---

## 9. SNS Topic Configuration

Events published automatically:
- `RESUME_UPLOADED_AND_RANKED`
- `CANDIDATE_SHORTLISTED`
- `INTERVIEW_SCHEDULED`
- `CANDIDATE_HIRED`
- `CANDIDATE_REJECTED`
- `JOB_CREATED`
- `CANDIDATES_RERANKED`
- `TEST_ALERT`

Create the topic and email subscription:

```bash
export AWS_REGION=ap-south-1

TOPIC_ARN=$(aws sns create-topic \
  --region "$AWS_REGION" \
  --name TalentRank-Alerts \
  --query TopicArn --output text)

echo "SNS_TOPIC_ARN=$TOPIC_ARN"

aws sns subscribe \
  --region "$AWS_REGION" \
  --topic-arn "$TOPIC_ARN" \
  --protocol email \
  --notification-endpoint recruiter@yourcompany.com
```

Confirm the subscription link sent to your inbox.

---

## 10. Local Installation Instructions

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

---

## 11. Running the Application Locally

```bash
source .venv/bin/activate
python app.py
```

Open **http://127.0.0.1:5000**. Without AWS credentials configured, `APP_MODE=auto` safely starts in **Local Demo Mode** with realistic pre-seeded jobs, candidates, and SNS notification logs saved persistently to `instance/demo_data.json`.

---

## 12. AWS EC2 Deployment Steps

1. Launch an **Ubuntu 22.04 / 24.04 EC2 instance** (`t3.small` or `t3.micro` for testing).
2. Configure **Security Group** inbound rules:
   - `SSH (22)` from your IP only
   - `HTTP (80)` / `HTTPS (443)` from `0.0.0.0/0` (or internal corporate CIDR)
3. Attach the **`TalentRankEC2Role`** IAM Instance Profile.
4. Create the 3 DynamoDB tables and SNS topic (Sections 7 & 9).
5. Upload/clone the repository to `/opt/talentrank-ai` and run:
   ```bash
   export AWS_REGION=ap-south-1
   export SNS_TOPIC_ARN="arn:aws:sns:ap-south-1:YOUR_ACCOUNT_ID:TalentRank-Alerts"
   bash deploy_ec2.sh
   ```
6. Configure Nginx (`/etc/nginx/sites-available/talentrank`) to reverse-proxy port `80` to `http://127.0.0.1:5000`, then run `sudo systemctl restart nginx`.
7. Visit `http://<EC2-PUBLIC-IP>/notifications` to verify runtime badge shows **AWS Mode (DynamoDB + SNS)**.

---

## 13. Environment Variable Configuration

Only **non-secret** configuration variables are used (see `.env.example`):

| Variable | Default | Description |
| :--- | :--- | :--- |
| `APP_MODE` | `auto` | `auto` (AWS with safe local fallback), `local`, or `aws` |
| `PORT` | `5000` | Flask listening port |
| `FLASK_DEBUG` | `0` | Set to `1` only for local debugging |
| `SECRET_KEY` | dev default | Random secret for Flask session security |
| `AWS_REGION` | `ap-south-1` | Target AWS region |
| `JOBS_TABLE_NAME` | `ResumeRank_Jobs` | DynamoDB Jobs table name |
| `CANDIDATES_TABLE_NAME` | `ResumeRank_Candidates` | DynamoDB Candidates table name |
| `ACTIVITY_TABLE_NAME` | `ResumeRank_ActivityLogs` | DynamoDB Activity/SNS log table name |
| `SNS_TOPIC_ARN` | `""` | Target Amazon SNS topic ARN |

---

## 14. Testing Instructions

In **Local Demo Mode**, verify:
1. All 7 pages load with HTTP `200` and clean styling (`/`, `/upload`, `/candidates`, `/candidates/CND-1001`, `/jobs`, `/assistant`, `/notifications`).
2. Upload a resume via file drop or **Load Sample Resume** on `/upload` → confirm score breakdown and SNS log creation.
3. Filter, sort, compare, update stage, and export CSV on `/candidates`.
4. Create a job requisition, edit required skills, and run **Re-Rank Candidates** on `/jobs`.
5. Ask natural-language questions on `/assistant` (top candidates, skill search, compare, missing skills, interview invite draft).
6. Trigger a test alert on `/notifications`.
7. Restart `python app.py` and verify newly created records persist in `instance/demo_data.json`.

> **Note:** Real AWS DynamoDB and SNS integration tests require an AWS account with the 3 DynamoDB tables, SNS topic, and attached IAM Instance Profile configured. Local verification covers Local Demo Mode and Boto3 client wiring only.
