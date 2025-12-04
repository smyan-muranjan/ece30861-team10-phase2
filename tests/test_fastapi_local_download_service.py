"""
Comprehensive tests for local_download_service.py
Targets 80%+ coverage including ZIP streaming, error handling, and all platforms
"""

import io
import json
import os
import struct
import zlib
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch, mock_open

import pytest
import requests

from fastapi_app.services import local_download_service


# ========== ZipStreamReader Tests ==========

def test_zipstreamreader_read_exact_success():
    """Test reading exact number of bytes from stream"""
    data = b"test data here"
    stream = io.BytesIO(data)
    
    reader = local_download_service.ZipStreamReader(stream)
    result = reader._read_exact(4)
    
    assert result == b"test"
    assert reader.position == 4


def test_zipstreamreader_read_exact_eof():
    """Test EOF error when not enough data available"""
    stream = io.BytesIO(b"short")
    reader = local_download_service.ZipStreamReader(stream)
    
    with pytest.raises(EOFError, match="Unexpected EOF"):
        reader._read_exact(100)


def test_zipstreamreader_peek():
    """Test peeking at data without consuming it"""
    stream = io.BytesIO(b"test data")
    reader = local_download_service.ZipStreamReader(stream)
    
    peeked = reader._peek(4)
    assert peeked == b"test"
    assert len(reader.buffer) >= 4
    
    # Reading after peek should get same data
    result = reader._read_exact(4)
    assert result == b"test"


def test_zipstreamreader_peek_eof():
    """Test peek when stream is exhausted"""
    stream = io.BytesIO(b"short")
    reader = local_download_service.ZipStreamReader(stream)
    
    peeked = reader._peek(100)
    assert len(peeked) == 5  # Only what's available


def test_zipstreamreader_push_back():
    """Test pushing data back into buffer"""
    stream = io.BytesIO(b"test")
    reader = local_download_service.ZipStreamReader(stream)
    
    reader._read_exact(4)
    assert reader.position == 4
    
    reader._push_back(b"back")
    assert reader.position == 0
    assert reader.buffer.startswith(b"back")


def test_zipstreamreader_iter_files_empty():
    """Test iteration with empty stream"""
    stream = io.BytesIO(b"")
    reader = local_download_service.ZipStreamReader(stream)
    
    files = list(reader.iter_files())
    assert len(files) == 0


def test_zipstreamreader_iter_files_central_directory():
    """Test that iteration stops at central directory signature"""
    # Create stream with central directory signature
    stream = io.BytesIO(struct.pack("<I", 0x02014B50))
    reader = local_download_service.ZipStreamReader(stream)
    
    files = list(reader.iter_files())
    assert len(files) == 0


def test_zipstreamreader_iter_files_unknown_signature():
    """Test handling of unknown ZIP signatures"""
    # Unknown signature
    stream = io.BytesIO(struct.pack("<I", 0xFFFFFFFF))
    reader = local_download_service.ZipStreamReader(stream)
    
    files = list(reader.iter_files())
    assert len(files) == 0


def test_zipstreamreader_read_local_file_header():
    """Test reading local file header"""
    # Construct minimal local file header
    signature = struct.pack("<I", 0x04034B50)
    header = struct.pack("<HHHHHIIIHH", 
        20,      # version
        0,       # flags
        0,       # method (stored)
        0, 0,    # time, date
        0, 0, 0, # crc, compressed, uncompressed
        8,       # filename length
        0        # extra field length
    )
    filename = b"test.txt"
    
    stream = io.BytesIO(signature + header + filename)
    reader = local_download_service.ZipStreamReader(stream)
    reader._read_exact(4)  # Skip signature
    
    name, entry_stream = reader._read_local_file_header()
    assert name == "test.txt"


def test_zipstreamreader_read_local_file_header_with_extra():
    """Test reading header with extra field"""
    signature = struct.pack("<I", 0x04034B50)
    header = struct.pack("<HHHHHIIIHH",
        20, 0, 0, 0, 0, 0, 0, 0,
        4,       # filename length
        10       # extra field length
    )
    filename = b"test"
    extra = b"0123456789"
    
    stream = io.BytesIO(signature + header + filename + extra)
    reader = local_download_service.ZipStreamReader(stream)
    reader._read_exact(4)
    
    name, _ = reader._read_local_file_header()
    assert name == "test"


# ========== ZipEntryStream Tests ==========

def test_zipentrystream_stored_no_descriptor():
    """Test reading stored (uncompressed) file without data descriptor"""
    data = b"file contents here"
    stream = io.BytesIO(data)
    zip_reader = local_download_service.ZipStreamReader(stream)
    
    entry = local_download_service.ZipEntryStream(
        zip_reader, method=0, has_data_descriptor=False, compressed_size=len(data)
    )
    
    result = entry.read()
    assert result == data


def test_zipentrystream_stored_with_descriptor():
    """Test that stored with data descriptor raises NotImplementedError"""
    stream = io.BytesIO(b"test")
    zip_reader = local_download_service.ZipStreamReader(stream)
    
    entry = local_download_service.ZipEntryStream(
        zip_reader, method=0, has_data_descriptor=True, compressed_size=0
    )
    
    with pytest.raises(NotImplementedError, match="Stored with Data Descriptor"):
        entry.read(4)


def test_zipentrystream_deflate():
    """Test reading deflate-compressed data"""
    original = b"test data to compress" * 100
    compressed = zlib.compress(original)[2:-4]  # Remove header/trailer for raw deflate
    
    stream = io.BytesIO(compressed)
    zip_reader = local_download_service.ZipStreamReader(stream)
    
    entry = local_download_service.ZipEntryStream(
        zip_reader, method=8, has_data_descriptor=False, compressed_size=len(compressed)
    )
    
    result = entry.read()
    assert result == original


def test_zipentrystream_unsupported_method():
    """Test that unsupported compression methods raise error"""
    stream = io.BytesIO(b"test")
    zip_reader = local_download_service.ZipStreamReader(stream)
    
    with pytest.raises(NotImplementedError, match="Unsupported compression method"):
        local_download_service.ZipEntryStream(
            zip_reader, method=99, has_data_descriptor=False, compressed_size=4
        )


def test_zipentrystream_read_chunks():
    """Test reading data in chunks"""
    data = b"0123456789" * 10
    stream = io.BytesIO(data)
    zip_reader = local_download_service.ZipStreamReader(stream)
    
    entry = local_download_service.ZipEntryStream(
        zip_reader, method=0, has_data_descriptor=False, compressed_size=len(data)
    )
    
    chunk1 = entry.read(10)
    chunk2 = entry.read(10)
    
    assert chunk1 == b"0123456789"
    assert chunk2 == b"0123456789"


def test_zipentrystream_read_all_at_once():
    """Test reading entire stream at once with read(-1)"""
    data = b"entire content"
    stream = io.BytesIO(data)
    zip_reader = local_download_service.ZipStreamReader(stream)
    
    entry = local_download_service.ZipEntryStream(
        zip_reader, method=0, has_data_descriptor=False, compressed_size=len(data)
    )
    
    result = entry.read(-1)
    assert result == data


def test_zipentrystream_read_after_finished():
    """Test that reading after stream is finished returns empty bytes"""
    data = b"test"
    stream = io.BytesIO(data)
    zip_reader = local_download_service.ZipStreamReader(stream)
    
    entry = local_download_service.ZipEntryStream(
        zip_reader, method=0, has_data_descriptor=False, compressed_size=len(data)
    )
    
    entry.read()  # Read all
    assert entry.read() == b""


def test_zipentrystream_consume_data_descriptor_with_signature():
    """Test consuming data descriptor with optional signature"""
    # Create data descriptor with signature
    descriptor = struct.pack("<I", 0x08074B50) + b"0" * 12
    stream = io.BytesIO(descriptor)
    zip_reader = local_download_service.ZipStreamReader(stream)
    
    entry = local_download_service.ZipEntryStream(
        zip_reader, method=0, has_data_descriptor=True, compressed_size=0
    )
    entry.finished = True
    entry.has_data_descriptor = True
    
    entry._consume_data_descriptor()
    assert zip_reader.position == 16


def test_zipentrystream_consume_data_descriptor_no_signature():
    """Test consuming data descriptor without signature"""
    descriptor = b"0" * 12
    stream = io.BytesIO(descriptor)
    zip_reader = local_download_service.ZipStreamReader(stream)
    
    entry = local_download_service.ZipEntryStream(
        zip_reader, method=0, has_data_descriptor=True, compressed_size=0
    )
    entry.finished = True
    
    entry._consume_data_descriptor()
    assert zip_reader.position == 12


def test_zipentrystream_deflate_eof_error():
    """Test error when deflate stream ends unexpectedly"""
    incomplete_data = b"incomplete"
    stream = io.BytesIO(incomplete_data)
    zip_reader = local_download_service.ZipStreamReader(stream)
    
    entry = local_download_service.ZipEntryStream(
        zip_reader, method=8, has_data_descriptor=False, compressed_size=100
    )
    
    with pytest.raises(EOFError, match="Unexpected EOF"):
        entry.read()


# ========== stream_to_file Tests ==========

def test_stream_to_file_success(tmp_path):
    """Test streaming data to file"""
    data = b"test content" * 1000
    stream = io.BytesIO(data)
    
    file_path = tmp_path / "output" / "test.txt"
    local_download_service.stream_to_file(stream, str(file_path))
    
    assert file_path.exists()
    assert file_path.read_bytes() == data


def test_stream_to_file_creates_parent_dirs(tmp_path):
    """Test that parent directories are created"""
    stream = io.BytesIO(b"test")
    file_path = tmp_path / "deep" / "nested" / "dirs" / "file.txt"
    
    local_download_service.stream_to_file(stream, str(file_path))
    
    assert file_path.exists()
    assert file_path.parent.exists()


def test_stream_to_file_chunked_writing(tmp_path):
    """Test writing large data in chunks"""
    large_data = b"x" * (5 * 1024 * 1024)  # 5MB
    stream = io.BytesIO(large_data)
    
    file_path = tmp_path / "large.bin"
    local_download_service.stream_to_file(stream, str(file_path), chunk_size=1024*1024)
    
    assert file_path.read_bytes() == large_data


# ========== GitHub Download Tests ==========

@patch("fastapi_app.services.local_download_service.session")
def test_download_github_repo_local_success(mock_session, tmp_path):
    """Test successful GitHub repo download"""
    # Create mock ZIP response
    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_STORED) as zf:
        zf.writestr("owner-repo-abc123/file1.txt", "content1")
        zf.writestr("owner-repo-abc123/dir/file2.txt", "content2")
    
    zip_buffer.seek(0)
    
    mock_response = MagicMock()
    mock_response.raw = zip_buffer
    mock_response.raw.decode_content = True
    mock_response.raise_for_status.return_value = None
    mock_session.get.return_value.__enter__.return_value = mock_response
    
    with patch.dict(os.environ, {"LOCAL_STORAGE_DIR": str(tmp_path)}):
        result = local_download_service.download_github_repo_local(
            "https://github.com/owner/repo", "prefix"
        )
    
    assert result["file_count"] == 2
    assert result["content_size_bytes"] > 0
    assert "download_time_seconds" in result


@patch("fastapi_app.services.local_download_service.session")
def test_download_github_repo_local_with_token(mock_session, tmp_path):
    """Test GitHub download with authentication token"""
    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, 'w') as zf:
        zf.writestr("repo/file.txt", "content")
    zip_buffer.seek(0)
    
    mock_response = MagicMock()
    mock_response.raw = zip_buffer
    mock_response.raw.decode_content = True
    mock_session.get.return_value.__enter__.return_value = mock_response
    
    with patch.dict(os.environ, {
        "LOCAL_STORAGE_DIR": str(tmp_path),
        "GITHUB_TOKEN": "test-token-123"
    }):
        local_download_service.download_github_repo_local(
            "https://github.com/owner/repo", "prefix"
        )
    
    # Verify token was used in headers
    call_args = mock_session.get.call_args
    assert "headers" in call_args.kwargs
    assert "Authorization" in call_args.kwargs["headers"]
    assert "test-token-123" in call_args.kwargs["headers"]["Authorization"]


@patch("fastapi_app.services.local_download_service.session")
def test_download_github_repo_local_git_extension(mock_session, tmp_path):
    """Test handling of .git extension in repo URL"""
    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, 'w') as zf:
        zf.writestr("repo/file.txt", "content")
    zip_buffer.seek(0)
    
    mock_response = MagicMock()
    mock_response.raw = zip_buffer
    mock_response.raw.decode_content = True
    mock_session.get.return_value.__enter__.return_value = mock_response
    
    with patch.dict(os.environ, {"LOCAL_STORAGE_DIR": str(tmp_path)}):
        local_download_service.download_github_repo_local(
            "https://github.com/owner/repo.git", "prefix"
        )
    
    # Should use "repo" not "repo.git" in API call
    call_args = mock_session.get.call_args[0][0]
    assert "/repo.git/" not in call_args
    assert "/repo/" in call_args


@patch("fastapi_app.services.local_download_service.session")
def test_download_github_repo_local_skip_directories(mock_session, tmp_path):
    """Test that directory entries are skipped"""
    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, 'w') as zf:
        zf.writestr("repo/dir/", "")  # Directory entry
        zf.writestr("repo/file.txt", "content")
    zip_buffer.seek(0)
    
    mock_response = MagicMock()
    mock_response.raw = zip_buffer
    mock_response.raw.decode_content = True
    mock_session.get.return_value.__enter__.return_value = mock_response
    
    with patch.dict(os.environ, {"LOCAL_STORAGE_DIR": str(tmp_path)}):
        result = local_download_service.download_github_repo_local(
            "https://github.com/owner/repo", "prefix"
        )
    
    assert result["file_count"] == 1  # Only file, not directory


@patch("fastapi_app.services.local_download_service.session")
def test_download_github_repo_local_file_error_recovery(mock_session, tmp_path):
    """Test that errors writing individual files don't crash entire download"""
    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, 'w') as zf:
        zf.writestr("repo/good.txt", "content")
        zf.writestr("repo/bad.txt", "content")
    zip_buffer.seek(0)
    
    mock_response = MagicMock()
    mock_response.raw = zip_buffer
    mock_response.raw.decode_content = True
    mock_session.get.return_value.__enter__.return_value = mock_response
    
    with patch.dict(os.environ, {"LOCAL_STORAGE_DIR": str(tmp_path)}):
        with patch("fastapi_app.services.local_download_service.stream_to_file") as mock_stream:
            # First file succeeds, second fails
            mock_stream.side_effect = [None, Exception("Write error")]
            
            result = local_download_service.download_github_repo_local(
                "https://github.com/owner/repo", "prefix"
            )
    
    # Should continue despite error
    assert result["file_count"] == 0  # Neither succeeded due to mock


@patch("fastapi_app.services.local_download_service.session")
def test_download_github_repo_local_http_error(mock_session):
    """Test handling of HTTP errors"""
    mock_response = MagicMock()
    mock_response.raise_for_status.side_effect = requests.HTTPError("404 Not Found")
    mock_session.get.return_value.__enter__.return_value = mock_response
    
    with pytest.raises(requests.HTTPError):
        local_download_service.download_github_repo_local(
            "https://github.com/owner/nonexistent", "prefix"
        )


# ========== HuggingFace Download Tests ==========

@patch("fastapi_app.services.local_download_service.session")
def test_download_huggingface_model_local_success(mock_session, tmp_path):
    """Test successful HuggingFace model download"""
    with patch("fastapi_app.services.local_download_service.list_repo_files") as mock_list, \
         patch("fastapi_app.services.local_download_service.hf_hub_url") as mock_url:
        
        mock_list.return_value = ["config.json", "model.bin"]
        mock_url.side_effect = lambda **kwargs: f"https://hf.co/files/{kwargs['filename']}"
        
        # Mock file downloads
        mock_response = MagicMock()
        mock_response.iter_content.return_value = [b"file content"]
        mock_response.raise_for_status.return_value = None
        mock_session.get.return_value.__enter__.return_value = mock_response
        
        with patch.dict(os.environ, {"LOCAL_STORAGE_DIR": str(tmp_path)}):
            result = local_download_service.download_huggingface_model_local(
                "https://huggingface.co/owner/model", "prefix"
            )
        
        assert result["file_count"] == 2
        assert result["content_size_bytes"] > 0


@patch("fastapi_app.services.local_download_service.session")
def test_download_huggingface_dataset(mock_session, tmp_path):
    """Test downloading HuggingFace dataset (not model)"""
    with patch("fastapi_app.services.local_download_service.list_repo_files") as mock_list, \
         patch("fastapi_app.services.local_download_service.hf_hub_url") as mock_url:
        
        mock_list.return_value = ["data.csv"]
        mock_url.return_value = "https://hf.co/files/data.csv"
        
        mock_response = MagicMock()
        mock_response.iter_content.return_value = [b"data"]
        mock_response.raise_for_status.return_value = None
        mock_session.get.return_value.__enter__.return_value = mock_response
        
        with patch.dict(os.environ, {"LOCAL_STORAGE_DIR": str(tmp_path)}):
            result = local_download_service.download_huggingface_model_local(
                "https://huggingface.co/datasets/owner/dataset", "prefix"
            )
        
        assert result["file_count"] == 1
        # Verify repo_type was set to "dataset"
        assert mock_list.call_args.kwargs["repo_type"] == "dataset"


@patch("fastapi_app.services.local_download_service.session")
def test_download_huggingface_file_download_error(mock_session, tmp_path):
    """Test handling of individual file download errors"""
    with patch("fastapi_app.services.local_download_service.list_repo_files") as mock_list, \
         patch("fastapi_app.services.local_download_service.hf_hub_url") as mock_url:
        
        mock_list.return_value = ["file1.txt", "file2.txt"]
        mock_url.return_value = "https://hf.co/files/file"
        
        # First succeeds, second fails
        mock_response_good = MagicMock()
        mock_response_good.iter_content.return_value = [b"content"]
        mock_response_good.raise_for_status.return_value = None
        
        mock_response_bad = MagicMock()
        mock_response_bad.raise_for_status.side_effect = requests.HTTPError("Failed")
        
        mock_session.get.return_value.__enter__.side_effect = [
            mock_response_good, mock_response_bad
        ]
        
        with patch.dict(os.environ, {"LOCAL_STORAGE_DIR": str(tmp_path)}):
            result = local_download_service.download_huggingface_model_local(
                "https://huggingface.co/owner/model", "prefix"
            )
        
        # Should continue despite one failure
        assert result["file_count"] == 1


def test_download_huggingface_missing_dependency():
    """Test error when huggingface_hub is not installed"""
    with patch.dict("sys.modules", {"huggingface_hub": None}):
        with pytest.raises(Exception, match="huggingface_hub is required"):
            local_download_service.download_huggingface_model_local(
                "https://huggingface.co/owner/model", "prefix"
            )


# ========== Kaggle Download Tests ==========

@patch("fastapi_app.services.local_download_service.session")
def test_download_kaggle_to_local_success(mock_session, tmp_path):
    """Test successful Kaggle dataset download"""
    # Create mock ZIP
    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, 'w') as zf:
        zf.writestr("data.csv", "csv content")
    zip_buffer.seek(0)
    
    mock_response = MagicMock()
    mock_response.raw = zip_buffer
    mock_response.raw.decode_content = True
    mock_response.raise_for_status.return_value = None
    mock_session.get.return_value.__enter__.return_value = mock_response
    
    with patch.dict(os.environ, {
        "LOCAL_STORAGE_DIR": str(tmp_path),
        "KAGGLE_USERNAME": "test_user",
        "KAGGLE_KEY": "test_key"
    }):
        result = local_download_service.download_kaggle_to_local(
            "https://www.kaggle.com/datasets/owner/dataset", "prefix"
        )
    
    assert result["file_count"] == 1
    assert result["content_size_bytes"] > 0


@patch("fastapi_app.services.local_download_service.session")
def test_download_kaggle_with_kaggle_json(mock_session, tmp_path):
    """Test Kaggle download using ~/.kaggle/kaggle.json credentials"""
    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, 'w') as zf:
        zf.writestr("data.csv", "content")
    zip_buffer.seek(0)
    
    mock_response = MagicMock()
    mock_response.raw = zip_buffer
    mock_response.raw.decode_content = True
    mock_response.raise_for_status.return_value = None
    mock_session.get.return_value.__enter__.return_value = mock_response
    
    kaggle_creds = {"username": "json_user", "key": "json_key"}
    
    with patch.dict(os.environ, {"LOCAL_STORAGE_DIR": str(tmp_path)}, clear=True):
        with patch("os.path.exists", return_value=True):
            with patch("builtins.open", mock_open(read_data=json.dumps(kaggle_creds))):
                result = local_download_service.download_kaggle_to_local(
                    "https://www.kaggle.com/datasets/owner/dataset", "prefix"
                )
    
    assert result["file_count"] == 1


def test_download_kaggle_invalid_url():
    """Test error with invalid Kaggle URL"""
    with pytest.raises(ValueError, match="Invalid Kaggle dataset URL"):
        local_download_service.download_kaggle_to_local(
            "https://www.kaggle.com/invalid", "prefix"
        )


def test_download_kaggle_missing_credentials():
    """Test error when Kaggle credentials are missing"""
    with patch.dict(os.environ, {}, clear=True):
        with patch("os.path.exists", return_value=False):
            with pytest.raises(Exception, match="Kaggle credentials not found"):
                local_download_service.download_kaggle_to_local(
                    "https://www.kaggle.com/datasets/owner/dataset", "prefix"
                )


@patch("fastapi_app.services.local_download_service.session")
def test_download_kaggle_skip_directories(mock_session, tmp_path):
    """Test that directory entries are skipped in Kaggle downloads"""
    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, 'w') as zf:
        zf.writestr("dir/", "")  # Directory
        zf.writestr("file.csv", "content")
    zip_buffer.seek(0)
    
    mock_response = MagicMock()
    mock_response.raw = zip_buffer
    mock_response.raw.decode_content = True
    mock_response.raise_for_status.return_value = None
    mock_session.get.return_value.__enter__.return_value = mock_response
    
    with patch.dict(os.environ, {
        "LOCAL_STORAGE_DIR": str(tmp_path),
        "KAGGLE_USERNAME": "user",
        "KAGGLE_KEY": "key"
    }):
        result = local_download_service.download_kaggle_to_local(
            "https://www.kaggle.com/datasets/owner/dataset", "prefix"
        )
    
    assert result["file_count"] == 1


# ========== Main Dispatcher Tests ==========

def test_download_artifact_to_local_github():
    """Test dispatcher routes GitHub URLs correctly"""
    with patch("fastapi_app.services.local_download_service.download_github_repo_local") as mock_gh:
        mock_gh.return_value = {"file_count": 1}
        
        local_download_service.download_artifact_to_local(
            "https://github.com/owner/repo", "prefix"
        )
        
        mock_gh.assert_called_once()


def test_download_artifact_to_local_huggingface():
    """Test dispatcher routes HuggingFace URLs correctly"""
    with patch("fastapi_app.services.local_download_service.download_huggingface_model_local") as mock_hf:
        mock_hf.return_value = {"file_count": 1}
        
        local_download_service.download_artifact_to_local(
            "https://huggingface.co/owner/model", "prefix"
        )
        
        mock_hf.assert_called_once()


def test_download_artifact_to_local_kaggle():
    """Test dispatcher routes Kaggle URLs correctly"""
    with patch("fastapi_app.services.local_download_service.download_kaggle_to_local") as mock_kg:
        mock_kg.return_value = {"file_count": 1}
        
        local_download_service.download_artifact_to_local(
            "https://www.kaggle.com/datasets/owner/dataset", "prefix"
        )
        
        mock_kg.assert_called_once()


def test_download_artifact_to_local_unsupported():
    """Test error for unsupported URLs"""
    with pytest.raises(ValueError, match="Unsupported URL"):
        local_download_service.download_artifact_to_local(
            "https://unsupported.com/data", "prefix"
        )
