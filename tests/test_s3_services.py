from unittest.mock import MagicMock, patch

import pytest
from botocore.exceptions import ClientError

from fastapi_app.services import s3_service

# === S3 Service Tests (s3_service.py) ===

@pytest.fixture
def mock_s3_client():
    with patch("fastapi_app.services.s3_service.get_s3_client") as mock:
        client = MagicMock()
        mock.return_value = client
        yield client

def test_generate_presigned_download_url(mock_s3_client):
    mock_s3_client.generate_presigned_url.return_value = "http://presigned-url"
    
    url = s3_service.generate_presigned_download_url("test.zip")
    
    assert url == "http://presigned-url"
    mock_s3_client.generate_presigned_url.assert_called_with(
        "get_object",
        Params={"Bucket": s3_service.S3_BUCKET, "Key": "test.zip"},
        ExpiresIn=3600
    )

def test_generate_presigned_url_error(mock_s3_client):
    mock_s3_client.generate_presigned_url.side_effect = ClientError({}, "GeneratePresignedUrl")
    
    with pytest.raises(ClientError):
        s3_service.generate_presigned_download_url("test.zip")

@pytest.mark.asyncio
async def test_check_s3_object_exists_true(mock_s3_client):
    mock_s3_client.head_object.return_value = {}
    exists = await s3_service.check_s3_object_exists("key")
    assert exists is True

@pytest.mark.asyncio
async def test_check_s3_object_exists_false(mock_s3_client):
    error_response = {"Error": {"Code": "404"}}
    mock_s3_client.head_object.side_effect = ClientError(error_response, "HeadObject")
    
    exists = await s3_service.check_s3_object_exists("key")
    assert exists is False

@pytest.mark.asyncio
async def test_check_s3_object_exists_other_error(mock_s3_client):
    error_response = {"Error": {"Code": "500"}}
    mock_s3_client.head_object.side_effect = ClientError(error_response, "HeadObject")
    
    with pytest.raises(ClientError):
        await s3_service.check_s3_object_exists("key")

@pytest.mark.asyncio
async def test_get_s3_object_size_success(mock_s3_client):
    mock_s3_client.head_object.return_value = {"ContentLength": 1024}
    size = await s3_service.get_s3_object_size("key")
    assert size == 1024

@pytest.mark.asyncio
async def test_get_s3_object_size_not_found(mock_s3_client):
    error_response = {"Error": {"Code": "404"}}
    mock_s3_client.head_object.side_effect = ClientError(error_response, "HeadObject")
    
    size = await s3_service.get_s3_object_size("key")
    assert size is None

@pytest.mark.asyncio
async def test_list_s3_objects_pagination(mock_s3_client):
    paginator = MagicMock()
    mock_s3_client.get_paginator.return_value = paginator
    
    # Mock two pages of results
    paginator.paginate.return_value = [
        {"Contents": [{"Key": "a", "Size": 10}]},
        {"Contents": [{"Key": "b", "Size": 20}]}
    ]
    
    results = await s3_service.list_s3_objects("prefix")
    assert len(results) == 2
    assert results[0]["Key"] == "a"
    assert results[1]["Key"] == "b"

@pytest.mark.asyncio
async def test_list_s3_objects_error(mock_s3_client):
    mock_s3_client.get_paginator.side_effect = ClientError({}, "ListObjectsV2")
    
    with pytest.raises(ClientError):
        await s3_service.list_s3_objects("prefix")

@pytest.mark.asyncio
async def test_delete_s3_objects_success(mock_s3_client):
    mock_s3_client.delete_objects.return_value = {"Deleted": [{"Key": "a"}, {"Key": "b"}]}
    
    count = await s3_service.delete_s3_objects(["a", "b"])
    assert count == 2
    mock_s3_client.delete_objects.assert_called()

@pytest.mark.asyncio
async def test_delete_s3_objects_empty(mock_s3_client):
    count = await s3_service.delete_s3_objects([])
    assert count == 0
    mock_s3_client.delete_objects.assert_not_called()

@pytest.mark.asyncio
async def test_calculate_prefix_size(mock_s3_client):
    # Reuse list logic via mock
    with patch("fastapi_app.services.s3_service.list_s3_objects") as mock_list:
        mock_list.return_value = [
            {"Key": "file1", "Size": 100},
            {"Key": "file2", "Size": 200}
        ]
        
        result = await s3_service.calculate_prefix_size("prefix")
        
        assert result["total_bytes"] == 300
        assert result["file_count"] == 2
        assert len(result["files"]) == 2