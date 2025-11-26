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
  -d '{"url": "https://github.com/octocat/Hello-World"}'

# Upload artifact (HuggingFace model)
curl -X POST http://localhost:8000/artifact/model \
  -H "Content-Type: application/json" \
  -d '{"url": "https://huggingface.co/google-bert/bert-base-uncased"}'

# Upload dataset
curl -X POST http://localhost:8000/artifact/dataset \
  -H "Content-Type: application/json" \
  -d '{"url": "https://huggingface.co/datasets/fka/awesome-chatgpt-prompts"}'

curl -X POST http://localhost:8000/artifact/model \
  -H "Content-Type: application/json" \
  -d '{"url": "https://huggingface.co/openai/whisper-tiny"}'

# Upload dataset
curl -X POST http://localhost:8000/artifact/dataset \
  -H "Content-Type: application/json" \
  -d '{"url": "https://huggingface.co/datasets/squad"}'

# Get artifact by ID (returns metadata with download_url)
curl http://localhost:8000/artifacts/model/1

# Update artifact (replaces content with new URL)
curl -X PUT http://localhost:8000/artifacts/model/1 \
  -H "Content-Type: application/json" \
  -d '{
    "metadata": {
      "name": "whisper-tiny",
      "id": 1,
      "type": "model"
    },
    "data": {
      "url": "https://huggingface.co/openai/whisper-base"
    }
  }'

# Get model rating by ID (returns computed metrics)
curl http://localhost:8000/artifact/model/1/rate

# Check license compatibility (model + GitHub project)
curl -X POST http://localhost:8000/artifact/model/1/license-check \
  -H "Content-Type: application/json" \
  -d '{"github_url": "https://github.com/openai/whisper"}'

# List all artifacts (using wildcard)
curl -X POST http://localhost:8000/artifacts \
  -H "Content-Type: application/json" \
  -d '[{"name": "*"}]'

# Search artifacts by name and filter by type
curl -X POST http://localhost:8000/artifacts \
  -H "Content-Type: application/json" \
  -d '[{"name": "bert-base-uncased", "types": ["model"]}]'

# Reset database (clears all artifacts)
curl -X DELETE http://localhost:8000/reset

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
| PUT | `/artifacts/{type}/{id}` | ✅ Working |
| POST | `/artifacts` | ✅ Working |
| GET | `/artifact/model/{id}/rate` | ✅ Working |
| POST | `/artifact/model/{id}/license-check` | ✅ Working |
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
