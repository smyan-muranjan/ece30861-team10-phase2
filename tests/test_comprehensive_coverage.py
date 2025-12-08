import pytest
import io
import os
import zipfile
import json
import asyncio
from unittest.mock import patch, MagicMock, mock_open, ANY
from fastapi.testclient import TestClient
from fastapi_app.main import app

@pytest.fixture
def client():
    return TestClient(app)

# === API Tests ===

def test_create_artifact_success_patched(client):
    with patch("fastapi_app.api.artifacts.get_artifact_metadata") as mock_meta, \
         patch("fastapi_app.api.artifacts.check_artifact_exists", return_value=None), \
         patch("fastapi_app.api.artifacts.create_artifact_db", return_value=1), \
         patch("fastapi_app.api.artifacts.rate_artifact", return_value=({}, 0.8, True, {})), \
         patch("fastapi_app.api.artifacts.save_rating"), \
         patch("fastapi_app.api.artifacts.download_artifact_to_s3", return_value={"file_count": 5}), \
         patch("fastapi_app.services.zip_service.create_zip_from_storage", return_value={"file_count": 1}), \
         patch("fastapi_app.database.get_db") as mock_db, \
         patch("fastapi_app.services.storage_adapter.generate_download_url", return_value="http://dl"), \
         patch("fastapi_app.services.storage_adapter.list_objects", return_value=[]):
        
        mock_meta.return_value = ("model", "my-model", "1.0", MagicMock())
        mock_db.return_value.__enter__.return_value = MagicMock()
        
        response = client.post("/artifact/model", json={"url": "http://github.com/a/b"})
        assert response.status_code == 201

def test_search_by_regex_success(client):
    with patch("fastapi_app.services.artifact_service.search_artifacts_by_regex") as mock_search:
        mock_search.return_value = [{"id": 1, "name": "test-artifact", "type": "model"}]
        response = client.post("/artifact/byRegEx", json={"regex": "^test.*"})
        assert response.status_code == 200

# === Service Unit Tests ===

@pytest.mark.asyncio
async def test_search_artifacts():
    from fastapi_app.services.artifact_service import search_artifacts
    
    # Patch get_db specifically for the service
    with patch("fastapi_app.services.artifact_service.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        # Setup mocks for fetchall (results) AND fetchone (count)
        # Sequence: execute(query) -> fetchall() -> execute(count) -> fetchone()
        mock_cursor.fetchall.return_value = [{"id": 1, "name": "art1", "type": "model", "version": "1.0"}]
        mock_cursor.fetchone.return_value = [1]
        
        # Mock rows to list dict conversion manually if the service assumes raw tuples
        # Based on service code: rows = cursor.fetchall(), results = [{"id": row[0]...}]
        mock_cursor.fetchall.return_value = [(1, "art1", "1.0", "model")]

        results, count = await search_artifacts(name="art1")
        assert count == 1
        assert results[0]["name"] == "art1"

def test_local_download_github():
    from fastapi_app.services.local_download_service import download_github_repo_local
    
    zip_bytes = b"PK\x03\x04..." # Minimal zip header
    
    # Patch the requests module imported in local_download_service
    with patch("fastapi_app.services.local_download_service.requests") as mock_requests, \
         patch("builtins.open", mock_open()) as mock_file, \
         patch("os.makedirs"), \
         patch("zipfile.ZipFile"), \
         patch("os.path.getsize", return_value=10):
        
        mock_resp = MagicMock()
        mock_resp.raw = io.BytesIO(zip_bytes)
        mock_resp.raw.decode_content = True
        mock_requests.get.return_value.__enter__.return_value = mock_resp
        
        # Should NOT raise 404 now because we mock the response
        res = download_github_repo_local("https://github.com/u/r", "prefix")
        assert res["file_count"] == 0 # Mocked zipfile returns empty

@pytest.mark.asyncio
async def test_search_by_regex_service_logic():
    from fastapi_app.services.artifact_service import search_artifacts_by_regex
    
    with patch("fastapi_app.services.artifact_service.get_db") as mock_db, \
         patch("multiprocessing.Process") as mock_proc, \
         patch("multiprocessing.Queue") as mock_queue:
        
        mock_conn = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value.fetchall.return_value = [(1, "match-me", "model")]
        
        # Queue returns result
        mock_queue.return_value.empty.return_value = False
        mock_queue.return_value.get.return_value = [{"id": 1, "name": "match-me", "type": "model"}]
        
        # Process is NOT alive, so timeout loop breaks immediately
        mock_proc.return_value.is_alive.return_value = False
        
        results = await search_artifacts_by_regex("^match.*")
        assert len(results) == 1