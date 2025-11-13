#!/bin/bash
# Local deployment script for testing
# This simulates what the CD pipeline does

set -e

DEPLOY_DIR="/opt/ece461-api"
SERVICE_NAME="ece461-api"

echo "=== ECE 461 FastAPI - Local Deployment ==="

# Check if running as root or with sudo
if [ "$EUID" -ne 0 ]; then 
    echo "Please run with sudo"
    exit 1
fi

# Create deployment package
echo "Creating deployment package..."
cd "$(dirname "$0")/.."
mkdir -p /tmp/ece461-deploy
tar -czf /tmp/deployment.tar.gz \
    --exclude='*.pyc' \
    --exclude='__pycache__' \
    --exclude='.git' \
    --exclude='node_modules' \
    --exclude='venv' \
    --exclude='*.db' \
    fastapi_app/ src/ lambdas/ requirements.txt

# Extract to deployment directory
echo "Extracting to $DEPLOY_DIR..."
mkdir -p "$DEPLOY_DIR"
tar -xzf /tmp/deployment.tar.gz -C "$DEPLOY_DIR"
chown -R ec2-user:ec2-user "$DEPLOY_DIR"

# Install dependencies
echo "Installing dependencies..."
cd "$DEPLOY_DIR/fastapi_app"

# Create/activate virtual environment
if [ ! -d "$DEPLOY_DIR/venv" ]; then
    echo "Creating virtual environment..."
    python3.12 -m venv "$DEPLOY_DIR/venv"
fi

source "$DEPLOY_DIR/venv/bin/activate"
pip install --upgrade pip
pip install -r requirements.txt
pip install -r ../requirements.txt

# Create data directory
mkdir -p "$DEPLOY_DIR/fastapi_app/data"
chown -R ec2-user:ec2-user "$DEPLOY_DIR/fastapi_app/data"

# Restart service
echo "Restarting $SERVICE_NAME service..."
systemctl daemon-reload
systemctl restart "$SERVICE_NAME"
sleep 3

# Check status
echo ""
systemctl status "$SERVICE_NAME" --no-pager

# Health check
echo ""
echo "Performing health check..."
sleep 2

if curl -f http://localhost:8000/health > /dev/null 2>&1; then
    echo "✅ Health check passed!"
    curl http://localhost:8000/health
else
    echo "❌ Health check failed!"
    echo "Check logs: journalctl -u $SERVICE_NAME -n 50"
    exit 1
fi

echo ""
echo "=== Deployment Complete! ==="
echo "API: http://localhost:8000"
echo "Docs: http://localhost:8000/docs"
echo "Logs: journalctl -u $SERVICE_NAME -f"
echo ""

# Cleanup
rm -f /tmp/deployment.tar.gz
