#!/bin/bash
# Additional setup script for React frontend on EC2
# Run this AFTER setup-ec2.sh to add frontend support

set -e

echo "=== Adding React Frontend Support ==="

# Install Node.js 18 (LTS)
echo "Installing Node.js 18..."
if ! command -v node &> /dev/null; then
    curl -fsSL https://rpm.nodesource.com/setup_18.x | sudo bash -
    sudo yum install -y nodejs
fi

# Verify installation
node --version
npm --version

# Update nginx configuration to serve frontend
echo "Updating nginx configuration for frontend..."
sudo tee /etc/nginx/conf.d/ece461-api.conf > /dev/null <<'EOF'
# Production API and Frontend
server {
    listen 80;
    server_name _;

    client_max_body_size 1000M;

    # Serve frontend static files
    location / {
        root /opt/ece461-api/frontend/build;
        try_files $uri $uri/ /index.html;
        
        # Cache static assets
        location ~* \.(js|css|png|jpg|jpeg|gif|ico|svg|woff|woff2|ttf|eot)$ {
            expires 1y;
            add_header Cache-Control "public, immutable";
        }
    }

    # Proxy API requests to FastAPI
    location /api/ {
        proxy_pass http://127.0.0.1:8000/;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 300s;
        proxy_connect_timeout 75s;
    }

    # Proxy specific API routes (without /api prefix for backward compatibility)
    location ~ ^/(artifact|artifacts|health|tracks|docs|redoc|openapi\.json) {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 300s;
        proxy_connect_timeout 75s;
    }
}

# Preview environments (dynamic ports 8001-8099)
# Each PR gets its own port: 8000 + PR_NUMBER
EOF

# Test nginx configuration
echo "Testing nginx configuration..."
sudo nginx -t

# Reload nginx
echo "Reloading nginx..."
sudo systemctl reload nginx

echo ""
echo "=== Frontend Support Added! ==="
echo ""
echo "Next steps:"
echo "1. Build frontend: cd /opt/ece461-api/frontend && npm install && npm run build"
echo "2. Or deploy via GitHub Actions (will build automatically)"
echo ""

