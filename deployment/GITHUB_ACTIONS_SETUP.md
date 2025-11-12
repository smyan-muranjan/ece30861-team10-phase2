# GitHub Actions Setup for CD Pipeline

This document provides step-by-step instructions for setting up the CD pipeline for the ECE 461 FastAPI deployment.

## Required GitHub Secrets

Navigate to your repository → Settings → Secrets and variables → Actions → New repository secret

### 1. AWS Credentials

**AWS_ACCESS_KEY_ID**
- IAM user access key with permissions for EC2, S3, and SSM
- Example: `AKIAIOSFODNN7EXAMPLE`

**AWS_SECRET_ACCESS_KEY**
- Corresponding secret key
- Example: `wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY`

### 2. EC2 Instance Information

**PRODUCTION_EC2_INSTANCE_ID**
- EC2 instance ID for production deployments
- Example: `i-0abcd1234efgh5678`
- Find it: AWS Console → EC2 → Instances → Select instance → Copy Instance ID
- Or via CLI: `aws ec2 describe-instances --filters "Name=tag:Name,Values=ECE461-API-Production" --query "Reservations[0].Instances[0].InstanceId" --output text`

**PREVIEW_EC2_INSTANCE_ID** (Optional)
- EC2 instance ID for PR preview deployments
- Example: `i-0wxyz9876abcd4321`
- Can use same instance as production if needed

**PRODUCTION_API_URL**
- Full URL of production API (with http:// or https://)
- Example: `http://ec2-3-85-123-45.compute-1.amazonaws.com`
- Or with custom domain: `https://api.ece461.example.com`
- Find it: AWS Console → EC2 → Select instance → Copy Public IPv4 DNS
- Or via CLI: `aws ec2 describe-instances --instance-ids i-YOUR-INSTANCE-ID --query "Reservations[0].Instances[0].PublicDnsName" --output text`

**PREVIEW_EC2_HOST**
- Public DNS name or IP of preview EC2 instance (without http://)
- Example: `ec2-3-85-123-46.compute-1.amazonaws.com` or `3.85.123.46`
- Used to construct preview URLs like `http://HOST:8001`

## EC2 Instance Requirements

### IAM Role

Your EC2 instance must have an IAM role with these permissions:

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

To attach this role:
1. AWS Console → IAM → Roles → Create role
2. Select "AWS service" → "EC2"
3. Create policy with above JSON
4. Attach to EC2 instance: EC2 Console → Select instance → Actions → Security → Modify IAM role

### SSM Agent

Verify SSM agent is running:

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

### Security Group

Allow inbound traffic:
- HTTP (80) from 0.0.0.0/0
- HTTPS (443) from 0.0.0.0/0
- SSH (22) from your IP (for setup only)
- Custom TCP (8000-8100) from 0.0.0.0/0 (for preview environments)

## Quick Start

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
  --tag-specifications 'ResourceType=instance,Tags=[{Key=Name,Value=ECE461-API-Production}]'
```

### 2. Run Setup Script

```bash
# SSH to instance
ssh -i your-key.pem ec2-user@YOUR_EC2_IP

# Download and run setup
curl -O https://raw.githubusercontent.com/smyan-muranjan/ece30861-team15-phase2/main/deployment/setup-ec2.sh
chmod +x setup-ec2.sh
sudo ./setup-ec2.sh
```

### 3. Configure GitHub Secrets

Get your instance ID:
```bash
aws ec2 describe-instances \
  --filters "Name=tag:Name,Values=ECE461-API-Production" \
  --query "Reservations[0].Instances[0].{ID:InstanceId,DNS:PublicDnsName}" \
  --output table
```

Add secrets to GitHub:
- Settings → Secrets and variables → Actions → New repository secret

### 4. Test the Pipeline

**Test Production Deployment:**
```bash
# Commit and push to main
git add .
git commit -m "Test deployment"
git push origin main

# Watch deployment in GitHub Actions tab
```

**Test Preview Deployment:**
```bash
# Create a PR
git checkout -b test-preview
git push origin test-preview

# Open PR on GitHub
# Check Actions tab for preview deployment
# Look for comment on PR with preview URL
```

## Workflow Overview

### Production Deployment (Push to main)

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

### Preview Deployment (Pull Request)

1. **Build and Test Job** (same as above)

2. **Deploy Preview Job**
   - Download deployment artifact
   - Upload to S3 with PR number
   - Deploy to preview EC2
   - Create systemd service on unique port (8000 + PR#)
   - Start preview service
   - Comment on PR with preview URL

3. **Cleanup Preview Job** (on PR close)
   - Stop and disable systemd service
   - Remove preview files
   - Delete S3 artifact
   - Comment on PR about cleanup

## Testing the Deployment

### Manual Testing

```bash
# Test production API
curl http://YOUR_EC2_DNS/health
curl http://YOUR_EC2_DNS/tracks

# Test preview API (while PR is open)
curl http://YOUR_EC2_DNS:8001/health  # For PR #1
curl http://YOUR_EC2_DNS:8002/health  # For PR #2
```

### Monitoring Deployments

1. **GitHub Actions Tab**
   - Shows real-time deployment progress
   - Displays logs for each step
   - Shows success/failure status

2. **EC2 Logs**
   ```bash
   # SSH to EC2
   ssh -i your-key.pem ec2-user@YOUR_EC2_IP
   
   # View application logs
   journalctl -u ece461-api -f
   
   # View nginx logs
   sudo tail -f /var/log/nginx/access.log
   sudo tail -f /var/log/nginx/error.log
   ```

3. **AWS CloudWatch** (if configured)
   - SSM command execution logs
   - EC2 instance metrics

## Troubleshooting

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
2. Check IAM role has S3 permissions
3. Test from EC2:
   ```bash
   aws s3 ls s3://ece461-sam-artifacts-smyan-muranjan/
   ```

## Cost Optimization

### Reduce Preview Environment Costs

Option 1: Use same EC2 instance for production and preview
```yaml
# In cd.yml, set both to same instance ID
PRODUCTION_EC2_INSTANCE_ID: i-same-instance-id
PREVIEW_EC2_INSTANCE_ID: i-same-instance-id
```

Option 2: Use on-demand spot instance for previews
- Launch preview EC2 as spot instance (~70% cost reduction)
- Acceptable for non-critical preview environments

### Stop EC2 During Off-Hours

If not in active use:
```bash
# Stop instance (keeps EBS, releases public IP)
aws ec2 stop-instances --instance-ids i-YOUR-INSTANCE-ID

# Start instance (gets new public IP, update GitHub secret)
aws ec2 start-instances --instance-ids i-YOUR-INSTANCE-ID
```

Or use EventBridge rules to auto-stop/start on schedule.

## Next Steps

1. ✅ Set up EC2 instance(s)
2. ✅ Configure IAM roles and security groups
3. ✅ Run setup script on EC2
4. ✅ Add GitHub secrets
5. ✅ Test deployment by pushing to main
6. ✅ Test preview by creating PR
7. ⏳ Configure custom domain (optional)
8. ⏳ Set up SSL/TLS with Let's Encrypt (optional)
9. ⏳ Configure CloudWatch monitoring (optional)
10. ⏳ Set up log aggregation (optional)

## Additional Resources

- [AWS Systems Manager Documentation](https://docs.aws.amazon.com/systems-manager/)
- [GitHub Actions Documentation](https://docs.github.com/en/actions)
- [FastAPI Deployment Guide](https://fastapi.tiangolo.com/deployment/)
- [nginx Configuration Guide](https://nginx.org/en/docs/)

## Support

For questions or issues:
- Check deployment logs in GitHub Actions
- Review EC2 logs: `journalctl -u ece461-api -f`
- See main deployment guide: `deployment/README.md`
- Contact: smyan@purdue.edu
