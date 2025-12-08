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


async def save_rating(
    artifact_id: int,
    scores: Dict[str, float],
    net_score: float,
    name: str = "Unknown",
    category: str = "Unknown",
):
    """Save rating to DynamoDB (updates artifact item)"""
    table = get_table()
    try:
        # We store ratings as a map attribute "ratings" within the artifact item
        
        # Helper to recursively convert floats to Decimal (handled by boto3 mostly, but good to be safe)
        # Boto3 handles float -> Decimal conversion automatically now in recent versions
        
        rating_data = {
            "net_score": str(net_score),  # storing scores as strings/numbers
            "name": name,
            "category": category,
            "computed_at": int(time.time()),
            **{k: str(v) for k, v in scores.items()}
        }
        
        table.update_item(
            Key={"id": artifact_id},
            UpdateExpression="SET ratings = :r",
            ExpressionAttributeValues={":r": rating_data}
        )
        logger.info(f"Saved rating for artifact {artifact_id} in DynamoDB")
        
    except ClientError as e:
        logger.error(f"Failed to save rating to DynamoDB: {e}")
        raise


async def get_rating(artifact_id: int) -> Optional[Dict]:
    """Get rating from DynamoDB"""
    table = get_table()
    try:
        response = table.get_item(Key={"id": artifact_id}, ProjectionExpression="ratings")
        item = response.get("Item")
        
        if not item or "ratings" not in item:
            return None
            
        r = item["ratings"]
        
        # Convert back to expected format
        # Note: stored as strings/decimals, need to convert back to float/structure
        
        # Handle size_score special case (if it was flattened or nested)
        # In save_rating we flattened everything to str(v).
        # But wait, artifact_service passes a dict for size_score_json sometimes? 
        # No, artifact_service.save_rating takes `scores` dict where values are floats, 
        # EXCEPT `size_score` is separate in SQL but might be in `scores`?
        # In artifact_service:
        # size_score = scores.get("size_score", default_dict)
        # And it saves `json.dumps(size_score)` to `size_score_json` column.
        
        # In my simple save_rating above, I did `{k: str(v)}`. 
        # If `scores` contains a dict (size_score), `str(dict)` will be stringified dict.
        
        # Let's verify what `scores` contains in `ingest_artifact`.
        # rating_service returns `scores` (dict of floats). 
        # It usually does NOT contain `size_score` dict, that's constructed in `save_rating`.
        
        # So `scores` is flat.
        
        # But wait, `artifact_service.save_rating` logic:
        # size_val = scores.get("Size", 0.0)
        # size_score = scores.get("size_score", {...default...})
        
        # So I should replicate that logic to reconstruct the return value.
        
        result = {
            "name": r.get("name"),
            "category": r.get("category"),
            "net_score": float(r.get("net_score", 0)),
            "computed_at": r.get("computed_at"),
            
            # Reconstruct standard metrics
            "ramp_up_time": float(r.get("RampUpTime", 0)),
            "bus_factor": float(r.get("BusFactor", 0)),
            "performance_claims": float(r.get("PerformanceClaims", 0)),
            "license": float(r.get("License", 0)),
            "dataset_and_code_score": float(r.get("DatasetAvailability", 0)), # Map correctly?
            "dataset_quality": float(r.get("DatasetQuality", 0)),
            "code_quality": float(r.get("CodeQuality", 0)),
            "reproducibility": float(r.get("Reproducibility", 0)),
            "reviewedness": float(r.get("Reviewedness", 0)),
            "tree_score": float(r.get("Treescore", 0)),
            
            # Latencies
            "net_score_latency": float(r.get("net_score_latency", 0)),
            "ramp_up_time_latency": float(r.get("ramp_up_time_latency", 0)),
            "bus_factor_latency": float(r.get("bus_factor_latency", 0)),
            "performance_claims_latency": float(r.get("performance_claims_latency", 0)),
            "license_latency": float(r.get("license_latency", 0)),
            "dataset_and_code_score_latency": float(r.get("dataset_and_code_score_latency", 0)),
            "dataset_quality_latency": float(r.get("dataset_quality_latency", 0)),
            "code_quality_latency": float(r.get("code_quality_latency", 0)),
            "reproducibility_latency": float(r.get("reproducibility_latency", 0)),
            "reviewedness_latency": float(r.get("reviewedness_latency", 0)),
            "tree_score_latency": float(r.get("tree_score_latency", 0)),
            "size_score_latency": float(r.get("size_score_latency", 0)),
        }
        
        # Construct size_score
        size_val = float(r.get("Size", 0))
        result["size_score"] = {
            "raspberry_pi": size_val,
            "jetson_nano": size_val,
            "desktop_pc": size_val,
            "aws_server": size_val,
        }
        
        return result
        
    except ClientError as e:
        logger.error(f"Failed to get rating from DynamoDB: {e}")
        return None


async def reset_db():
    """Reset DynamoDB table (delete all items)"""
    table = get_table()
    try:
        # Scan and delete is inefficient but sufficient for this scale/usage
        scan = table.scan()
        with table.batch_writer() as batch:
            for each in scan['Items']:
                batch.delete_item(
                    Key={
                        'id': each['id']
                    }
                )
        logger.info("DynamoDB table cleared")
        return True
    except ClientError as e:
        logger.error(f"Failed to reset DynamoDB: {e}")
        raise
