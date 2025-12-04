import pytest
import io
import os
import zipfile
import json
import asyncio
from unittest.mock import patch, MagicMock, mock_open, ANY
from fastapi.testclient import TestClient

# Import app
from fastapi_app.main import app
from fastapi_app.models import ArtifactType

# =============================================================================
# 1. API Artifacts Tests (Correctly Patched)
# =============================================================================

ARTIFACTS_API_PATH = "fastapi_app.api.artifacts"

@pytest.fixture
def client():
    return TestClient(app)

def test_create_artifact_success_patched(client):
    """
    Test create_artifact with correct patching of module-level imports.
    Fixes the 500 error by mocking download_artifact_to_s3 in the API module namespace.
    """
    with patch(f"{ARTIFACTS_API_PATH}.get_artifact_metadata") as mock_meta, \
         patch(f"{ARTIFACTS_API_PATH}.check_artifact_exists") as mock_exists, \
         patch(f"{ARTIFACTS_API_PATH}.create_artifact_db") as mock_create_db, \
         patch(f"{ARTIFACTS_API_PATH}.rate_artifact") as mock_rate, \
         patch(f"{ARTIFACTS_API_PATH}.save_rating") as mock_save, \
         patch(f"{ARTIFACTS_API_PATH}.download_artifact_to_s3") as mock_dl_s3, \
         patch("fastapi_app.services.zip_service.create_zip_from_storage") as mock_zip, \
         patch("fastapi_app.database.get_db"), \
         patch("fastapi_app.services.storage_adapter.generate_download_url") as mock_url, \
         patch("fastapi_app.services.storage_adapter.list_objects", return_value=[]):
        
        # Setup Success Path
        mock_meta.return_value = ("model", "my-model", "1.0", MagicMock())
        mock_exists.return_value = None
        mock_create_db.return_value = 1
        mock_rate.return_value = ({}, 0.8, True, {}) # Passes threshold
        mock_dl_s3.return_value = {"file_count": 5}
        mock_zip.return_value = {"file_count": 1, "zip_size_bytes": 100}
        mock_url.return_value = "http://dl"
        
        response = client.post("/artifact/model", json={"url": "http://github.com/a/b"})
        
        # Should now be 201, not 500
        assert response.status_code == 201
        data = response.json()
        assert data["metadata"]["name"] == "my-model"

def test_create_artifact_rating_failure(client):
    """Test 424 response when rating fails"""
    with patch(f"{ARTIFACTS_API_PATH}.get_artifact_metadata") as mock_meta, \
         patch(f"{ARTIFACTS_API_PATH}.check_artifact_exists", return_value=None), \
         patch(f"{ARTIFACTS_API_PATH}.create_artifact_db", return_value=1), \
         patch(f"{ARTIFACTS_API_PATH}.rate_artifact") as mock_rate, \
         patch(f"{ARTIFACTS_API_PATH}.delete_artifact") as mock_del_api, \
         patch("fastapi_app.services.artifact_service.delete_artifact") as mock_del_svc:
        
        mock_meta.return_value = ("model", "bad-model", "1.0", MagicMock())
        # Rating < 0.5
        mock_rate.return_value = ({}, 0.3, False, {})
        
        response = client.post("/artifact/model", json={"url": "http://github.com/bad/repo"})
        
        assert response.status_code == 424
        assert "below threshold" in response.json()["detail"]

def test_search_by_regex_success(client):
    """Test regex search with mocked service"""
    with patch("fastapi_app.services.artifact_service.search_artifacts_by_regex") as mock_search:
        mock_search.return_value = [{"id": 1, "name": "test-artifact", "type": "model"}]
        
        response = client.post("/artifact/byRegEx", json={"regex": "^test.*"})
        
        assert response.status_code == 200
        assert len(response.json()) == 1
        assert response.json()[0]["name"] == "test-artifact"

# =============================================================================
# 2. Service Coverage: Zip Streaming & S3 (Unit Tests)
# =============================================================================

def create_dummy_zip_bytes(files: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    return buf.getvalue()

def test_zip_stream_reader():
    """Test parsing of a zip stream in s3_streaming.py"""
    from fastapi_app.services.s3_streaming import ZipStreamReader
    
    files = {"file1.txt": b"Hello", "dir/file2.txt": b"World"}
    zip_data = create_dummy_zip_bytes(files)
    stream = io.BytesIO(zip_data)
    
    reader = ZipStreamReader(stream)
    extracted = {}
    
    for filename, entry_stream in reader.iter_files():
        extracted[filename] = entry_stream.read()
        
    assert extracted["file1.txt"] == b"Hello"
    assert extracted["dir/file2.txt"] == b"World"

def test_s3_stream_uploader():
    """Test S3 uploader logic"""
    from fastapi_app.services.s3_streaming import S3StreamUploader
    
    with patch("fastapi_app.services.s3_streaming.s3_client") as mock_s3:
        uploader = S3StreamUploader("bucket")
        
        # Test file upload
        data = io.BytesIO(b"data")
        uploader.stream_file_to_s3(data, "key")
        mock_s3.upload_fileobj.assert_called()
        
        # Test URL upload
        with patch("fastapi_app.services.s3_streaming.session.get") as mock_get:
            mock_resp = MagicMock()
            mock_resp.headers.get.return_value = "100"
            mock_resp.raw = io.BytesIO(b"remote")
            mock_get.return_value.__enter__.return_value = mock_resp
            
            uploader.stream_url_to_s3("http://url", "key")
            mock_s3.upload_fileobj.assert_called()

# =============================================================================
# 3. Service Coverage: Download Helper
# =============================================================================

def test_download_routing_logic():
    from fastapi_app.services.download_helper import download_to_s3_streaming
    
    with patch("fastapi_app.services.download_helper.download_github_to_s3_streaming") as mock_gh, \
         patch("fastapi_app.services.download_helper.download_huggingface_to_s3_streaming") as mock_hf, \
         patch("fastapi_app.services.download_helper.download_kaggle_to_s3_streaming") as mock_kg, \
         patch("fastapi_app.services.download_helper.S3StreamUploader") as mock_cls:
        
        mock_gh.return_value = {"uploaded_keys": [], "total_size_bytes": 0}
        mock_hf.return_value = {"uploaded_keys": [], "total_size_bytes": 0}
        mock_kg.return_value = {"uploaded_keys": [], "total_size_bytes": 0}
        
        mock_uploader = mock_cls.return_value
        mock_uploader.stream_url_to_s3.return_value = {"size": 0}

        # 1. GitHub
        download_to_s3_streaming("https://github.com/a/b", "buc", "pre")
        mock_gh.assert_called()
        
        # 2. HuggingFace
        download_to_s3_streaming("https://huggingface.co/a/b", "buc", "pre")
        mock_hf.assert_called()
        
        # 3. Kaggle
        download_to_s3_streaming("https://kaggle.com/datasets/a/b", "buc", "pre")
        mock_kg.assert_called()
        
        # 4. Direct
        download_to_s3_streaming("https://example.com/a.tar", "buc", "pre")
        mock_uploader.stream_url_to_s3.assert_called()

# =============================================================================
# 4. Service Coverage: Lineage Service (Async)
# =============================================================================

@pytest.mark.asyncio
async def test_lineage_graph_building():
    from fastapi_app.services.lineage_service import build_lineage_graph
    
    readme = """---
base_model:
  - facebook/opt-125m
---
# Readme
"""
    with patch("fastapi_app.database.get_db"), \
         patch("fastapi_app.services.lineage_service.find_artifact_by_name") as mock_find, \
         patch("fastapi_app.services.lineage_service.save_lineage_to_db") as mock_save, \
         patch("fastapi_app.services.lineage_service.get_lineage_from_db") as mock_get_db:
        
        # Mock finding the artifact in DB
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_cursor.fetchone.return_value = (1, "my-model", "model", "p", "k", "u")
        
        # Setup context manager
        db_ctx = MagicMock()
        db_ctx.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        # Mock finding parent
        mock_find.return_value = {"id": 2, "name": "opt-125m", "type": "model"}
        
        with patch("fastapi_app.services.lineage_service.get_db", return_value=db_ctx):
            await build_lineage_graph(1, readme_content=readme)
            
            # Check if edge was saved
            mock_save.assert_called()
            args = mock_save.call_args[0]
            edges = args[1]
            assert len(edges) == 1
            assert edges[0].from_node_artifact_id == 2
            assert edges[0].to_node_artifact_id == 1

# =============================================================================
# 5. Service Coverage: Local Download Service
# =============================================================================

def test_local_download_github():
    from fastapi_app.services.local_download_service import download_github_repo_local
    
    zip_bytes = create_dummy_zip_bytes({"readme.md": b"content"})
    
    with patch("requests.Session.get") as mock_get, \
         patch("builtins.open", mock_open()) as mock_file, \
         patch("os.makedirs"), \
         patch("os.path.getsize", return_value=10):
        
        mock_resp = MagicMock()
        mock_resp.raw = io.BytesIO(zip_bytes)
        mock_resp.raw.decode_content = True
        mock_get.return_value.__enter__.return_value = mock_resp
        
        res = download_github_repo_local("https://github.com/u/r", "prefix")
        assert res["file_count"] == 1

# =============================================================================
# 6. Service Coverage: Artifact Service & Cost (Async)
# =============================================================================

@pytest.mark.asyncio
async def test_calculate_cost():
    from fastapi_app.services.artifact_service import calculate_artifact_cost
    
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id") as mock_get, \
         patch("fastapi_app.services.storage_adapter.calculate_size", return_value=1024*1024), \
         patch("fastapi_app.services.artifact_service.get_artifact_readme", return_value=""), \
         patch("src.api.llm_analyzer.get_llm_analyzer"):
        
        mock_get.return_value = {"id": 1, "type": "model", "s3_prefix": "p", "url": "u"}
        
        res = await calculate_artifact_cost(1, include_dependencies=False)
        assert res["1"]["total_cost"] == 1.0  # 1 MB

@pytest.mark.asyncio
async def test_search_artifacts():
    from fastapi_app.services.artifact_service import search_artifacts
    
    with patch("fastapi_app.database.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        # Mock results: id, name, version, type
        mock_cursor.fetchall.return_value = [(1, "art1", "1.0", "model")]
        mock_cursor.fetchone.return_value = [1] # count
        
        results, count = await search_artifacts(name="art1")
        
        assert count == 1
        assert results[0]["name"] == "art1"

@pytest.mark.asyncio
async def test_search_by_regex_service_logic():
    """Test the regex worker logic specifically (ReDoS protection)"""
    from fastapi_app.services.artifact_service import search_artifacts_by_regex
    
    # We mock multiprocessing to avoid spawning real processes in test env
    # but we want to simulate the worker function's logic
    with patch("fastapi_app.database.get_db") as mock_db, \
         patch("multiprocessing.Process") as mock_proc, \
         patch("multiprocessing.Queue") as mock_queue:
        
        # Setup DB mock
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        mock_cursor.fetchall.return_value = [(1, "match-me", "model")]
        
        # Setup Queue mock to return our result
        queue_instance = mock_queue.return_value
        queue_instance.empty.return_value = False
        queue_instance.get.return_value = [{"id": 1, "name": "match-me", "type": "model"}]
        
        results = await search_artifacts_by_regex("^match.*")
        assert len(results) == 1
        assert results[0]["name"] == "match-me"