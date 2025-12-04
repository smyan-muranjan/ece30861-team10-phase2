import pytest
import io
import os
import zipfile
import json
from unittest.mock import patch, MagicMock, mock_open
from fastapi.testclient import TestClient

# Import app creation
from fastapi_app.main import app
from fastapi_app.models import ArtifactType

@pytest.fixture
def client():
    return TestClient(app)

# =============================================================================
# 1. API Artifacts Tests (Fixed Patching)
# =============================================================================

# When testing api/artifacts.py, we must patch the names AS THEY ARE IMPORTED in that file
# if they are top-level imports.
ARTIFACTS_API_PATH = "fastapi_app.api.artifacts"

def test_create_artifact_success_fixed(client):
    """
    Test create_artifact with correct patching of top-level imports in api/artifacts.py
    """
    with patch(f"{ARTIFACTS_API_PATH}.get_artifact_metadata") as mock_meta, \
         patch(f"{ARTIFACTS_API_PATH}.check_artifact_exists") as mock_exists, \
         patch(f"{ARTIFACTS_API_PATH}.create_artifact_db") as mock_create_db, \
         patch(f"{ARTIFACTS_API_PATH}.rate_artifact") as mock_rate, \
         patch(f"{ARTIFACTS_API_PATH}.save_rating") as mock_save, \
         patch("fastapi_app.services.download_service.download_artifact_to_s3") as mock_dl_s3, \
         patch("fastapi_app.services.zip_service.create_zip_from_storage") as mock_zip, \
         patch("fastapi_app.database.get_db"), \
         patch("fastapi_app.services.storage_adapter.generate_download_url") as mock_url, \
         patch("fastapi_app.services.storage_adapter.list_objects", return_value=[]):
        
        # Setup Success Path
        mock_meta.return_value = ("model", "my-model", "1.0", MagicMock())
        mock_exists.return_value = None # Does not exist
        mock_create_db.return_value = 1
        mock_rate.return_value = ({}, 0.8, True, {}) # Passes threshold
        mock_dl_s3.return_value = {"file_count": 5}
        mock_zip.return_value = {"file_count": 1, "zip_size_bytes": 100}
        mock_url.return_value = "http://dl"
        
        response = client.post("/artifact/model", json={"url": "http://github.com/a/b"})
        
        assert response.status_code == 201
        data = response.json()
        assert data["metadata"]["name"] == "my-model"
        assert data["metadata"]["id"] == 1

def test_create_artifact_rating_failure_fixed(client):
    """Test rejection when rating is too low"""
    with patch(f"{ARTIFACTS_API_PATH}.get_artifact_metadata") as mock_meta, \
         patch(f"{ARTIFACTS_API_PATH}.check_artifact_exists", return_value=None), \
         patch(f"{ARTIFACTS_API_PATH}.create_artifact_db", return_value=1), \
         patch(f"{ARTIFACTS_API_PATH}.rate_artifact") as mock_rate, \
         patch("fastapi_app.services.artifact_service.delete_artifact") as mock_del:
        
        mock_meta.return_value = ("model", "bad-model", "1.0", MagicMock())
        # Rating < 0.5
        mock_rate.return_value = ({}, 0.3, False, {})
        
        response = client.post("/artifact/model", json={"url": "http://github.com/bad/repo"})
        
        assert response.status_code == 424
        assert "below threshold" in response.json()["detail"]
        mock_del.assert_called_with(1)

# =============================================================================
# 2. Service Coverage: Zip Service & Streaming (Unit Tests)
# =============================================================================

def create_dummy_zip_bytes(files: dict) -> bytes:
    """Helper to create a valid zip file in memory"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    return buf.getvalue()

def test_zip_stream_reader():
    """Test the ZipStreamReader class in s3_streaming.py"""
    from fastapi_app.services.s3_streaming import ZipStreamReader
    
    # Create a real zip
    files = {
        "file1.txt": b"Hello World",
        "dir/file2.txt": b"Nested content"
    }
    zip_data = create_dummy_zip_bytes(files)
    stream = io.BytesIO(zip_data)
    
    reader = ZipStreamReader(stream)
    extracted = {}
    
    for filename, entry_stream in reader.iter_files():
        extracted[filename] = entry_stream.read()
        
    assert extracted["file1.txt"] == b"Hello World"
    assert extracted["dir/file2.txt"] == b"Nested content"

def test_s3_stream_uploader():
    """Test S3StreamUploader"""
    from fastapi_app.services.s3_streaming import S3StreamUploader
    
    with patch("fastapi_app.services.s3_streaming.s3_client") as mock_s3:
        uploader = S3StreamUploader("my-bucket")
        
        # Test file stream
        data = io.BytesIO(b"content")
        uploader.stream_file_to_s3(data, "key")
        mock_s3.upload_fileobj.assert_called()
        
        # Test URL stream (mocking requests)
        with patch("fastapi_app.services.s3_streaming.session.get") as mock_get:
            mock_resp = MagicMock()
            mock_resp.headers.get.return_value = "100"
            mock_resp.raw = io.BytesIO(b"remote content")
            mock_get.return_value.__enter__.return_value = mock_resp
            
            uploader.stream_url_to_s3("http://url", "key")
            mock_s3.upload_fileobj.assert_called()

# =============================================================================
# 3. Service Coverage: Download Helper
# =============================================================================

def test_download_helper_routing():
    """Test that download_to_s3_streaming routes to correct function"""
    from fastapi_app.services.download_helper import download_to_s3_streaming
    
    with patch("fastapi_app.services.download_helper.download_github_to_s3_streaming") as mock_gh, \
         patch("fastapi_app.services.download_helper.download_huggingface_to_s3_streaming") as mock_hf, \
         patch("fastapi_app.services.download_helper.download_kaggle_to_s3_streaming") as mock_kg, \
         patch("fastapi_app.services.download_helper.S3StreamUploader") as mock_uploader:
        
        # Mock returns
        mock_gh.return_value = {"uploaded_keys": ["k1"], "total_size_bytes": 10}
        mock_hf.return_value = {"uploaded_keys": ["k2"], "total_size_bytes": 20}
        mock_kg.return_value = {"uploaded_keys": ["k3"], "total_size_bytes": 30}
        
        # 1. GitHub
        res = download_to_s3_streaming("https://github.com/u/r", "b", "p")
        assert res["is_github"] is True
        mock_gh.assert_called()
        
        # 2. HuggingFace
        res = download_to_s3_streaming("https://huggingface.co/u/r", "b", "p")
        assert res["is_huggingface"] is True
        mock_hf.assert_called()
        
        # 3. Kaggle
        res = download_to_s3_streaming("https://kaggle.com/datasets/u/d", "b", "p")
        assert res["is_kaggle"] is True
        mock_kg.assert_called()
        
        # 4. Direct
        mock_uploader_inst = mock_uploader.return_value
        mock_uploader_inst.stream_url_to_s3.return_value = {"size": 100}
        res = download_to_s3_streaming("https://example.com/file.tar", "b", "p")
        mock_uploader_inst.stream_url_to_s3.assert_called()

# =============================================================================
# 4. Service Coverage: Lineage Service
# =============================================================================

@pytest.mark.asyncio
async def test_lineage_extraction_and_building():
    """Test lineage metadata extraction and graph building"""
    from fastapi_app.services.lineage_service import build_lineage_graph, extract_metadata_from_readme
    
    readme_content = """---
base_model:
  - facebook/opt-125m
  - mistralai/Mistral-7B
---
# My Model
"""
    
    with patch("fastapi_app.database.get_db"), \
         patch("fastapi_app.services.lineage_service.find_artifact_by_name") as mock_find, \
         patch("fastapi_app.services.lineage_service.save_lineage_to_db") as mock_save, \
         patch("fastapi_app.services.lineage_service.get_lineage_from_db") as mock_get_graph, \
         patch("fastapi_app.services.storage_adapter.list_objects") as mock_list, \
         patch("fastapi_app.services.storage_adapter.get_from_storage") as mock_get_file:
        
        # Mock artifact DB return (called inside build_lineage_graph)
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        # id, name, type, s3_prefix, zip_key, url
        mock_cursor.fetchone.return_value = (1, "my-finetune", "model", "prefix", "key", "url")
        # Context manager for get_db
        db_ctx = MagicMock()
        db_ctx.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        # Mock finding parent artifacts
        mock_find.side_effect = lambda name: {"id": 10, "name": "opt-125m", "type": "model"} if "opt" in name else None
        
        # Test build_lineage_graph
        # Pass readme_content directly to skip S3 fetch
        with patch("fastapi_app.services.lineage_service.get_db", return_value=db_ctx):
            await build_lineage_graph(1, readme_content=readme_content)
            
            # Should have called save_lineage_to_db
            mock_save.assert_called()
            call_args = mock_save.call_args[0]
            artifact_id, edges = call_args
            
            assert artifact_id == 1
            # We found opt-125m, but maybe not mistral if mock returned None
            # Based on side_effect above, only 'opt' returns an artifact
            assert len(edges) == 1
            assert edges[0].from_node_artifact_id == 10
            assert edges[0].to_node_artifact_id == 1
            assert edges[0].relationship == "base_model"

# =============================================================================
# 5. Service Coverage: Local Download Service
# =============================================================================

def test_local_download_services():
    from fastapi_app.services.local_download_service import download_github_repo_local
    
    # Create dummy zip bytes
    zip_bytes = create_dummy_zip_bytes({"readme.md": b"content"})
    
    with patch("requests.Session.get") as mock_get, \
         patch("builtins.open", mock_open()) as mock_file, \
         patch("os.makedirs"), \
         patch("os.path.getsize", return_value=100):
        
        # Mock Response
        mock_resp = MagicMock()
        mock_resp.raw = io.BytesIO(zip_bytes)
        mock_resp.raw.decode_content = True
        mock_get.return_value.__enter__.return_value = mock_resp
        
        # Test GitHub local download
        result = download_github_repo_local("https://github.com/u/r", "prefix")
        
        assert result["file_count"] == 1
        assert result["content_size_bytes"] == 100
        assert "storage_path" in result

# =============================================================================
# 6. Service Coverage: Artifact Cost
# =============================================================================

@pytest.mark.asyncio
async def test_calculate_artifact_cost():
    from fastapi_app.services.artifact_service import calculate_artifact_cost
    
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id") as mock_get, \
         patch("fastapi_app.services.storage_adapter.calculate_size") as mock_size, \
         patch("fastapi_app.services.artifact_service.get_artifact_readme", return_value="Dep: https://huggingface.co/datasets/glue"), \
         patch("src.api.llm_analyzer.get_llm_analyzer") as mock_analyzer_cls, \
         patch("fastapi_app.services.artifact_service.search_artifacts") as mock_search:
        
        # 1. Main artifact
        mock_get.side_effect = [
            {"id": 1, "type": "model", "s3_prefix": "p1", "url": "u1"}, # First call
            {"id": 2, "type": "dataset", "s3_prefix": "p2"}             # Dependency call
        ]
        mock_size.side_effect = [10*1024*1024, 5*1024*1024] # 10MB, 5MB
        
        # 2. Mock LLM Analyzer
        mock_analyzer = MagicMock()
        mock_analyzer.analyze_dependencies.return_value = {"datasets": ["https://huggingface.co/datasets/glue"], "code": []}
        mock_analyzer_cls.return_value = mock_analyzer
        
        # 3. Mock Search to find dependency
        mock_search.return_value = ([{"id": 2}], 1)
        
        # Execute
        result = await calculate_artifact_cost(1, include_dependencies=True)
        
        # Check result
        # Main artifact: 10MB
        # Dependency: 5MB
        # Total for 1: 15MB
        assert str(1) in result
        assert result[str(1)]["standalone_cost"] == 10.0
        assert result[str(1)]["total_cost"] == 15.0