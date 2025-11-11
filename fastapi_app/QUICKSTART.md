# FastAPI Skeleton Quick Reference

## 🚀 Quick Start

```bash
cd fastapi_app
./dev_run.sh
```

Then visit: http://localhost:8000/docs

## 📁 Project Structure

```
fastapi_app/
├── main.py                # Entry point, app initialization
├── models.py              # Pydantic schemas (all request/response models)
├── database.py            # SQLite setup, init_db(), reset_db()
├── api/                   # Route handlers
│   ├── health.py         # ✅ WORKING: /health, /health/components
│   ├── artifacts.py      # ⏳ STUBS: All artifact endpoints
│   ├── authentication.py # ⏳ STUB: /authenticate (returns 501)
│   └── tracks.py         # ✅ WORKING: /tracks
├── requirements.txt       # Python dependencies
├── dev_run.sh            # Development runner script
├── test_skeleton.py      # Test script to verify endpoints
└── README.md             # Full documentation
```

## 🎯 Current Status

### ✅ Working Endpoints

| Method | Path | Status | Notes |
|--------|------|--------|-------|
| GET | `/` | ✅ Working | Root info |
| GET | `/health` | ✅ Working | Liveness probe |
| GET | `/health/components` | ✅ Working | Component health (stub) |
| GET | `/tracks` | ✅ Working | Returns ["Access control track"] |
| DELETE | `/reset` | ✅ Working | Resets database |

### ⏳ Stub Endpoints (Return 501)

All artifact endpoints are stubbed and return HTTP 501:
- POST `/artifact/{type}` - Create artifact
- GET `/artifacts/{type}/{id}` - Get artifact
- PUT `/artifacts/{type}/{id}` - Update artifact
- DELETE `/artifacts/{type}/{id}` - Delete artifact
- POST `/artifacts` - List/search artifacts
- GET `/artifact/model/{id}/rate` - Rate model
- GET `/artifact/{type}/{id}/cost` - Get cost
- GET `/artifact/model/{id}/lineage` - Get lineage
- POST `/artifact/model/{id}/license-check` - Check license
- POST `/artifact/byRegEx` - Search by regex
- GET `/artifact/byName/{name}` - Get by name
- PUT `/authenticate` - Authenticate user

## 🗄️ Database Schema

SQLite database at `./data/registry.db`:

**Tables:**
- `artifacts` - Artifact metadata (id, name, version, type, url, s3_prefix, etc.)
- `ratings` - Model ratings (all metrics from Phase 1 + Phase 2)
- `users` - User accounts (username, password_hash, is_admin)
- `auth_tokens` - Active authentication tokens
- `audit_log` - Activity audit trail (CREATE, UPDATE, DOWNLOAD, etc.)
- `lineage` - Model lineage relationships

**Default User:**
- Username: `ece30861defaultadminuser`
- Password: `correcthorsebatterystaple123(!__+@**(A;DROP TABLE packages`
- Is Admin: `true`

## 🧪 Testing

```bash
# Start server in one terminal
cd fastapi_app
./dev_run.sh

# In another terminal, run tests
cd fastapi_app
python test_skeleton.py
```

Or use httpx/curl:

```bash
# Health check
curl http://localhost:8000/health

# Get tracks
curl http://localhost:8000/tracks

# Reset database
curl -X DELETE http://localhost:8000/reset \
  -H "X-Authorization: bearer test"
```

## 📝 Next Implementation Steps

### Phase 1: Core Artifact Operations

1. **Create services/** directory:
   ```bash
   mkdir -p services
   ```

2. **Implement `services/rating_service.py`**:
   - Import from `../src/core.py` and `../src/metric_eval.py`
   - Function: `async def rate_artifact(url: str, artifact_type: str) -> ModelRating`
   - Handle Phase 1 metrics + Phase 2 metrics (Reproducibility, Reviewedness, TreeScore)

3. **Implement `services/download_service.py`**:
   - Import from `../src/api/gh_client.py` and `../src/api/hf_client.py`
   - Function: `async def download_artifact(url: str) -> str` (returns local path)

4. **Implement `services/s3_service.py`**:
   - Use boto3 to upload/download from S3
   - Function: `async def upload_to_s3(local_path: str, s3_key: str)`
   - Function: `async def create_zip(s3_prefix: str) -> str` (returns ZIP S3 key)

5. **Wire up `api/artifacts.py`**:
   - `create_artifact`: Rate → Upload to S3 → Save to DB → Return 201 or 424
   - `get_artifact`: Query DB → Return metadata
   - `list_artifacts`: Parse queries → Query DB with pagination

### Phase 2: Advanced Features

6. **Implement lineage parsing**:
   - Download config.json from S3
   - Parse parent models/datasets
   - Store in lineage table

7. **Implement license checking**:
   - Get model license from HuggingFace
   - Get GitHub license from GitHub API
   - Use ModelGo logic for compatibility

8. **Implement TreeScore**:
   - Query lineage table for parents
   - Average their net scores

### Phase 3: Security Track

9. **Implement authentication**:
   - JWT token generation with `python-jose`
   - Password hashing with `passlib`
   - Token validation middleware
   - Update all endpoints to check X-Authorization

10. **Implement audit logging**:
    - Log all CREATE, UPDATE, DOWNLOAD, RATE, DELETE actions
    - Store in audit_log table

## 🔧 Environment Setup

Copy `.env.example` to `.env`:

```bash
cp .env.example .env
```

Edit `.env` with your AWS credentials:

```env
DB_DIR=./data
AWS_BUCKET=ece461-p2-registry
AWS_REGION=us-east-1
LOG_LEVEL=INFO
```

## 🌐 API Documentation

Once running, visit:
- **Swagger UI**: http://localhost:8000/docs
- **ReDoc**: http://localhost:8000/redoc
- **OpenAPI JSON**: http://localhost:8000/openapi.json

## 🐛 Debugging

View logs:
```bash
# Server logs are printed to stdout
# Or check systemd logs on EC2:
sudo journalctl -u fastapi -f
```

Inspect database:
```bash
sqlite3 data/registry.db
.tables
.schema artifacts
SELECT * FROM artifacts;
```

## 📦 Reusing Existing Code

The FastAPI app can import from your existing `src/` directory:

```python
# Add parent directory to path
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

# Now you can import
from src.core import rate_url
from src.api.gh_client import GitHubClient
from src.api.hf_client import HuggingFaceClient
```

## 🚢 Deployment to EC2

See `README.md` for full deployment instructions.

Quick version:
1. SSH to EC2
2. Clone repo
3. Run `./dev_run.sh` (or set up systemd service)
4. Configure security group to allow port 8000

## ✅ Checklist

- [x] FastAPI skeleton created
- [x] All endpoints defined (stubs)
- [x] Database schema created
- [x] Pydantic models match OpenAPI spec
- [x] Health endpoints working
- [x] Reset endpoint working
- [x] Tracks endpoint working
- [ ] Rating service implemented
- [ ] S3 upload/download implemented
- [ ] Artifact CRUD operations implemented
- [ ] Authentication implemented
- [ ] React frontend integrated
- [ ] Tests added
- [ ] Deployed to EC2
