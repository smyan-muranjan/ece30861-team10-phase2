"""
PLACEHOLDER FLASK APP !

This Flask application is ONLY for local development and testing.
Everything here uses in-memory storage - NO DATABASE, NO S3, NO LAMBDA (yet)
Sorry this is just a placeholder </3

=====================================
IMPORTANT: AWS MIGRATION REQUIREMENTS
=====================================

This entire file will be REPLACED when deploying to AWS:

1. REPLACE WITH LAMBDA FUNCTIONS:
   Each route (@app.route) should become a separate Lambda function:
   - /api/health         → HealthLambda function
   - /api/upload         → UploadLambda function  
   - /api/packages       → ListPackagesLambda function
   - /api/ingest         → IngestLambda function
   - /api/search         → SearchLambda function
   - /api/reset          → ResetLambda function

2. REPLACE WITH DATABASE:
   - PLACEHOLDER_MODELS list → Use DynamoDB table
   - Change all data operations to use boto3 DynamoDB client
   - Add pagination using DynamoDB pagination tokens

3. REPLACE WITH S3:
   - File uploads → Store in S3 bucket
   - Generate pre-signed URLs for downloads
   - Use S3 event triggers for processing

4. REPLACE WITH API GATEWAY:
   - Flask routes → API Gateway REST API
   - Add proper request/response transformations
   - Configure CORS headers
   - Add authentication via Cognito

5. ADD CLOUDWATCH LOGGING:
   - Replace print statements with CloudWatch logging
   - Add structured logging for debugging
   - Set up log retention policies

EXAMPLE Lambda Function Structure:
-----------------------------------
def lambda_handler(event, context):
    # Extract data from API Gateway event
    body = json.loads(event.get('body', '{}'))
    
    # Connect to DynamoDB (not in-memory list!)
    dynamodb = boto3.resource('dynamodb')
    table = dynamodb.Table('models')
    
    # Perform operation
    response = table.scan()  # or put, get, query, etc.
    
    # Return API Gateway response
    return {
        'statusCode': 200,
        'body': json.dumps(response),
        'headers': {'Content-Type': 'application/json'}
    }
"""
from datetime import datetime
from flask import Flask, jsonify, render_template, request

# init flask app
# Point Flask to the root directory for templates and static files
import os
from pathlib import Path

# Get the project root directory (parent of src)
PROJECT_ROOT = Path(__file__).parent.parent

app = Flask(__name__, 
    template_folder=str(PROJECT_ROOT / 'templates'),
    static_folder=str(PROJECT_ROOT / 'static')
)

# placeholder data
PLACEHOLDER_MODELS = [
    {
        "id": "model-001",
        "name": "bert-base-uncased",
        "net_score": 0.85,
        "license": "Apache-2.0",
        "size_bytes": 440451642,
        "upload_date": "2025-10-01",
        "ramp_up_time": 0.9,
        "bus_factor": 0.8,
        "performance_claims": 0.7,
        "code_quality": 0.85
    },
    {
        "id": "model-002", 
        "name": "gpt2-small",
        "net_score": 0.75,
        "license": "MIT",
        "size_bytes": 548476904,
        "upload_date": "2025-10-05",
        "ramp_up_time": 0.8,
        "bus_factor": 0.7,
        "performance_claims": 0.6,
        "code_quality": 0.75
    },
    {
        "id": "model-003",
        "name": "distilbert-base-uncased",
        "net_score": 0.88,
        "license": "Apache-2.0",
        "size_bytes": 268249654,
        "upload_date": "2025-10-10",
        "ramp_up_time": 0.9,
        "bus_factor": 0.9,
        "performance_claims": 0.8,
        "code_quality": 0.9
    }
]

# placeholder metrics
def get_health_metrics():
    """Generate placeholder health metrics."""
    return {
        "requests_per_sec": 45.2,
        "error_rate": 0.02,
        "avg_latency_ms": 123.5,
        "median_latency_ms": 98.2,
        "p99_latency_ms": 456.8,
        "active_downloads": 3,
        "storage_usage_gb": 1250.5,
        "timestamp": datetime.now().isoformat()
    }


@app.route('/')
def index():
    """Main dashboard page."""
    return render_template('index.html')


@app.route('/api/health', methods=['GET'])
def api_health():
    """Health metrics endpoint."""
    return jsonify(get_health_metrics())


@app.route('/api/upload', methods=['POST'])
def api_upload():
    """Placeholder upload endpoint."""
    if 'model' not in request.files:
        return jsonify({"error": "No file provided"}), 400
    
    file = request.files['model']
    # In production, this would upload to S3
    # For now, just return success
    
    new_model = {
        "id": f"model-{len(PLACEHOLDER_MODELS) + 1:03d}",
        "name": file.filename.replace('.zip', ''),
        "net_score": 0.75,
        "license": "Apache-2.0",
        "size_bytes": 0,  # Would calculate from file
        "upload_date": datetime.now().strftime("%Y-%m-%d"),
        "ramp_up_time": 0.8,
        "bus_factor": 0.7,
        "performance_claims": 0.7,
        "code_quality": 0.75
    }
    
    PLACEHOLDER_MODELS.append(new_model)
    
    return jsonify({
        "status": "success",
        "model_id": new_model["id"],
        "message": "Model uploaded successfully (placeholder)"
    }), 201


@app.route('/api/packages', methods=['GET'])
def api_packages():
    """List all packages with pagination."""
    limit = request.args.get('limit', 25, type=int)
    offset = request.args.get('offset', 0, type=int)
    
    paginated = PLACEHOLDER_MODELS[offset:offset + limit]
    
    return jsonify({
        "packages": paginated,
        "total": len(PLACEHOLDER_MODELS),
        "limit": limit,
        "offset": offset
    })


@app.route('/api/packages/<model_id>', methods=['GET'])
def api_package_detail(model_id):
    """Get details for a specific package."""
    model = next((m for m in PLACEHOLDER_MODELS if m["id"] == model_id), None)
    
    if not model:
        return jsonify({"error": "Model not found"}), 404
    
    return jsonify(model)


@app.route('/api/packages/<model_id>/download', methods=['GET'])
def api_download(model_id):
    """
    PLACEHOLDER DOWNLOAD ENDPOINT!!
    
    TODO: Replace with S3 pre-signed URL generation in Lambda function.

    """
    model = next((m for m in PLACEHOLDER_MODELS if m["id"] == model_id), None)
    
    if not model:
        return jsonify({"error": "Model not found"}), 404
    
    part = request.args.get('part', 'full')
    
    return jsonify({
        "model_id": model_id,
        "download_url": f"http://example.com/download/{model_id}?part={part}",
        "expires_in": 3600,
        "message": "PLACEHOLDER: Replace with S3 pre-signed URL in Lambda"
    })


@app.route('/api/packages/<model_id>/rate', methods=['POST'])
def api_rate(model_id):
    """Rate a model."""
    model = next((m for m in PLACEHOLDER_MODELS if m["id"] == model_id), None)
    
    if not model:
        return jsonify({"error": "Model not found"}), 404
    
    # In production, this would compute actual scores
    return jsonify({
        "model_id": model_id,
        "net_score": model["net_score"],
        "scores": {
            "license": 0.8,
            "ramp_up_time": model["ramp_up_time"],
            "bus_factor": model["bus_factor"],
            "performance_claims": model["performance_claims"],
            "code_quality": model["code_quality"],
            "dataset_availability": 0.7,
            "dataset_quality": 0.75
        },
        "timestamp": datetime.now().isoformat()
    })


@app.route('/api/ingest/<hf_model_id>', methods=['POST'])
def api_ingest(hf_model_id):
    """Ingest a model from Hugging Face."""
    # Placeholder - in production would fetch from HF and score
    # Only ingest if net_score >= 0.5
    
    mock_score = 0.6
    
    if mock_score < 0.5:
        return jsonify({
            "status": "rejected",
            "reason": "Net score below threshold (0.5)",
            "score": mock_score
        }), 200
    
    new_model = {
        "id": f"model-{len(PLACEHOLDER_MODELS) + 1:03d}",
        "name": hf_model_id,
        "net_score": mock_score,
        "license": "Apache-2.0",
        "size_bytes": 500000000,
        "upload_date": datetime.now().strftime("%Y-%m-%d"),
        "ramp_up_time": 0.7,
        "bus_factor": 0.8,
        "performance_claims": 0.6,
        "code_quality": 0.7
    }
    
    PLACEHOLDER_MODELS.append(new_model)
    
    return jsonify({
        "status": "ingested",
        "model_id": new_model["id"],
        "message": f"Successfully ingested {hf_model_id}"
    }), 200


@app.route('/api/search', methods=['GET'])
def api_search():
    """Search packages by regex on name/model card."""
    query = request.args.get('q', '')
    model = request.args.get('model', None)
    
    if not query and not model:
        return jsonify({"error": "Query or model parameter required"}), 400
    
    results = []
    for pkg in PLACEHOLDER_MODELS:
        if query and query.lower() in pkg["name"].lower():
            results.append(pkg)
        elif model and pkg["id"] == model:
            results.append(pkg)
    
    return jsonify({"results": results, "count": len(results)})


@app.route('/api/packages/<model_id>/lineage', methods=['GET'])
def api_lineage(model_id):
    """Get lineage graph for a model."""
    model = next((m for m in PLACEHOLDER_MODELS if m["id"] == model_id), None)
    
    if not model:
        return jsonify({"error": "Model not found"}), 404
    
    # Placeholder lineage data
    return jsonify({
        "model_id": model_id,
        "parents": [],
        "children": [],
        "treescore": None,
        "message": "No lineage data available (placeholder)"
    })


@app.route('/api/license/check', methods=['GET'])
def api_license_check():
    """Check license compatibility."""
    model_id = request.args.get('model', None)
    github_url = request.args.get('github_url', None)
    
    if not model_id:
        return jsonify({"error": "model parameter required"}), 400
    
    # Placeholder response
    return jsonify({
        "compatible": True,
        "model_license": "Apache-2.0",
        "github_license": "MIT",
        "reason": "Both licenses are compatible for commercial use",
        "spdx_id": "Apache-2.0"
    })


@app.route('/api/reset', methods=['POST'])
def api_reset():
    """Reset registry to default state."""
    global PLACEHOLDER_MODELS
    PLACEHOLDER_MODELS = []
    
    return jsonify({
        "status": "success",
        "message": "Registry reset successfully"
    })


if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)

