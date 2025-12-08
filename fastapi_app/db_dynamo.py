"""
DynamoDB Backend for Artifact Registry
"""
import logging
import os
import time
import uuid
from typing import Any, Dict, List, Optional, Tuple

import boto3
from boto3.dynamodb.conditions import Attr, Key
from botocore.exceptions import ClientError

logger = logging.getLogger(__name__)

# DynamoDB Configuration
DYNAMODB_TABLE = os.environ.get("DYNAMODB_TABLE", "ece461-p2-registry-artifacts")
AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")

_dynamodb_resource = None


def get_dynamodb_resource():
    """Get or create global boto3 DynamoDB resource"""
    global _dynamodb_resource
    if _dynamodb_resource is None:
        _dynamodb_resource = boto3.resource("dynamodb", region_name=AWS_REGION)
    return _dynamodb_resource


def get_table():
    """Get the DynamoDB table"""
    dynamodb = get_dynamodb_resource()
    return dynamodb.Table(DYNAMODB_TABLE)


def init_dynamodb():
    """Initialize DynamoDB table if it doesn't exist"""
    dynamodb = get_dynamodb_resource()
    try:
        table = dynamodb.create_table(
            TableName=DYNAMODB_TABLE,
            KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}],
            AttributeDefinitions=[
                {"AttributeName": "id", "AttributeType": "N"},
                {"AttributeName": "name", "AttributeType": "S"},
                {"AttributeName": "type", "AttributeType": "S"},
            ],
            GlobalSecondaryIndexes=[
                {
                    "IndexName": "NameIndex",
                    "KeySchema": [{"AttributeName": "name", "KeyType": "HASH"}],
                    "Projection": {"ProjectionType": "ALL"},
                    "ProvisionedThroughput": {
                        "ReadCapacityUnits": 5,
                        "WriteCapacityUnits": 5,
                    },
                },
                {
                    "IndexName": "TypeIndex",
                    "KeySchema": [{"AttributeName": "type", "KeyType": "HASH"}],
                    "Projection": {"ProjectionType": "ALL"},
                    "ProvisionedThroughput": {
                        "ReadCapacityUnits": 5,
                        "WriteCapacityUnits": 5,
                    },
                },
            ],
            ProvisionedThroughput={"ReadCapacityUnits": 5, "WriteCapacityUnits": 5},
        )
        logger.info(f"Creating DynamoDB table {DYNAMODB_TABLE}...")
        table.wait_until_exists()
        logger.info(f"DynamoDB table {DYNAMODB_TABLE} created.")
    except ClientError as e:
        if e.response["Error"]["Code"] == "ResourceInUseException":
            logger.info(f"DynamoDB table {DYNAMODB_TABLE} already exists.")
        else:
            logger.error(f"Failed to create DynamoDB table: {e}")
            raise


async def create_artifact(
    url: str,
    category: str,
    name: str,
    version: str,
    s3_prefix: Optional[str] = None,
    zip_key: Optional[str] = None,
    content_size_bytes: Optional[int] = None,
    file_count: Optional[int] = None,
    uploaded_keys: Optional[List[str]] = None,
) -> int:
    """Create a new artifact entry in DynamoDB"""
    table = get_table()
    
    # Generate a numeric ID (simulating auto-increment)
    # In a real distributed system, we'd use UUIDs, but the API expects int ID
    # For simplicity, we'll use a timestamp-based integer
    artifact_id = int(time.time() * 1000)
    
    item = {
        "id": artifact_id,
        "name": name,
        "version": version,
        "type": category.lower(),
        "url": url,
        "s3_prefix": s3_prefix,
        "zip_key": zip_key,
        "created_at": int(time.time()),
        "updated_at": int(time.time()),
    }
    
    try:
        table.put_item(Item=item)
        logger.info(f"Created artifact {artifact_id} in DynamoDB")
        return artifact_id
    except ClientError as e:
        logger.error(f"Failed to create artifact in DynamoDB: {e}")
        raise


async def get_artifact_by_id(artifact_id: int) -> Optional[Dict]:
    """Get artifact by ID from DynamoDB"""
    table = get_table()
    try:
        response = table.get_item(Key={"id": artifact_id})
        item = response.get("Item")
        if not item:
            return None
            
        # Convert DynamoDB types to match SQLite schema expectations
        return {
            "id": int(item["id"]),
            "name": item["name"],
            "version": item["version"],
            "type": item["type"],
            "url": item["url"],
            "s3_prefix": item.get("s3_prefix"),
            "zip_key": item.get("zip_key"),
            "js_program": item.get("js_program"),
            "created_at": str(item["created_at"]), # Return as string/timestamp
            "updated_at": str(item["updated_at"]),
        }
    except ClientError as e:
        logger.error(f"Failed to get artifact {artifact_id} from DynamoDB: {e}")
        raise


async def check_artifact_exists(name: str, version: str, type_: str) -> Optional[int]:
    """Check if artifact exists in DynamoDB"""
    table = get_table()
    try:
        # Scan is inefficient, but for "minimal work" and checking existence it works
        # Ideally we'd use a GSI on (name, version, type)
        response = table.scan(
            FilterExpression=Attr("name").eq(name) & Attr("version").eq(version) & Attr("type").eq(type_.lower())
        )
        items = response.get("Items", [])
        if items:
            return int(items[0]["id"])
        return None
    except ClientError as e:
        logger.error(f"Failed to check artifact existence in DynamoDB: {e}")
        raise


async def search_artifacts(
    name: Optional[str] = None,
    types: Optional[List[str]] = None,
    limit: int = 100,
    offset: int = 0,
) -> Tuple[List[Dict], int]:
    """Search artifacts in DynamoDB"""
    table = get_table()
    try:
        # Build filter expression
        filter_exp = None
        
        if name and name != "*":
            filter_exp = Attr("name").eq(name)
            
        if types:
            type_filter = Attr("type").is_in([t.lower() for t in types])
            if filter_exp:
                filter_exp = filter_exp & type_filter
            else:
                filter_exp = type_filter
                
        scan_kwargs = {}
        if filter_exp:
            scan_kwargs["FilterExpression"] = filter_exp
            
        # DynamoDB Scan (pagination is manual)
        response = table.scan(**scan_kwargs)
        items = response.get("Items", [])
        
        # Sort manually (DynamoDB scan doesn't sort)
        # Handle potential type mismatch (Decimal vs int vs str vs float-str)
        items.sort(key=lambda x: float(x.get("created_at", 0)), reverse=True)
        
        total_count = len(items)
        
        # Apply limit/offset manually
        paginated_items = items[offset : offset + limit]
        
        results = [
            {
                "id": int(item["id"]),
                "name": item["name"],
                "version": item["version"],
                "type": item["type"]
            }
            for item in paginated_items
        ]
        
        return results, total_count
        
    except ClientError as e:
        logger.error(f"Failed to search artifacts in DynamoDB: {e}")
        raise


async def update_artifact(
    artifact_id: int,
    url: str,
    s3_prefix: Optional[str] = None,
    zip_key: Optional[str] = None,
) -> bool:
    """Update artifact in DynamoDB"""
    table = get_table()
    try:
        # Build update expression dynamically
        update_expr = "SET #u = :u, updated_at = :t"
        expr_attr_names = {"#u": "url"}
        expr_attr_values = {
            ":u": url,
            ":t": int(time.time())
        }
        
        if s3_prefix:
            update_expr += ", s3_prefix = :s"
            expr_attr_values[":s"] = s3_prefix
            
        if zip_key:
            update_expr += ", zip_key = :z"
            expr_attr_values[":z"] = zip_key
            
        table.update_item(
            Key={"id": artifact_id},
            UpdateExpression=update_expr,
            ExpressionAttributeNames=expr_attr_names,
            ExpressionAttributeValues=expr_attr_values
        )
        logger.info(f"Updated artifact {artifact_id} in DynamoDB")
        return True
    except ClientError as e:
        logger.error(f"Failed to update artifact {artifact_id} in DynamoDB: {e}")
        return False


async def delete_artifact(artifact_id: int) -> bool:
    """Delete artifact from DynamoDB"""
    table = get_table()
    try:
        table.delete_item(Key={"id": artifact_id})
        logger.info(f"Deleted artifact {artifact_id} from DynamoDB")
        return True
    except ClientError as e:
        logger.error(f"Failed to delete artifact {artifact_id} from DynamoDB: {e}")
        return False
