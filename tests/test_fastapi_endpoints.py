import pytest
from unittest.mock import patch, MagicMock
from fastapi.testclient import TestClient
from fastapi_app.main import app

@pytest.fixture
def client():
    return TestClient(app)

# === 1. Create Artifact Tests ===

def test_create_artifact_success(client):
    # Patch dependencies in the API module namespace
    with patch("fastapi_app.api.artifacts.get_artifact_metadata") as mock_meta, \
         patch("fastapi_app.api.artifacts.check_artifact_exists", return_value=None), \
         patch("fastapi_app.api.artifacts.create_artifact_db", return_value=1), \
         patch("fastapi_app.api.artifacts.rate_artifact", return_value=({}, 1.0, True, {})), \
         patch("fastapi_app.api.artifacts.save_rating"), \
         patch("fastapi_app.api.artifacts.download_artifact_to_s3", return_value={"file_count": 5}), \
         patch("fastapi_app.services.zip_service.create_zip_from_storage", return_value={"file_count": 1, "zip_size_bytes": 100}), \
         patch("fastapi_app.database.get_db") as mock_db, \
         patch("fastapi_app.services.storage_adapter.generate_download_url", return_value="http://dl"), \
         patch("fastapi_app.services.storage_adapter.list_objects", return_value=[]):
        
        mock_meta.return_value = ("model", "my-model", "1.0", MagicMock())
        
        # Mock DB context
        mock_conn = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        
        response = client.post("/artifact/model", json={"url": "http://github.com/user/repo"})
        assert response.status_code == 201
        assert response.json()["metadata"]["name"] == "my-model"

def test_create_artifact_dataset_no_rating(client):
    with patch("fastapi_app.api.artifacts.get_artifact_metadata") as mock_meta, \
         patch("fastapi_app.api.artifacts.check_artifact_exists", return_value=None), \
         patch("fastapi_app.api.artifacts.create_artifact_db", return_value=1), \
         patch("fastapi_app.api.artifacts.rate_artifact") as mock_rate, \
         patch("fastapi_app.api.artifacts.download_artifact_to_s3", return_value={"file_count": 1}), \
         patch("fastapi_app.services.zip_service.create_zip_from_storage", return_value={"file_count": 1}), \
         patch("fastapi_app.database.get_db") as mock_db, \
         patch("fastapi_app.services.storage_adapter.generate_download_url", return_value="http://dl"), \
         patch("fastapi_app.services.storage_adapter.list_objects", return_value=[]):

        mock_meta.return_value = ("dataset", "my-data", "1.0", None)
        mock_conn = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn

        response = client.post("/artifact/dataset", json={"url": "http://url"})
        assert response.status_code == 201
        # Rating should NOT be called for dataset
        mock_rate.assert_not_called()

def test_create_artifact_exists(client):
    with patch("fastapi_app.api.artifacts.get_artifact_metadata") as mock_meta, \
         patch("fastapi_app.api.artifacts.check_artifact_exists", return_value=123):
        
        mock_meta.return_value = ("model", "exist", "1.0", None)
        response = client.post("/artifact/model", json={"url": "http://url"})
        assert response.status_code == 409

def test_create_artifact_low_rating(client):
    with patch("fastapi_app.api.artifacts.get_artifact_metadata") as mock_meta, \
         patch("fastapi_app.api.artifacts.check_artifact_exists", return_value=None), \
         patch("fastapi_app.api.artifacts.create_artifact_db", return_value=1), \
         patch("fastapi_app.api.artifacts.rate_artifact", return_value=({}, 0.2, False, {})), \
         patch("fastapi_app.api.artifacts.delete_artifact") as mock_del:
        
        mock_meta.return_value = ("model", "bad", "1.0", None)
        response = client.post("/artifact/model", json={"url": "http://url"})
        assert response.status_code == 424

def test_create_artifact_type_mismatch(client):
    with patch("fastapi_app.api.artifacts.get_artifact_metadata") as mock_meta:
        mock_meta.return_value = ("dataset", "name", "1.0", None)
        response = client.post("/artifact/model", json={"url": "http://url"})
        assert response.status_code == 400

# === 2. Get Artifact Tests ===

def test_get_artifact_success(client):
    with patch("fastapi_app.database.get_db") as mock_db, \
         patch("fastapi_app.services.storage_adapter.generate_download_url", return_value="http://dl"):
        
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value.cursor.return_value = mock_cursor
        mock_cursor.fetchone.return_value = (1, "name", "1.0", "model", "url", "prefix", "key")
        
        response = client.get("/artifacts/model/1")
        assert response.status_code == 200
        assert response.json()["data"]["download_url"] == "http://dl"

def test_get_artifact_no_zip(client):
    with patch("fastapi_app.database.get_db") as mock_db:
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value.cursor.return_value = mock_cursor
        # zip_key is None
        mock_cursor.fetchone.return_value = (1, "name", "1.0", "model", "url", "prefix", None)
        
        response = client.get("/artifacts/model/1")
        assert response.status_code == 200
        assert response.json()["data"]["download_url"] is None

def test_get_artifact_type_mismatch(client):
    with patch("fastapi_app.database.get_db") as mock_db:
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value.cursor.return_value = mock_cursor
        # Stored as dataset, requested as model
        mock_cursor.fetchone.return_value = (1, "name", "1.0", "dataset", "url", "prefix", "key")
        
        response = client.get("/artifacts/model/1")
        assert response.status_code == 404

# === 3. Update & List Tests ===

def test_update_artifact_success(client):
    with patch("fastapi_app.database.get_db") as mock_db, \
         patch("fastapi_app.services.rating_service.get_artifact_metadata") as mock_meta, \
         patch("fastapi_app.services.download_service.download_artifact_to_storage", return_value={"file_count":1}), \
         patch("fastapi_app.services.zip_service.create_zip_from_storage", return_value={"file_count":1}), \
         patch("fastapi_app.services.artifact_service.update_artifact", return_value=True), \
         patch("fastapi_app.services.storage_adapter.delete_objects"), \
         patch("fastapi_app.services.storage_adapter.delete_from_storage"):
        
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value.cursor.return_value = mock_cursor
        mock_cursor.fetchone.return_value = (1, "name", "model", "old_p", "old_z")
        
        mock_meta.return_value = ("model", "name", "2.0", None)
        
        response = client.put("/artifacts/model/1", json={
            "metadata": {"name": "name", "id": 1, "type": "model"},
            "data": {"url": "http://new"}
        })
        assert response.status_code == 200

def test_list_artifacts(client):
    with patch("fastapi_app.services.artifact_service.search_artifacts") as mock_search:
        mock_search.return_value = ([{"id": 1, "name": "a", "type": "model"}], 1)
        response = client.post("/artifacts", json=[{"name": "a"}])
        assert response.status_code == 200
        assert len(response.json()) == 1

def test_search_by_regex_success(client):
    with patch("fastapi_app.services.artifact_service.search_artifacts_by_regex") as mock_search:
        mock_search.return_value = [{"id": 1, "name": "found", "type": "model"}]
        response = client.post("/artifact/byRegEx", json={"regex": "found"})
        assert response.status_code == 200
        assert len(response.json()) == 1

# === 4. Logic & Metrics Tests ===

def test_check_license_success(client):
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id", return_value={"id": 1, "type": "model"}), \
         patch("fastapi_app.services.license_service.get_model_license_from_db", return_value="mit"), \
         patch("fastapi_app.services.license_service.detect_license_from_github", return_value="mit"), \
         patch("fastapi_app.services.license_service.check_compatibility", return_value=(True, "ok")):
        
        response = client.post("/artifact/model/1/license-check", json={"github_url": "https://github.com/a/b"})
        assert response.status_code == 200
        assert response.json() is True

def test_check_license_not_model(client):
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id", return_value={"id": 1, "type": "dataset"}):
        response = client.post("/artifact/model/1/license-check", json={"github_url": "https://github.com/a/b"})
        assert response.status_code == 400

def test_rate_model_success(client):
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id", return_value={"id": 1, "type": "model"}), \
         patch("fastapi_app.services.artifact_service.get_rating") as mock_rate:
        
        mock_rate.return_value = {
            "name": "n", "category": "model", "net_score": 0.9, "net_score_latency": 0.1,
            "ramp_up_time": 0.9, "ramp_up_time_latency": 0.1,
            "bus_factor": 0.9, "bus_factor_latency": 0.1,
            "performance_claims": 0.9, "performance_claims_latency": 0.1,
            "license": 0.9, "license_latency": 0.1,
            "dataset_and_code_score": 0.9, "dataset_and_code_score_latency": 0.1,
            "dataset_quality": 0.9, "dataset_quality_latency": 0.1,
            "code_quality": 0.9, "code_quality_latency": 0.1,
            "reproducibility": 0.9, "reproducibility_latency": 0.1,
            "reviewedness": 0.9, "reviewedness_latency": 0.1,
            "tree_score": 0.9, "tree_score_latency": 0.1,
            "size_score": {"a": 1}, "size_score_latency": 0.1,
            "computed_at": "2023"
        }
        
        response = client.get("/artifact/model/1/rate")
        assert response.status_code == 200

def test_get_lineage(client):
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id", return_value={"id": 1, "type": "model"}), \
         patch("fastapi_app.services.lineage_service.get_lineage_from_db") as mock_graph:
        
        mock_graph.return_value = MagicMock(nodes=[], edges=[])
        response = client.get("/artifact/model/1/lineage")
        assert response.status_code == 200