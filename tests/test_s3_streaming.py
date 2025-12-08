import io
import os
from unittest.mock import MagicMock, Mock, patch

import pytest

from fastapi_app.services import s3_streaming

# === Fixtures ===

@pytest.fixture
def mock_s3_client_global():
    """Patches the global s3_client used in s3_streaming module"""
    with patch("fastapi_app.services.s3_streaming.s3_client") as mock:
        yield mock

@pytest.fixture
def mock_session_global():
    """Patches the global session used in s3_streaming module"""
    with patch("fastapi_app.services.s3_streaming.session") as mock:
        yield mock

@pytest.fixture
def uploader():
    return s3_streaming.S3StreamUploader("test-bucket")

# === Tests for S3StreamUploader ===

def test_stream_file_to_s3_simple(uploader, mock_s3_client_global):
    """Test simple file streaming"""
    file_content = b"small content"
    stream = io.BytesIO(file_content)
    
    result = uploader.stream_file_to_s3(stream, "key", len(file_content))
    
    assert result["s3_key"] == "key"
    assert result["status"] == "success"
    
    # Verify the global s3_client was used
    mock_s3_client_global.upload_fileobj.assert_called_once()
    args, kwargs = mock_s3_client_global.upload_fileobj.call_args
    assert args[0] == stream
    assert args[1] == "test-bucket"
    assert args[2] == "key"
    assert "Config" in kwargs

def test_stream_url_to_s3_success(uploader, mock_session_global):
    """Test streaming from URL"""
    # Setup mock response
    mock_response = MagicMock()
    mock_response.headers = {"content-length": "100"}
    mock_response.raw = io.BytesIO(b"content")
    
    # Configure session.get to return a context manager that yields the mock response
    mock_session_global.get.return_value.__enter__.return_value = mock_response

    # Patch stream_file_to_s3 to verify handoff
    with patch.object(uploader, "stream_file_to_s3") as mock_stream_file:
        mock_stream_file.return_value = {"s3_key": "key", "status": "success"}
        
        result = uploader.stream_url_to_s3("http://url", "key")
        
        assert result["s3_key"] == "key"
        assert result["size"] == 100
        mock_stream_file.assert_called_with(mock_response.raw, "key", 100)

def test_stream_url_to_s3_failure(uploader, mock_session_global):
    """Test failure during URL streaming"""
    mock_session_global.get.side_effect = Exception("Connection error")
    
    with pytest.raises(Exception) as exc:
        uploader.stream_url_to_s3("http://url", "key")
    # The code re-raises the original exception
    assert "Connection error" in str(exc.value)

# === Tests for GitHub Download ===

def test_download_github_success(mock_s3_client_global, mock_session_global):
    """Test GitHub zip streaming success"""
    # Mock response
    mock_response = MagicMock()
    mock_response.raw = MagicMock()
    mock_session_global.get.return_value.__enter__.return_value = mock_response
    
    # Mock ZipStreamReader to avoid needing real zip binary data
    with patch("fastapi_app.services.s3_streaming.ZipStreamReader") as MockZipReader:
        # Configure the mock reader to yield one file
        mock_reader_instance = MockZipReader.return_value
        mock_file_stream = io.BytesIO(b"file content")
        # yield (filename, stream)
        mock_reader_instance.iter_files.return_value = [("owner-repo/file.txt", mock_file_stream)]
        
        result = s3_streaming.download_github_to_s3_streaming(
            "https://github.com/user/repo", "bucket", "prefix"
        )
        
        assert result["file_count"] == 1
        assert "prefix/file.txt" in result["uploaded_keys"]
        
        # Verify upload called
        mock_s3_client_global.upload_fileobj.assert_called()
        args, _ = mock_s3_client_global.upload_fileobj.call_args
        assert args[1] == "bucket"
        assert args[2] == "prefix/file.txt"

def test_download_github_skip_directories(mock_s3_client_global, mock_session_global):
    """Test that directories in zip are skipped"""
    mock_response = MagicMock()
    mock_session_global.get.return_value.__enter__.return_value = mock_response
    
    with patch("fastapi_app.services.s3_streaming.ZipStreamReader") as MockZipReader:
        mock_reader_instance = MockZipReader.return_value
        mock_stream = MagicMock()
        
        # FIX: Ensure read returns data then empty bytes to break the while loop
        mock_stream.read.side_effect = [b"data", b""]
        
        # First item is a directory, second is a file
        mock_reader_instance.iter_files.return_value = [
            ("owner-repo/folder/", mock_stream), 
            ("owner-repo/file.txt", io.BytesIO(b"data"))
        ]
        
        result = s3_streaming.download_github_to_s3_streaming(
            "https://github.com/user/repo", "bucket", "prefix"
        )
        
        # Only the file should be uploaded
        assert result["file_count"] == 1
        # verify the directory stream was consumed
        assert mock_stream.read.call_count > 0

def test_download_github_upload_error(mock_s3_client_global, mock_session_global):
    """Test handling of upload errors for individual files"""
    mock_response = MagicMock()
    mock_session_global.get.return_value.__enter__.return_value = mock_response
    
    with patch("fastapi_app.services.s3_streaming.ZipStreamReader") as MockZipReader:
        mock_reader_instance = MockZipReader.return_value
        mock_stream = MagicMock()
        # Mock read behavior to act like a stream
        mock_stream.read.side_effect = [b"data", b""] 
        
        mock_reader_instance.iter_files.return_value = [("owner-repo/file.txt", mock_stream)]
        
        # Make upload fail
        mock_s3_client_global.upload_fileobj.side_effect = Exception("S3 Error")
        
        result = s3_streaming.download_github_to_s3_streaming(
            "https://github.com/user/repo", "bucket", "prefix"
        )
        
        # Should finish but with 0 successful uploads
        assert result["file_count"] == 0
        # Should try to consume the rest of the stream
        assert mock_stream.read.call_count > 0

# === Tests for HuggingFace Download ===

def test_download_hf_success(mock_s3_client_global, mock_session_global):
    """Test HF download success"""
    # Mock dependencies
    with patch.dict("sys.modules", {"huggingface_hub": MagicMock()}):
        with patch("huggingface_hub.list_repo_files") as mock_list, \
             patch("huggingface_hub.hf_hub_url") as mock_url, \
             patch("fastapi_app.services.s3_streaming.S3StreamUploader") as MockUploader:
            
            # Setup HF mocks
            mock_list.return_value = ["model.bin", "config.json"]
            mock_url.side_effect = lambda repo_id, filename, repo_type: f"http://hf.co/{filename}"
            
            # Setup Session Mock for file size calls
            mock_response = MagicMock()
            mock_response.headers = {"content-length": "500"}
            mock_response.raw = MagicMock()
            mock_session_global.get.return_value.__enter__.return_value = mock_response
            
            # Setup Uploader Mock
            uploader_instance = MockUploader.return_value
            uploader_instance.stream_file_to_s3.return_value = {"s3_key": "k", "status": "success"}
            
            result = s3_streaming.download_huggingface_to_s3_streaming(
                "bert", "bucket", "prefix"
            )
            
            assert result["file_count"] == 2
            # 500 bytes * 2 files
            assert result["total_size_bytes"] == 1000
            
            # Verify stream_file_to_s3 called (NOT stream_url_to_s3)
            assert uploader_instance.stream_file_to_s3.call_count == 2

def test_download_hf_missing_library():
    """Test behavior when huggingface_hub is missing"""
    with patch.dict("sys.modules", {"huggingface_hub": None}):
        # Mocking Import to fail
        with patch("builtins.__import__", side_effect=ImportError):
             with pytest.raises(Exception) as exc:
                 s3_streaming.download_huggingface_to_s3_streaming("r", "b", "p")
             # The error message in the code is generic
             assert "huggingface_hub is required" in str(exc.value)

def test_download_hf_upload_failure(mock_session_global):
    """Test HF download with partial failures"""
    with patch.dict("sys.modules", {"huggingface_hub": MagicMock()}):
        with patch("huggingface_hub.list_repo_files") as mock_list, \
             patch("huggingface_hub.hf_hub_url") as mock_url, \
             patch("fastapi_app.services.s3_streaming.S3StreamUploader") as MockUploader:
            
            mock_list.return_value = ["file1", "file2"]
            
            mock_response = MagicMock()
            mock_response.headers = {"content-length": "100"}
            mock_session_global.get.return_value.__enter__.return_value = mock_response
            
            uploader = MockUploader.return_value
            # First file fails, second succeeds
            uploader.stream_file_to_s3.side_effect = [Exception("Upload Error"), {}]
            
            result = s3_streaming.download_huggingface_to_s3_streaming(
                "r", "b", "p")
            
            # 1 succeeded
            assert result["file_count"] == 1
            assert result["total_size_bytes"] == 100

# === Tests for Kaggle Download ===

def test_download_kaggle_success(mock_s3_client_global, mock_session_global):
    """Test Kaggle download success"""
    mock_response = MagicMock()
    mock_session_global.get.return_value.__enter__.return_value = mock_response

    # Mock Credentials
    with patch.dict(os.environ, {"KAGGLE_USERNAME": "user", "KAGGLE_KEY": "key"}):
        with patch("fastapi_app.services.s3_streaming.ZipStreamReader") as MockZipReader:
            mock_reader = MockZipReader.return_value
            mock_reader.iter_files.return_value = [("dataset.csv", io.BytesIO(b"csv data"))]
            
            result = s3_streaming.download_kaggle_to_s3_streaming("dataset", "bucket", "prefix")
            
            assert result["file_count"] == 1
            assert "prefix/dataset.csv" in result["uploaded_keys"]
            
            mock_s3_client_global.upload_fileobj.assert_called()

def test_download_kaggle_no_creds():
    """Test Kaggle failure without credentials"""
    # Ensure env vars are unset and file doesn't exist
    with patch.dict(os.environ, {}, clear=True), \
         patch("os.path.exists", return_value=False):
        
        with pytest.raises(Exception) as exc:
            s3_streaming.download_kaggle_to_s3_streaming("d", "b", "p")
        assert "Kaggle credentials not found" in str(exc.value)