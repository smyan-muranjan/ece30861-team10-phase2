"""
Tests for fastapi_app/db_dynamo.py
Uses moto to mock DynamoDB.
"""

import os
import pytest
import boto3
from moto import mock_aws
from botocore.exceptions import ClientError
from unittest.mock import patch, MagicMock
from fastapi_app import db_dynamo

# Setup dummy AWS credentials for moto
os.environ["AWS_ACCESS_KEY_ID"] = "testing"
os.environ["AWS_SECRET_ACCESS_KEY"] = "testing"
os.environ["AWS_SECURITY_TOKEN"] = "testing"
os.environ["AWS_SESSION_TOKEN"] = "testing"
os.environ["AWS_REGION"] = "us-east-1"

@pytest.fixture
def dynamodb_setup():
    """Mock DynamoDB and initialize the table"""
    with mock_aws():
        # Patch the constant in the module to ensure consistent table name
        with patch("fastapi_app.db_dynamo.DYNAMODB_TABLE", "test-table"):
            # Reset the global resource in db_dynamo to ensure we get the mocked one
            db_dynamo._dynamodb_resource = None
            # Initialize table
            db_dynamo.init_dynamodb()
            yield
            db_dynamo._dynamodb_resource = None

@pytest.mark.asyncio
async def test_init_dynamodb_idempotency(dynamodb_setup):
    """Test that init_dynamodb handles existing table gracefully"""
    # Ensure we are using the patched table name context
    with patch("fastapi_app.db_dynamo.DYNAMODB_TABLE", "test-table"):
        # Table already created by fixture. Call again to trigger ResourceInUseException path
        db_dynamo.init_dynamodb()
        
        table = db_dynamo.get_table()
        assert table.name == "test-table"
        # Verify it is active
        assert table.table_status == "ACTIVE"

def test_init_dynamodb_error():
    """Test error handling in init_dynamodb"""
    with mock_aws():
        db_dynamo._dynamodb_resource = None
        with patch("fastapi_app.db_dynamo.get_dynamodb_resource") as mock_res:
            mock_dynamo = MagicMock()
            mock_res.return_value = mock_dynamo
            
            # Simulate a generic ClientError (not ResourceInUseException)
            error = ClientError(
                {"Error": {"Code": "InternalError", "Message": "Fail"}}, 
                "create_table"
            )
            mock_dynamo.create_table.side_effect = error
            
            with pytest.raises(ClientError):
                db_dynamo.init_dynamodb()

@pytest.mark.asyncio
async def test_create_and_get_artifact(dynamodb_setup):
    """Test creating an artifact and retrieving it by ID"""
    with patch("fastapi_app.db_dynamo.DYNAMODB_TABLE", "test-table"):
        artifact_id = await db_dynamo.create_artifact(
            url="http://test.com",
            category="model",
            name="test-artifact",
            version="1.0",
            s3_prefix="s3://bucket/prefix",
            zip_key="key.zip"
        )
        
        assert isinstance(artifact_id, int)

        # Retrieve
        artifact = await db_dynamo.get_artifact_by_id(artifact_id)
        assert artifact is not None
        assert artifact["id"] == artifact_id
        assert artifact["name"] == "test-artifact"
        assert artifact["type"] == "model"
        assert artifact["s3_prefix"] == "s3://bucket/prefix"
        # Check timestamps exist (converted to string in get_artifact_by_id)
        assert "created_at" in artifact
        assert "updated_at" in artifact

@pytest.mark.asyncio
async def test_get_artifact_not_found(dynamodb_setup):
    """Test getting a non-existent artifact"""
    with patch("fastapi_app.db_dynamo.DYNAMODB_TABLE", "test-table"):
        result = await db_dynamo.get_artifact_by_id(999999)
        assert result is None

@pytest.mark.asyncio
async def test_check_artifact_exists(dynamodb_setup):
    """Test check_artifact_exists logic"""
    with patch("fastapi_app.db_dynamo.DYNAMODB_TABLE", "test-table"):
        await db_dynamo.create_artifact(
            url="http://exists.com",
            category="dataset",
            name="existing-data",
            version="1.0"
        )

        # Should find it (case insensitive check in creation puts 'dataset')
        exists_id = await db_dynamo.check_artifact_exists("existing-data", "1.0", "dataset")
        assert exists_id is not None

        # Should not find mismatch
        not_exists = await db_dynamo.check_artifact_exists("other", "1.0", "dataset")
        assert not_exists is None

@pytest.mark.asyncio
async def test_search_artifacts(dynamodb_setup):
    """Test searching with filters and pagination"""
    with patch("fastapi_app.db_dynamo.DYNAMODB_TABLE", "test-table"):
        # Create a few artifacts
        with patch("time.time") as mock_time:
            # Use mocking time to ensure sort order (created_at desc)
            mock_time.return_value = 1000.0
            await db_dynamo.create_artifact("u1", "model", "oldest", "1.0")
            
            mock_time.return_value = 2000.0
            await db_dynamo.create_artifact("u2", "dataset", "middle", "1.0")
            
            mock_time.return_value = 3000.0
            await db_dynamo.create_artifact("u3", "model", "newest", "1.0")

        # 1. Search all (name="*")
        results, count = await db_dynamo.search_artifacts(name="*")
        assert count == 3
        assert len(results) == 3
        # Check sorting (reverse created_at)
        assert results[0]["name"] == "newest"
        assert results[2]["name"] == "oldest"

        # 2. Filter by name
        results, count = await db_dynamo.search_artifacts(name="middle")
        assert count == 1
        assert results[0]["name"] == "middle"

        # 3. Filter by type
        results, count = await db_dynamo.search_artifacts(types=["model"])
        assert count == 2
        names = [r["name"] for r in results]
        assert "newest" in names
        assert "oldest" in names
        assert "middle" not in names

        # 4. Pagination
        # Get first page of size 1
        results, count = await db_dynamo.search_artifacts(name="*", limit=1, offset=0)
        assert len(results) == 1
        assert results[0]["name"] == "newest" # First one
        assert count == 3 # Total count in scan

@pytest.mark.asyncio
async def test_update_artifact(dynamodb_setup):
    """Test updating artifact details"""
    with patch("fastapi_app.db_dynamo.DYNAMODB_TABLE", "test-table"):
        aid = await db_dynamo.create_artifact("orig_url", "model", "test", "1.0")
        
        success = await db_dynamo.update_artifact(aid, "new_url", "new_prefix", "new_key")
        assert success is True

        art = await db_dynamo.get_artifact_by_id(aid)
        assert art["url"] == "new_url"
        assert art["s3_prefix"] == "new_prefix"
        assert art["zip_key"] == "new_key"

@pytest.mark.asyncio
async def test_delete_artifact(dynamodb_setup):
    """Test deleting an artifact"""
    with patch("fastapi_app.db_dynamo.DYNAMODB_TABLE", "test-table"):
        aid = await db_dynamo.create_artifact("url", "model", "test", "1.0")
        
        success = await db_dynamo.delete_artifact(aid)
        assert success is True

        art = await db_dynamo.get_artifact_by_id(aid)
        assert art is None

@pytest.mark.asyncio
async def test_rating_system(dynamodb_setup):
    """Test saving and retrieving ratings"""
    with patch("fastapi_app.db_dynamo.DYNAMODB_TABLE", "test-table"):
        aid = await db_dynamo.create_artifact("url", "model", "test", "1.0")
        
        scores = {
            "RampUpTime": 0.5,
            "BusFactor": 0.8,
            "Size": 0.9, # Used for size_score construction
            "net_score_latency": 0.1
        }
        
        await db_dynamo.save_rating(aid, scores, 0.75, "test-name", "model")
        
        rating = await db_dynamo.get_rating(aid)
        assert rating is not None
        assert rating["net_score"] == 0.75
        assert rating["name"] == "test-name"
        assert rating["ramp_up_time"] == 0.5
        
        # Check size score reconstruction
        assert rating["size_score"]["raspberry_pi"] == 0.9
        assert rating["size_score"]["aws_server"] == 0.9

@pytest.mark.asyncio
async def test_get_rating_none(dynamodb_setup):
    """Test getting rating for artifact that has none"""
    with patch("fastapi_app.db_dynamo.DYNAMODB_TABLE", "test-table"):
        aid = await db_dynamo.create_artifact("url", "model", "test", "1.0")
        # No save_rating called
        rating = await db_dynamo.get_rating(aid)
        assert rating is None

@pytest.mark.asyncio
async def test_reset_db(dynamodb_setup):
    """Test resetting the database"""
    with patch("fastapi_app.db_dynamo.DYNAMODB_TABLE", "test-table"):
        await db_dynamo.create_artifact("1", "model", "1", "1")
        await db_dynamo.create_artifact("2", "model", "2", "1")
        
        table = db_dynamo.get_table()
        assert table.scan()["Count"] == 2
        
        await db_dynamo.reset_db()
        
        assert table.scan()["Count"] == 0

@pytest.mark.asyncio
async def test_db_dynamo_errors(dynamodb_setup):
    """Test exception handling for DynamoDB operations"""
    
    # Mock the table object to raise ClientError
    with patch("fastapi_app.db_dynamo.get_table") as mock_get_table:
        mock_table = MagicMock()
        mock_get_table.return_value = mock_table
        
        # Create a generic ClientError
        error = ClientError({"Error": {"Code": "ValidationException", "Message": "Bad"}}, "op")
        
        # 1. Error in create_artifact
        mock_table.put_item.side_effect = error
        with pytest.raises(ClientError):
            await db_dynamo.create_artifact("u", "c", "n", "v")
            
        # 2. Error in get_artifact_by_id
        mock_table.get_item.side_effect = error
        with pytest.raises(ClientError):
            await db_dynamo.get_artifact_by_id(1)
            
        # 3. Error in check_artifact_exists (scan)
        mock_table.scan.side_effect = error
        with pytest.raises(ClientError):
            await db_dynamo.check_artifact_exists("n", "v", "t")
            
        # 4. Error in search_artifacts
        with pytest.raises(ClientError):
            await db_dynamo.search_artifacts("name")
            
        # 5. Error in update_artifact (returns False, logs error)
        mock_table.update_item.side_effect = error
        res = await db_dynamo.update_artifact(1, "u")
        assert res is False
        
        # 6. Error in delete_artifact (returns False, logs error)
        mock_table.delete_item.side_effect = error
        res = await db_dynamo.delete_artifact(1)
        assert res is False
        
        # 7. Error in save_rating
        mock_table.update_item.side_effect = error
        with pytest.raises(ClientError):
            await db_dynamo.save_rating(1, {}, 0.5)
            
        # 8. Error in get_rating (returns None)
        mock_table.get_item.side_effect = error
        res = await db_dynamo.get_rating(1)
        assert res is None
        
        # 9. Error in reset_db
        mock_table.scan.side_effect = error
        with pytest.raises(ClientError):
            await db_dynamo.reset_db()