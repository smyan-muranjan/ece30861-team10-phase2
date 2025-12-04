"""
Comprehensive tests for s3_streaming.py
Targets 80%+ coverage including ZIP streaming and S3 upload logic
"""

import io
import json
import os
import struct
import zlib
from unittest.mock import MagicMock, Mock, patch, mock_open

import pytest

from fastapi_app.services import s3_streaming


# ========== S3StreamUploader Tests ==========

def test_s3_stream_uploader_init():
    """Test S3StreamUploader initialization"""
    uploader = s3_streaming.S3StreamUploader("test-bucket")
    assert uploader.bucket_name == "test-bucket"
    assert uploader.transfer_config is not None


def test_stream_file_to_s3_success():
    """Test successful file streaming to S3"""
    with patch("fastapi_app.services.s3_streaming.s3_client") as mock_s3:
        uploader = s3_streaming.S3StreamUploader("test-bucket")
        file_stream = io.BytesIO(b"test content")
        
        result = uploader.stream_file_to_s3(file_stream, "test-key.txt")
        
        assert result["s3_key"] == "test-key.txt"
        assert result["status"] == "success"
        mock_s3.upload_fileobj.assert_called_once()


def test_stream_file_to_s3_with_size():
    """Test streaming with file size hint"""
    with patch("fastapi_app.services.s3_streaming.s3_client") as mock_s3:
        uploader = s3_streaming.S3StreamUploader("test-bucket")
        file_stream = io.BytesIO(b"test content")
        
        result = uploader.stream_file_to_s3(file_stream, "key.txt", file_size=12)
        
        assert result["status"] == "success"


def test_stream_file_to_s3_error():
    """Test error handling in file streaming"""
    with patch("fastapi_app.services.s3_streaming.s3_client") as mock_s3:
        mock_s3.upload_fileobj.side_effect = Exception("S3 upload failed")
        
        uploader = s3_streaming.S3StreamUploader("test-bucket")
        file_stream = io.BytesIO(b"test")
        
        with pytest.raises(Exception, match="S3 upload failed"):
            uploader.stream_file_to_s3(file_stream, "key.txt")


def test_stream_url_to_s3_success():
    """Test successful URL streaming to S3"""
    with patch("fastapi_app.services.s3_streaming.session") as mock_session, \
         patch("fastapi_app.services.s3_streaming.s3_client") as mock_s3:
        
        mock_response = MagicMock()
        mock_response.raw = io.BytesIO(b"content from url")
        mock_response.headers = {"content-length": "16"}
        mock_response.raise_for_status.return_value = None
        mock_session.get.return_value.__enter__.return_value = mock_response
        
        uploader = s3_streaming.S3StreamUploader("test-bucket")
        result = uploader.stream_url_to_s3("https://example.com/file.txt", "key.txt")
        
        assert result["s3_key"] == "key.txt"
        assert result["size"] == 16


def test_stream_url_to_s3_no_content_length():
    """Test URL streaming when content-length header is missing"""
    with patch("fastapi_app.services.s3_streaming.session") as mock_session, \
         patch("fastapi_app.services.s3_streaming.s3_client"):
        
        mock_response = MagicMock()
        mock_response.raw = io.BytesIO(b"content")
        mock_response.headers = {}  # No content-length
        mock_response.raise_for_status.return_value = None
        mock_session.get.return_value.__enter__.return_value = mock_response
        
        uploader = s3_streaming.S3StreamUploader("test-bucket")
        result = uploader.stream_url_to_s3("https://example.com/file.txt", "key.txt")
        
        assert result["size"] == 0


def test_stream_url_to_s3_http_error():
    """Test error handling for HTTP failures"""
    with patch("fastapi_app.services.s3_streaming.session") as mock_session:
        mock_response = MagicMock()
        mock_response.raise_for_status.side_effect = Exception("404 Not Found")
        mock_session.get.return_value.__enter__.return_value = mock_response
        
        uploader = s3_streaming.S3StreamUploader("test-bucket")
        
        with pytest.raises(Exception, match="404 Not Found"):
            uploader.stream_url_to_s3("https://example.com/missing.txt", "key.txt")


# ========== ZipStreamReader Tests ==========

def test_zipstreamreader_read_exact_eof():
    """Test EOF handling in _read_exact"""
    stream = io.BytesIO(b"short")
    reader = s3_streaming.ZipStreamReader(stream)
    
    with pytest.raises(EOFError, match="Unexpected EOF"):
        reader._read_exact(100)


def test_zipstreamreader_peek_partial():
    """Test peeking when stream has less data than requested"""
    stream = io.BytesIO(b"test")
    reader = s3_streaming.ZipStreamReader(stream)
    
    peeked = reader._peek(10)
    assert len(peeked) == 4  # Only what's available


def test_zipstreamreader_iter_files_empty():
    """Test iteration with empty stream"""
    stream = io.BytesIO(b"")
    reader = s3_streaming.ZipStreamReader(stream)
    
    files = list(reader.iter_files())
    assert len(files) == 0


def test_zipstreamreader_iter_files_unknown_signature():
    """Test handling of unknown ZIP signature"""
    # Create stream with unknown signature
    stream = io.BytesIO(struct.pack("<I", 0xFFFFFFFF))
    reader = s3_streaming.ZipStreamReader(stream)
    
    files = list(reader.iter_files())
    assert len(files) == 0


def test_zipstreamreader_iter_files_central_directory():
    """Test that iteration stops at central directory"""
    # Central directory signature
    stream = io.BytesIO(struct.pack("<I", 0x02014B50))
    reader = s3_streaming.ZipStreamReader(stream)
    
    files = list(reader.iter_files())
    assert len(files) == 0


def test_zipstreamreader_read_local_file_header_with_extra():
    """Test reading local file header with extra field"""
    # Build a minimal local file header
    signature = struct.pack("<I", 0x04034B50)
    header = struct.pack("<HHHHHIIIHH",
        20,      # version
        0,       # flags
        0,       # method (stored)
        0, 0,    # time, date
        0, 0, 0, # crc, compressed, uncompressed
        4,       # filename length
        8        # extra field length
    )
    filename = b"test"
    extra = b"12345678"
    
    stream = io.BytesIO(signature + header + filename + extra)
    reader = s3_streaming.ZipStreamReader(stream)
    reader._read_exact(4)  # Skip signature
    
    name, entry_stream = reader._read_local_file_header()
    assert name == "test"


# ========== ZipEntryStream Tests ==========

def test_zipentrystream_stored_method():
    """Test reading stored (uncompressed) ZIP entry"""
    data = b"uncompressed content"
    stream = io.BytesIO(data)
    zip_reader = s3_streaming.ZipStreamReader(stream)
    
    entry = s3_streaming.ZipEntryStream(
        zip_reader, method=0, has_data_descriptor=False, compressed_size=len(data)
    )
    
    result = entry.read()
    assert result == data


def test_zipentrystream_stored_with_descriptor():
    """Test that stored with data descriptor raises NotImplementedError"""
    stream = io.BytesIO(b"test")
    zip_reader = s3_streaming.ZipStreamReader(stream)
    
    entry = s3_streaming.ZipEntryStream(
        zip_reader, method=0, has_data_descriptor=True, compressed_size=0
    )
    
    with pytest.raises(NotImplementedError, match="Stored with Data Descriptor"):
        entry.read(4)


def test_zipentrystream_deflate():
    """Test reading deflated ZIP entry"""
    original = b"test data to compress" * 100
    compressed = zlib.compress(original)[2:-4]  # Remove header/trailer
    
    stream = io.BytesIO(compressed)
    zip_reader = s3_streaming.ZipStreamReader(stream)
    
    entry = s3_streaming.ZipEntryStream(
        zip_reader, method=8, has_data_descriptor=False, compressed_size=len(compressed)
    )
    
    result = entry.read()
    assert result == original


def test_zipentrystream_unsupported_method():
    """Test unsupported compression method"""
    stream = io.BytesIO(b"test")
    zip_reader = s3_streaming.ZipStreamReader(stream)
    
    with pytest.raises(NotImplementedError, match="Unsupported compression method"):
        s3_streaming.ZipEntryStream(
            zip_reader, method=99, has_data_descriptor=False, compressed_size=4
        )


def test_zipentrystream_read_chunks():
    """Test reading data in chunks"""
    data = b"0123456789" * 10
    stream = io.BytesIO(data)
    zip_reader = s3_streaming.ZipStreamReader(stream)
    
    entry = s3_streaming.ZipEntryStream(
        zip_reader, method=0, has_data_descriptor=False, compressed_size=len(data)
    )
    
    chunk1 = entry.read(10)
    chunk2 = entry.read(10)
    
    assert chunk1 == b"0123456789"
    assert chunk2 == b"0123456789"


def test_zipentrystream_read_finished():
    """Test reading after stream is finished"""
    data = b"test"
    stream = io.BytesIO(data)
    zip_reader = s3_streaming.ZipStreamReader(stream)
    
    entry = s3_streaming.ZipEntryStream(
        zip_reader, method=0, has_data_descriptor=False, compressed_size=len(data)
    )
    
    entry.read()  # Read all
    assert entry.read() == b""


def test_zipentrystream_deflate_eof_error():
    """Test EOF error during deflate decompression"""
    incomplete = b"incomplete compressed data"
    stream = io.BytesIO(incomplete)
    zip_reader = s3_streaming.ZipStreamReader(stream)
    
    entry = s3_streaming.ZipEntryStream(
        zip_reader, method=8, has_data_descriptor=False, compressed_size=100
    )
    
    with pytest.raises(EOFError, match="Unexpected EOF"):
        entry.read()


def test_zipentrystream_consume_data_descriptor_with_sig():
    """Test consuming data descriptor with signature"""
    descriptor = struct.pack("<I", 0x08074B50) + b"0" * 12
    stream = io.BytesIO(descriptor)
    zip_reader = s3_streaming.ZipStreamReader(stream)
    
    entry = s3_streaming.ZipEntryStream(
        zip_reader, method=0, has_data_descriptor=True, compressed_size=0
    )
    entry.finished = True
    
    entry._consume_data_descriptor()
    assert zip_reader.position == 16


def test_zipentrystream_consume_data_descriptor_no_sig():
    """Test consuming data descriptor without signature"""
    descriptor = b"0" * 12
    stream = io.BytesIO(descriptor)
    zip_reader = s3_streaming.ZipStreamReader(stream)
    
    entry = s3_streaming.ZipEntryStream(
        zip_reader, method=0, has_data_descriptor=True, compressed_size=0
    )
    entry.finished = True
    
    entry._consume_data_descriptor()
    assert zip_reader.position == 12


# ========== HuggingFace Download Tests ==========

def test_download_huggingface_missing_library():
    """Test error when huggingface_hub is not installed"""
    with patch.dict("sys.modules", {"huggingface_hub": None}):
        with pytest.raises(Exception, match="huggingface_hub is required"):
            s3_streaming.download_huggingface_to_s3_streaming(
                "owner/model", "bucket", "prefix"
            )


def test_download_huggingface_success():
    """Test successful HuggingFace download"""
    with patch("fastapi_app.services.s3_streaming.list_repo_files") as mock_list, \
         patch("fastapi_app.services.s3_streaming.hf_hub_url") as mock_url, \
         patch("fastapi_app.services.s3_streaming.session") as mock_session, \
         patch("fastapi_app.services.s3_streaming.s3_client") as mock_s3:
        
        mock_list.return_value = ["config.json", "model.bin"]
        mock_url.side_effect = lambda **kw: f"https://hf.co/{kw['filename']}"
        
        mock_response = MagicMock()
        mock_response.raw = io.BytesIO(b"file content")
        mock_response.headers = {"content-length": "12"}
        mock_response.raise_for_status.return_value = None
        mock_session.get.return_value.__enter__.return_value = mock_response
        
        result = s3_streaming.download_huggingface_to_s3_streaming(
            "owner/model", "test-bucket", "prefix"
        )
        
        assert result["file_count"] == 2
        assert result["total_size_bytes"] > 0
        assert "download_time_seconds" in result


def test_download_huggingface_file_failure():
    """Test handling of individual file download failures"""
    with patch("fastapi_app.services.s3_streaming.list_repo_files") as mock_list, \
         patch("fastapi_app.services.s3_streaming.hf_hub_url") as mock_url, \
         patch("fastapi_app.services.s3_streaming.session") as mock_session, \
         patch("fastapi_app.services.s3_streaming.s3_client") as mock_s3:
        
        mock_list.return_value = ["file1.txt", "file2.txt"]
        mock_url.return_value = "https://hf.co/file"
        
        # First file succeeds, second fails
        mock_response_good = MagicMock()
        mock_response_good.raw = io.BytesIO(b"content")
        mock_response_good.headers = {"content-length": "7"}
        mock_response_good.raise_for_status.return_value = None
        
        mock_response_bad = MagicMock()
        mock_response_bad.raise_for_status.side_effect = Exception("Download failed")
        
        mock_session.get.return_value.__enter__.side_effect = [
            mock_response_good, mock_response_bad
        ]
        
        result = s3_streaming.download_huggingface_to_s3_streaming(
            "owner/model", "bucket", "prefix"
        )
        
        # Should continue despite one failure
        assert result["file_count"] == 1


def test_download_huggingface_progress_logging():
    """Test progress logging during download"""
    with patch("fastapi_app.services.s3_streaming.list_repo_files") as mock_list, \
         patch("fastapi_app.services.s3_streaming.hf_hub_url") as mock_url, \
         patch("fastapi_app.services.s3_streaming.session") as mock_session, \
         patch("fastapi_app.services.s3_streaming.s3_client"):
        
        # Create 15 files to trigger progress logging (10, 20, etc.)
        mock_list.return_value = [f"file{i}.txt" for i in range(15)]
        mock_url.return_value = "https://hf.co/file"
        
        mock_response = MagicMock()
        mock_response.raw = io.BytesIO(b"content")
        mock_response.headers = {"content-length": "7"}
        mock_response.raise_for_status.return_value = None
        mock_session.get.return_value.__enter__.return_value = mock_response
        
        result = s3_streaming.download_huggingface_to_s3_streaming(
            "owner/model", "bucket", "prefix", repo_type="dataset"
        )
        
        assert result["file_count"] == 15


# ========== GitHub Download Tests ==========

def test_download_github_success():
    """Test successful GitHub repo download"""
    with patch("fastapi_app.services.s3_streaming.session") as mock_session, \
         patch("fastapi_app.services.s3_streaming.s3_client"):
        
        # Create mock ZIP response
        zip_buffer = io.BytesIO()
        import zipfile
        with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_STORED) as zf:
            zf.writestr("owner-repo-abc123/file1.txt", "content1")
            zf.writestr("owner-repo-abc123/dir/file2.txt", "content2")
        zip_buffer.seek(0)
        
        mock_response = MagicMock()
        mock_response.raw = zip_buffer
        mock_response.raw.decode_content = True
        mock_response.raise_for_status.return_value = None
        mock_session.get.return_value.__enter__.return_value = mock_response
        
        result = s3_streaming.download_github_to_s3_streaming(
            "https://github.com/owner/repo", "bucket", "prefix"
        )
        
        assert result["file_count"] == 2


def test_download_github_with_git_suffix():
    """Test GitHub URL parsing with .git suffix"""
    with patch("fastapi_app.services.s3_streaming.session") as mock_session, \
         patch("fastapi_app.services.s3_streaming.s3_client"):
        
        zip_buffer = io.BytesIO()
        import zipfile
        with zipfile.ZipFile(zip_buffer, 'w') as zf:
            zf.writestr("repo/file.txt", "content")
        zip_buffer.seek(0)
        
        mock_response = MagicMock()
        mock_response.raw = zip_buffer
        mock_response.raw.decode_content = True
        mock_response.raise_for_status.return_value = None
        mock_session.get.return_value.__enter__.return_value = mock_response
        
        result = s3_streaming.download_github_to_s3_streaming(
            "https://github.com/owner/repo.git", "bucket", "prefix"
        )
        
        # Verify .git was stripped
        call_args = mock_session.get.call_args[0][0]
        assert "/repo.git/" not in call_args


def test_download_github_with_token():
    """Test GitHub download with authentication token"""
    with patch("fastapi_app.services.s3_streaming.session") as mock_session, \
         patch("fastapi_app.services.s3_streaming.s3_client"), \
         patch.dict(os.environ, {"GITHUB_TOKEN": "test-token-123"}):
        
        zip_buffer = io.BytesIO()
        import zipfile
        with zipfile.ZipFile(zip_buffer, 'w') as zf:
            zf.writestr("repo/file.txt", "content")
        zip_buffer.seek(0)
        
        mock_response = MagicMock()
        mock_response.raw = zip_buffer
        mock_response.raw.decode_content = True
        mock_response.raise_for_status.return_value = None
        mock_session.get.return_value.__enter__.return_value = mock_response
        
        s3_streaming.download_github_to_s3_streaming(
            "https://github.com/owner/repo", "bucket", "prefix"
        )
        
        # Verify token was used
        call_kwargs = mock_session.get.call_args[1]
        assert "headers" in call_kwargs
        assert "test-token-123" in call_kwargs["headers"]["Authorization"]


def test_download_github_skip_directories():
    """Test that directory entries are skipped"""
    with patch("fastapi_app.services.s3_streaming.session") as mock_session, \
         patch("fastapi_app.services.s3_streaming.s3_client"):
        
        zip_buffer = io.BytesIO()
        import zipfile
        with zipfile.ZipFile(zip_buffer, 'w') as zf:
            zf.writestr("repo/dir/", "")  # Directory
            zf.writestr("repo/file.txt", "content")
        zip_buffer.seek(0)
        
        mock_response = MagicMock()
        mock_response.raw = zip_buffer
        mock_response.raw.decode_content = True
        mock_response.raise_for_status.return_value = None
        mock_session.get.return_value.__enter__.return_value = mock_response
        
        result = s3_streaming.download_github_to_s3_streaming(
            "https://github.com/owner/repo", "bucket", "prefix"
        )
        
        assert result["file_count"] == 1  # Only file, not directory


def test_download_github_file_upload_error():
    """Test handling of S3 upload errors"""
    with patch("fastapi_app.services.s3_streaming.session") as mock_session, \
         patch("fastapi_app.services.s3_streaming.s3_client") as mock_s3:
        
        zip_buffer = io.BytesIO()
        import zipfile
        with zipfile.ZipFile(zip_buffer, 'w') as zf:
            zf.writestr("repo/file1.txt", "content1")
            zf.writestr("repo/file2.txt", "content2")
        zip_buffer.seek(0)
        
        mock_response = MagicMock()
        mock_response.raw = zip_buffer
        mock_response.raw.decode_content = True
        mock_response.raise_for_status.return_value = None
        mock_session.get.return_value.__enter__.return_value = mock_response
        
        # First upload succeeds, second fails
        mock_s3.upload_fileobj.side_effect = [None, Exception("S3 error")]
        
        result = s3_streaming.download_github_to_s3_streaming(
            "https://github.com/owner/repo", "bucket", "prefix"
        )
        
        # Should continue despite error
        assert result["file_count"] == 1


# ========== Kaggle Download Tests ==========

def test_download_kaggle_with_env_credentials():
    """Test Kaggle download with environment variables"""
    with patch("fastapi_app.services.s3_streaming.session") as mock_session, \
         patch("fastapi_app.services.s3_streaming.s3_client"), \
         patch.dict(os.environ, {"KAGGLE_USERNAME": "user", "KAGGLE_KEY": "key"}):
        
        zip_buffer = io.BytesIO()
        import zipfile
        with zipfile.ZipFile(zip_buffer, 'w') as zf:
            zf.writestr("data.csv", "csv content")
        zip_buffer.seek(0)
        
        mock_response = MagicMock()
        mock_response.raw = zip_buffer
        mock_response.raw.decode_content = True
        mock_response.raise_for_status.return_value = None
        mock_session.get.return_value.__enter__.return_value = mock_response
        
        result = s3_streaming.download_kaggle_to_s3_streaming(
            "owner/dataset", "bucket", "prefix"
        )
        
        assert result["file_count"] == 1


def test_download_kaggle_with_json_credentials():
    """Test Kaggle download using kaggle.json file"""
    with patch("fastapi_app.services.s3_streaming.session") as mock_session, \
         patch("fastapi_app.services.s3_streaming.s3_client"), \
         patch.dict(os.environ, {}, clear=True), \
         patch("os.path.exists", return_value=True), \
         patch("builtins.open", mock_open(read_data='{"username": "json_user", "key": "json_key"}')):
        
        zip_buffer = io.BytesIO()
        import zipfile
        with zipfile.ZipFile(zip_buffer, 'w') as zf:
            zf.writestr("data.csv", "content")
        zip_buffer.seek(0)
        
        mock_response = MagicMock()
        mock_response.raw = zip_buffer
        mock_response.raw.decode_content = True
        mock_response.raise_for_status.return_value = None
        mock_session.get.return_value.__enter__.return_value = mock_response
        
        result = s3_streaming.download_kaggle_to_s3_streaming(
            "owner/dataset", "bucket", "prefix"
        )
        
        assert result["file_count"] == 1


def test_download_kaggle_missing_credentials():
    """Test error when Kaggle credentials are missing"""
    with patch.dict(os.environ, {}, clear=True), \
         patch("os.path.exists", return_value=False):
        
        with pytest.raises(Exception, match="Kaggle credentials not found"):
            s3_streaming.download_kaggle_to_s3_streaming(
                "owner/dataset", "bucket", "prefix"
            )


def test_download_kaggle_skip_directories():
    """Test that directory entries in Kaggle ZIP are skipped"""
    with patch("fastapi_app.services.s3_streaming.session") as mock_session, \
         patch("fastapi_app.services.s3_streaming.s3_client"), \
         patch.dict(os.environ, {"KAGGLE_USERNAME": "u", "KAGGLE_KEY": "k"}):
        
        zip_buffer = io.BytesIO()
        import zipfile
        with zipfile.ZipFile(zip_buffer, 'w') as zf:
            zf.writestr("subdir/", "")  # Directory
            zf.writestr("data.csv", "content")
        zip_buffer.seek(0)
        
        mock_response = MagicMock()
        mock_response.raw = zip_buffer
        mock_response.raw.decode_content = True
        mock_response.raise_for_status.return_value = None
        mock_session.get.return_value.__enter__.return_value = mock_response
        
        result = s3_streaming.download_kaggle_to_s3_streaming(
            "owner/dataset", "bucket", "prefix"
        )
        
        assert result["file_count"] == 1


def test_download_kaggle_upload_error():
    """Test handling of S3 upload errors in Kaggle download"""
    with patch("fastapi_app.services.s3_streaming.session") as mock_session, \
         patch("fastapi_app.services.s3_streaming.s3_client") as mock_s3, \
         patch.dict(os.environ, {"KAGGLE_USERNAME": "u", "KAGGLE_KEY": "k"}):
        
        zip_buffer = io.BytesIO()
        import zipfile
        with zipfile.ZipFile(zip_buffer, 'w') as zf:
            zf.writestr("file1.csv", "content1")
            zf.writestr("file2.csv", "content2")
        zip_buffer.seek(0)
        
        mock_response = MagicMock()
        mock_response.raw = zip_buffer
        mock_response.raw.decode_content = True
        mock_response.raise_for_status.return_value = None
        mock_session.get.return_value.__enter__.return_value = mock_response
        
        # Second upload fails
        mock_s3.upload_fileobj.side_effect = [None, Exception("Upload failed")]
        
        result = s3_streaming.download_kaggle_to_s3_streaming(
            "owner/dataset", "bucket", "prefix"
        )
        
        # Should continue despite error
        assert result["file_count"] == 1
