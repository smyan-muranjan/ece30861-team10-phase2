"""
Comprehensive tests for zip_service.py
Targets 80%+ coverage for both local and S3 storage modes
"""

import io
import os
import tarfile
import zipfile
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch, mock_open, call

import pytest

# Import the module to test
from fastapi_app.services import zip_service


# ========== LOCAL STORAGE TESTS ==========

@pytest.fixture
def mock_local_storage(tmp_path):
    """Create a temporary local storage directory with test files"""
    storage_dir = tmp_path / "local_storage"
    storage_dir.mkdir()
    
    # Create test artifact structure
    artifact_dir = storage_dir / "model" / "test-model" / "1.0"
    artifact_dir.mkdir(parents=True)
    
    # Create test files
    (artifact_dir / "model.bin").write_bytes(b"fake model weights" * 1000)
    (artifact_dir / "config.json").write_text('{"version": "1.0"}')
    
    subdir = artifact_dir / "checkpoints"
    subdir.mkdir()
    (subdir / "checkpoint1.bin").write_bytes(b"checkpoint data" * 500)
    
    return storage_dir


@pytest.mark.asyncio
async def test_create_zip_local_storage_success(mock_local_storage):
    """Test successful ZIP creation from local storage"""
    with patch.dict(os.environ, {
        "USE_LOCAL_STORAGE": "true",
        "LOCAL_STORAGE_DIR": str(mock_local_storage)
    }):
        # Reload module to pick up env vars
        import importlib
        importlib.reload(zip_service)
        
        storage_prefix = "model/test-model/1.0"
        zip_key = "zips/test-model-1.0.zip"
        
        result = await zip_service.create_zip_from_storage(storage_prefix, zip_key)
        
        assert result["zip_key"] == zip_key
        assert result["file_count"] == 3
        assert result["zip_size_bytes"] > 0
        assert result["original_size_bytes"] > 0
        assert "compression_time_seconds" in result
        
        # Verify ZIP was created
        zip_path = mock_local_storage / zip_key
        assert zip_path.exists()
        
        # Verify ZIP contents
        with zipfile.ZipFile(zip_path, 'r') as zf:
            names = zf.namelist()
            assert len(names) == 3
            assert "model.bin" in names
            assert "config.json" in names
            assert "checkpoints/checkpoint1.bin" in names


@pytest.mark.asyncio
async def test_create_zip_local_storage_cached(mock_local_storage):
    """Test ZIP creation when file already exists (cache hit)"""
    with patch.dict(os.environ, {
        "USE_LOCAL_STORAGE": "true",
        "LOCAL_STORAGE_DIR": str(mock_local_storage)
    }):
        import importlib
        importlib.reload(zip_service)
        
        storage_prefix = "model/test-model/1.0"
        zip_key = "zips/test-cached.zip"
        
        # Create ZIP first time
        result1 = await zip_service.create_zip_from_storage(storage_prefix, zip_key)
        assert result1.get("cached", False) is not True  # First creation
        
        # Ensure file exists at the expected path (simulate persistence)
        zip_path = mock_local_storage / zip_key
        assert zip_path.exists()
        
        # Create again - should be cached
        result2 = await zip_service.create_zip_from_storage(storage_prefix, zip_key)
        assert result2.get("cached") is True
        assert result2["compression_time_seconds"] == 0.0
        assert result2["file_count"] == 3


@pytest.mark.asyncio
async def test_create_zip_local_storage_empty_directory(tmp_path):
    """Test ZIP creation with empty directory"""
    storage_dir = tmp_path / "empty_storage"
    storage_dir.mkdir()
    
    empty_dir = storage_dir / "empty"
    empty_dir.mkdir()
    
    with patch.dict(os.environ, {
        "USE_LOCAL_STORAGE": "true",
        "LOCAL_STORAGE_DIR": str(storage_dir)
    }):
        import importlib
        importlib.reload(zip_service)
        
        result = await zip_service.create_zip_from_storage("empty", "zips/empty.zip")
        
        assert result["file_count"] == 0
        assert result["zip_size_bytes"] > 0  # ZIP header still exists


@pytest.mark.asyncio
async def test_create_zip_local_storage_missing_source():
    """Test error handling when source directory doesn't exist"""
    # The current implementation of os.walk doesn't raise error on missing dir, just empty
    # So we expect 0 files
    with patch.dict(os.environ, {
        "USE_LOCAL_STORAGE": "true",
        "LOCAL_STORAGE_DIR": "/nonexistent"
    }):
        import importlib
        importlib.reload(zip_service)
        
        result = await zip_service.create_zip_from_storage("missing", "zips/fail.zip")
        assert result["file_count"] == 0


@pytest.mark.asyncio
async def test_create_zip_local_storage_creates_parent_dirs(tmp_path):
    """Test that parent directories for ZIP are created"""
    storage_dir = tmp_path / "storage"
    storage_dir.mkdir()
    
    source_dir = storage_dir / "source"
    source_dir.mkdir()
    (source_dir / "file.txt").write_text("test")
    
    with patch.dict(os.environ, {
        "USE_LOCAL_STORAGE": "true",
        "LOCAL_STORAGE_DIR": str(storage_dir)
    }):
        import importlib
        importlib.reload(zip_service)
        
        # ZIP path with nested directories that don't exist yet
        zip_key = "deep/nested/path/archive.zip"
        result = await zip_service.create_zip_from_storage("source", zip_key)
        
        assert result["zip_key"] == zip_key
        zip_path = storage_dir / zip_key
        assert zip_path.exists()
        assert zip_path.parent.exists()


# ========== S3 STORAGE TESTS ==========

@pytest.fixture
def mock_s3_client():
    """Mock boto3 S3 client"""
    client = MagicMock()
    
    # Mock create_multipart_upload
    client.create_multipart_upload.return_value = {"UploadId": "test-upload-id"}
    
    # Mock upload_part
    client.upload_part.return_value = {"ETag": "test-etag"}
    
    # Mock complete_multipart_upload
    client.complete_multipart_upload.return_value = {}
    
    return client


@pytest.mark.asyncio
async def test_s3_multipart_upload_writer_init(mock_s3_client):
    """Test S3MultipartUploadWriter initialization"""
    with patch.dict(os.environ, {"USE_LOCAL_STORAGE": "false"}):
        import importlib
        importlib.reload(zip_service)
        
        writer = zip_service.S3MultipartUploadWriter(
            mock_s3_client, "test-bucket", "test-key"
        )
        
        assert writer.upload_id == "test-upload-id"
        assert writer.part_number == 1
        assert len(writer.parts) == 0
        assert writer.total_bytes_uploaded == 0
        assert not writer.closed


@pytest.mark.asyncio
async def test_s3_multipart_upload_writer_write_small_data(mock_s3_client):
    """Test writing small amount of data (doesn't trigger flush)"""
    with patch.dict(os.environ, {"USE_LOCAL_STORAGE": "false"}):
        import importlib
        importlib.reload(zip_service)
        
        writer = zip_service.S3MultipartUploadWriter(
            mock_s3_client, "test-bucket", "test-key", min_part_size=10*1024*1024
        )
        
        data = b"small data"
        bytes_written = writer.write(data)
        
        assert bytes_written == len(data)
        assert writer.buffer.tell() == len(data)
        # Should NOT have uploaded yet (below min_part_size)
        assert not mock_s3_client.upload_part.called


@pytest.mark.asyncio
async def test_s3_multipart_upload_writer_write_large_data(mock_s3_client):
    """Test writing data that exceeds min_part_size (triggers flush)"""
    with patch.dict(os.environ, {"USE_LOCAL_STORAGE": "false"}):
        import importlib
        importlib.reload(zip_service)
        
        # Use enough data to trigger the 5MB hardcoded limit in _flush_part
        writer = zip_service.S3MultipartUploadWriter(
            mock_s3_client, "test-bucket", "test-key", min_part_size=1024
        )
        
        # 6MB of data > 5MB limit
        data = b"x" * (6 * 1024 * 1024)
        writer.write(data)
        
        # Should have triggered upload
        assert mock_s3_client.upload_part.called
        assert len(writer.parts) == 1
        assert writer.parts[0]["PartNumber"] == 1


@pytest.mark.asyncio
async def test_s3_multipart_upload_writer_close(mock_s3_client):
    """Test closing the writer completes multipart upload"""
    with patch.dict(os.environ, {"USE_LOCAL_STORAGE": "false"}):
        import importlib
        importlib.reload(zip_service)
        
        writer = zip_service.S3MultipartUploadWriter(
            mock_s3_client, "test-bucket", "test-key"
        )
        
        writer.write(b"test data")
        writer.close()
        
        assert writer.closed
        assert mock_s3_client.complete_multipart_upload.called


@pytest.mark.asyncio
async def test_s3_multipart_upload_writer_close_idempotent(mock_s3_client):
    """Test that closing multiple times is safe"""
    with patch.dict(os.environ, {"USE_LOCAL_STORAGE": "false"}):
        import importlib
        importlib.reload(zip_service)
        
        writer = zip_service.S3MultipartUploadWriter(
            mock_s3_client, "test-bucket", "test-key"
        )
        
        writer.close()
        call_count = mock_s3_client.complete_multipart_upload.call_count
        
        writer.close()  # Close again
        # Should not call complete again
        assert mock_s3_client.complete_multipart_upload.call_count == call_count


@pytest.mark.asyncio
async def test_s3_multipart_upload_writer_write_after_close(mock_s3_client):
    """Test that writing after close raises error"""
    with patch.dict(os.environ, {"USE_LOCAL_STORAGE": "false"}):
        import importlib
        importlib.reload(zip_service)
        
        writer = zip_service.S3MultipartUploadWriter(
            mock_s3_client, "test-bucket", "test-key"
        )
        
        writer.close()
        
        with pytest.raises(ValueError, match="closed file"):
            writer.write(b"data")


@pytest.mark.asyncio
async def test_s3_multipart_upload_writer_abort_on_error(mock_s3_client):
    """Test that upload is aborted on error"""
    mock_s3_client.upload_part.side_effect = Exception("Upload failed")
    
    with patch.dict(os.environ, {"USE_LOCAL_STORAGE": "false"}):
        import importlib
        importlib.reload(zip_service)
        
        writer = zip_service.S3MultipartUploadWriter(
            mock_s3_client, "test-bucket", "test-key", min_part_size=100
        )
        
        with pytest.raises(Exception, match="Upload failed"):
            # Write enough data to trigger >5MB check
            writer.write(b"x" * (6 * 1024 * 1024))
        
        # Abort should be called
        assert mock_s3_client.abort_multipart_upload.called


@pytest.mark.asyncio
async def test_s3_multipart_upload_writer_properties(mock_s3_client):
    """Test writer properties (seekable, readable, writable, tell)"""
    with patch.dict(os.environ, {"USE_LOCAL_STORAGE": "false"}):
        import importlib
        importlib.reload(zip_service)
        
        writer = zip_service.S3MultipartUploadWriter(
            mock_s3_client, "test-bucket", "test-key"
        )
        
        assert writer.writable() is True
        assert writer.readable() is False
        assert writer.seekable() is False
        
        writer.write(b"test")
        assert writer.tell() == 4


@pytest.mark.asyncio
async def test_create_tar_stream_from_s3_success(mock_s3_client):
    """Test successful TAR streaming from S3"""
    with patch.dict(os.environ, {
        "USE_LOCAL_STORAGE": "false",
        "AWS_BUCKET": "test-bucket"
    }):
        import importlib
        importlib.reload(zip_service)
        
        # Mock paginator for list_objects_v2
        paginator = MagicMock()
        mock_s3_client.get_paginator.return_value = paginator
        
        file1_content = b"file1 content"
        file2_content = b"file2 content"
        
        # Mock S3 objects with matching sizes
        paginator.paginate.return_value = [
            {
                "Contents": [
                    {"Key": "prefix/file1.txt", "Size": len(file1_content)},
                    {"Key": "prefix/file2.txt", "Size": len(file2_content)},
                ]
            }
        ]
        
        # Mock get_object for streaming
        mock_body = MagicMock()
        mock_body.read.side_effect = [file1_content, file2_content]
        mock_s3_client.get_object.return_value = {"Body": mock_body}
        
        with patch("fastapi_app.services.zip_service.get_s3_client", return_value=mock_s3_client):
            result = await zip_service.create_tar_stream_from_s3("prefix", "output.tar")
        
        assert result["zip_key"] == "output.tar"
        assert result["file_count"] == 2
        assert result["original_size_bytes"] == len(file1_content) + len(file2_content)


@pytest.mark.asyncio
async def test_create_tar_stream_from_s3_empty(mock_s3_client):
    """Test TAR streaming with no files found"""
    with patch.dict(os.environ, {
        "USE_LOCAL_STORAGE": "false",
        "AWS_BUCKET": "test-bucket"
    }):
        import importlib
        importlib.reload(zip_service)
        
        # Mock empty response
        paginator = MagicMock()
        mock_s3_client.get_paginator.return_value = paginator
        paginator.paginate.return_value = [{}]  # No Contents
        
        with patch("fastapi_app.services.zip_service.get_s3_client", return_value=mock_s3_client):
            with pytest.raises(ValueError, match="No files found"):
                await zip_service.create_tar_stream_from_s3("empty-prefix", "output.tar")


@pytest.mark.asyncio
async def test_create_tar_stream_from_s3_skip_directories(mock_s3_client):
    """Test that directory markers are skipped"""
    with patch.dict(os.environ, {
        "USE_LOCAL_STORAGE": "false",
        "AWS_BUCKET": "test-bucket"
    }):
        import importlib
        importlib.reload(zip_service)
        
        paginator = MagicMock()
        mock_s3_client.get_paginator.return_value = paginator
        
        file_content = b"content"
        # Include directory markers
        paginator.paginate.return_value = [
            {
                "Contents": [
                    {"Key": "prefix/", "Size": 0},  # Directory marker
                    {"Key": "prefix/subdir/", "Size": 0},  # Directory marker
                    {"Key": "prefix/file.txt", "Size": len(file_content)},
                ]
            }
        ]
        
        mock_body = MagicMock()
        mock_body.read.return_value = file_content
        mock_s3_client.get_object.return_value = {"Body": mock_body}
        
        with patch("fastapi_app.services.zip_service.get_s3_client", return_value=mock_s3_client):
            result = await zip_service.create_tar_stream_from_s3("prefix", "output.tar")
        
        # Should only count the file, not directories
        assert result["file_count"] == 1


@pytest.mark.asyncio
async def test_create_zip_from_storage_s3_mode(mock_s3_client):
    """Test create_zip_from_storage in S3 mode delegates to TAR streaming"""
    with patch.dict(os.environ, {
        "USE_LOCAL_STORAGE": "false",
        "AWS_BUCKET": "test-bucket"
    }):
        import importlib
        importlib.reload(zip_service)
        
        paginator = MagicMock()
        mock_s3_client.get_paginator.return_value = paginator
        
        file_content = b"content"
        paginator.paginate.return_value = [
            {"Contents": [{"Key": "prefix/file.txt", "Size": len(file_content)}]}
        ]
        
        mock_body = MagicMock()
        mock_body.read.return_value = file_content
        mock_s3_client.get_object.return_value = {"Body": mock_body}
        
        with patch("fastapi_app.services.zip_service.get_s3_client", return_value=mock_s3_client):
            result = await zip_service.create_zip_from_storage("prefix", "output.zip")
        
        assert result["zip_key"] == "output.zip"


@pytest.mark.asyncio
async def test_legacy_create_zip_from_s3(mock_s3_client):
    """Test legacy function redirects to create_zip_from_storage"""
    with patch.dict(os.environ, {
        "USE_LOCAL_STORAGE": "false",
        "AWS_BUCKET": "test-bucket"
    }):
        import importlib
        importlib.reload(zip_service)
        
        with patch("fastapi_app.services.zip_service.create_zip_from_storage") as mock_create:
            mock_create.return_value = {"zip_key": "test.tar"}
            
            result = await zip_service.create_zip_from_s3("prefix", "test.tar")
            
            mock_create.assert_called_once_with("prefix", "test.tar")
            assert result["zip_key"] == "test.tar"


@pytest.mark.asyncio
async def test_s3_writer_no_parts_uploaded(mock_s3_client):
    """Test handling when no parts were uploaded (empty TAR edge case)"""
    with patch.dict(os.environ, {"USE_LOCAL_STORAGE": "false"}):
        import importlib
        importlib.reload(zip_service)
        
        writer = zip_service.S3MultipartUploadWriter(
            mock_s3_client, "test-bucket", "test-key"
        )
        
        # Close without writing anything
        writer.close()
        
        # Should abort instead of complete
        assert mock_s3_client.abort_multipart_upload.called
        assert not mock_s3_client.complete_multipart_upload.called


@pytest.mark.asyncio  
async def test_s3_writer_init_failure():
    """Test initialization failure when creating multipart upload"""
    mock_client = MagicMock()
    mock_client.create_multipart_upload.side_effect = Exception("Access denied")
    
    with patch.dict(os.environ, {"USE_LOCAL_STORAGE": "false"}):
        import importlib
        importlib.reload(zip_service)
        
        with pytest.raises(Exception, match="Access denied"):
            zip_service.S3MultipartUploadWriter(mock_client, "bucket", "key")


@pytest.mark.asyncio
async def test_get_s3_client():
    """Test get_s3_client function"""
    with patch.dict(os.environ, {
        "USE_LOCAL_STORAGE": "false",
        "AWS_REGION": "us-west-2"
    }):
        import importlib
        importlib.reload(zip_service)
        
        with patch("boto3.client") as mock_boto:
            zip_service.get_s3_client()
            mock_boto.assert_called_once_with("s3", region_name="us-west-2")