# FastAPI Trustworthy Model Registry

This is the FastAPI-based implementation of the ECE 461 Trustworthy Model Registry.

## Architecture

```
fastapi_app/
├── main.py                 # FastAPI application entry point
├── models.py               # Pydantic models (request/response schemas)
├── database.py             # SQLite database setup and utilities
├── api/                    # API route modules
│   ├── __init__.py
│   ├── health.py          # /health endpoints
│   ├── artifacts.py       # /artifact endpoints (CRUD, rate, cost, etc.)
│   ├── authentication.py  # /authenticate endpoint
│   └── tracks.py          # /tracks endpoint
├── services/              # Business logic (to be created)
│   ├── rating_service.py  # Reuse Phase 1 rating logic
│   ├── s3_service.py      # S3 upload/download
│   └── download_service.py # Download from GitHub/HuggingFace
└── requirements.txt       # Python dependencies
```

## Local Development Setup

### 1. Create Virtual Environment

```bash
cd fastapi_app
python3 -m venv venv
source venv/bin/activate  # On macOS/Linux
# or
venv\Scripts\activate     # On Windows
```

### 2. Install Dependencies

```bash
pip install -r requirements.txt
```

### 3. Set Environment Variables

```bash
# Create .env file (optional)
export DB_DIR="./data"              # SQLite database location
export AWS_BUCKET="ece461-p2-registry"  # S3 bucket name
export AWS_REGION="us-east-1"
export LOG_LEVEL="INFO"
```

### 4. Run the Server

```bash
# Development mode (auto-reload)
uvicorn main:app --reload --host 0.0.0.0 --port 8000

# Or using Python directly
python main.py
```

### 5. Access the API

- **API Documentation**: http://localhost:8000/docs
- **Alternative Docs**: http://localhost:8000/redoc
- **Health Check**: http://localhost:8000/health

## Testing Locally

### Using the Interactive Docs

Navigate to http://localhost:8000/docs and use the Swagger UI to test endpoints.

### Using curl

```bash
# Health check
curl http://localhost:8000/health

# Get tracks
curl http://localhost:8000/tracks

# Create artifact (when implemented)
curl -X POST http://localhost:8000/artifact/model \
  -H "Content-Type: application/json" \
  -H "X-Authorization: bearer token" \
  -d '{"url": "https://huggingface.co/google-bert/bert-base-uncased"}'
```

### Using httpx (Python)

```python
import httpx

response = httpx.get("http://localhost:8000/health")
print(response.json())
```

## Database

SQLite database is created automatically at `./data/registry.db` on first run.

To reset the database:

```bash
rm -rf ./data/registry.db
# Restart the server to recreate
```

Or use the API endpoint:

```bash
curl -X DELETE http://localhost:8000/reset \
  -H "X-Authorization: bearer token"
```

## Project Integration

This FastAPI app is designed to reuse existing code from the `src/` directory:

- **Rating Logic**: Import from `../src/core.py` and `../src/metric_eval.py`
- **GitHub Client**: Import from `../src/api/gh_client.py`
- **HuggingFace Client**: Import from `../src/api/hf_client.py`

Example:

```python
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from src.core import rate_url
from src.api.gh_client import GitHubClient
```

## Deployment to EC2

### 1. Install on EC2

```bash
# SSH into EC2
ssh ec2-user@your-ec2-instance

# Clone repository
git clone <your-repo-url>
cd ece30861-team15-phase2/fastapi_app

# Install Python dependencies
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 2. Run as a Service

Create systemd service file `/etc/systemd/system/fastapi.service`:

```ini
[Unit]
Description=FastAPI Trustworthy Model Registry
After=network.target

[Service]
Type=simple
User=ec2-user
WorkingDirectory=/home/ec2-user/ece30861-team15-phase2/fastapi_app
Environment="PATH=/home/ec2-user/ece30861-team15-phase2/fastapi_app/venv/bin"
ExecStart=/home/ec2-user/ece30861-team15-phase2/fastapi_app/venv/bin/uvicorn main:app --host 0.0.0.0 --port 8000
Restart=always

[Install]
WantedBy=multi-user.target
```

Enable and start:

```bash
sudo systemctl daemon-reload
sudo systemctl enable fastapi
sudo systemctl start fastapi
sudo systemctl status fastapi
```

### 3. Configure Security Group

Allow inbound traffic on port 8000 in EC2 security group.

## Next Steps

1. ✅ **Skeleton Complete** - Basic structure is set up
2. ⏳ **Implement Rating Service** - Integrate Phase 1 rating logic
3. ⏳ **Implement S3 Service** - Upload/download artifacts
4. ⏳ **Implement Download Service** - GitHub and HuggingFace integration
5. ⏳ **Complete Artifact Endpoints** - Wire up database and services
6. ⏳ **Add Authentication** - Security track implementation
7. ⏳ **Add Frontend** - React app integration
8. ⏳ **Add Tests** - Unit and integration tests

## OpenAPI Spec Compliance

The API is designed to comply with `ece461_fall_2025_openapi_spec.yaml`.

Check compliance:
- All endpoint paths match
- Request/response models match schemas
- Status codes match specification
- Authentication header handling
