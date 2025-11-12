# ECE 461 FastAPI Deployment Guide

## Architecture Overview

The new deployment architecture uses:
- **FastAPI** instead of Lambda functions
- **EC2** instead of API Gateway
- **SQLite** instead of DynamoDB
- **nginx** as reverse proxy
- **systemd** for process management
- **GitHub Actions** for CI/CD

## Prerequisites

### AWS Resources

1. **EC2 Instance** (Production)
   - Instance Type: t3.medium or larger (2 vCPU, 4GB RAM minimum)
   - OS: Amazon Linux 2023 or Ubuntu 22.04
   - Storage: 30GB+ EBS volume
   - Security Group: Allow inbound HTTP (80), HTTPS (443), SSH (22)
   - IAM Role: With permissions for S3 and SSM

2. **EC2 Instance** (Preview/Staging - Optional)
   - Same specs as production
   - Used for PR preview deployments

3. **S3 Bucket**
   - For storing deployment artifacts
   - Existing bucket: `ece461-sam-artifacts-smyan-muranjan`

4. **IAM Role for EC2**
   ```json
   {
     "Version": "2012-10-17",
     "Statement": [
       {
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

### GitHub Secrets

Configure these secrets in your GitHub repository:

| Secret Name | Description | Example |
|-------------|-------------|---------|
| `AWS_ACCESS_KEY_ID` | AWS access key for deployments | `AKIAIOSFODNN7EXAMPLE` |
| `AWS_SECRET_ACCESS_KEY` | AWS secret key | `wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY` |
| `PRODUCTION_EC2_INSTANCE_ID` | EC2 instance ID for production | `i-1234567890abcdef0` |
| `PREVIEW_EC2_INSTANCE_ID` | EC2 instance ID for preview (optional) | `i-0987654321fedcba0` |
| `PRODUCTION_API_URL` | Public URL of production API | `http://ec2-x-x-x-x.compute.amazonaws.com` |
| `PREVIEW_EC2_HOST` | Public DNS/IP for preview | `ec2-y-y-y-y.compute.amazonaws.com` |

## Initial EC2 Setup

### 1. Launch EC2 Instance

```bash
# Using AWS CLI
aws ec2 run-instances \
  --image-id ami-0c55b159cbfafe1f0 \
  --instance-type t3.medium \
  --key-name your-key-pair \
  --iam-instance-profile Name=ECE461-EC2-Role \
  --security-group-ids sg-xxxxxxxxx \
  --subnet-id subnet-xxxxxxxxx \
  --block-device-mappings 'DeviceName=/dev/xvda,Ebs={VolumeSize=30}' \
  --tag-specifications 'ResourceType=instance,Tags=[{Key=Name,Value=ECE461-API-Production}]'
```

### 2. Connect to EC2

```bash
# Via SSH
ssh -i your-key.pem ec2-user@your-ec2-public-ip

# Or via AWS Systems Manager Session Manager (no SSH key needed)
aws ssm start-session --target i-1234567890abcdef0
```

### 3. Run Setup Script

```bash
# Download and run setup script
curl -O https://raw.githubusercontent.com/smyan-muranjan/ece30861-team15-phase2/main/deployment/setup-ec2.sh
chmod +x setup-ec2.sh
sudo ./setup-ec2.sh
```

Or manually copy the script:

```bash
# Copy setup-ec2.sh to EC2
scp -i your-key.pem deployment/setup-ec2.sh ec2-user@your-ec2-ip:~

# Run it
ssh -i your-key.pem ec2-user@your-ec2-ip
chmod +x setup-ec2.sh
sudo ./setup-ec2.sh
```

### 4. Verify Setup

```bash
# Check Python version
python3.12 --version

# Check nginx
sudo systemctl status nginx

# Check SSM agent
sudo systemctl status amazon-ssm-agent

# Check IAM role
aws sts get-caller-identity
```

## Deployment Methods

### Method 1: GitHub Actions (Automated)

1. **Production Deployment**
   - Push to `main` branch
   - GitHub Actions automatically deploys to production EC2
   - Runs health checks
   - Notifies on failure

2. **Preview Deployment**
   - Open a Pull Request
   - GitHub Actions deploys to preview environment
   - Each PR gets its own port (8000 + PR number)
   - Comment on PR with preview URL
   - Automatically cleaned up when PR is closed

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

# View logs
journalctl -u ece461-api -f
journalctl -u ece461-api -n 100 --no-pager
```

### nginx Commands

```bash
# Test configuration
sudo nginx -t

# Reload configuration
sudo systemctl reload nginx

# Restart nginx
sudo systemctl restart nginx

# View access logs
sudo tail -f /var/log/nginx/access.log

# View error logs
sudo tail -f /var/log/nginx/error.log
```

## Environment Configuration

### Production Environment Variables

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

## Monitoring and Debugging

### Health Checks

```bash
# Basic health check
curl http://localhost:8000/health

# Component health (when implemented)
curl http://localhost:8000/health/components

# Get tracks
curl http://localhost:8000/tracks
```

### Logs

```bash
# Application logs
journalctl -u ece461-api -f

# nginx access logs
sudo tail -f /var/log/nginx/access.log

# nginx error logs
sudo tail -f /var/log/nginx/error.log

# System logs
dmesg | tail
```

### Performance Monitoring

```bash
# CPU and memory usage
htop

# Disk usage
df -h
du -sh /opt/ece461-api/*

# Network connections
ss -tulpn | grep :8000

# Process info
ps aux | grep uvicorn
```

## Troubleshooting

### Service Won't Start

```bash
# Check service status
sudo systemctl status ece461-api

# Check logs
journalctl -u ece461-api -n 50 --no-pager

# Test manually
cd /opt/ece461-api/fastapi_app
source ../venv/bin/activate
uvicorn main:app --host 0.0.0.0 --port 8000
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

## Scaling Considerations

### Horizontal Scaling

- Use Application Load Balancer (ALB) with multiple EC2 instances
- Share SQLite database via EFS or migrate to PostgreSQL/RDS
- Use Redis for session management

### Vertical Scaling

- Upgrade instance type (t3.medium → t3.large → t3.xlarge)
- Increase worker processes in uvicorn:
  ```bash
  uvicorn main:app --host 0.0.0.0 --port 8000 --workers 4
  ```

## Cost Estimation

### Monthly Costs (Approximate)

| Resource | Configuration | Cost |
|----------|--------------|------|
| EC2 (Production) | t3.medium (24/7) | ~$30 |
| EC2 (Preview) | t3.medium (on-demand) | ~$10 |
| EBS Storage | 30GB per instance | ~$3 |
| S3 Storage | 100GB | ~$2.30 |
| Data Transfer | 100GB out | ~$9 |
| **Total** | | **~$54/month** |

Compare to Lambda:
- Lambda + API Gateway + DynamoDB: ~$20-40/month (for low traffic)
- EC2 more cost-effective at high traffic volumes

## Migration from Lambda

See `MIGRATION_STATUS.md` for detailed migration status.

Key changes:
- ✅ All BASELINE endpoints implemented (10/12)
- ✅ Rating service migrated from Phase 1
- ✅ Download service migrated from Lambda
- ✅ Storage supports both S3 and local modes
- ⏳ Authentication not yet enforced
- ⏳ Cost and Lineage endpoints pending

## Support

For issues or questions:
1. Check logs: `journalctl -u ece461-api -n 100`
2. Review `MIGRATION_STATUS.md` for endpoint status
3. Test locally: `cd fastapi_app && ./dev_run.sh`
4. Contact: smyan@purdue.edu
