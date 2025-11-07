"""DynamoDB-based database operations for artifact metadata."""

from __future__ import annotations

import json
import logging
import os
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

import boto3
from botocore.exceptions import ClientError

logger = logging.getLogger(__name__)

# Get table name from environment
DYNAMODB_TABLE_NAME = os.environ.get("DYNAMODB_TABLE_NAME", "artifact-metadata")

# Initialize DynamoDB resource
dynamodb = boto3.resource('dynamodb')
table = dynamodb.Table(DYNAMODB_TABLE_NAME)


def convert_decimals(obj):
    """Convert DynamoDB Decimal types to Python native types."""
    if isinstance(obj, list):
        return [convert_decimals(i) for i in obj]
    elif isinstance(obj, dict):
        return {k: convert_decimals(v) for k, v in obj.items()}
    elif isinstance(obj, Decimal):
        if obj % 1 == 0:
            return int(obj)
        else:
            return float(obj)
    else:
        return obj


def python_to_dynamodb(obj):
    """Convert Python floats to Decimal for DynamoDB."""
    if isinstance(obj, float):
        return Decimal(str(obj))
    elif isinstance(obj, dict):
        return {k: python_to_dynamodb(v) for k, v in obj.items()}
    elif isinstance(obj, list):
        return [python_to_dynamodb(i) for i in obj]
    else:
        return obj


def open_db(db_path: Any) -> Any:
    """Compatibility function - returns table reference instead of connection."""
    logger.info("Using DynamoDB table: %s", DYNAMODB_TABLE_NAME)
    return table


def upsert_resource(
    conn: Any,
    category: str,
    canonical_key: str,
    base: Dict[str, Any],
    files: List[Any]
) -> int:
    """
    Insert or update resource metadata in DynamoDB.
    Returns resource_id (auto-incremented).
    """
    try:
        # Check if resource exists by canonical_key
        response = table.query(
            IndexName='canonical-key-index',
            KeyConditionExpression='canonical_key = :key',
            ExpressionAttributeValues={':key': canonical_key}
        )
        
        if response['Items']:
            # Update existing
            existing = response['Items'][0]
            resource_id = int(existing['resource_id'])
            logger.info("Updating existing resource_id=%s", resource_id)
        else:
            # Create new with auto-increment ID
            resource_id = _get_next_resource_id()
            logger.info("Creating new resource_id=%s", resource_id)
        
        # Prepare files data
        files_data = []
        for f in files:
            def _get(obj, key, default=None):
                if isinstance(obj, dict):
                    return obj.get(key, default)
                return getattr(obj, key, default)
            
            path = _get(f, "path")
            if path:
                files_data.append({
                    'path': str(path),
                    'ext': _get(f, "ext"),
                    'size_bytes': int(_get(f, "size_bytes", 0) or 0)
                })
        
        # Build item
        item = {
            'resource_id': resource_id,
            'canonical_key': canonical_key,
            'category': category,
            'base': python_to_dynamodb(base),
            'files': files_data
        }
        
        # Put item
        table.put_item(Item=item)
        logger.info("Upserted resource_id=%s to DynamoDB", resource_id)
        
        return resource_id
        
    except ClientError as e:
        logger.error("DynamoDB error in upsert_resource: %s", e)
        raise
    except Exception as e:
        logger.error("Error in upsert_resource: %s", e)
        raise


def _get_next_resource_id() -> int:
    """Get next available resource_id using atomic counter."""
    try:
        # Use a special counter item
        counter_response = table.update_item(
            Key={'resource_id': 0},  # Special ID for counter
            UpdateExpression='SET next_id = if_not_exists(next_id, :start) + :inc',
            ExpressionAttributeValues={
                ':start': 0,
                ':inc': 1
            },
            ReturnValues='UPDATED_NEW'
        )
        return int(counter_response['Attributes']['next_id'])
    except Exception as e:
        logger.error("Error getting next resource ID: %s", e)
        # Fallback: scan table for max ID
        response = table.scan(
            ProjectionExpression='resource_id',
            FilterExpression='resource_id > :zero',
            ExpressionAttributeValues={':zero': 0}
        )
        max_id = max([int(item['resource_id']) for item in response['Items']], default=0)
        return max_id + 1


def upsert_metric(
    conn: Any,
    resource_id: int,
    metric_name: str,
    value: float,
    latency_ms: int,
    aux: Dict[str, Any],
    metric_version: str,
    input_fingerprint_parts: List[str]
) -> None:
    """Store metric data in DynamoDB under the resource item."""
    try:
        # Store metrics as a map within the resource item
        metric_data = {
            'value': python_to_dynamodb(value),
            'latency_ms': latency_ms,
            'aux': python_to_dynamodb(aux),
            'metric_version': metric_version,
            'input_fingerprint': '::'.join(input_fingerprint_parts)
        }
        
        table.update_item(
            Key={'resource_id': resource_id},
            UpdateExpression=f'SET metrics.#metric_name = :metric_data',
            ExpressionAttributeNames={
                '#metric_name': metric_name
            },
            ExpressionAttributeValues={
                ':metric_data': metric_data
            }
        )
        
        logger.debug("Stored metric %s for resource_id=%s", metric_name, resource_id)
        
    except ClientError as e:
        logger.error("DynamoDB error in upsert_metric: %s", e)
        raise
    except Exception as e:
        logger.error("Error in upsert_metric: %s", e)
        raise


def get_resource_by_id(resource_id: int) -> Optional[Dict[str, Any]]:
    """Retrieve resource by ID."""
    try:
        response = table.get_item(Key={'resource_id': resource_id})
        if 'Item' in response:
            return convert_decimals(response['Item'])
        return None
    except ClientError as e:
        logger.error("DynamoDB error in get_resource_by_id: %s", e)
        return None


def get_resource_by_canonical_key(canonical_key: str) -> Optional[Dict[str, Any]]:
    """Retrieve resource by canonical key."""
    try:
        response = table.query(
            IndexName='canonical-key-index',
            KeyConditionExpression='canonical_key = :key',
            ExpressionAttributeValues={':key': canonical_key}
        )
        if response['Items']:
            return convert_decimals(response['Items'][0])
        return None
    except ClientError as e:
        logger.error("DynamoDB error in get_resource_by_canonical_key: %s", e)
        return None


def delete_resource(resource_id: int) -> bool:
    """Delete a resource by ID."""
    try:
        table.delete_item(Key={'resource_id': resource_id})
        logger.info("Deleted resource_id=%s", resource_id)
        return True
    except ClientError as e:
        logger.error("DynamoDB error in delete_resource: %s", e)
        return False


# Compatibility shims for code expecting SQLite connection
class DynamoDBConnection:
    """Shim to make DynamoDB table act like a connection."""
    def __init__(self, table_ref):
        self.table = table_ref
    
    def commit(self):
        """No-op for DynamoDB (auto-commits)."""
        pass
    
    def rollback(self):
        """No-op for DynamoDB."""
        logger.warning("Rollback called on DynamoDB - no transaction support")
    
    def close(self):
        """No-op for DynamoDB."""
        pass
    
    def execute(self, *args, **kwargs):
        """Not implemented - use specific functions."""
        raise NotImplementedError("Use specific DynamoDB functions")
    
    def executemany(self, *args, **kwargs):
        """Not implemented - use specific functions."""
        raise NotImplementedError("Use specific DynamoDB functions")


# For compatibility with existing code
def open_db(db_path: Any = None) -> DynamoDBConnection:
    """Return a connection-like object for DynamoDB."""
    return DynamoDBConnection(table)


# Expose these for compatibility
import sqlite3
sqlite3.Connection = DynamoDBConnection  # type: ignore
sqlite3.Error = ClientError  # type: ignore
