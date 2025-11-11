"""
AWS Lambda function for creating ZIP files from S3 artifacts.

This Lambda is invoked asynchronously after artifact upload to create
a downloadable ZIP file containing all artifact files.
"""

import io
import logging
import os
import zipfile
from typing import Any, Dict

import boto3
from botocore.exceptions import ClientError

# Configure logging
logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Initialize AWS clients
s3_client = boto3.client('s3')
dynamodb = boto3.resource('dynamodb')

# Get environment variables
S3_BUCKET_NAME = os.environ.get('S3_BUCKET_NAME')
DYNAMODB_TABLE_NAME = os.environ.get('DYNAMODB_TABLE_NAME')


def lambda_handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """
    Create a ZIP file from S3 artifacts and update DynamoDB status.
    
    Expected event structure:
    {
        "resource_id": 1,
        "s3_bucket": "bucket-name",
        "s3_prefix": "model/name/hf",
        "zip_key": "downloads/artifact-1.zip"
    }
    """
    request_id = context.aws_request_id if context else "unknown"
    logger.info("[%s] Starting ZIP creation", request_id)
    logger.info("[%s] Event: %s", request_id, event)
    
    try:
        # Extract parameters
        resource_id = event['resource_id']
        s3_bucket = event['s3_bucket']
        s3_prefix = event['s3_prefix']
        zip_key = event['zip_key']
        
        logger.info(
            "[%s] Creating ZIP for resource_id=%s, s3://%s/%s -> %s",
            request_id, resource_id, s3_bucket, s3_prefix, zip_key
        )
        
        # Create ZIP file
        create_zip_file(
            s3_bucket=s3_bucket,
            s3_prefix=s3_prefix,
            zip_key=zip_key,
            request_id=request_id
        )
        
        # Update DynamoDB status to "ready"
        update_zip_status(resource_id, "ready", request_id)
        
        logger.info("[%s] ZIP creation completed successfully", request_id)
        return {
            'statusCode': 200,
            'body': {
                'resource_id': resource_id,
                'zip_key': zip_key,
                'status': 'ready'
            }
        }
        
    except KeyError as e:
        logger.error("[%s] Missing required parameter: %s", request_id, e)
        # Update status to failed if we have resource_id
        if 'resource_id' in event:
            update_zip_status(event['resource_id'], "failed", request_id)
        raise
        
    except Exception as e:
        logger.error("[%s] Error creating ZIP: %s", request_id, e, exc_info=True)
        # Update status to failed
        if 'resource_id' in event:
            update_zip_status(event['resource_id'], "failed", request_id)
        raise


def create_zip_file(
    s3_bucket: str,
    s3_prefix: str,
    zip_key: str,
    request_id: str
) -> None:
    """
    Create a ZIP file from all objects under s3_prefix and upload to s3_bucket.
    
    Uses streaming for large files to avoid memory issues.
    """
    logger.info("[%s] Listing objects in s3://%s/%s", request_id, s3_bucket, s3_prefix)
    
    # List all objects under the prefix
    paginator = s3_client.get_paginator('list_objects_v2')
    
    # Create ZIP in memory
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
                
                # Calculate relative path for ZIP (remove prefix)
                relative_path = s3_key[len(s3_prefix):].lstrip('/')
                
                logger.info(
                    "[%s] Adding to ZIP: %s (%.2f MB)",
                    request_id, s3_key, file_size / 1024 / 1024
                )
                
                # For large files (>50MB), stream in chunks
                if file_size > 50 * 1024 * 1024:
                    logger.info("[%s] Streaming large file: %s", request_id, s3_key)
                    
                    # Get S3 object
                    response = s3_client.get_object(Bucket=s3_bucket, Key=s3_key)
                    
                    # Write to ZIP using streaming
                    zip_info = zipfile.ZipInfo(relative_path)
                    zip_info.compress_type = zipfile.ZIP_DEFLATED
                    
                    with zip_file.open(zip_info, 'w') as dest:
                        # Stream in 10MB chunks
                        chunk_size = 10 * 1024 * 1024
                        while True:
                            chunk = response['Body'].read(chunk_size)
                            if not chunk:
                                break
                            dest.write(chunk)
                else:
                    # Small files - load fully into memory
                    response = s3_client.get_object(Bucket=s3_bucket, Key=s3_key)
                    file_content = response['Body'].read()
                    zip_file.writestr(relative_path, file_content)
                
                file_count += 1
                total_size += file_size
        
        logger.info(
            "[%s] Added %d files to ZIP (total: %.2f MB)",
            request_id, file_count, total_size / 1024 / 1024
        )
    
    # Upload ZIP to S3
    zip_buffer.seek(0)
    zip_size = len(zip_buffer.getvalue())
    
    logger.info(
        "[%s] Uploading ZIP to s3://%s/%s (%.2f MB)",
        request_id, s3_bucket, zip_key, zip_size / 1024 / 1024
    )
    
    s3_client.put_object(
        Bucket=s3_bucket,
        Key=zip_key,
        Body=zip_buffer.getvalue(),
        ContentType='application/zip'
    )
    
    logger.info("[%s] ZIP uploaded successfully", request_id)


def update_zip_status(resource_id: int, status: str, request_id: str) -> None:
    """Update the zip_status field in DynamoDB."""
    try:
        table = dynamodb.Table(DYNAMODB_TABLE_NAME)
        
        logger.info(
            "[%s] Updating DynamoDB: resource_id=%s, zip_status=%s",
            request_id, resource_id, status
        )
        
        table.update_item(
            Key={'resource_id': resource_id},
            UpdateExpression='SET zip_status = :status',
            ExpressionAttributeValues={':status': status}
        )
        
        logger.info("[%s] DynamoDB updated successfully", request_id)
        
    except ClientError as e:
        logger.error(
            "[%s] DynamoDB error updating zip_status: %s",
            request_id, e, exc_info=True
        )
        raise
    except Exception as e:
        logger.error(
            "[%s] Error updating zip_status: %s",
            request_id, e, exc_info=True
        )
        raise
