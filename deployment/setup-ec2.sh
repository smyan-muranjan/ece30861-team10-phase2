#!/bin/bash
# EC2 Initial Setup Script for ECE 461 FastAPI Server
# Run this once on a fresh EC2 instance to prepare it for deployments

set -e

echo "=== ECE 461 FastAPI Server - EC2 Setup ==="

# Update system
echo "Updating system packages..."
sudo yum update -y

# Install Python 3.12
echo "Installing Python 3.12..."
sudo yum install -y python3.12 python3.12-pip python3.12-devel

# Install system dependencies
echo "Installing system dependencies..."
sudo yum install -y git gcc make nginx

# Install Node.js 18 (LTS) for frontend builds
echo "Installing Node.js 18..."
if ! command -v node &> /dev/null; then
    curl -fsSL https://rpm.nodesource.com/setup_18.x | sudo bash -
    sudo yum install -y nodejs
fi

# Verify Node.js installation
node --version
npm --version

# Install AWS CLI v2 (if not already installed)
if ! command -v aws &> /dev/null; then
    echo "Installing AWS CLI v2..."
    curl "https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip" -o "awscliv2.zip"
    unzip awscliv2.zip
    sudo ./aws/install
    rm -rf aws awscliv2.zip
fi

# Create application directory
echo "Creating application directories..."
sudo mkdir -p /opt/ece461-api
sudo chown ec2-user:ec2-user /opt/ece461-api

# Create systemd service for production
echo "Creating systemd service..."
sudo tee /etc/systemd/system/ece461-api.service > /dev/null <<EOF
[Unit]
Description=ECE 461 FastAPI Model Registry
After=network.target

[Service]
Type=simple
User=ec2-user
WorkingDirectory=/opt/ece461-api
Environment="PATH=/opt/ece461-api/venv/bin:/usr/local/bin:/usr/bin:/bin"
Environment="PYTHONPATH=/opt/ece461-api"
Environment="USE_LOCAL_STORAGE=false"
Environment="AWS_REGION=us-east-1"
Environment="DB_DIR=/opt/ece461-api/fastapi_app/data"
# Optimized for t3.large (8GB RAM): 2 workers, limit concurrency
ExecStart=/opt/ece461-api/venv/bin/uvicorn fastapi_app.main:app --host 0.0.0.0 --port 8000 --workers 2 --limit-concurrency 10
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
EOF

# Create Python virtual environment
echo "Creating Python virtual environment..."
cd /opt/ece461-api
python3.12 -m venv venv
source venv/bin/activate
pip install --upgrade pip

# Configure nginx as reverse proxy with frontend support
echo "Configuring nginx..."
sudo tee /etc/nginx/conf.d/ece461-api.conf > /dev/null <<EOF
# Production API and Frontend
server {
    listen 80;
    server_name _;

    client_max_body_size 1000M;

    # Serve frontend static files
    location / {
        root /opt/ece461-api/frontend/build;
        try_files \$uri \$uri/ /index.html;
        
        # Cache static assets
        location ~* \.(js|css|png|jpg|jpeg|gif|ico|svg|woff|woff2|ttf|eot)$ {
            expires 1y;
            add_header Cache-Control "public, immutable";
        }
    }

    # Proxy API requests to FastAPI
    location /api/ {
        proxy_pass http://127.0.0.1:8000/;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_read_timeout 300s;
        proxy_connect_timeout 75s;
    }

    # Proxy specific API routes (without /api prefix for backward compatibility)
    location ~ ^/(artifact|artifacts|health|tracks|docs|redoc|openapi\.json) {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_read_timeout 300s;
        proxy_connect_timeout 75s;
    }
}

# Preview environments (dynamic ports 8001-8099)
# Each PR gets its own port: 8000 + PR_NUMBER
EOF

# Enable and start nginx
echo "Starting nginx..."
sudo systemctl enable nginx
sudo systemctl start nginx

# Configure firewall (if using firewalld)
if systemctl is-active --quiet firewalld; then
    echo "Configuring firewall..."
    sudo firewall-cmd --permanent --add-service=http
    sudo firewall-cmd --permanent --add-service=https
    sudo firewall-cmd --permanent --add-port=8000-8100/tcp
    sudo firewall-cmd --reload
fi

# Create log directory
sudo mkdir -p /var/log/ece461-api
sudo chown ec2-user:ec2-user /var/log/ece461-api

# Enable systemd service
echo "Enabling ece461-api service..."
sudo systemctl daemon-reload
sudo systemctl enable ece461-api

echo ""
echo "=== Setup Complete! ==="
echo ""
echo "Next steps:"
echo "1. Configure AWS credentials for EC2 instance (IAM role recommended)"
echo "2. Set GitHub secrets:"
echo "   - PRODUCTION_EC2_INSTANCE_ID: Instance ID for SSM"
echo "   - PREVIEW_EC2_INSTANCE_ID: Instance ID for preview deployments"
echo "   - PRODUCTION_API_URL: Public URL (e.g., http://ec2-x-x-x-x.compute.amazonaws.com)"
echo "   - PREVIEW_EC2_HOST: EC2 public DNS/IP for preview URLs"
echo "3. Deploy via GitHub Actions or manual deployment"
echo ""
echo "Manual deployment command:"
echo "cd /opt/ece461-api/fastapi_app && sudo systemctl restart ece461-api"
echo ""
