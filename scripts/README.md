# Frontend Integration Scripts

This directory contains scripts for testing and integrating the frontend with the backend API.

## Prerequisites

### For API Audit Script
```bash
pip install requests
```

### For Selenium Test
```bash
pip install selenium webdriver-manager
```

## Step 1: API Audit Script

The API audit script tests the "Golden Path" workflow on the live API to verify the contract.

### Usage

```bash
# Test against local API
python scripts/api_audit.py

# Test against deployed API
python scripts/api_audit.py --api-url https://xxx.execute-api.us-east-1.amazonaws.com/Prod

# With authentication token
python scripts/api_audit.py --api-url <API_URL> --auth-token <TOKEN>

# Using environment variables
export API_URL=https://xxx.execute-api.us-east-1.amazonaws.com/Prod
export AUTH_TOKEN=your_token_here
python scripts/api_audit.py
```

### What It Tests

1. **HEALTH**: `/health` endpoint
2. **RESET**: `DELETE /reset` to clear registry
3. **UPLOAD**: `POST /artifact/model` with a sample HuggingFace URL
4. **LIST**: `POST /artifacts` to enumerate uploaded artifacts
5. **DOWNLOAD**: `GET /artifacts/{type}/{id}` to retrieve artifact metadata

### Output

- Console output with step-by-step results
- `api_audit_results.json` file with detailed JSON responses
- Bug report template if upload fails

### Example Output

```
✅ [HEALTH] Status: 200
✅ [RESET] Registry reset successfully
✅ [UPLOAD] Success! Artifact ID: 12345, Name: bert-base-uncased
   📦 Full Response JSON:
   {
     "metadata": {
       "name": "bert-base-uncased",
       "id": 12345,
       "type": "model"
     },
     "data": {
       "url": "https://huggingface.co/google-bert/bert-base-uncased"
     }
   }
✅ [LIST] Found 1 artifact(s)
✅ [DOWNLOAD] Success! Retrieved artifact metadata
```

## Step 2: Service Layer

The TypeScript service layer (`frontend/src/api/artifacts.ts` and `frontend/src/api/health.ts`) has been updated with:

- **Error Handling**: Custom error types (`APIError`, `TimeoutError`, `NetworkError`)
- **Timeout Support**: Configurable timeouts for long-running operations (upload, rating, download)
- **CloudWatch Metrics**: Support for `/health/components` endpoint with proper TypeScript interfaces

### Key Features

- Automatic timeout detection for Lambda functions
- Network error handling
- Proper error messages for API failures
- Type-safe interfaces matching OpenAPI spec

## Step 3: Selenium E2E Test

The Selenium test simulates a real user flow to verify behavioral correctness.

### Usage

```bash
# Test against local frontend
python tests/test_frontend_selenium.py

# Test against deployed frontend
python tests/test_frontend_selenium.py --base-url http://your-frontend-url.com

# Run in headless mode
python tests/test_frontend_selenium.py --headless

# Using environment variable
export FRONTEND_URL=http://your-frontend-url.com
python tests/test_frontend_selenium.py
```

### What It Tests

1. **Open UI**: Navigate to the frontend
2. **Upload Artifact**: Fill form and submit artifact upload
3. **Wait for NetScore**: Verify rating/score appears
4. **Search Package**: Search for uploaded artifact by name
5. **Download**: Click download button

### Requirements

- Chrome browser installed
- ChromeDriver (automatically managed by webdriver-manager)
- Frontend must be running and accessible

### Troubleshooting

If ChromeDriver fails:
```bash
# Install webdriver-manager
pip install webdriver-manager

# Or manually install ChromeDriver
# Download from: https://chromedriver.chromium.org/
```

## Integration Workflow

1. **Run API Audit First**
   ```bash
   python scripts/api_audit.py --api-url <YOUR_API_URL>
   ```
   
   If this fails, stop and report bugs to backend team using the generated bug report.

2. **Verify Service Layer**
   - Check that TypeScript interfaces match the JSON structure from API audit
   - Update interfaces if needed based on actual API responses

3. **Run Selenium Test**
   ```bash
   python tests/test_frontend_selenium.py --base-url <YOUR_FRONTEND_URL>
   ```

## Bug Reporting

If the API audit fails at the UPLOAD step, the script will generate a bug report template. Send this to your backend teammates (Carl and Smyan) with:

- The exact error message
- The API endpoint tested
- The request payload
- Expected vs actual behavior
- CloudWatch log references (if available)



