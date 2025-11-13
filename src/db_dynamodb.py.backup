"""DynamoDB-based database operations for artifact metadata."""

from __future__ import annotations

import logging
import os
from decimal import Decimal
from typing import Any, Dict, List, Optional, Union

import boto3  # type: ignore[import-untyped]
from botocore.exceptions import ClientError  # type: ignore[import-untyped]

logger = logging.getLogger(__name__)

# Get table name from environment
DYNAMODB_TABLE_NAME = os.environ.get("DYNAMODB_TABLE_NAME", "artifact-metadata")

# Lazy initialization - only create connection when needed
_dynamodb = None
_table = None


def _get_table():
    """Lazily initialize and return the DynamoDB table."""
    global _dynamodb, _table
    if _table is None:
        _dynamodb = boto3.resource('dynamodb')
        _table = _dynamodb.Table(DYNAMODB_TABLE_NAME)
    return _table


# For backwards compatibility - return the table object
def table():
    """Get the DynamoDB table (for backwards compatibility)."""
    return _get_table()


def convert_decimals(obj: Any) -> Any:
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


def python_to_dynamodb(obj: Any) -> Any:
    """Convert Python floats to Decimal for DynamoDB."""
    if isinstance(obj, float):
        return Decimal(str(obj))
    elif isinstance(obj, dict):
        return {k: python_to_dynamodb(v) for k, v in obj.items()}
    elif isinstance(obj, list):
        return [python_to_dynamodb(i) for i in obj]
    else:
        return obj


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
    
    Note: 'base' dict is now flattened - each field is stored as a top-level attribute.
    """
    try:
        # Check if resource exists by canonical_key
        response = _get_table().query(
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
            def _get(obj: Any, key: str, default: Any = None) -> Any:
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
        
        # Build item with flattened attributes
        item = {
            'resource_id': resource_id,
            'canonical_key': canonical_key,
            'category': category,
            'files': files_data,
            'metric_data': {}  # Initialize empty metrics map
        }
        
        # Add individual fields from base dict as top-level attributes
        # This avoids storing everything in a JSON blob
        if 'url' in base:
            item['url'] = base['url']
        if 's3_bucket' in base:
            item['s3_bucket'] = base['s3_bucket']
        if 's3_prefix' in base:
            item['s3_prefix'] = base['s3_prefix']
        if 'name' in base:
            item['name'] = base['name']
        if 'version' in base:
            item['version'] = base['version']
        if 'pending_upload' in base:
            item['pending_upload'] = base['pending_upload']
        if 'content_size_bytes' in base:
            item['content_size_bytes'] = python_to_dynamodb(base['content_size_bytes'])
        if 'file_count' in base:
            item['file_count'] = python_to_dynamodb(base['file_count'])
        if 'is_github' in base:
            item['is_github'] = base['is_github']
        if 'is_huggingface' in base:
            item['is_huggingface'] = base['is_huggingface']
        
        # Store uploaded_keys as an array (needed for S3 cleanup operations)
        # This is acceptable as JSON since it's a list structure
        if 'uploaded_keys' in base:
            item['uploaded_keys'] = base['uploaded_keys']
        
        # ZIP tracking fields for async ZIP creation
        if 'zip_key' in base:
            item['zip_key'] = base['zip_key']  # S3 key for the ZIP file (e.g., "downloads/artifact-1.zip")
        if 'zip_status' in base:
            item['zip_status'] = base['zip_status']  # "pending" | "ready" | "failed"
        
        # Store aux metadata if present (truly auxiliary data)
        if 'aux' in base:
            item['aux'] = python_to_dynamodb(base['aux'])
        
        # Put item
        _get_table().put_item(Item=item)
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
        counter_response = _get_table().update_item(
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
        response = _get_table().scan(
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
        
        # Use ExpressionAttributeNames to handle reserved keywords
        _get_table().update_item(
            Key={'resource_id': resource_id},
            UpdateExpression='SET #metric_data.#metric_name = :data',
            ExpressionAttributeNames={
                '#metric_data': 'metric_data',  # Avoid 'metrics' reserved word
                '#metric_name': metric_name
            },
            ExpressionAttributeValues={
                ':data': metric_data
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
        response = _get_table().get_item(Key={'resource_id': resource_id})
        if 'Item' in response:
            return convert_decimals(response['Item'])
        return None
    except ClientError as e:
        logger.error("DynamoDB error in get_resource_by_id: %s", e)
        return None


def get_resource_by_canonical_key(canonical_key: str) -> Optional[Dict[str, Any]]:
    """Retrieve resource by canonical key."""
    try:
        response = _get_table().query(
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
        _get_table().delete_item(Key={'resource_id': resource_id})
        logger.info("Deleted resource_id=%s", resource_id)
        return True
    except ClientError as e:
        logger.error("DynamoDB error in delete_resource: %s", e)
        return False


# Compatibility shims for code expecting SQLite connection
class DynamoDBConnection:
    """Shim to make DynamoDB table act like a connection."""
    def __init__(self, table_ref: Any) -> None:
        self.table = table_ref
    
    def commit(self) -> None:
        """No-op for DynamoDB (auto-commits)."""
        pass
    
    def rollback(self) -> None:
        """No-op for DynamoDB."""
        logger.warning("Rollback called on DynamoDB - no transaction support")
    
    def close(self) -> None:
        """No-op for DynamoDB."""
        pass
    
    def execute(self, *args: Any, **kwargs: Any) -> Any:
        """Not implemented - use specific functions."""
        raise NotImplementedError("Use specific DynamoDB functions")
    
    def executemany(self, *args: Any, **kwargs: Any) -> Any:
        """Not implemented - use specific functions."""
        raise NotImplementedError("Use specific DynamoDB functions")


# Connection type alias for better type checking
Connection = Union[DynamoDBConnection, Any]


# For compatibility with existing code
def open_db(db_path: Any = None) -> DynamoDBConnection:
    """Return a connection-like object for DynamoDB."""
    return DynamoDBConnection(_get_table())


def latest_metric(
    conn: Any,
    resource_id: int,
    metric_name: str
) -> Optional[Dict[str, Any]]:
    """
    Retrieve the latest metric value for a given resource and metric name.
    Returns metric data or None if not found.
    """
    try:
        response = _get_table().get_item(Key={'resource_id': resource_id})
        
        if 'Item' not in response:
            logger.warning("Resource %s not found", resource_id)
            return None
        
        item = convert_decimals(response['Item'])
        
        # Get metric_data map
        metric_data = item.get('metric_data', {})
        
        if metric_name not in metric_data:
            logger.warning("Metric %s not found for resource %s", metric_name, resource_id)
            return None
        
        return metric_data[metric_name]
        
    except ClientError as e:
        logger.error("DynamoDB error in latest_metric: %s", e)
        return None
    except Exception as e:
        logger.error("Error in latest_metric: %s", e)
        return None


def link_resources(
    conn: Any,
    parent_id: int,
    child_id: int,
    link_type: str
) -> None:
    """
    Link two resources together (e.g., model -> code, model -> dataset).
    For DynamoDB, this is handled in the resource record itself via linked_code/linked_datasets.
    This function exists for compatibility but may not be needed in DynamoDB implementation.
    """
    logger.warning("link_resources called but not implemented for DynamoDB "
    "- links stored in resource records")
    pass


def resource_id_by_key(canonical_key: str) -> Optional[int]:
    """
    Get resource ID by canonical key.
    Wrapper around get_resource_by_canonical_key for compatibility.
    """
    resource = get_resource_by_canonical_key(canonical_key)
    if resource:
        return resource.get('resource_id')
    return None
