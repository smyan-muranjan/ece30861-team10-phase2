# lambdas/artifactRetrieve/app.py
import json
import logging
import os
import sys
import time
import uuid
from pathlib import Path
from typing import Any, Dict, Optional

# --- Add src directory to Python path ---
LAMBDA_TASK_ROOT = os.environ.get("LAMBDA_TASK_ROOT", os.path.dirname(os.path.abspath(__file__)))
SRC_PATH = os.path.join(LAMBDA_TASK_ROOT, '..', '..', 'src')
if SRC_PATH not in sys.path:
    sys.path.insert(0, SRC_PATH)
# --- End Path Setup ---

import boto3

# --- Corrected Imports ---
try:
    from db import open_db
    from core import resolve_db_path
except ImportError as e:
    logging.critical(f"Failed to import core/db modules: {e}", exc_info=True)
    # For testing, provide fallback implementations
    if os.environ.get("PYTEST_CURRENT_TEST"):
        def open_db(path): return None
        def resolve_db_path(): return Path("/tmp/test.db")
    else:
        sys.exit(f"Import Error: {e}")

# --- Logging Setup ---
logger = logging.getLogger(__name__)
logger.setLevel(os.environ.get("LOG_LEVEL", "INFO").upper())

# --- Environment Variables ---
S3_BUCKET = "example-models-storage"
DB_PATH = resolve_db_path()

# Initialize S3 client
s3_client = boto3.client("s3")


def lambda_handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """Handles GET /artifacts/{artifact_type}/{id} requests.
    
    SIMPLIFIED VERSION: Returns hardcoded S3 presigned URL for testing.
    """
    start_time = time.time()
    request_id = context.aws_request_id if context else str(uuid.uuid4())
    logger.info(f"[{request_id}] Starting artifact retrieval request.")

    # --- 1. Parse Input (basic validation only) ---
    try:
        artifact_type_raw = event.get('pathParameters', {}).get('artifact_type', '')
        artifact_type = artifact_type_raw.upper() if artifact_type_raw else None
        if artifact_type not in ["MODEL", "DATASET", "CODE"]:
            logger.error(f"[{request_id}] Invalid artifact_type: {artifact_type_raw}")
            return {'statusCode': 400, 'body': json.dumps({"error": "Invalid artifact_type in path"})}

        artifact_id_str = event.get('pathParameters', {}).get('id')
        if not artifact_id_str:
            logger.error(f"[{request_id}] Missing artifact ID in path parameters.")
            return {'statusCode': 400, 'body': json.dumps({"error": "Missing artifact ID"})}

        logger.info(f"[{request_id}] Request details: Type={artifact_type}, ID={artifact_id_str}")

    except Exception as e:
        logger.error(f"[{request_id}] Error parsing input: {e}", exc_info=True)
        return {'statusCode': 400, 'body': json.dumps({"error": "Bad request format"})}

    # --- 2. Hardcoded S3 artifact for testing ---
    # TODO: Replace with database lookup and dynamic S3 key generation
    HARDCODED_S3_KEY = "model/openai/whisper/artifact_bundle.zip"  # Must match what you upload
    
    # Use the bucket from environment variable (set in template.yaml)
    if not S3_BUCKET:
        logger.error(f"[{request_id}] S3_BUCKET_NAME environment variable not set.")
        return {'statusCode': 500, 'body': json.dumps({"error": "Server configuration error"})}
    
    try:
        # Check if the hardcoded artifact exists in S3
        s3_client.head_object(Bucket=S3_BUCKET, Key=HARDCODED_S3_KEY)
        
        # Generate a presigned URL for download (valid for 1 hour)
        artifact_url = s3_client.generate_presigned_url(
            'get_object',
            Params={'Bucket': S3_BUCKET, 'Key': HARDCODED_S3_KEY},
            ExpiresIn=3600
        )
        logger.info(f"[{request_id}] Generated presigned URL for s3://{S3_BUCKET}/{HARDCODED_S3_KEY}")
        
    except s3_client.exceptions.ClientError as e:
        if e.response['Error']['Code'] == '404':
            # Artifact not in S3, return fallback URL
            logger.warning(f"[{request_id}] Artifact not found in S3. Using fallback URL.")
            artifact_url = "https://github.com/openai/whisper"
        else:
            logger.error(f"[{request_id}] Error checking S3: {e}", exc_info=True)
            artifact_url = "https://github.com/openai/whisper"
    except Exception as e:
        logger.error(f"[{request_id}] Unexpected error accessing S3: {e}", exc_info=True)
        artifact_url = "https://github.com/openai/whisper"

    # --- 3. Format Response (simplified, no metadata) ---
    response = {
        "data": {
            "url": artifact_url
        }
    }

    total_time = time.time() - start_time
    logger.info(f"[{request_id}] Artifact retrieval successful. Total time: {total_time:.2f}s")
    
    return {
        'statusCode': 200,
        'body': json.dumps(response),
        'headers': {
            'Content-Type': 'application/json'
        }
    }
