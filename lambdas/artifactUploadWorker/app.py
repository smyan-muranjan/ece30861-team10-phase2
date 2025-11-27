"""
Upload Worker Lambda - Handles async S3 upload and ZIP creation trigger
This Lambda is invoked asynchronously by the main Upload Lambda after rating completes.
"""

import json
import logging
import os
import sys
import traceback

import boto3
from download_helper import (  # type: ignore[import-not-found]  # noqa: F401
    check_s3_exists,
    download_to_s3_streaming,
    get_s3_stats,
)

from db import get_resource_by_id, upsert_resource  # noqa: E402

# Add src directory to path for database imports
sys.path.insert(
    0,
    os.path.join(
        os.path.dirname(os.path.dirname(
            os.path.dirname(os.path.abspath(__file__)))),
        "src",
    ),
)

# Import download function from shared helper in artifactUpload directory
sys.path.insert(
    0,
    os.path.join(
        os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "artifactUpload"
    ),
)

logger = logging.getLogger()
logger.setLevel(logging.INFO)

lambda_client = boto3.client("lambda")


def cleanup_s3_artifact(s3_bucket, s3_prefix, uploaded_keys):
    """Clean up S3 artifacts on failure"""
    try:
        s3_client = boto3.client("s3")
        for key in uploaded_keys:
            try:
                s3_client.delete_object(Bucket=s3_bucket, Key=key)
                logger.info(f"Deleted S3 object: s3://{s3_bucket}/{key}")
            except Exception as e:
                logger.error(f"Failed to delete s3://{s3_bucket}/{key}: {e}")
    except Exception as e:
        logger.error(f"Error during S3 cleanup: {e}", exc_info=True)


def lambda_handler(event, context):
    """
    Async worker to upload artifact to S3 and trigger ZIP creation.

    Event payload from main Upload Lambda:
    {
        "resource_id": "123e4567-e89b-12d3-a456-426614174000",
        "url": "https://github.com/owner/repo",
        "s3_bucket": "ece461-pr-32-artifacts",
        "s3_prefix": "artifacts/resource-123e4567-e89b-12d3-a456-426614174000/",
        "zip_key": "downloads/artifact-123e4567-e89b-12d3-a456-426614174000.zip",
        "canonical_key": "github.com/owner/repo",
        "category": "Model",
        "name": "MyModel",
        "version": "1.0.0",
        "request_id": "abc123"
    }
    """
    try:
        # Extract parameters from event
        resource_id = event.get("resource_id")
        url = event.get("url")
        s3_bucket = event.get("s3_bucket")
        s3_prefix = event.get("s3_prefix")
        zip_key = event.get("zip_key")
        canonical_key = event.get("canonical_key")
        category = event.get("category")
        name = event.get("name")
        version = event.get("version")
        request_id = event.get("request_id", "unknown")

        logger.info(
            f"[{request_id}] Upload worker started for resource {resource_id}")
        logger.info(
            f"[{request_id}] URL: {url}, S3: s3://{s3_bucket}/{s3_prefix}")

        # Step 1: Download and upload to S3
        try:
            # Optimization: Check if already exists
            if check_s3_exists(s3_bucket, s3_prefix):
                logger.info(
                    f"[{request_id}] Artifacts already exist in "
                    f"s3://{s3_bucket}/{s3_prefix}. Skipping download."
                )
                stats = get_s3_stats(s3_bucket, s3_prefix)
                download_metadata = {
                    "content_size_bytes": stats["content_size_bytes"],
                    "file_count": stats["file_count"],
                    "uploaded_keys": stats["uploaded_keys"],
                    "is_github": "github.com" in url,
                    "is_huggingface": "huggingface.co" in url,
                }
            else:
                logger.info(f"[{request_id}] Starting S3 upload from {url}...")
                download_metadata = download_to_s3_streaming(
                    url, s3_bucket, s3_prefix)
                logger.info(
                    f"[{request_id}] Successfully uploaded artifact to s3://{s3_bucket}/{s3_prefix}"
                )
                logger.info(
                    f"[{request_id}] Upload stats: {download_metadata.get('file_count', 0)} files, "
                    f"{download_metadata.get('content_size_bytes', 0)} bytes"
                )
        except Exception as e:
            logger.error(
                f"[{request_id}] Failed to download artifact: {e}", exc_info=True
            )
            # Update DB to mark upload failed
            try:
                upsert_resource(
                    None,  # conn not used in DynamoDB version
                    category=category,
                    canonical_key=canonical_key,
                    base={
                        "url": url,
                        "s3_bucket": s3_bucket,
                        "s3_prefix": s3_prefix,
                        "category": category,
                        "name": name,
                        "version": version,
                        "pending_upload": False,
                        "upload_failed": True,
                        "upload_error": str(e),
                        "zip_status": "failed",
                    },
                    files=[],
                )
                logger.info(f"[{request_id}] Updated DB to mark upload failed")
            except Exception as db_err:
                logger.error(
                    f"[{request_id}] Failed to update DB with error status: {db_err}"
                )

            return {
                "statusCode": 500,
                "body": json.dumps({"error": f"S3 upload failed: {str(e)}"}),
            }

        # Step 2: Update database with S3 information
        try:
            # Extract download metadata
            content_size_bytes = download_metadata.get("content_size_bytes", 0)
            file_count = download_metadata.get("file_count", 0)
            is_github = download_metadata.get("is_github", False)
            is_huggingface = download_metadata.get("is_huggingface", False)
            uploaded_keys = download_metadata.get("uploaded_keys", [])

            base_dict = {
                "url": url,
                "s3_bucket": s3_bucket,
                "s3_prefix": s3_prefix,
                "category": category,
                "name": name,
                "version": version,
                "content_size_bytes": content_size_bytes,
                "file_count": file_count,
                "is_github": is_github,
                "is_huggingface": is_huggingface,
                "uploaded_keys": uploaded_keys,
                "pending_upload": False,  # Upload now complete
                "zip_key": zip_key,
                "zip_status": "pending",  # ZIP will be created next
            }

            # Get existing files metadata from DB (set during rating)
            existing_resource = get_resource_by_id(resource_id)
            files_metadata = (
                existing_resource.get("files", []) if existing_resource else []
            )

            upsert_resource(
                None,  # conn not used in DynamoDB version
                category=category,
                canonical_key=canonical_key,
                base=base_dict,
                files=files_metadata,
            )
            logger.info(
                f"[{request_id}] Updated resource {resource_id} with S3 information"
            )
        except Exception as e:
            logger.error(
                f"[{request_id}] Database error updating S3 info: {e}", exc_info=True
            )
            # Clean up S3 since we couldn't save the reference
            cleanup_s3_artifact(s3_bucket, s3_prefix, uploaded_keys)
            return {
                "statusCode": 500,
                "body": json.dumps({"error": "Database error saving S3 metadata."}),
            }

        # Step 3: Trigger ZIP creation Lambda asynchronously
        try:
            zip_lambda_name = os.environ.get(
                "ZIP_LAMBDA_NAME",
                f"{os.environ.get('AWS_STACK_NAME', 'ece461-pr-32')}-ArtifactZipFunction",
            )
            logger.info(
                f"[{request_id}] Triggering ZIP creation Lambda: {zip_lambda_name}"
            )

            lambda_client.invoke(
                FunctionName=zip_lambda_name,
                InvocationType="Event",  # Asynchronous invocation
                Payload=json.dumps(
                    {
                        "resource_id": resource_id,
                        "s3_bucket": s3_bucket,
                        "s3_prefix": s3_prefix,
                        "zip_key": zip_key,
                    }
                ),
            )
            logger.info(f"[{request_id}] ZIP Lambda invoked successfully")
        except Exception as e:
            logger.error(
                f"[{request_id}] Failed to invoke ZIP Lambda: {e}", exc_info=True
            )
            # Don't fail the entire operation if ZIP creation trigger fails
            # The ZIP can be created later via retry mechanism

        logger.info(f"[{request_id}] Upload worker completed successfully")
        return {
            "statusCode": 200,
            "body": json.dumps(
                {"message": "Upload and ZIP creation triggered successfully"}
            ),
        }

    except Exception as e:
        logger.error(
            f"Unexpected error in upload worker: {e}\n{traceback.format_exc()}"
        )
        return {
            "statusCode": 500,
            "body": json.dumps({"error": f"Upload worker failed: {str(e)}"}),
        }
