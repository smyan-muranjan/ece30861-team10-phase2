"""
Extended tests for storage_adapter.py to improve coverage
"""

import os
from unittest.mock import MagicMock, Mock, patch

import pytest

from fastapi_app.services import storage_adapter


class TestStorageAdapterLocal:
    """Test storage adapter in local mode"""

    @pytest.fixture(autouse=True)
    def setup_local_mode(self, monkeypatch):
        """Force local storage mode for these tests"""
        monkeypatch.setenv("USE_LOCAL_STORAGE", "true")
        import importlib
        importlib.reload(storage_adapter)

    def test_save_to_storage_local(self, tmp_path):
        """Test saving file in local mode"""
        # Patch the LOCAL_STORAGE_DIR in the local_storage_service module where it is defined
        with patch("fastapi_app.services.local_storage_service.LOCAL_STORAGE_DIR", str(tmp_path)):
            test_key = "test/file.txt"
            test_content = b"test content"
            
            storage_adapter.save_to_storage(test_key, test_content)
            
            # Verify file was created
            file_path = tmp_path / "test" / "file.txt"
            assert file_path.exists()
            assert file_path.read_bytes() == test_content

    def test_get_from_storage_local(self, tmp_path):
        """Test retrieving file in local mode"""
        with patch("fastapi_app.services.local_storage_service.LOCAL_STORAGE_DIR", str(tmp_path)):
            # Create test file
            test_dir = tmp_path / "test"
            test_dir.mkdir()
            test_file = test_dir / "file.txt"
            test_content = b"test content"
            test_file.write_bytes(test_content)
            
            # Retrieve it
            result = storage_adapter.get_from_storage("test/file.txt")
            assert result == test_content

    def test_delete_from_storage_local(self, tmp_path):
        """Test deleting file in local mode"""
        with patch("fastapi_app.services.local_storage_service.LOCAL_STORAGE_DIR", str(tmp_path)):
            # Create test file
            test_dir = tmp_path / "test"
            test_dir.mkdir()
            test_file = test_dir / "file.txt"
            test_file.write_bytes(b"test")
            
            # Delete it
            storage_adapter.delete_from_storage("test/file.txt")
            assert not test_file.exists()

    @pytest.mark.asyncio
    async def test_list_objects_local(self, tmp_path):
        """Test listing objects in local mode"""
        with patch("fastapi_app.services.local_storage_service.LOCAL_STORAGE_DIR", str(tmp_path)):
            # Create test files
            test_dir = tmp_path / "prefix"
            test_dir.mkdir()
            (test_dir / "file1.txt").write_bytes(b"test1")
            (test_dir / "file2.txt").write_bytes(b"test2")
            
            # List objects
            result = await storage_adapter.list_objects("prefix/")
            
            assert isinstance(result, list)
            assert len(result) >= 2
            # Should return S3-like format
            assert all("Key" in obj for obj in result)

    @pytest.mark.asyncio
    async def test_delete_objects_local(self, tmp_path):
        """Test deleting multiple objects in local mode"""
        with patch("fastapi_app.services.local_storage_service.LOCAL_STORAGE_DIR", str(tmp_path)):
            # Create test files
            test_dir = tmp_path / "prefix"
            test_dir.mkdir()
            (test_dir / "file1.txt").write_bytes(b"test1")
            (test_dir / "file2.txt").write_bytes(b"test2")
            
            # Delete prefix
            count = await storage_adapter.delete_objects("prefix/")
            
            assert isinstance(count, int)
            assert not test_dir.exists() or len(list(test_dir.iterdir())) == 0

    @pytest.mark.asyncio
    async def test_calculate_size_local(self, tmp_path):
        """Test calculating size in local mode"""
        with patch("fastapi_app.services.local_storage_service.LOCAL_STORAGE_DIR", str(tmp_path)):
            # Create test files
            test_dir = tmp_path / "prefix"
            test_dir.mkdir()
            (test_dir / "file1.txt").write_bytes(b"12345")  # 5 bytes
            (test_dir / "file2.txt").write_bytes(b"1234567890")  # 10 bytes
            
            # Calculate size
            size = await storage_adapter.calculate_size("prefix/")
            
            assert isinstance(size, int)
            assert size >= 15  # At least 15 bytes

    def test_object_exists_local(self, tmp_path):
        """Test checking object existence in local mode"""
        with patch("fastapi_app.services.local_storage_service.LOCAL_STORAGE_DIR", str(tmp_path)):
            # Create test file
            test_dir = tmp_path / "test"
            test_dir.mkdir()
            test_file = test_dir / "exists.txt"
            test_file.write_bytes(b"test")
            
            # Check existence
            assert storage_adapter.object_exists("test/exists.txt") is True
            assert storage_adapter.object_exists("test/nonexistent.txt") is False

    def test_generate_download_url_local(self, tmp_path):
        """Test generating download URL in local mode"""
        with patch("fastapi_app.services.local_storage_service.LOCAL_STORAGE_DIR", str(tmp_path)):
            url = storage_adapter.generate_download_url("test/file.txt", expiration=3600)
            
            assert isinstance(url, str)
            assert len(url) > 0


class TestStorageAdapterS3:
    """Test storage adapter in S3 mode"""

    @pytest.fixture(autouse=True)
    def setup_s3_mode(self, monkeypatch):
        """Force S3 storage mode for these tests"""
        monkeypatch.setenv("USE_LOCAL_STORAGE", "false")
        monkeypatch.setenv("AWS_BUCKET", "test-bucket")
        monkeypatch.setenv("AWS_REGION", "us-east-1")
        import importlib
        importlib.reload(storage_adapter)
        
        # Ensure s3_service is also reloaded to pick up env vars
        from fastapi_app.services import s3_service
        importlib.reload(s3_service)

    @pytest.fixture
    def mock_s3_client(self):
        """Mock boto3 S3 client"""
        s3_mock = Mock()
        s3_mock.put_object.return_value = {'ETag': 'test-etag'}
        s3_mock.get_object.return_value = {
            'Body': Mock(read=lambda: b'test content')
        }
        s3_mock.delete_object.return_value = {}
        s3_mock.head_object.return_value = {'ContentLength': 100}
        
        # Patch boto3.client in s3_service for indirect calls (list_objects, etc.)
        with patch('fastapi_app.services.s3_service.boto3.client') as mock_s3_factory:
            mock_s3_factory.return_value = s3_mock
            
            # Patch boto3.client in storage_adapter for direct calls (save_to_storage, etc.)
            with patch('fastapi_app.services.storage_adapter.boto3.client') as mock_storage_factory:
                mock_storage_factory.return_value = s3_mock
                yield s3_mock

    def test_save_to_storage_s3(self, mock_s3_client):
        """Test saving file in S3 mode"""
        storage_adapter.save_to_storage("test/file.txt", b"test content")
        
        mock_s3_client.put_object.assert_called_once()
        call_args = mock_s3_client.put_object.call_args
        assert call_args[1]['Key'] == "test/file.txt"
        assert call_args[1]['Body'] == b"test content"

    def test_get_from_storage_s3(self, mock_s3_client):
        """Test retrieving file in S3 mode"""
        result = storage_adapter.get_from_storage("test/file.txt")
        
        assert result == b"test content"
        mock_s3_client.get_object.assert_called_once()

    def test_delete_from_storage_s3(self, mock_s3_client):
        """Test deleting file in S3 mode"""
        storage_adapter.delete_from_storage("test/file.txt")
        
        mock_s3_client.delete_object.assert_called_once()
        call_args = mock_s3_client.delete_object.call_args
        assert call_args[1]['Key'] == "test/file.txt"

    def test_object_exists_s3_true(self, mock_s3_client):
        """Test checking object existence in S3 mode - exists"""
        result = storage_adapter.object_exists("test/file.txt")
        
        assert result is True
        mock_s3_client.head_object.assert_called_once()

    def test_object_exists_s3_false(self, mock_s3_client):
        """Test checking object existence in S3 mode - does not exist"""
        mock_s3_client.head_object.side_effect = Exception("Not found")
        
        result = storage_adapter.object_exists("test/nonexistent.txt")
        
        assert result is False

    @pytest.mark.asyncio
    async def test_list_objects_s3(self, mock_s3_client):
        """Test listing objects in S3 mode"""
        with patch('fastapi_app.services.s3_service.list_s3_objects') as mock_list:
            mock_list.return_value = [
                {"Key": "prefix/file1.txt"},
                {"Key": "prefix/file2.txt"}
            ]
            
            result = await storage_adapter.list_objects("prefix/")
            
            assert isinstance(result, list)
            assert len(result) == 2
            assert all("Key" in obj for obj in result)

    @pytest.mark.asyncio
    async def test_delete_objects_s3(self, mock_s3_client):
        """Test deleting multiple objects in S3 mode"""
        with patch('fastapi_app.services.s3_service.list_s3_objects') as mock_list:
            with patch('fastapi_app.services.s3_service.delete_s3_objects') as mock_delete:
                mock_list.return_value = [
                    {"Key": "prefix/file1.txt"},
                    {"Key": "prefix/file2.txt"}
                ]
                mock_delete.return_value = 2
                
                count = await storage_adapter.delete_objects("prefix/")
                
                assert count == 2
                mock_delete.assert_called_once()

    @pytest.mark.asyncio
    async def test_delete_objects_s3_empty(self, mock_s3_client):
        """Test deleting objects when prefix is empty"""
        with patch('fastapi_app.services.s3_service.list_s3_objects') as mock_list:
            mock_list.return_value = []
            
            count = await storage_adapter.delete_objects("empty/prefix/")
            
            assert count == 0

    @pytest.mark.asyncio
    async def test_calculate_size_s3(self, mock_s3_client):
        """Test calculating size in S3 mode"""
        with patch('fastapi_app.services.s3_service.calculate_prefix_size') as mock_calc:
            mock_calc.return_value = {"total_bytes": 12345}
            
            size = await storage_adapter.calculate_size("prefix/")
            
            assert size == 12345

    @pytest.mark.asyncio
    async def test_calculate_size_s3_missing_key(self, mock_s3_client):
        """Test calculating size when total_bytes is missing"""
        with patch('fastapi_app.services.s3_service.calculate_prefix_size') as mock_calc:
            mock_calc.return_value = {}  # Missing total_bytes key
            
            size = await storage_adapter.calculate_size("prefix/")
            
            assert size == 0  # Should default to 0

    def test_generate_download_url_s3(self, mock_s3_client):
        """Test generating download URL in S3 mode"""
        with patch('fastapi_app.services.s3_service.generate_presigned_download_url') as mock_gen:
            mock_gen.return_value = "https://s3.amazonaws.com/bucket/key?signature=abc"
            
            url = storage_adapter.generate_download_url("test/file.txt", expiration=7200)
            
            assert isinstance(url, str)
            assert url.startswith("https://")
            mock_gen.assert_called_once_with("test/file.txt", 7200)


class TestStorageAdapterConfig:
    """Test storage adapter configuration"""

    def test_storage_mode_local(self, monkeypatch):
        """Test STORAGE_MODE constant in local mode"""
        monkeypatch.setenv("USE_LOCAL_STORAGE", "true")
        import importlib
        importlib.reload(storage_adapter)
        
        assert storage_adapter.STORAGE_MODE == "local"

    def test_storage_mode_s3(self, monkeypatch):
        """Test STORAGE_MODE constant in S3 mode"""
        monkeypatch.setenv("USE_LOCAL_STORAGE", "false")
        import importlib
        importlib.reload(storage_adapter)
        
        assert storage_adapter.STORAGE_MODE == "s3"

    def test_storage_location_local(self, monkeypatch):
        """Test STORAGE_LOCATION in local mode"""
        monkeypatch.setenv("USE_LOCAL_STORAGE", "true")
        monkeypatch.setenv("LOCAL_STORAGE_DIR", "/custom/path")
        import importlib
        importlib.reload(storage_adapter)
        
        assert "/custom/path" in storage_adapter.STORAGE_LOCATION

    def test_storage_location_s3(self, monkeypatch):
        """Test STORAGE_LOCATION in S3 mode"""
        monkeypatch.setenv("USE_LOCAL_STORAGE", "false")
        monkeypatch.setenv("AWS_BUCKET", "my-bucket")
        import importlib
        importlib.reload(storage_adapter)
        
        assert "s3://" in storage_adapter.STORAGE_LOCATION
        assert "my-bucket" in storage_adapter.STORAGE_LOCATION