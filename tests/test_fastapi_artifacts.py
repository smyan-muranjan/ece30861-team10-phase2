"""
Comprehensive tests for api/artifacts.py
Targets 80%+ coverage for all endpoints including error paths
"""

import json
from unittest.mock import MagicMock, Mock, patch, AsyncMock

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from fastapi_app.main import app
from fastapi_app.models import ArtifactType


client = TestClient(app)


# ========== Search by Regex Tests ==========

def test_search_regex_missing_header():
    """Test regex search with missing auth header (warning only)"""
    with patch("fastapi_app.services.artifact_service.search_artifacts_by_regex", new_callable=AsyncMock) as mock_search:
        mock_search.return_value = []
        response = client.post("/artifact/byRegEx", json={"regex": "test.*"})
        assert response.status_code in [200, 404]


def test_search_regex_empty_regex():
    """Test regex search with empty regex string"""
    response = client.post("/artifact/byRegEx", json={"regex": "   "})
    assert response.status_code == 400
    assert "empty regex" in response.json()["detail"].lower()


def test_search_regex_timeout_redos():
    """Test ReDoS detection via timeout"""
    with patch("fastapi_app.services.artifact_service.search_artifacts_by_regex", new_callable=AsyncMock) as mock_search:
        mock_search.side_effect = ValueError("Regex search timed out - potential ReDoS")
        
        response = client.post("/artifact/byRegEx", json={"regex": "(a+)+b"})
        assert response.status_code == 400
        assert "timed out" in response.json()["detail"].lower()


def test_search_regex_server_error():
    """Test unexpected error in regex search"""
    with patch("fastapi_app.services.artifact_service.search_artifacts_by_regex", new_callable=AsyncMock) as mock_search:
        mock_search.side_effect = Exception("Database connection failed")
        
        response = client.post("/artifact/byRegEx", json={"regex": "test"})
        assert response.status_code == 500


# ========== Create Artifact Tests ==========

def test_create_artifact_type_mismatch_detected():
    """Test when URL category doesn't match path artifact_type"""
    # Patch get_artifact_metadata in api.artifacts because it's a top-level import there
    with patch("fastapi_app.api.artifacts.get_artifact_metadata", new_callable=AsyncMock) as mock_meta:
        mock_meta.return_value = ("dataset", "my-data", "1.0", Mock())
        
        response = client.post("/artifact/model", json={"url": "https://hf.co/datasets/data"})
        assert response.status_code == 400
        assert "mismatch" in response.json()["detail"].lower()


def test_create_artifact_name_override():
    """Test creating artifact with custom name override"""
    with patch("fastapi_app.api.artifacts.get_artifact_metadata", new_callable=AsyncMock) as mock_meta, \
         patch("fastapi_app.api.artifacts.check_artifact_exists", new_callable=AsyncMock) as mock_exists, \
         patch("fastapi_app.api.artifacts.create_artifact_db", new_callable=AsyncMock) as mock_create, \
         patch("fastapi_app.api.artifacts.rate_artifact", new_callable=AsyncMock) as mock_rate, \
         patch("fastapi_app.api.artifacts.save_rating", new_callable=AsyncMock) as mock_save, \
         patch("fastapi_app.services.storage_adapter.list_objects", new_callable=AsyncMock) as mock_list, \
         patch("fastapi_app.services.storage_adapter.object_exists") as mock_obj_exists, \
         patch("fastapi_app.api.artifacts.download_artifact_to_s3", new_callable=AsyncMock) as mock_dl, \
         patch("fastapi_app.services.zip_service.create_zip_from_storage", new_callable=AsyncMock) as mock_zip, \
         patch("fastapi_app.services.lineage_service.build_lineage_graph", new_callable=AsyncMock) as mock_lineage, \
         patch("fastapi_app.database.get_db") as mock_db, \
         patch("fastapi_app.services.storage_adapter.generate_download_url") as mock_url:
        
        mock_meta.return_value = ("model", "extracted-name", "1.0", Mock(readme_text=""))
        mock_exists.return_value = None
        mock_create.return_value = 1
        mock_rate.return_value = ({}, 0.8, True, {})
        mock_list.return_value = []
        mock_obj_exists.return_value = False
        mock_dl.return_value = {"file_count": 1}
        mock_zip.return_value = {"file_count": 1, "zip_size_bytes": 100}
        mock_url.return_value = "http://download"
        
        # Correctly mock the context manager for get_db
        mock_conn = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        
        response = client.post("/artifact/model", 
                               json={"url": "https://url.com", "name": "custom-name"})
        
        assert response.status_code == 201
        assert mock_create.call_args[1]["name"] == "custom-name"


def test_create_model_rating_exception():
    """Test handling of rating failure for models"""
    with patch("fastapi_app.api.artifacts.get_artifact_metadata", new_callable=AsyncMock) as mock_meta, \
         patch("fastapi_app.api.artifacts.check_artifact_exists", new_callable=AsyncMock) as mock_exists, \
         patch("fastapi_app.api.artifacts.create_artifact_db", new_callable=AsyncMock) as mock_create, \
         patch("fastapi_app.api.artifacts.rate_artifact", new_callable=AsyncMock) as mock_rate, \
         patch("fastapi_app.services.artifact_service.delete_artifact", new_callable=AsyncMock) as mock_delete, \
         patch("fastapi_app.database.get_db") as mock_db:
        
        mock_meta.return_value = ("model", "test-model", "1.0", Mock())
        mock_exists.return_value = None
        mock_create.return_value = 1
        mock_rate.side_effect = Exception("Rating system crashed")
        
        mock_conn = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn

        response = client.post("/artifact/model", json={"url": "https://url.com"})
        
        assert response.status_code == 400
        assert "Failed to rate" in response.json()["detail"]
        mock_delete.assert_called_with(1)


def test_create_artifact_existing_files_optimization():
    """Test optimization when artifact files already exist"""
    with patch("fastapi_app.api.artifacts.get_artifact_metadata", new_callable=AsyncMock) as mock_meta, \
         patch("fastapi_app.api.artifacts.check_artifact_exists", new_callable=AsyncMock) as mock_exists, \
         patch("fastapi_app.api.artifacts.create_artifact_db", new_callable=AsyncMock) as mock_create, \
         patch("fastapi_app.services.storage_adapter.list_objects", new_callable=AsyncMock) as mock_list, \
         patch("fastapi_app.services.storage_adapter.object_exists") as mock_obj_exists, \
         patch("fastapi_app.services.zip_service.create_zip_from_storage", new_callable=AsyncMock) as mock_zip, \
         patch("fastapi_app.database.get_db") as mock_db, \
         patch("fastapi_app.services.storage_adapter.generate_download_url") as mock_url, \
         patch("fastapi_app.api.artifacts.download_artifact_to_s3", new_callable=AsyncMock) as mock_dl:
        
        mock_meta.return_value = ("dataset", "data", "1.0", Mock())
        mock_exists.return_value = None
        mock_create.return_value = 1
        mock_list.return_value = ["file1", "file2"]  # Files exist
        mock_obj_exists.return_value = False
        mock_zip.return_value = {"file_count": 2, "zip_size_bytes": 1024}
        mock_url.return_value = "http://download"
        
        mock_conn = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        
        response = client.post("/artifact/dataset", json={"url": "https://url.com"})
        
        assert response.status_code == 201
        # Should skip download since files exist
        mock_dl.assert_not_called()


def test_create_artifact_existing_archive():
    """Test when archive already exists (caching)"""
    with patch("fastapi_app.api.artifacts.get_artifact_metadata", new_callable=AsyncMock) as mock_meta, \
         patch("fastapi_app.api.artifacts.check_artifact_exists", new_callable=AsyncMock) as mock_exists, \
         patch("fastapi_app.api.artifacts.create_artifact_db", new_callable=AsyncMock) as mock_create, \
         patch("fastapi_app.services.storage_adapter.list_objects", new_callable=AsyncMock) as mock_list, \
         patch("fastapi_app.services.storage_adapter.object_exists") as mock_obj_exists, \
         patch("fastapi_app.api.artifacts.download_artifact_to_s3", new_callable=AsyncMock) as mock_dl, \
         patch("fastapi_app.database.get_db") as mock_db, \
         patch("fastapi_app.services.storage_adapter.generate_download_url") as mock_url:
        
        mock_meta.return_value = ("code", "repo", "1.0", Mock())
        mock_exists.return_value = None
        mock_create.return_value = 1
        mock_list.return_value = []
        mock_obj_exists.return_value = True  # Archive exists
        mock_dl.return_value = {"file_count": 5}
        mock_url.return_value = "http://download"
        
        mock_conn = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        
        response = client.post("/artifact/code", json={"url": "https://github.com/owner/repo"})
        
        assert response.status_code == 201


def test_create_artifact_kaggle_premade_zip():
    """Test Kaggle dataset with pre-made ZIP optimization"""
    with patch("fastapi_app.api.artifacts.get_artifact_metadata", new_callable=AsyncMock) as mock_meta, \
         patch("fastapi_app.api.artifacts.check_artifact_exists", new_callable=AsyncMock) as mock_exists, \
         patch("fastapi_app.api.artifacts.create_artifact_db", new_callable=AsyncMock) as mock_create, \
         patch("fastapi_app.services.storage_adapter.list_objects", new_callable=AsyncMock) as mock_list, \
         patch("fastapi_app.services.storage_adapter.object_exists") as mock_obj_exists, \
         patch("fastapi_app.api.artifacts.download_artifact_to_s3", new_callable=AsyncMock) as mock_dl, \
         patch("fastapi_app.database.get_db") as mock_db, \
         patch("fastapi_app.services.storage_adapter.generate_download_url") as mock_url:
        
        mock_meta.return_value = ("dataset", "kaggle-data", "1.0", Mock())
        mock_exists.return_value = None
        mock_create.return_value = 1
        mock_list.return_value = []
        # First call: regular archive doesn't exist, second: premade exists
        mock_obj_exists.side_effect = [False, True]
        mock_dl.return_value = {"file_count": 100}
        mock_url.return_value = "http://download"
        
        mock_conn = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        
        response = client.post("/artifact/dataset", 
                               json={"url": "https://kaggle.com/datasets/owner/data"})
        
        assert response.status_code == 201


def test_create_artifact_lineage_failure():
    """Test that lineage build failure doesn't crash artifact creation"""
    with patch("fastapi_app.api.artifacts.get_artifact_metadata", new_callable=AsyncMock) as mock_meta, \
         patch("fastapi_app.api.artifacts.check_artifact_exists", new_callable=AsyncMock) as mock_exists, \
         patch("fastapi_app.api.artifacts.create_artifact_db", new_callable=AsyncMock) as mock_create, \
         patch("fastapi_app.api.artifacts.rate_artifact", new_callable=AsyncMock) as mock_rate, \
         patch("fastapi_app.api.artifacts.save_rating", new_callable=AsyncMock) as mock_save, \
         patch("fastapi_app.services.storage_adapter.list_objects", new_callable=AsyncMock) as mock_list, \
         patch("fastapi_app.services.storage_adapter.object_exists") as mock_obj_exists, \
         patch("fastapi_app.api.artifacts.download_artifact_to_s3", new_callable=AsyncMock) as mock_dl, \
         patch("fastapi_app.services.zip_service.create_zip_from_storage", new_callable=AsyncMock) as mock_zip, \
         patch("fastapi_app.services.lineage_service.build_lineage_graph", new_callable=AsyncMock) as mock_lineage, \
         patch("fastapi_app.database.get_db") as mock_db, \
         patch("fastapi_app.services.storage_adapter.generate_download_url") as mock_url:
        
        mock_meta.return_value = ("model", "m", "1.0", Mock(readme_text=""))
        mock_exists.return_value = None
        mock_create.return_value = 1
        mock_rate.return_value = ({}, 0.8, True, {})
        mock_list.return_value = []
        mock_obj_exists.return_value = False
        mock_dl.return_value = {"file_count": 1}
        mock_zip.return_value = {"file_count": 1, "zip_size_bytes": 100}
        mock_lineage.side_effect = Exception("Lineage failed")
        mock_url.return_value = "http://download"
        
        mock_conn = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        
        response = client.post("/artifact/model", json={"url": "https://url.com"})
        
        # Should succeed despite lineage failure
        assert response.status_code == 201


# ========== Get Artifact Tests ==========

def test_get_artifact_invalid_id():
    """Test getting artifact with non-integer ID"""
    response = client.get("/artifacts/model/invalid-id")
    assert response.status_code == 404
    assert "integer" in response.json()["detail"].lower()


def test_get_artifact_download_url_generation_failure():
    """Test when download URL generation fails"""
    with patch("fastapi_app.database.get_db") as mock_db, \
         patch("fastapi_app.services.storage_adapter.generate_download_url") as mock_url:
        
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        mock_cursor.fetchone.return_value = (1, "model", "1.0", "model", 
                                               "https://url.com", "prefix", "key.zip")
        mock_url.side_effect = Exception("S3 error")
        
        response = client.get("/artifacts/model/1")
        
        # Should still return artifact, just without download_url
        assert response.status_code == 200
        
        data = response.json()["data"]
        assert "download_url" not in data or data["download_url"] is None


def test_get_artifact_no_zip_key():
    """Test getting artifact when zip is still being processed"""
    with patch("fastapi_app.database.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        # zip_key is None
        mock_cursor.fetchone.return_value = (1, "model", "1.0", "model",
                                               "https://url.com", "prefix", None)
        
        response = client.get("/artifacts/model/1")
        
        assert response.status_code == 200
        
        data = response.json()["data"]
        assert "download_url" not in data or data["download_url"] is None


# ========== Update Artifact Tests ==========

def test_update_artifact_url_category_mismatch():
    """Test update with URL category mismatch"""
    with patch("fastapi_app.database.get_db") as mock_db, \
         patch("fastapi_app.services.rating_service.get_artifact_metadata", new_callable=AsyncMock) as mock_meta:
        
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        mock_cursor.fetchone.return_value = (1, "model-name", "model", "prefix", "key.zip")
        mock_meta.return_value = ("dataset", "data", "1.0", None)  # Wrong category
        
        payload = {
            "metadata": {"name": "model-name", "id": 1, "type": "model"},
            "data": {"url": "https://hf.co/datasets/data"}
        }
        
        response = client.put("/artifacts/model/1", json=payload)
        assert response.status_code == 400
        assert "category mismatch" in response.json()["detail"].lower()


def test_update_artifact_delete_old_zip_failure():
    """Test that old zip deletion failure doesn't crash update"""
    with patch("fastapi_app.database.get_db") as mock_db, \
         patch("fastapi_app.services.storage_adapter.delete_objects") as mock_del_obj, \
         patch("fastapi_app.services.storage_adapter.delete_from_storage") as mock_del_zip, \
         patch("fastapi_app.services.rating_service.get_artifact_metadata", new_callable=AsyncMock) as mock_meta, \
         patch("fastapi_app.services.download_service.download_artifact_to_storage", new_callable=AsyncMock) as mock_dl, \
         patch("fastapi_app.services.storage_adapter.object_exists") as mock_exists, \
         patch("fastapi_app.services.zip_service.create_zip_from_storage", new_callable=AsyncMock) as mock_zip, \
         patch("fastapi_app.services.artifact_service.update_artifact", new_callable=AsyncMock) as mock_update:
        
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        mock_cursor.fetchone.return_value = (1, "model", "model", "old-prefix", "old.zip")
        mock_del_obj.return_value = 5
        mock_del_zip.side_effect = Exception("Zip doesn't exist")  # Error on old zip delete
        mock_meta.return_value = ("model", "model", "2.0", None)
        mock_dl.return_value = {"file_count": 3}
        mock_exists.return_value = False
        mock_zip.return_value = {"file_count": 3, "zip_size_bytes": 1024}
        mock_update.return_value = True
        
        payload = {
            "metadata": {"name": "model", "id": 1, "type": "model"},
            "data": {"url": "https://new-url.com"}
        }
        
        response = client.put("/artifacts/model/1", json=payload)
        
        # Should succeed despite zip deletion error
        assert response.status_code == 200


def test_update_artifact_existing_archive():
    """Test update when new archive already exists"""
    with patch("fastapi_app.database.get_db") as mock_db, \
         patch("fastapi_app.services.storage_adapter.delete_objects") as mock_del, \
         patch("fastapi_app.services.rating_service.get_artifact_metadata", new_callable=AsyncMock) as mock_meta, \
         patch("fastapi_app.services.download_service.download_artifact_to_storage", new_callable=AsyncMock) as mock_dl, \
         patch("fastapi_app.services.storage_adapter.object_exists") as mock_exists, \
         patch("fastapi_app.services.artifact_service.update_artifact", new_callable=AsyncMock) as mock_update:
        
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        mock_cursor.fetchone.return_value = (1, "model", "model", "prefix", "key")
        mock_del.return_value = 0
        mock_meta.return_value = ("model", "model", "2.0", None)
        mock_dl.return_value = {"file_count": 5}
        mock_exists.return_value = True  # Archive exists
        mock_update.return_value = True
        
        payload = {
            "metadata": {"name": "model", "id": 1, "type": "model"},
            "data": {"url": "https://url.com"}
        }
        
        response = client.put("/artifacts/model/1", json=payload)
        assert response.status_code == 200


def test_update_artifact_db_update_failure():
    """Test when database update fails"""
    with patch("fastapi_app.database.get_db") as mock_db, \
         patch("fastapi_app.services.storage_adapter.delete_objects"), \
         patch("fastapi_app.services.rating_service.get_artifact_metadata", new_callable=AsyncMock) as mock_meta, \
         patch("fastapi_app.services.download_service.download_artifact_to_storage", new_callable=AsyncMock) as mock_dl, \
         patch("fastapi_app.services.storage_adapter.object_exists") as mock_exists, \
         patch("fastapi_app.services.zip_service.create_zip_from_storage", new_callable=AsyncMock) as mock_zip, \
         patch("fastapi_app.services.artifact_service.update_artifact", new_callable=AsyncMock) as mock_update:
        
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        mock_cursor.fetchone.return_value = (1, "model", "model", "prefix", "key")
        mock_meta.return_value = ("model", "model", "2.0", None)
        mock_dl.return_value = {"file_count": 1}
        mock_exists.return_value = False
        mock_zip.return_value = {"file_count": 1, "zip_size_bytes": 100}
        mock_update.return_value = False  # Update failed
        
        payload = {
            "metadata": {"name": "model", "id": 1, "type": "model"},
            "data": {"url": "https://url.com"}
        }
        
        response = client.put("/artifacts/model/1", json=payload)
        assert response.status_code == 404


# ========== Delete Artifact Tests ==========

def test_delete_artifact_preserves_storage():
    """Test that delete preserves storage files"""
    with patch("fastapi_app.database.get_db") as mock_db, \
         patch("fastapi_app.services.artifact_service.delete_artifact", new_callable=AsyncMock) as mock_delete:
        
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        mock_cursor.fetchone.return_value = (1, "model", "model", "prefix", "key.zip")
        mock_delete.return_value = True
        
        response = client.delete("/artifacts/model/1")
        
        assert response.status_code == 200


def test_delete_artifact_invalid_id():
    """Test deleting with invalid ID format"""
    response = client.delete("/artifacts/model/not-a-number")
    assert response.status_code == 404
    assert "integer" in response.json()["detail"].lower()


# ========== List Artifacts Tests ==========

def test_list_artifacts_no_queries():
    """Test list with empty query array"""
    response = client.post("/artifacts", json=[])
    assert response.status_code == 400
    assert "one query" in response.json()["detail"].lower()


def test_list_artifacts_with_offset():
    """Test pagination with offset parameter"""
    with patch("fastapi_app.services.artifact_service.search_artifacts", new_callable=AsyncMock) as mock_search:
        mock_search.return_value = ([{"id": 3, "name": "m3", "type": "model"}], 10)
        
        response = client.post("/artifacts?offset=2", json=[{"name": "*"}])
        
        assert response.status_code == 200
        assert "offset" in response.headers
        assert response.headers["offset"] == "3"  # 2 + 1 result


def test_list_artifacts_deduplication():
    """Test that multiple queries deduplicate results"""
    with patch("fastapi_app.services.artifact_service.search_artifacts", new_callable=AsyncMock) as mock_search:
        # Both queries return same artifact
        mock_search.return_value = ([{"id": 1, "name": "m", "type": "model"}], 1)
        
        queries = [{"name": "m"}, {"name": "m"}]
        response = client.post("/artifacts", json=queries)
        
        assert response.status_code == 200
        assert len(response.json()) == 1  # Deduplicated


# ========== Rate Model Tests ==========

def test_rate_model_invalid_id():
    """Test rating with invalid ID"""
    response = client.get("/artifact/model/abc/rate")
    assert response.status_code == 404


def test_rate_model_not_a_model():
    """Test rating a non-model artifact"""
    # get_artifact_by_id is imported locally in endpoint
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = {"id": 1, "type": "dataset"}
        
        response = client.get("/artifact/model/1/rate")
        assert response.status_code == 400
        assert "not a model" in response.json()["detail"].lower()


def test_rate_model_no_rating_available():
    """Test when rating hasn't been computed yet"""
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id", new_callable=AsyncMock) as mock_get, \
         patch("fastapi_app.services.artifact_service.get_rating", new_callable=AsyncMock) as mock_rating:
        
        mock_get.return_value = {"id": 1, "type": "model"}
        mock_rating.return_value = None
        
        response = client.get("/artifact/model/1/rate")
        assert response.status_code == 500
        assert "not available" in response.json()["detail"].lower()


# ========== Get Cost Tests ==========

def test_get_cost_invalid_id():
    """Test cost with invalid ID"""
    response = client.get("/artifact/model/invalid/cost")
    assert response.status_code == 404


def test_get_cost_type_mismatch():
    """Test cost when artifact type doesn't match"""
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = {"id": 1, "type": "dataset"}
        
        response = client.get("/artifact/model/1/cost")
        assert response.status_code == 404
        assert "not a model" in response.json()["detail"].lower()


def test_get_cost_with_dependency():
    """Test cost calculation with dependencies"""
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id", new_callable=AsyncMock) as mock_get, \
         patch("fastapi_app.services.artifact_service.calculate_artifact_cost", new_callable=AsyncMock) as mock_calc:
        
        mock_get.return_value = {"id": 1, "type": "model"}
        mock_calc.return_value = {"1": {"total_cost": 150.0, "standalone_cost": 100.0}}
        
        response = client.get("/artifact/model/1/cost?dependency=true")
        
        assert response.status_code == 200
        assert mock_calc.call_args[1]["include_dependencies"] is True


def test_get_cost_value_error():
    """Test cost calculation ValueError"""
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id", new_callable=AsyncMock) as mock_get, \
         patch("fastapi_app.services.artifact_service.calculate_artifact_cost", new_callable=AsyncMock) as mock_calc:
        
        mock_get.return_value = {"id": 1, "type": "model"}
        mock_calc.side_effect = ValueError("Invalid artifact")
        
        response = client.get("/artifact/model/1/cost")
        assert response.status_code == 404


# ========== Lineage Tests ==========

def test_get_lineage_invalid_id():
    """Test lineage with invalid ID"""
    response = client.get("/artifact/model/xyz/lineage")
    assert response.status_code == 404


def test_get_lineage_not_model():
    """Test lineage for non-model artifact"""
    # get_artifact_by_id is imported locally in lineage endpoint
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = {"id": 1, "type": "dataset"}
        
        response = client.get("/artifact/model/1/lineage")
        assert response.status_code == 400
        assert "only supported for models" in response.json()["detail"].lower()


# ========== License Check Tests ==========

def test_license_check_invalid_id():
    """Test license check with invalid ID"""
    response = client.post("/artifact/model/abc/license-check",
                           json={"github_url": "https://github.com/owner/repo"})
    assert response.status_code == 404


def test_license_check_not_model():
    """Test license check for non-model"""
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = {"id": 1, "type": "code"}
        
        response = client.post("/artifact/model/1/license-check",
                               json={"github_url": "https://github.com/owner/repo"})
        assert response.status_code == 400


def test_license_check_invalid_github_url():
    """Test license check with invalid GitHub URL"""
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = {"id": 1, "type": "model"}
        
        response = client.post("/artifact/model/1/license-check",
                               json={"github_url": "https://invalid.com/repo"})
        assert response.status_code == 400
        assert "Invalid GitHub URL" in response.json()["detail"]


def test_license_check_unknown_model_license():
    """Test when model has unknown license"""
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id", new_callable=AsyncMock) as mock_get, \
         patch("fastapi_app.services.license_service.get_model_license_from_db") as mock_lic:
        
        mock_get.return_value = {"id": 1, "type": "model"}
        mock_lic.return_value = "unknown"
        
        response = client.post("/artifact/model/1/license-check",
                               json={"github_url": "https://github.com/owner/repo"})
        
        assert response.status_code == 200
        assert response.json() is False


def test_license_check_github_no_license():
    """Test when GitHub repo has no license"""
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id", new_callable=AsyncMock) as mock_get, \
         patch("fastapi_app.services.license_service.get_model_license_from_db") as mock_lic, \
         patch("fastapi_app.services.license_service.detect_license_from_github") as mock_gh:
        
        mock_get.return_value = {"id": 1, "type": "model"}
        mock_lic.return_value = "mit"
        mock_gh.return_value = "unknown"
        
        response = client.post("/artifact/model/1/license-check",
                               json={"github_url": "https://github.com/owner/repo"})
        
        assert response.status_code == 404
        assert "no detectable license" in response.json()["detail"].lower()


def test_license_check_external_error():
    """Test license check external service error"""
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id", new_callable=AsyncMock) as mock_get, \
         patch("fastapi_app.services.license_service.get_model_license_from_db") as mock_lic:
        
        mock_get.return_value = {"id": 1, "type": "model"}
        mock_lic.side_effect = Exception("External API failed")
        
        response = client.post("/artifact/model/1/license-check",
                               json={"github_url": "https://github.com/owner/repo"})
        
        assert response.status_code == 502


# ========== Get by Name Tests ==========

def test_get_by_name_not_found():
    """Test get by name when no artifacts found"""
    with patch("fastapi_app.services.artifact_service.search_artifacts", new_callable=AsyncMock) as mock_search:
        mock_search.return_value = ([], 0)
        
        response = client.get("/artifact/byName/nonexistent")
        assert response.status_code == 404


def test_get_by_name_server_error():
    """Test unexpected error in get by name"""
    with patch("fastapi_app.services.artifact_service.search_artifacts", new_callable=AsyncMock) as mock_search:
        mock_search.side_effect = Exception("Database error")
        
        response = client.get("/artifact/byName/test")
        assert response.status_code == 500


# ========== Audit Trail Tests ==========

def test_get_audit_trail_not_implemented():
    """Test that audit trail returns 501"""
    response = client.get("/artifact/model/1/audit")
    assert response.status_code == 501