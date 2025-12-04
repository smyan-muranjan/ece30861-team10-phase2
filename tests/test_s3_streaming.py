import os
import io
import pytest
from unittest.mock import patch, MagicMock, mock_open, ANY, Mock
from fastapi_app.services import s3_streaming

# === Fixtures ===

@pytest.fixture
def mock_boto3():
    with patch("fastapi_app.services.s3_streaming.boto3") as mock:
        client = MagicMock()
        mock.client.return_value = client
        yield client

@pytest.fixture
def mock_s3_client():
    with patch('boto3.client') as mock_client:
        s3_mock = Mock()
        s3_mock.put_object.return_value = {'ETag': 'test-etag'}
        s3_mock.create_multipart_upload.return_value = {'UploadId': 'test-upload'}
        mock_client.return_value = s3_mock
        yield s3_mock

@pytest.fixture
def uploader(mock_boto3):
    return s3_streaming.S3StreamUploader("test-bucket")

# === Tests for S3StreamUploader ===

def test_stream_file_to_s3_simple(uploader):
    # Small file (< 5MB) -> simple upload
    file_content = b"small content"
    stream = io.BytesIO(file_content)
    
    result = uploader.stream_file_to_s3(stream, "key", len(file_content))
    
    assert result["upload_type"] == "simple"
    uploader.s3_client.upload_fileobj.assert_called_once()

def test_stream_file_to_s3_multipart(uploader):
    # Large file -> multipart upload
    # Mock chunks
    chunk_size = uploader.chunk_size
    large_content = b"a" * (chunk_size + 100) # 1 full chunk + 1 partial
    stream = io.BytesIO(large_content)
    
    # Setup S3 responses
    uploader.s3_client.create_multipart_upload.return_value = {"UploadId": "uid"}
    uploader.s3_client.upload_part.return_value = {"ETag": "etag"}
    
    result = uploader.stream_file_to_s3(stream, "key", len(large_content))
    
    assert result["upload_type"] == "multipart"
    assert result["parts"] == 2 # 2 parts uploaded
    
    # Verify calls
    uploader.s3_client.create_multipart_upload.assert_called()
    assert uploader.s3_client.upload_part.call_count == 2
    uploader.s3_client.complete_multipart_upload.assert_called()

def test_stream_file_to_s3_multipart_failure(uploader):
    # Simulate failure during upload part
    stream = io.BytesIO(b"data" * 1024 * 1024) # Big enough to start reading
    uploader.s3_client.create_multipart_upload.return_value = {"UploadId": "uid"}
    uploader.s3_client.upload_part.side_effect = Exception("Upload Failed")
    
    with pytest.raises(Exception) as exc:
        uploader.stream_file_to_s3(stream, "key", 10 * 1024 * 1024)
        
    assert "Upload Failed" in str(exc.value)
    uploader.s3_client.abort_multipart_upload.assert_called()

def test_stream_url_to_s3_success(uploader):
    with patch("fastapi_app.services.s3_streaming.requests.get") as mock_get:
        mock_response = MagicMock()
        mock_response.headers = {"content-length": "100"}
        mock_response.raw = io.BytesIO(b"content")
        mock_get.return_value = mock_response
        
        # Patch internal method to verify handoff
        with patch.object(uploader, "stream_file_to_s3") as mock_stream_file:
            mock_stream_file.return_value = {"status": "ok"}
            
            result = uploader.stream_url_to_s3("http://url", "key")
            
            assert result["status"] == "ok"
            mock_stream_file.assert_called_with(mock_response.raw, "key", 100)

# === Tests for GitHub Download ===

def test_download_github_success(mock_boto3):
    # Mock temp dir, git clone, and file walk
    with patch("tempfile.TemporaryDirectory") as mock_temp, \
         patch("subprocess.run") as mock_run, \
         patch("os.walk") as mock_walk, \
         patch("os.path.getsize") as mock_size, \
         patch("builtins.open", mock_open(read_data=b"data")), \
         patch("os.remove") as mock_remove, \
         patch("shutil.rmtree"):
             
        mock_temp.return_value.__enter__.return_value = "/tmp/repo"
        # Simulate one file found
        mock_walk.return_value = [("/tmp/repo", [], ["file.txt"])]
        mock_size.return_value = 100
        
        result = s3_streaming.download_github_to_s3_streaming(
            "https://github.com/user/repo", "bucket", "prefix"
        )
        
        assert result["file_count"] == 1
        assert result["total_size_bytes"] == 100
        mock_run.assert_called() # Git clone called
        mock_remove.assert_called() # File removed after upload

def test_download_github_clone_failure():
    with patch("subprocess.run", side_effect=Exception("Git not found")):
        with pytest.raises(Exception) as exc:
            s3_streaming.download_github_to_s3_streaming("http://g.com/u/r", "b", "p")
        assert "GitHub streaming download failed" in str(exc.value)

def test_download_github_file_upload_error(mock_boto3):
    # Simulate error during single file processing (should allow loop to continue if designed resiliently, 
    # but the code catches generic Exception and logs warning, confusing flow? 
    # The code: `except Exception as err: logger.warning... continue`
    
    with patch("tempfile.TemporaryDirectory") as mock_temp, \
         patch("subprocess.run"), \
         patch("os.walk") as mock_walk, \
         patch("os.path.getsize", side_effect=Exception("File locked")):
             
        mock_temp.return_value.__enter__.return_value = "/tmp/repo"
        mock_walk.return_value = [("/tmp/repo", [], ["file1.txt", "file2.txt"])]
        
        # We need a partial success scenario: file1 fails, file2 succeeds?
        # But here getsize is patched globally. Let's make it work for the second call?
        # Simpler: just ensure function doesn't crash on file error
        
        result = s3_streaming.download_github_to_s3_streaming("u", "b", "p")
        # Should return success but with 0 files since both failed
        assert result["file_count"] == 0

# === Tests for HuggingFace Download ===

def test_download_hf_success(mock_boto3):
    # Mock huggingface imports locally since they might be inside the function
    with patch.dict("sys.modules", {"huggingface_hub": MagicMock()}):
        with patch("fastapi_app.services.s3_streaming.S3StreamUploader") as MockUploader, \
             patch("huggingface_hub.list_repo_files") as mock_list, \
             patch("huggingface_hub.hf_hub_url") as mock_url:
            
            # Setup Uploader Mock
            uploader_instance = MockUploader.return_value
            uploader_instance.stream_url_to_s3.return_value = {}
            uploader_instance.s3_client.head_object.return_value = {"ContentLength": 500}
            
            # Setup HF Mocks
            mock_list.return_value = ["model.bin", "config.json"]
            mock_url.side_effect = lambda repo_id, filename: f"http://hf.co/{filename}"
            
            result = s3_streaming.download_huggingface_to_s3_streaming(
                "bert", "bucket", "prefix"
            )
            
            assert result["file_count"] == 2
            assert result["total_size_bytes"] == 1000
            assert uploader_instance.stream_url_to_s3.call_count == 2

def test_download_hf_missing_library():
    # Simulate ImportError
    with patch.dict("sys.modules", {"huggingface_hub": None}):
        # We need to force reload or ensure the import fails.
        # Since the import is inside the function:
        with patch("builtins.__import__", side_effect=ImportError):
             with pytest.raises(Exception) as exc:
                 s3_streaming.download_huggingface_to_s3_streaming("r", "b", "p")
             assert "huggingface_hub is required" in str(exc.value)

def test_download_hf_upload_failure(mock_boto3):
    # One file fails, one succeeds
    with patch.dict("sys.modules", {"huggingface_hub": MagicMock()}):
        with patch("fastapi_app.services.s3_streaming.S3StreamUploader") as MockUploader, \
             patch("huggingface_hub.list_repo_files", return_value=["bad.bin", "good.bin"]):
            
            uploader = MockUploader.return_value
            # First call fails, second succeeds
            uploader.stream_url_to_s3.side_effect = [Exception("Net Error"), {}]
            uploader.s3_client.head_object.return_value = {"ContentLength": 100}
            
            result = s3_streaming.download_huggingface_to_s3_streaming("r", "b", "p")
            
            # 1 succeeded
            assert result["file_count"] == 1
            assert result["total_size_bytes"] == 100