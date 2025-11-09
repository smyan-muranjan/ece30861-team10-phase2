"""
Lambda handler for retrieving artifact metadata and download URL.
Handles GET /artifacts/{artifact_type}/{id}
"""

import json
import logging
import os
import sys
from pathlib import Path
from typing import Any, Dict

# Add parent directory to path to import src modules
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
from src.db import get_resource_by_id

logger = logging.getLogger()
logger.setLevel(getattr(logging, os.environ.get("LOG_LEVEL", "INFO").upper(), logging.INFO))

# Environment variables
S3_BUCKET_NAME = os.environ.get("S3_BUCKET_NAME")
API_ENDPOINT = os.environ.get("API_ENDPOINT")


def lambda_handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """
    Handle GET /artifacts/{artifact_type}/{id} request.
    Returns artifact metadata and download URL.
    """
    request_id = context.aws_request_id if context else "local"
    logger.info("[%s] Starting artifact retrieve request", request_id)
    
    try:
        # Parse path parameters
        path_params = event.get('pathParameters') or {}
        artifact_type = (path_params.get('artifact_type', '') or '').lower()
        artifact_id_str = path_params.get('id', '')
        
        if not artifact_type or not artifact_id_str:
            return {
                'statusCode': 400,
                'body': json.dumps({
                    "error": "Missing artifact_type or id in path parameters"
                })
            }
        
        # Validate artifact type
        if artifact_type not in ['model', 'dataset', 'code']:
            return {
                'statusCode': 400,
                'body': json.dumps({
                    "error": f"Invalid artifact_type: {artifact_type}. Must be model, dataset, or code"
                })
            }
        
        # Parse artifact ID as integer
        try:
            artifact_id = int(artifact_id_str)
        except ValueError:
            return {
                'statusCode': 400,
                'body': json.dumps({
                    "error": "Invalid artifact ID format. Must be a number"
                })
            }
        
        logger.info("[%s] Retrieving artifact: type=%s, id=%s", request_id, artifact_type, artifact_id)
        
        # Check authentication (placeholder)
        headers = event.get('headers') or {}
        auth_token = headers.get('X-Authorization')
        if not auth_token:
            logger.warning("[%s] Missing X-Authorization header", request_id)
            # Uncomment to enforce authentication:
            # return {
            #     'statusCode': 403,
            #     'body': json.dumps({
            #         "error": "Authentication failed due to invalid or missing AuthenticationToken"
            #     })
            # }
        
        # Retrieve resource from DynamoDB
        resource = get_resource_by_id(artifact_id)
        
        if not resource:
            logger.warning("[%s] Artifact not found: id=%s", request_id, artifact_id)
            return {
                'statusCode': 404,
                'body': json.dumps({
                    "error": "Artifact does not exist"
                })
            }
        
        # Validate artifact type matches
        stored_category = resource.get('category', '').lower()
        if stored_category != artifact_type:
            logger.warning(
                "[%s] Artifact type mismatch: requested=%s, stored=%s", 
                request_id, artifact_type, stored_category
            )
            return {
                'statusCode': 404,
                'body': json.dumps({
                    "error": "Artifact does not exist"
                })
            }
        
        # Extract metadata from resource
        base = resource.get('base', {})
        name = base.get('name', 'unknown')
        url = base.get('url', '')
        s3_prefix = base.get('s3_prefix', '')
        s3_bucket = base.get('s3_bucket', S3_BUCKET_NAME)
        
        # Generate download URL
        # For now, construct a presigned S3 URL or API endpoint URL
        # The download_url should point to where the artifact can be downloaded
        if s3_prefix and s3_bucket:
            # Option 1: Use API Gateway endpoint for download
            download_url = f"{API_ENDPOINT}/download/{artifact_type}/{artifact_id}"
            # Option 2: Direct S3 URL (if bucket is public or using presigned URLs)
            # download_url = f"https://{s3_bucket}.s3.amazonaws.com/{s3_prefix}"
        else:
            download_url = None
        
        logger.info("[%s] Successfully retrieved artifact: name=%s, id=%s", request_id, name, artifact_id)
        
        # Build response according to Artifact schema
        response_body = {
            "metadata": {
                "name": name,
                "id": str(artifact_id),
                "type": artifact_type
            },
            "data": {
                "url": url
            }
        }
        
        # Add download_url if available
        if download_url:
            response_body["data"]["download_url"] = download_url
        
        return {
            'statusCode': 200,
            'body': json.dumps(response_body)
        }
        
    except Exception as e:
        logger.error("[%s] Unexpected error during retrieve: %s", request_id, e, exc_info=True)
        return {
            'statusCode': 500,
            'body': json.dumps({
                "error": f"Internal server error: {str(e)}"
            })
        }
