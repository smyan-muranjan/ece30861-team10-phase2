"""
AWS Lambda handler for retrieving artifact metadata and generating download URLs.
"""

import json
import logging
import os
import sys
from pathlib import Path
from typing import Any, Dict

import boto3

from src.db import get_resource_by_id

# Add parent directory to path to import src modules
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

logger = logging.getLogger()
logger.setLevel(
    getattr(logging, os.environ.get("LOG_LEVEL", "INFO").upper(), logging.INFO)
)

# Environment variables
S3_BUCKET_NAME = os.environ.get("S3_BUCKET_NAME")


def generate_download_url(s3_bucket: str, zip_key: str, request_id: str) -> str:
    """
    Generate a pre-signed URL for downloading the artifact ZIP file.

    Args:
        s3_bucket: S3 bucket name
        zip_key: S3 key for the ZIP file (e.g., "downloads/artifact-1.zip")
        request_id: Request ID for logging

    Returns:
        Pre-signed URL for the ZIP file (valid for 1 hour)
    """
    s3_client = boto3.client("s3")

    try:
        logger.info(
            "[%s] Generating pre-signed URL for s3://%s/%s",
            request_id,
            s3_bucket,
            zip_key,
        )

        # Generate pre-signed URL (valid for 1 hour)
        presigned_url = s3_client.generate_presigned_url(
            "get_object", Params={"Bucket": s3_bucket, "Key": zip_key}, ExpiresIn=3600
        )

        logger.info("[%s] Generated pre-signed URL successfully", request_id)
        return presigned_url

    except Exception as e:
        logger.error(
            "[%s] Error generating pre-signed URL: %s", request_id, e, exc_info=True
        )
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
        path_params = event.get("pathParameters") or {}
        artifact_type = (path_params.get("artifact_type", "") or "").lower()
        artifact_id_str = path_params.get("id", "")

        if not artifact_type or not artifact_id_str:
            return {
                "statusCode": 400,
                "body": json.dumps(
                    {"error": "Missing artifact_type or id in path parameters"}
                ),
            }

        # Validate artifact type
        if artifact_type not in ["model", "dataset", "code"]:
            return {
                "statusCode": 400,
                "body": json.dumps(
                    {
                        "error": (
                            f"Invalid artifact_type: {artifact_type}. "
                            "Must be model, dataset, or code"
                        )
                    }
                ),
            }

        # Parse artifact ID as integer
        try:
            artifact_id = int(artifact_id_str)
        except ValueError:
            return {
                "statusCode": 400,
                "body": json.dumps(
                    {"error": "Invalid artifact ID format. Must be a number"}
                ),
            }

        logger.info(
            "[%s] Retrieving artifact: type=%s, id=%s",
            request_id,
            artifact_type,
            artifact_id,
        )

        # Check authentication (placeholder)
        headers = event.get("headers") or {}
        auth_token = headers.get("X-Authorization")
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
            logger.warning("[%s] Artifact not found: id=%s",
                           request_id, artifact_id)
            return {
                "statusCode": 404,
                "body": json.dumps({"error": "Artifact does not exist"}),
            }

        # Validate artifact type matches
        stored_category = resource.get("category", "").lower()
        if stored_category != artifact_type:
            logger.warning(
                "[%s] Artifact type mismatch: requested=%s, stored=%s",
                request_id,
                artifact_type,
                stored_category,
            )
            return {
                "statusCode": 404,
                "body": json.dumps({"error": "Artifact does not exist"}),
            }

        # Extract metadata from resource (now flattened)
        name = resource.get("name", "unknown")
        url = resource.get("url", "")
        zip_key = resource.get("zip_key")
        zip_status = resource.get("zip_status")
        s3_bucket = resource.get("s3_bucket")

        # Fallback to environment variable if not in resource
        if not s3_bucket:
            s3_bucket = S3_BUCKET_NAME

        # Log what we retrieved from DynamoDB
        logger.info(
            "[%s] Retrieved from DB: s3_bucket=%s, zip_key=%s, zip_status=%s",
            request_id,
            s3_bucket,
            zip_key,
            zip_status,
        )
        logger.info(
            "[%s] Full resource data: %s",
            request_id,
            {
                k: v
                for k, v in resource.items()
                if k
                in [
                    "s3_bucket",
                    "s3_prefix",
                    "zip_key",
                    "zip_status",
                    "category",
                    "name",
                ]
            },
        )

        # Generate download URL from zip_key
        download_url = None
        if zip_key and s3_bucket:
            logger.info(
                "[%s] Generating download URL for s3://%s/%s (status=%s)",
                request_id,
                s3_bucket,
                zip_key,
                zip_status,
            )
            try:
                download_url = generate_download_url(
                    s3_bucket=s3_bucket, zip_key=zip_key, request_id=request_id
                )
                logger.info(
                    "[%s] Successfully generated download URL", request_id)
            except Exception as e:
                logger.error(
                    "[%s] Failed to generate download URL: %s",
                    request_id,
                    e,
                    exc_info=True,
                )
                download_url = None
        else:
            logger.warning(
                "[%s] Missing zip_key (%s) or s3_bucket (%s) - cannot generate download URL",
                request_id,
                zip_key,
                s3_bucket,
            )

        logger.info(
            "[%s] Successfully retrieved artifact: name=%s, id=%s, download_url=%s",
            request_id,
            name,
            artifact_id,
            "present" if download_url else "missing",
        )

        # Build response according to Artifact schema
        response_body = {
            "metadata": {"name": name, "id": str(artifact_id), "type": artifact_type},
            "data": {"url": url},
        }

        # Add download_url if available
        if download_url:
            response_body["data"]["download_url"] = download_url

        return {"statusCode": 200, "body": json.dumps(response_body)}

    except Exception as e:
        logger.error(
            "[%s] Unexpected error during retrieve: %s", request_id, e, exc_info=True
        )
        return {
            "statusCode": 500,
            "body": json.dumps({"error": f"Internal server error: {str(e)}"}),
        }
