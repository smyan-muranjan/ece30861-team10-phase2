# ECE 461 FastAPI Deployment Guide

Complete guide for deploying the ECE 461 project on AWS EC2 with GitHub Actions CI/CD.

---

## Table of Contents

1. [Overview](#overview)
2. [Quick Start](#quick-start) - **Start here for first-time setup**
3. [Prerequisites](#prerequisites) - Detailed AWS resource requirements
4. [GitHub Actions Configuration](#github-actions-configuration) - CI/CD setup details
5. [Deployment Methods](#deployment-methods) - Different ways to deploy
6. [Service Management](#service-management) - Managing the running service
7. [Monitoring and Debugging](#monitoring-and-debugging) - Logs and health checks
8. [Cost Management](#cost-management) - Optimize your AWS bill
9. [Troubleshooting](#troubleshooting) - Common issues and solutions
10. [Rollback Procedure](#rollback-procedure) - Recover from bad deployments
11. [Maintenance Checklist](#maintenance-checklist) - Ongoing tasks
12. [Migration Notes](#migration-notes) - Lambda to EC2 transition info

---

## Overview

### Architecture

The deployment uses:
- **FastAPI** instead of Lambda functions
- **EC2** instead of API Gateway
- **SQLite** instead of DynamoDB
- **nginx** as reverse proxy
- **systemd** for process management
- **GitHub Actions** for CI/CD

### Recommended Configuration

**Instance Type: t3.large**
- **8GB RAM** - Handles large models (whisper, BERT) + frontend without crashes
- **2 vCPUs** - Good for concurrent operations
- **50GB Storage** - Room for artifacts and frontend builds
- **Cost**: $0.0832/hour = ~$15-20/month with stop/start scheduling

> **Note**: t3.medium (4GB RAM) works for light usage but may have memory issues with large models.

---

## Quick Start

> **Note**: This guide uses a **single EC2 instance** for both production and preview deployments. Preview environments run on different ports (8001, 8002, etc.) on the same instance, saving costs while maintaining isolation.

### 1. Launch EC2 Instance (5 minutes)

**AWS Console**: https://console.aws.amazon.com/ec2/

1. Click **"Launch instances"**
2. Configure:
   ```
   Name: ECE461-API-Production
   AMI: Amazon Linux 2023
   Instance type: t3.large
   Key pair: Create new (save the .pem file!)
   Storage: 50 GiB gp3
   ```

3. **Network settings** → Click "Edit":
   ```
   Auto-assign public IP: Enable
   ```

4. **Firewall (security groups)** → Click "Create security group":
   ```
   Security group name: ece461-api-sg
   
   Inbound rules:
   ✓ HTTP (80) from Anywhere (0.0.0.0/0)
   ✓ HTTPS (443) from Anywhere (0.0.0.0/0)
   ✓ Custom TCP (8000-8100) from Anywhere (for preview)
   ✓ SSH (22) from "My IP"
   ```

5. **Advanced details** → IAM instance profile:
   - Select **ECE461-EC2-Role** (if already created)
   - Or leave blank and attach later

6. **Launch instance**

#### Alternative: Using AWS CLI

```bash
aws ec2 run-instances \
  --image-id ami-0c55b159cbfafe1f0 \
  --instance-type t3.large \
  --key-name your-key-pair \
  --iam-instance-profile Name=ECE461-EC2-Role \
  --security-group-ids sg-xxxxxxxxx \
  --subnet-id subnet-xxxxxxxxx \
  --block-device-mappings 'DeviceName=/dev/xvda,Ebs={VolumeSize=50}' \
  --tag-specifications 'ResourceType=instance,Tags=[{Key=Name,Value=ECE461-API-Production}]'
```

---

### 2. Connect to Instance (2 minutes)

**Wait ~2 minutes** for instance to start.

#### Option A: Browser-Based (Easiest)
1. Go to EC2 Console → Instances
2. Select your instance
3. Click **"Connect"** button
4. Click **"Connect"** again (uses browser terminal)

#### Option B: SSH from Terminal
```bash
# Download your key file to ~/.ssh/
chmod 400 ~/.ssh/ece461-key.pem

# Get public DNS from console
ssh -i ~/.ssh/ece461-key.pem ec2-user@YOUR_EC2_DNS
```

#### Option C: AWS Systems Manager (No SSH key needed)
```bash
aws ssm start-session --target i-YOUR-INSTANCE-ID
```

---

### 3. Run Setup Script (10 minutes)

Once connected to your EC2 instance:

```bash
# Download setup script
curl -O https://raw.githubusercontent.com/smyan-muranjan/ece30861-team15-phase2/implement-baseline-endpoints/deployment/setup-ec2.sh

# Make executable
chmod +x setup-ec2.sh

# Run (takes ~5-10 minutes)
sudo ./setup-ec2.sh
```

The script installs:
- Python 3.12
- nginx
- AWS CLI
- Creates systemd service (optimized for 8GB RAM)
- Configures firewall

**Wait for "Setup Complete!" message.**

---

### 4. Get Instance Information (2 minutes)

Still in your EC2 terminal:

```bash
# Get Instance ID
TOKEN=$(curl -X PUT "http://169.254.169.254/latest/api/token" -H "X-aws-ec2-metadata-token-ttl-seconds: 21600")
INSTANCE_ID=$(curl -H "X-aws-ec2-metadata-token: $TOKEN" http://169.254.169.254/latest/meta-data/instance-id)
echo "Instance ID: $INSTANCE_ID"

# Get Public DNS
PUBLIC_DNS=$(curl -H "X-aws-ec2-metadata-token: $TOKEN" http://169.254.169.254/latest/meta-data/public-hostname)
echo "Public DNS: $PUBLIC_DNS"
```

**Save these values!** You'll need them for GitHub secrets.

#### Alternative: Get from AWS Console
1. EC2 → Instances → Select your instance
2. Copy "Instance ID" (e.g., `i-0abcd1234efgh5678`)
3. Copy "Public IPv4 DNS" (e.g., `ec2-3-85-123-45.compute-1.amazonaws.com`)

#### Or via AWS CLI
```bash
aws ec2 describe-instances \
  --filters "Name=tag:Name,Values=ECE461-API-Production" \
  --query "Reservations[0].Instances[0].{ID:InstanceId,DNS:PublicDnsName}" \
  --output table
```

---

### 5. Configure GitHub Secrets (3 minutes)

Now set up GitHub Actions for automated deployments.

1. Go to: `https://github.com/YOUR_USERNAME/YOUR_REPO/settings/secrets/actions`

2. Click **"New repository secret"** for each:

| Secret Name | Value | Where to Get It |
|-------------|-------|-----------------|
| `AWS_ACCESS_KEY_ID` | Your AWS access key | See Prerequisites section |
| `AWS_SECRET_ACCESS_KEY` | Your AWS secret key | See Prerequisites section |
| `PRODUCTION_EC2_INSTANCE_ID` | From step 4 above | `i-0abcd1234efgh5678` |
| `PREVIEW_EC2_INSTANCE_ID` | **Same as above** | `i-0abcd1234efgh5678` |
| `PRODUCTION_API_URL` | `http://` + Public DNS | `http://ec2-3-85-123-45.compute-1.amazonaws.com` |
| `PREVIEW_EC2_HOST` | Public DNS (no http://) | `ec2-3-85-123-45.compute-1.amazonaws.com` |

---

### 6. Test Your Setup (2 minutes)

In your EC2 terminal:

```bash
# Check if service is ready
sudo systemctl status ece461-api

# Run health check
curl http://localhost:8000/health

# Should see:
# {"status":"healthy","timestamp":"2025-..."}
```

---

### 7. Deploy from GitHub (1 minute)

From your **local machine**:

```bash
# Push to main branch
git add .
git commit -m "Configure EC2 deployment"
git push origin implement-baseline-endpoints

# Watch deployment
# Go to: https://github.com/YOUR_USERNAME/YOUR_REPO/actions
```

After ~3-5 minutes, your API will be live at:
```
http://YOUR_EC2_DNS/health
http://YOUR_EC2_DNS/docs  (interactive API docs)
```

🎉 **You're done!** Your FastAPI backend is now deployed on EC2 with automated CI/CD.

---

## Prerequisites

### AWS Resources

> **Single Instance Setup**: This guide assumes you're using **one EC2 instance** for both production and preview deployments. This is the recommended approach for cost efficiency in school projects.

#### 1. IAM Role for EC2

Create an IAM role with the following policy:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "S3Access",
      "Effect": "Allow",
      "Action": [
        "s3:GetObject",
        "s3:PutObject",
        "s3:ListBucket"
      ],
      "Resource": [
        "arn:aws:s3:::ece461-sam-artifacts-smyan-muranjan",
        "arn:aws:s3:::ece461-sam-artifacts-smyan-muranjan/*",
        "arn:aws:s3:::ece461-p2-registry",
        "arn:aws:s3:::ece461-p2-registry/*"
      ]
    },
    {
      "Sid": "SSMAccess",
      "Effect": "Allow",
      "Action": [
        "ssm:UpdateInstanceInformation",
        "ssmmessages:CreateControlChannel",
        "ssmmessages:CreateDataChannel",
        "ssmmessages:OpenControlChannel",
        "ssmmessages:OpenDataChannel",
        "ec2messages:GetMessages"
      ],
      "Resource": "*"
    }
  ]
}
```

**To create and attach this role:**
1. AWS Console → IAM → Roles → Create role
2. Select "AWS service" → "EC2"
3. Create policy with above JSON
4. Name it `ECE461-EC2-Role`
5. Attach to EC2 instance: EC2 Console → Select instance → Actions → Security → Modify IAM role

#### 2. SSM Agent

Verify SSM agent is running on your EC2 instance:

```bash
ssh -i your-key.pem ec2-user@your-ec2-ip
sudo systemctl status amazon-ssm-agent
```

If not installed:

```bash
# Amazon Linux 2023
sudo yum install -y amazon-ssm-agent
sudo systemctl enable amazon-ssm-agent
sudo systemctl start amazon-ssm-agent
```

#### 3. S3 Bucket

Use existing bucket: `ece461-sam-artifacts-smyan-muranjan`

Or create a new one:
```bash
aws s3 mb s3://your-bucket-name
```

#### 4. AWS Access Keys

You'll need AWS access keys to configure GitHub Actions for automated deployments.

**To create access keys:**
1. Go to: https://console.aws.amazon.com/iam/home#/users
2. Click your username → Security credentials tab
3. Scroll to "Access keys" → Create access key
4. Select "Command Line Interface (CLI)" → Next → Create
5. **Copy both values** (you can't see them again!)
   - Access key ID (e.g., `AKIAIOSFODNN7EXAMPLE`)
   - Secret access key (e.g., `wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY`)

**Save these securely!** You'll add them as GitHub secrets in the Quick Start section.

---

## GitHub Actions Configuration

### Required GitHub Secrets

Navigate to: `https://github.com/YOUR_USERNAME/YOUR_REPO/settings/secrets/actions`

Click **"New repository secret"** for each:

| Secret Name | Description | Example |
|-------------|-------------|---------|
| `AWS_ACCESS_KEY_ID` | AWS access key for deployments | `AKIAIOSFODNN7EXAMPLE` |
| `AWS_SECRET_ACCESS_KEY` | AWS secret key | `wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY` |
| `PRODUCTION_EC2_INSTANCE_ID` | EC2 instance ID for production | `i-1234567890abcdef0` |
| `PREVIEW_EC2_INSTANCE_ID` | **Same as production instance ID** | `i-1234567890abcdef0` |
| `PRODUCTION_API_URL` | Full URL of production API | `http://ec2-3-85-123-45.compute-1.amazonaws.com` |
| `PREVIEW_EC2_HOST` | **Same as production DNS** (no http://) | `ec2-3-85-123-45.compute-1.amazonaws.com` |

> **Important**: For cost efficiency, use the **same EC2 instance** for both production and preview. Set both `PRODUCTION_EC2_INSTANCE_ID` and `PREVIEW_EC2_INSTANCE_ID` to the same value. Preview deployments will run on different ports (8001, 8002, etc.) on the same instance.

### Workflow Overview

#### Production Deployment (Push to main)

1. **Build and Test Job**
   - Checkout code
   - Install Python dependencies
   - Run linting (optional)
   - Run unit tests
   - Create deployment package (tar.gz)
   - Upload artifact

2. **Deploy Production Job**
   - Download deployment artifact
   - Upload to S3
   - Deploy to EC2 via AWS SSM
   - Install dependencies
   - Restart systemd service
   - Run health check

#### Preview Deployment (Pull Request)

Preview deployments run on the **same EC2 instance** as production, but on different ports for isolation.

1. **Build and Test Job** (same as above)

2. **Deploy Preview Job**
   - Download deployment artifact
   - Upload to S3 with PR number
   - Deploy to **same EC2 instance** as production
   - Create systemd service on unique port (8000 + PR#)
   - Start preview service
   - Comment on PR with preview URL (e.g., `http://YOUR_EC2_DNS:8001`)

3. **Cleanup Preview Job** (on PR close)
   - Stop and disable systemd service
   - Remove preview files
   - Delete S3 artifact
   - Comment on PR about cleanup

**Port Assignment:**
- Production: Port 8000 → `http://YOUR_EC2_DNS`
- PR #1: Port 8001 → `http://YOUR_EC2_DNS:8001`
- PR #2: Port 8002 → `http://YOUR_EC2_DNS:8002`
- PR #N: Port 8000+N → `http://YOUR_EC2_DNS:800N`

---

## Deployment Methods

### Method 1: GitHub Actions (Automated - Recommended)

#### Test Production Deployment:
```bash
# Commit and push to main
git add .
git commit -m "Test deployment"
git push origin main

# Watch deployment in GitHub Actions tab
# https://github.com/YOUR_USERNAME/YOUR_REPO/actions
```

After ~3-5 minutes, your API will be live at:
```
http://YOUR_EC2_DNS/health
http://YOUR_EC2_DNS/docs  (interactive API docs)
```

#### Test Preview Deployment:
```bash
# Create a PR
git checkout -b test-preview
git push origin test-preview

# Open PR on GitHub
# Check Actions tab for preview deployment
# Look for comment on PR with preview URL
```

Preview URLs follow the pattern:
- PR #1: `http://YOUR_EC2_DNS:8001`
- PR #2: `http://YOUR_EC2_DNS:8002`
- etc.

### Method 2: Manual Deployment

```bash
# SSH to EC2
ssh -i your-key.pem ec2-user@your-ec2-ip

# Pull latest code
cd /opt/ece461-api
git pull origin main

# Install dependencies
source venv/bin/activate
pip install -r fastapi_app/requirements.txt
pip install -r requirements.txt

# Restart service
sudo systemctl restart ece461-api

# Check logs
journalctl -u ece461-api -f
```

### Method 3: Using Deploy Script

From your local machine:

```bash
# Copy and run deploy script
scp -i your-key.pem deployment/deploy-local.sh ec2-user@your-ec2-ip:~
ssh -i your-key.pem ec2-user@your-ec2-ip 'sudo ./deploy-local.sh'
```

---

## Service Management

### systemd Commands

```bash
# Start service
sudo systemctl start ece461-api

# Stop service
sudo systemctl stop ece461-api

# Restart service
sudo systemctl restart ece461-api

# Check status
sudo systemctl status ece461-api

# Enable auto-start on boot
sudo systemctl enable ece461-api

# View logs (live)
journalctl -u ece461-api -f

# View last 100 lines
journalctl -u ece461-api -n 100 --no-pager
```

### nginx Commands

```bash
# Test configuration
sudo nginx -t

# Reload configuration (no downtime)
sudo systemctl reload nginx

# Restart nginx
sudo systemctl restart nginx

# View access logs
sudo tail -f /var/log/nginx/access.log

# View error logs
sudo tail -f /var/log/nginx/error.log
```

### Environment Configuration

Edit `/etc/systemd/system/ece461-api.service`:

```ini
Environment="USE_LOCAL_STORAGE=false"
Environment="AWS_REGION=us-east-1"
Environment="AWS_BUCKET=ece461-p2-registry"
Environment="DB_DIR=/opt/ece461-api/fastapi_app/data"
Environment="LOG_LEVEL=INFO"
```

After editing, reload:

```bash
sudo systemctl daemon-reload
sudo systemctl restart ece461-api
```

---

## Monitoring and Debugging

### Health Checks

```bash
# Basic health check
curl http://localhost:8000/health

# Component health (when implemented)
curl http://localhost:8000/health/components

# Get tracks
curl http://localhost:8000/tracks

# Interactive API docs
# Visit: http://YOUR_EC2_DNS/docs
```

### Application Logs

```bash
# Live logs
journalctl -u ece461-api -f

# Last 100 lines
journalctl -u ece461-api -n 100 --no-pager

# Search for errors
journalctl -u ece461-api | grep -i error

# Check for memory errors
journalctl -u ece461-api | grep -i "memory\|oom"
```

### nginx Logs

```bash
# Access logs
sudo tail -f /var/log/nginx/access.log

# Error logs
sudo tail -f /var/log/nginx/error.log
```

### Performance Monitoring

#### Check Memory Usage

```bash
# Memory overview
free -h

# Should show (on t3.large):
#               total        used        free      shared  buff/cache   available
# Mem:           7.6Gi       500Mi       6.5Gi       1.0Mi       800Mi       6.9Gi
```

#### Check Disk Space

```bash
df -h

# Should show:
# Filesystem      Size  Used Avail Use% Mounted on
# /dev/xvda1       50G  5.0G   45G  10% /
```

#### Check CPU and Memory (Interactive)

```bash
# Install htop if not available
sudo yum install htop

# Run htop
htop
```

#### Check Network Connections

```bash
# List all network connections
ss -tulpn | grep :8000

# Check specific port
sudo lsof -i :8000
```

#### Process Information

```bash
# Check uvicorn processes
ps aux | grep uvicorn

# Check memory usage per process
ps aux --sort=-%mem | head -10
```

### Monitoring Deployments

#### 1. GitHub Actions Tab
- Shows real-time deployment progress
- Displays logs for each step
- Shows success/failure status
- URL: `https://github.com/YOUR_USERNAME/YOUR_REPO/actions`

#### 2. EC2 Logs (via SSH)
```bash
# SSH to EC2
ssh -i your-key.pem ec2-user@YOUR_EC2_IP

# View application logs
journalctl -u ece461-api -f

# View nginx logs
sudo tail -f /var/log/nginx/access.log
sudo tail -f /var/log/nginx/error.log
```

#### 3. AWS CloudWatch (Optional)
- SSM command execution logs
- EC2 instance metrics
- Available in AWS Console → CloudWatch

---

## Cost Management

### Monthly Cost Estimation

#### Stop/Start Schedule (Recommended for School Projects)

| Resource | Configuration | Cost |
|----------|--------------|------|
| EC2 (t3.large) | ~8 hours/day, 5 days/week | ~$15-20 |
| EBS Storage | 50GB | ~$5 |
| S3 Storage | 100GB | ~$2.30 |
| Data Transfer | 50GB out | ~$4.50 |
| **Total** | | **~$27-32/month** |

#### 24/7 Operation

| Resource | Configuration | Cost |
|----------|--------------|------|
| EC2 (t3.large) | 24/7 | ~$60 |
| EBS Storage | 50GB | ~$5 |
| S3 Storage | 100GB | ~$2.30 |
| Data Transfer | 100GB out | ~$9 |
| **Total** | | **~$76/month** |

### Save Money: Stop/Start Instance

#### Manual Stop/Start

**When you're done for the day:**
```bash
# From your laptop
aws ec2 stop-instances --instance-ids i-YOUR-INSTANCE-ID

# Saves ~$40/month by only running when needed
```

**To start again:**
```bash
aws ec2 start-instances --instance-ids i-YOUR-INSTANCE-ID

# Wait ~1 minute, then get new DNS:
aws ec2 describe-instances --instance-ids i-YOUR-INSTANCE-ID \
  --query 'Reservations[0].Instances[0].PublicDnsName' --output text
```

#### Or Use AWS Console
1. Go to EC2 → Instances
2. Select instance
3. **Instance state** → Stop/Start

**Important**: 
- Public IP changes when you stop/start
- Update GitHub secret `PRODUCTION_API_URL` with new DNS after restart
- Or use Elastic IP (costs $0/month if instance is running, $3.60/month if stopped)

### AWS Educate Credits

**Get $100 free credits:**

1. Go to: https://aws.amazon.com/education/awseducate/
2. Sign up with your .edu email
3. Wait 1-2 days for approval
4. Credits appear in your AWS account

**This covers**:
- t3.large 24/7 for 1.5 months
- OR t3.large with stop/start for 4+ months

### Single Instance Setup (Recommended)

**Use one EC2 instance for both production and preview** (already configured in this guide):

```yaml
# In GitHub secrets, set both to same instance ID
PRODUCTION_EC2_INSTANCE_ID: i-1234567890abcdef0
PREVIEW_EC2_INSTANCE_ID: i-1234567890abcdef0  # Same instance!
```

**Benefits:**
- 50% cost reduction (one instance instead of two)
- Easier to maintain and monitor
- Preview environments isolated by port numbers
- Sufficient for school projects with limited concurrent PRs

**Alternative**: If you need complete isolation or expect many concurrent PRs (5+), you can launch a separate EC2 instance for previews and use a spot instance (~70% cost reduction).

### Scaling Options

#### Horizontal Scaling
- Use Application Load Balancer (ALB) with multiple EC2 instances
- Share SQLite database via EFS or migrate to PostgreSQL/RDS
- Use Redis for session management

#### Vertical Scaling
- Upgrade instance type: t3.medium → t3.large → t3.xlarge
- Increase worker processes in uvicorn:
  ```bash
  uvicorn main:app --host 0.0.0.0 --port 8000 --workers 4
  ```

---

## Troubleshooting

### Service Won't Start

**Check service status:**
```bash
sudo systemctl status ece461-api

# View detailed logs
journalctl -u ece461-api -n 50 --no-pager
```

**Test manually:**
```bash
cd /opt/ece461-api/fastapi_app
source ../venv/bin/activate
uvicorn main:app --host 0.0.0.0 --port 8000
```

### Connection Refused

**Solution 1: Check if service is running**
```bash
sudo systemctl status ece461-api
sudo systemctl start ece461-api  # if stopped
```

**Solution 2: Check security group**
1. EC2 Console → Instances → Your instance
2. Security tab → Security groups
3. Verify inbound rule for HTTP port 80 from 0.0.0.0/0

### Service Crashes with Memory Error

**Solution 1: Check memory usage**
```bash
free -h
htop  # Install: sudo yum install htop
```

**Solution 2: Upgrade to t3.large (if using t3.medium)**
1. Stop instance
2. Actions → Instance settings → Change instance type → t3.large
3. Start instance

**Solution 3: Add swap space (temporary fix)**
```bash
sudo dd if=/dev/zero of=/swapfile bs=1M count=4096
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
```

### Deployment Fails with "SSM Command Timeout"

**Problem:** SSM agent not responding

**Solution:**
```bash
# SSH to EC2
ssh -i your-key.pem ec2-user@YOUR_EC2_IP

# Check SSM agent
sudo systemctl status amazon-ssm-agent

# Restart if needed
sudo systemctl restart amazon-ssm-agent

# Verify IAM role is attached
aws sts get-caller-identity
```

If still not working, attach IAM role:
1. EC2 Console → Instances → Your instance
2. Actions → Security → Modify IAM role
3. Select **ECE461-EC2-Role**
4. Save

### Deployment Succeeds but Health Check Fails

**Problem:** Service not starting properly

**Solution:**
```bash
# SSH to EC2
ssh -i your-key.pem ec2-user@YOUR_EC2_IP

# Check service status
sudo systemctl status ece461-api

# View logs
journalctl -u ece461-api -n 50

# Try starting manually
cd /opt/ece461-api/fastapi_app
source ../venv/bin/activate
uvicorn main:app --host 0.0.0.0 --port 8000
```

### Preview Deployment Port Conflicts

**Problem:** Port already in use

**Solution:**
```bash
# SSH to EC2
ssh -i your-key.pem ec2-user@YOUR_EC2_IP

# Check what's using the port
sudo lsof -i :8001

# Kill old preview services
sudo systemctl stop ece461-api-pr-*

# Clean up old services
sudo rm -f /etc/systemd/system/ece461-api-pr-*.service
sudo systemctl daemon-reload
```

### S3 Access Denied

**Problem:** EC2 can't access S3 bucket

**Solution:**
1. Verify IAM role is attached to EC2 instance
2. Check IAM role has S3 permissions (see Prerequisites section)
3. Test from EC2:
   ```bash
   aws s3 ls s3://ece461-sam-artifacts-smyan-muranjan/
   ```

### Can't SSH After Stop/Start

**Problem:** Public IP changed

**Solution:**
```bash
# Get new DNS
aws ec2 describe-instances --instance-ids i-YOUR-INSTANCE-ID \
  --query 'Reservations[0].Instances[0].PublicDnsName' --output text

# Use new DNS to connect
ssh -i ~/.ssh/ece461-key.pem ec2-user@NEW_DNS
```

### Database Issues

```bash
# Check database file
ls -lh /opt/ece461-api/fastapi_app/data/artifacts.db

# Check permissions
ls -la /opt/ece461-api/fastapi_app/data/

# Recreate database (CAUTION: Deletes all data)
rm -f /opt/ece461-api/fastapi_app/data/artifacts.db
sudo systemctl restart ece461-api
```

### Storage Issues

```bash
# Check S3 connectivity
aws s3 ls s3://ece461-p2-registry/

# Check local storage
ls -lh /opt/ece461-api/fastapi_app/local_storage/

# Check disk space
df -h
```

### Port Conflicts

```bash
# Check what's using port 8000
sudo lsof -i :8000

# Kill process on port 8000
sudo kill -9 $(sudo lsof -t -i:8000)
```

---

## Rollback Procedure

If a deployment fails:

1. **Stop the service**
   ```bash
   sudo systemctl stop ece461-api
   ```

2. **Restore previous version**
   ```bash
   cd /opt/ece461-api
   git log --oneline -10
   git reset --hard <previous-commit-hash>
   ```

3. **Reinstall dependencies**
   ```bash
   source venv/bin/activate
   pip install -r fastapi_app/requirements.txt
   ```

4. **Restart service**
   ```bash
   sudo systemctl start ece461-api
   ```

---

## Maintenance Checklist

### Daily (when working on project)
- [ ] Start instance: `aws ec2 start-instances --instance-ids i-YOUR-ID`
- [ ] Check service: `curl http://YOUR_DNS/health`
- [ ] After work: `aws ec2 stop-instances --instance-ids i-YOUR-ID`

### Weekly
- [ ] Check logs: `journalctl -u ece461-api -n 100`
- [ ] Check memory: `free -h`
- [ ] Check disk: `df -h`
- [ ] Update code (if manual changes): `cd /opt/ece461-api && git pull`

### Before Demo/Presentation
- [ ] Start instance 10 minutes early
- [ ] Run health check: `curl http://YOUR_DNS/health`
- [ ] Check logs for errors: `journalctl -u ece461-api -n 50`
- [ ] Test key endpoints: Visit `http://YOUR_DNS/docs`
- [ ] Clear old logs if needed: `sudo journalctl --vacuum-time=1d`

---

## Migration Notes

### From Lambda to FastAPI on EC2

Key changes:
- ✅ All BASELINE endpoints implemented (10/12)
- ✅ Rating service migrated from Phase 1
- ✅ Download service migrated from Lambda
- ✅ Storage supports both S3 and local modes
- ⏳ Authentication not yet enforced
- ⏳ Cost and Lineage endpoints pending

### Cost Comparison

**Lambda + API Gateway + DynamoDB:**
- ~$20-40/month (for low traffic)
- Scales automatically
- No maintenance

**EC2 + FastAPI + SQLite:**
- ~$27-32/month with stop/start
- ~$76/month for 24/7
- More cost-effective at high traffic volumes
- Full control over environment

See `MIGRATION_STATUS.md` for detailed migration status.

---

## Additional Resources

- [AWS Systems Manager Documentation](https://docs.aws.amazon.com/systems-manager/)
- [GitHub Actions Documentation](https://docs.github.com/en/actions)
- [FastAPI Deployment Guide](https://fastapi.tiangolo.com/deployment/)
- [nginx Configuration Guide](https://nginx.org/en/docs/)

---

## Support

For issues or questions:
1. Check logs: `journalctl -u ece461-api -n 100`
2. Review this guide's Troubleshooting section
3. Test locally: `cd fastapi_app && ./dev_run.sh`
4. Contact: smyan@purdue.edu

---

## Next Steps

1. ✅ EC2 instance running
2. ✅ GitHub Actions configured
3. ✅ API deployed and healthy
4. ⏩ **Add frontend** (optional):
   - Build React app
   - Serve static files via nginx
   - No extra memory needed!

5. ⏩ **Implement remaining endpoints**:
   - GET `/artifact/{type}/{id}/cost`
   - GET `/artifact/model/{id}/lineage`

6. ⏩ **Add monitoring** (optional):
   - CloudWatch metrics
   - Slack alerts for errors
   - Automatic restarts on OOM

7. ⏩ **Configure custom domain** (optional):
   - Register domain
   - Set up Route 53
   - Configure SSL with Let's Encrypt
