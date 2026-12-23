#!/usr/bin/env bash
set -euo pipefail

# TalentRank AI - Amazon EC2 Deployment Helper (Ubuntu 22.04/24.04)
# Prerequisite: Attach an IAM Instance Profile with iam_policy.json to this EC2 instance.

APP_DIR="${APP_DIR:-/opt/talentrank-ai}"
AWS_REGION="${AWS_REGION:-ap-south-1}"
JOBS_TABLE_NAME="${JOBS_TABLE_NAME:-ResumeRank_Jobs}"
CANDIDATES_TABLE_NAME="${CANDIDATES_TABLE_NAME:-ResumeRank_Candidates}"
ACTIVITY_TABLE_NAME="${ACTIVITY_TABLE_NAME:-ResumeRank_ActivityLogs}"
SNS_TOPIC_ARN="${SNS_TOPIC_ARN:-}"
PORT="${PORT:-5000}"

echo "Installing OS packages..."
sudo apt-get update -y
sudo apt-get install -y python3 python3-venv python3-pip nginx

echo "Setting up virtual environment in ${APP_DIR}..."
python3 -m venv "${APP_DIR}/.venv"
source "${APP_DIR}/.venv/bin/activate"
pip install --upgrade pip
pip install -r "${APP_DIR}/requirements.txt"

mkdir -p "${APP_DIR}/instance/uploads"

if [ ! -f /etc/talentrank.env ]; then
  SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
  sudo tee /etc/talentrank.env > /dev/null <<EOF
APP_MODE=aws
AWS_REGION=${AWS_REGION}
JOBS_TABLE_NAME=${JOBS_TABLE_NAME}
CANDIDATES_TABLE_NAME=${CANDIDATES_TABLE_NAME}
ACTIVITY_TABLE_NAME=${ACTIVITY_TABLE_NAME}
SNS_TOPIC_ARN=${SNS_TOPIC_ARN}
PORT=${PORT}
SECRET_KEY=${SECRET_KEY}
EOF
  sudo chmod 600 /etc/talentrank.env
fi

echo "Creating systemd service..."
sudo tee /etc/systemd/system/talentrank.service > /dev/null <<EOF
[Unit]
Description=TalentRank AI - Resume Ranking & Filtering Platform
After=network.target

[Service]
User=${USER}
WorkingDirectory=${APP_DIR}
EnvironmentFile=/etc/talentrank.env
ExecStart=${APP_DIR}/.venv/bin/gunicorn --workers 3 --bind 127.0.0.1:${PORT} app:app
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable --now talentrank.service
sudo systemctl status talentrank.service --no-pager

echo "Deployment complete. Configure Nginx reverse proxy to forward port 80 -> 127.0.0.1:${PORT}."
