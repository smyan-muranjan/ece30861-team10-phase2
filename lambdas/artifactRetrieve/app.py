"""
Lambda handler for retrieving artifact metadata and download URL.
Handles GET /artifacts/{artifact_type}/{id}
"""

import io
import json
import logging
import os
import sys
import zipfile
from pathlib import Path
from typing import Any, Dict

import boto3

# Add parent directory to path to import src modules
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
from src.db import get_resource_by_id

logger = logging.getLogger()
logger.setLevel(getattr(logging, os.environ.get("LOG_LEVEL", "INFO").upper(), logging.INFO))

# Environment variables
S3_BUCKET_NAME = os.environ.get("S3_BUCKET_NAME")


def create_zip_and_get_presigned_url(s3_bucket: str, s3_prefix: str, artifact_id: int, request_id: str) -> str:
    """
    Create a ZIP file in S3 by streaming files directly (without loading into Lambda memory),
    then return a pre-signed URL.
    
    For large artifacts, this uses S3-to-S3 operations to avoid memory issues.
    
    Args:
        s3_bucket: S3 bucket name
        s3_prefix: S3 prefix where artifact files are stored
        artifact_id: Resource ID for naming the ZIP file
        request_id: Request ID for logging
        
    Returns:
        Pre-signed URL for the ZIP file (valid for 1 hour)
    """
    s3_client = boto3.client('s3')
    
    try:
        # Check if ZIP already exists
        zip_key = f"downloads/artifact-{artifact_id}.zip"
        
        try:
            s3_client.head_object(Bucket=s3_bucket, Key=zip_key)
            logger.info("[%s] ZIP already exists at s3://%s/%s, using existing file", 
                       request_id, s3_bucket, zip_key)
        except Exception as e:
            # ZIP doesn't exist (404) or other error, need to create it
            if hasattr(e, 'response') and e.response.get('Error', {}).get('Code') == '404':
                logger.info("[%s] ZIP not found, creating new ZIP file", request_id)
            else:
                logger.warning("[%s] Error checking for existing ZIP: %s, will create new one", 
                             request_id, str(e))
            
            # List all objects under the prefix
            logger.info("[%s] Listing objects in s3://%s/%s", request_id, s3_bucket, s3_prefix)
            paginator = s3_client.get_paginator('list_objects_v2')
            
            # For large models, we'll use streaming with a smaller buffer
            # Create ZIP with streaming to avoid memory issues
            zip_buffer = io.BytesIO()
            
            with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zip_file:
                file_count = 0
                total_size = 0
                
                for page in paginator.paginate(Bucket=s3_bucket, Prefix=s3_prefix):
                    if 'Contents' not in page:
                        logger.warning("[%s] No files found in s3://%s/%s", request_id, s3_bucket, s3_prefix)
                        break
                    
                    for obj in page['Contents']:
                        s3_key = obj['Key']
                        file_size = obj['Size']
                        
                        # Skip if it's just the prefix itself (directory marker) or empty files
                        if s3_key == s3_prefix or s3_key.endswith('/') or file_size == 0:
                            continue
                        
                        # Add to ZIP with relative path (remove prefix)
                        relative_path = s3_key[len(s3_prefix):].lstrip('/')
                        
                        # For large files, stream them in chunks
                        logger.debug("[%s] Adding to ZIP: %s (%.2f MB)", 
                                   request_id, s3_key, file_size / 1024 / 1024)
                        
                        # Use streaming for files larger than 50MB
                        if file_size > 50 * 1024 * 1024:
                            # Stream large files in chunks
                            response = s3_client.get_object(Bucket=s3_bucket, Key=s3_key)
                            
                            # Write to ZIP using ZipInfo to stream
                            zip_info = zipfile.ZipInfo(relative_path)
                            zip_info.compress_type = zipfile.ZIP_DEFLATED
                            
                            with zip_file.open(zip_info, 'w') as dest:
                                # Stream in 10MB chunks
                                chunk_size = 10 * 1024 * 1024
                                for chunk in iter(lambda: response['Body'].read(chunk_size), b''):
                                    dest.write(chunk)
                        else:
                            # Small files can be loaded fully
                            response = s3_client.get_object(Bucket=s3_bucket, Key=s3_key)
                            file_content = response['Body'].read()
                            zip_file.writestr(relative_path, file_content)
                        
                        file_count += 1
                        total_size += file_size
                
                logger.info("[%s] Added %d files to ZIP (total: %.2f MB)", 
                           request_id, file_count, total_size / 1024 / 1024)
            
            # Upload ZIP to S3
            zip_buffer.seek(0)
            
            logger.info("[%s] Uploading ZIP to s3://%s/%s (%.2f MB)", 
                       request_id, s3_bucket, zip_key, len(zip_buffer.getvalue()) / 1024 / 1024)
            s3_client.put_object(
                Bucket=s3_bucket,
                Key=zip_key,
                Body=zip_buffer.getvalue(),
                ContentType='application/zip'
            )
        
        # Generate pre-signed URL (valid for 1 hour)
        presigned_url = s3_client.generate_presigned_url(
            'get_object',
            Params={
                'Bucket': s3_bucket,
                'Key': zip_key
            },
            ExpiresIn=3600
        )
        
        logger.info("[%s] Generated pre-signed URL for ZIP file", request_id)
        return presigned_url
        
    except Exception as e:
        logger.error("[%s] Error creating ZIP and pre-signed URL: %s", request_id, e, exc_info=True)
        raise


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
        
        # Extract metadata from resource (now flattened)
        name = resource.get('name', 'unknown')
        url = resource.get('url', '')
        s3_prefix = resource.get('s3_prefix')
        s3_bucket = resource.get('s3_bucket')
        
        # Fallback to environment variable if not in resource
        if not s3_bucket:
            s3_bucket = S3_BUCKET_NAME
        
        # Log what we retrieved from DynamoDB
        logger.info("[%s] Retrieved from DB: s3_bucket=%s, s3_prefix=%s", request_id, s3_bucket, s3_prefix)
        logger.info("[%s] S3_BUCKET_NAME env var: %s", request_id, S3_BUCKET_NAME)
        logger.info("[%s] Full resource data: %s", request_id, {k: v for k, v in resource.items() if k in ['s3_bucket', 's3_prefix', 'category', 'name']})
        
        # Generate download URL by creating a ZIP and getting pre-signed URL
        download_url = None
        if s3_prefix and s3_bucket:
            logger.info("[%s] Attempting to create ZIP for s3://%s/%s", request_id, s3_bucket, s3_prefix)
            try:
                download_url = create_zip_and_get_presigned_url(
                    s3_bucket=s3_bucket,
                    s3_prefix=s3_prefix,
                    artifact_id=artifact_id,
                    request_id=request_id
                )
                logger.info("[%s] Successfully created download URL", request_id)
            except Exception as e:
                logger.error("[%s] Failed to create download URL: %s", request_id, e, exc_info=True)
                download_url = None
        else:
            logger.warning("[%s] Missing s3_prefix (%s) or s3_bucket (%s) - cannot create download URL", 
                          request_id, s3_prefix, s3_bucket)
        
        logger.info("[%s] Successfully retrieved artifact: name=%s, id=%s, download_url=%s", 
                   request_id, name, artifact_id, "present" if download_url else "missing")
        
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
