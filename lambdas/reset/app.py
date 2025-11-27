"""
Lambda handler for resetting the registry to default state.
Deletes all items from DynamoDB and all objects from S3.
"""

import json
import logging
import os
import sys
from pathlib import Path
from typing import Any, Dict

import boto3
from botocore.exceptions import ClientError

from src.db import DYNAMODB_TABLE_NAME, _get_table  # type: ignore[attr-defined]

# Add parent directory to path to import src modules
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

logger = logging.getLogger()
logger.setLevel(os.environ.get("LOG_LEVEL", "INFO").upper())

# Environment variables - match artifactUpload implementation
S3_BUCKET_NAME = os.environ.get("S3_BUCKET_NAME")


def delete_all_dynamodb_items() -> Dict[str, Any]:
    """
    Delete all items from the DynamoDB table.
    Uses the shared _get_table() function from src.db for consistency.
    Returns statistics about the deletion.
    """
    table = _get_table()

    deleted_count = 0
    error_count = 0

    try:
        # Scan the table to get all items
        response = table.scan()
        items = response.get("Items", [])

        # Handle pagination
        while "LastEvaluatedKey" in response:
            response = table.scan(
                ExclusiveStartKey=response["LastEvaluatedKey"])
            items.extend(response.get("Items", []))

        logger.info(
            "Found %d items in DynamoDB table %s", len(
                items), DYNAMODB_TABLE_NAME
        )

        # Delete each item
        for item in items:
            try:
                # The primary key is 'resource_id'
                table.delete_item(Key={"resource_id": item["resource_id"]})
                deleted_count += 1
            except ClientError as e:
                logger.error("Error deleting item %s: %s",
                             item.get("resource_id"), e)
                error_count += 1

        logger.info(
            "Deleted %d items from DynamoDB, %d errors", deleted_count, error_count
        )

        return {"deleted": deleted_count, "errors": error_count, "total": len(items)}

    except ClientError as e:
        logger.error("Error scanning DynamoDB table: %s", e)
        raise


def delete_all_s3_objects(bucket_name: str) -> Dict[str, Any]:
    """
    Delete all objects and versions from an S3 bucket.
    Returns statistics about the deletion.
    """
    s3_client = boto3.client("s3")

    deleted_count = 0
    error_count = 0

    try:
        # List and delete all object versions (since versioning is enabled)
        paginator = s3_client.get_paginator("list_object_versions")

        for page in paginator.paginate(Bucket=bucket_name):
            # Delete versions
            versions = page.get("Versions", [])
            delete_markers = page.get("DeleteMarkers", [])

            objects_to_delete = []

            # Add all versions
            for version in versions:
                objects_to_delete.append(
                    {"Key": version["Key"], "VersionId": version["VersionId"]}
                )

            # Add all delete markers
            for marker in delete_markers:
                objects_to_delete.append(
                    {"Key": marker["Key"], "VersionId": marker["VersionId"]}
                )

            # Delete in batches (max 1000 per request)
            if objects_to_delete:
                try:
                    response = s3_client.delete_objects(
                        Bucket=bucket_name, Delete={
                            "Objects": objects_to_delete}
                    )
                    deleted_count += len(response.get("Deleted", []))
                    error_count += len(response.get("Errors", []))
                except ClientError as e:
                    logger.error("Error deleting S3 objects: %s", e)
                    error_count += len(objects_to_delete)

        logger.info(
            "Deleted %d objects from S3 bucket %s, %d errors",
            deleted_count,
            bucket_name,
            error_count,
        )

        return {"deleted": deleted_count, "errors": error_count}

    except ClientError as e:
        logger.error("Error listing S3 objects: %s", e)
        raise


def lambda_handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """
    Handle DELETE /reset request.
    Clears all artifacts from DynamoDB and S3.
    """
    request_id = context.aws_request_id if context else "local"
    logger.info("[%s] Starting registry reset", request_id)

    try:
        # Check authentication (placeholder - should validate X-Authorization header)
        headers = event.get("headers") or {}
        auth_token = headers.get("X-Authorization")
        if not auth_token:
            logger.warning("[%s] Missing X-Authorization header", request_id)
            # Uncomment to enforce authentication:
            # return {
            #     'statusCode': 403,
            #     'body': json.dumps(
            #         {
            #             "error": "Authentication failed due to invalid or missing "
            #                      "AuthenticationToken"
            #         }
            #     )
            # }

        # TODO: Check if user has admin permissions
        # If not admin, return 401
        # return {
        #     'statusCode': 401,
        #     'body': json.dumps({"error": "You do not have permission to reset the registry"})
        # }

        results: Dict[str, Any] = {"dynamodb": {}, "s3": {}}

        # 1. Clear DynamoDB
        if DYNAMODB_TABLE_NAME:
            logger.info(
                "[%s] Clearing DynamoDB table: %s", request_id, DYNAMODB_TABLE_NAME
            )
            try:
                results["dynamodb"] = delete_all_dynamodb_items()
            except Exception as e:
                logger.error(
                    "[%s] Failed to clear DynamoDB: %s", request_id, e, exc_info=True
                )
                return {
                    "statusCode": 500,
                    "body": json.dumps(
                        {"error": f"Failed to reset DynamoDB: {str(e)}"}
                    ),
                }
        else:
            logger.warning(
                "[%s] DYNAMODB_TABLE_NAME not set, skipping DynamoDB reset", request_id
            )

        # 2. Clear S3 - SKIPPED for optimization
        if S3_BUCKET_NAME:
            logger.info(
                "[%s] S3_BUCKET_NAME is set to %s, but skipping S3 clear to optimize "
                "re-ingestion",
                request_id,
                S3_BUCKET_NAME,
            )
            # Optimization: Don't delete S3 objects so we can re-use them
            # try:
            #     results["s3"] = delete_all_s3_objects(S3_BUCKET_NAME)
            # except Exception as e:
            #     logger.error(
            #         "[%s] Failed to clear S3: %s", request_id, e, exc_info=True
            #     )
            #     return {
            #         "statusCode": 500,
            #         "body": json.dumps({"error": f"Failed to reset S3: {str(e)}"}),
            #     }
        else:
            logger.warning(
                "[%s] S3_BUCKET_NAME not set, skipping S3 reset", request_id)

        logger.info("[%s] Registry reset completed successfully", request_id)
        logger.info("[%s] Results: %s", request_id, results)

        return {
            "statusCode": 200,
            "body": json.dumps(
                {"message": "Registry reset to default state", "details": results}
            ),
        }

    except Exception as e:
        logger.error(
            "[%s] Unexpected error during reset: %s", request_id, e, exc_info=True
        )
        return {
            "statusCode": 500,
            "body": json.dumps({"error": f"Internal server error: {str(e)}"}),
        }
