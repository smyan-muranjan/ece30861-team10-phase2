# Quick Start - Running Backend Locally

## Setup & Start

```bash
# First time only: Install dependencies
cd fastapi_app
python3 -m venv venv
./venv/bin/pip install -r requirements.txt

# Start server
./dev_run.sh
```

Server runs at: **http://localhost:8000**  
API Docs: **http://localhost:8000/docs**

**Note:** No AWS required - uses local storage by default (`./local_storage/`)

## Test Endpoints

```bash
# Health check
curl http://localhost:8000/health

# Get tracks (planned tracks)
curl http://localhost:8000/tracks

# Upload artifact (GitHub code)
curl -X POST http://localhost:8000/artifact/code \
  -H "Content-Type: application/json" \
  -H "X-Authorization: bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9" \
  -d '{"url": "https://github.com/octocat/Hello-World"}'

# Upload artifact (HuggingFace model)
curl -X POST http://localhost:8000/artifact/model \
  -H "Content-Type: application/json" \
  -H "X-Authorization: bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9" \
  -d '{"url": "https://huggingface.co/google-bert/bert-base-uncased"}'

# Upload dataset
curl -X POST http://localhost:8000/artifact/dataset \
  -H "Content-Type: application/json" \
  -H "X-Authorization: bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9" \
  -d '{"url": "https://huggingface.co/datasets/squad"}'

# Get artifact by ID (returns metadata with download_url)
curl http://localhost:8000/artifacts/model/1 \
  -H "X-Authorization: bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9"

# Reset database (clears all artifacts)
curl -X DELETE http://localhost:8000/reset \
  -H "X-Authorization: bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9"
```

## Stop Server

```bash
# In terminal: Ctrl+C
# Or: pkill -f "uvicorn main:app"
```

## Implemented Endpoints

| Method | Path | Status |
|--------|------|--------|
| GET | `/health` | ✅ Working |
| GET | `/tracks` | ✅ Working |
| POST | `/artifact/{type}` | ✅ Working |
| GET | `/artifacts/{type}/{id}` | ✅ Working |
| DELETE | `/reset` | ✅ Working |

## File Structure

```
fastapi_app/
├── main.py           # FastAPI app
├── models.py         # Pydantic schemas
├── database.py       # SQLite setup
├── .env              # Config (USE_LOCAL_STORAGE=true)
├── api/              # Endpoints
├── services/         # Business logic
├── data/             # SQLite database
└── local_storage/    # Downloaded artifacts
```
