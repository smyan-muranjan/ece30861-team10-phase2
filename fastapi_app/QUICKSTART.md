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
curl -w "\n" http://localhost:8000/health

# Get tracks (planned tracks)
curl -w "\n" http://localhost:8000/tracks

# Upload artifact (GitHub code)
curl -w "\n" -X POST http://localhost:8000/artifact/code \
  -H "Content-Type: application/json" \
  -d '{"url": "https://github.com/octocat/Hello-World"}'

curl -w "\n" -X POST http://localhost:8000/artifact/code \
-H "Content-Type: application/json" \
-d '{"url": "https://github.com/microsoft/git"}'

# Upload artifacts (low ratings)
curl -w "\n" -X POST http://localhost:8000/artifact/model \
  -H "Content-Type: application/json" \
  -d '{"url": "https://huggingface.co/parvk11/audience_classifier_model"}'

curl -w "\n" -X POST http://localhost:8000/artifact/model \
  -H "Content-Type: application/json" \
  -d '{"url": "https://huggingface.co/onnx-community/trained-gender-ONNX"}'

curl -w "\n" -X POST http://localhost:8000/artifact/model \
  -H "Content-Type: application/json" \
  -d '{"url": "https://huggingface.co/parvk11/audience_classifier_model"}'

# Upload artifact (HuggingFace model)
curl -w "\n" -X POST http://localhost:8000/artifact/model \
  -H "Content-Type: application/json" \
  -d '{"url": "https://huggingface.co/google-bert/bert-base-uncased"}'

# Upload another model artifact
curl -w "\n" -X POST http://localhost:8000/artifact/model \
  -H "Content-Type: application/json" \
  -d '{"url": "https://huggingface.co/openai/whisper-tiny"}'

curl -w "\n" -X POST http://localhost:8000/artifact/model \
  -H "Content-Type: application/json" \
  -d '{"url": "https://huggingface.co/parthvpatil18/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaab"}'

# Upload Test Case 5
curl -w "\n" -X POST http://localhost:8000/artifact/model \
  -H "Content-Type: application/json" \
  -d '{"url": "https://huggingface.co/vikhyatk/moondream2"}'

# Upload Test Case Dataset 4
curl -w "\n" -X POST http://localhost:8000/artifact/dataset \
  -H "Content-Type: application/json" \
  -d '{"url": "https://github.com/zalandoresearch/fashion-mnist"}'

# Upload Test Case Dataset 3
curl -w "\n" -X POST http://localhost:8000/artifact/dataset \
  -H "Content-Type: application/json" \
  -d '{"url": "https://www.kaggle.com/datasets/hliang001/flickr2k"}'

# Upload dataset
curl -w "\n" -X POST http://localhost:8000/artifact/dataset \
  -H "Content-Type: application/json" \
  -d '{"url": "https://huggingface.co/datasets/fka/awesome-chatgpt-prompts"}'

# Get artifact by name
curl -w "\n" http://localhost:8000/artifact/byName/whisper-tiny

# Get artifact by ID (returns metadata with download_url)
curl -w "\n" http://localhost:8000/artifacts/model/1

# Get artifact by ID: invalid ID (returns metadata with download_url)
curl -w "\n" http://localhost:8000/artifacts/model/invalidId99999

# Update artifact (replaces content with new URL)
curl -w "\n" -X PUT http://localhost:8000/artifacts/model/1 \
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
curl -w "\n" http://localhost:8000/artifact/model/1/rate

# Get model rating by invalid ID (returns computed metrics)
curl -w "\n" http://localhost:8000/artifact/model/invalidId/rate


# Check license compatibility (model + GitHub project)
curl -w "\n" -X POST http://localhost:8000/artifact/model/1/license-check \
  -H "Content-Type: application/json" \
  -d '{"github_url": "https://github.com/openai/whisper"}'

# List all artifacts (using wildcard)
curl -w "\n" -X POST http://localhost:8000/artifacts \
  -H "Content-Type: application/json" \
  -d '[{"name": "*"}]'

# Search artifacts by name and filter by type
curl -w "\n" -X POST http://localhost:8000/artifacts \
  -H "Content-Type: application/json" \
  -d '[{"name": "bert-base-uncased", "types": ["model"]}]'

# Reset database (clears all artifacts)
curl -w "\n" -X DELETE http://localhost:8000/reset

# Lineage test
# Add base model
curl -w "\n" -X POST http://localhost:8000/artifact/model \
  -H "Content-Type: application/json" \
  -d '{"url": "https://huggingface.co/microsoft/resnet-50"}'
# Check lineage
curl -w "\n" http://localhost:8000/artifact/model/1/lineage

# Add fine-tuned model
curl -w "\n" -X POST http://localhost:8000/artifact/model \
  -H "Content-Type: application/json" \
  -d '{"url": "https://huggingface.co/crangana/trained-gender"}'
# Check lineage (should be the same for both)
curl -w "\n" http://localhost:8000/artifact/model/2/lineage
curl -w "\n" http://localhost:8000/artifact/model/1/lineage

# Add third model
curl -w "\n" -X POST http://localhost:8000/artifact/model \
  -H "Content-Type: application/json" \
  -d '{"url": "https://huggingface.co/onnx-community/trained-gender-ONNX"}'
# Check lineage (should be the same for both)
curl -w "\n" http://localhost:8000/artifact/model/2/lineage
curl -w "\n" http://localhost:8000/artifact/model/1/lineage
curl -w "\n" http://localhost:8000/artifact/model/3/lineage

# Get cost of artifact
curl -w "\n" -X POST http://localhost:8000/artifact/model \
  -H "Content-Type: application/json" \
  -d '{"url": "https://huggingface.co/microsoft/resnet-50"}'
curl -w "\n" -X POST http://localhost:8000/artifact/dataset \
  -H "Content-Type: application/json" \
  -d '{"url": "https://huggingface.co/datasets/ILSVRC/imagenet-1k"}'
curl -w "\n" "http://localhost:8000/artifact/model/1/cost?dependency=false"
# Get cost of artifact with dependencies
curl -w "\n" "http://localhost:8000/artifact/model/1/cost?dependency=true"

# Regex
curl -w "\n" "http://localhost:8000/artifact/byRegEx" \
  -H "Content-Type: application/json" \
  -d '{
    "regex": "(a|aa)*$"
  }'

curl -w "%{http_code}\n" "http://localhost:8000/artifact/byRegEx" \
  -H "Content-Type: application/json" \
  -d '{
    "regex": ".*bookcorpus.*"
  }'

curl -w "%{http_code}\n" "http://localhost:8000/artifact/byRegEx" \
  -H "Content-Type: application/json" \
  -d '{
    "regex": "(a{1,99999}){1,99999}$"
  }'

curl -w "%{http_code}\n" "http://localhost:8000/artifact/byRegEx" \
  -H "Content-Type: application/json" \
  -d '{
    "regex": "(a+)+$"
  }'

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
