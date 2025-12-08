import pytest
from unittest.mock import patch, MagicMock
from fastapi_app.models import ArtifactType

# We patch the SERVICES directly because api.artifacts uses lazy imports (inside functions)
# for many of these dependencies.

# === 1. Search by Regex (/artifact/byRegEx) ===

def test_search_regex_success(client):
    # Imported inside the function
    with patch("fastapi_app.services.artifact_service.search_artifacts_by_regex") as mock_search:
        mock_search.return_value = [{"id": 1, "name": "found-model", "type": "model", "version": "1.0"}]
        
        response = client.post("/artifact/byRegEx", json={"regex": "^found.*"})
        
        assert response.status_code == 200
        assert len(response.json()) == 1
        assert response.json()[0]["name"] == "found-model"

def test_search_regex_empty(client):
    response = client.post("/artifact/byRegEx", json={"regex": "   "})
    assert response.status_code == 400
    assert "empty regex" in response.json()["detail"]

def test_search_regex_not_found(client):
    with patch("fastapi_app.services.artifact_service.search_artifacts_by_regex") as mock_search:
        mock_search.return_value = []
        
        response = client.post("/artifact/byRegEx", json={"regex": "missing"})
        
        assert response.status_code == 404
        assert "No artifact found" in response.json()["detail"]

def test_search_regex_invalid_pattern(client):
    with patch("fastapi_app.services.artifact_service.search_artifacts_by_regex") as mock_search:
        mock_search.side_effect = ValueError("Bad regex")
        
        response = client.post("/artifact/byRegEx", json={"regex": "["})
        
        assert response.status_code == 400
        assert "Bad regex" in response.json()["detail"]

# === 2. Create Artifact (/artifact/{type}) ===

def test_create_artifact_success(client):
    # These are imported at top level or inside, patching services is safest
    with patch("fastapi_app.services.rating_service.get_artifact_metadata") as mock_meta, \
         patch("fastapi_app.services.artifact_service.check_artifact_exists") as mock_exists, \
         patch("fastapi_app.services.artifact_service.create_artifact") as mock_create_db, \
         patch("fastapi_app.services.rating_service.rate_artifact") as mock_rate, \
         patch("fastapi_app.services.artifact_service.save_rating") as mock_save, \
         patch("fastapi_app.services.download_service.download_artifact_to_s3") as mock_dl, \
         patch("fastapi_app.services.zip_service.create_zip_from_storage") as mock_zip, \
         patch("fastapi_app.database.get_db") as mock_db, \
         patch("fastapi_app.services.storage_adapter.generate_download_url") as mock_url, \
         patch("fastapi_app.services.storage_adapter.list_objects", return_value=[]):
        
        # Setup Success Path
        mock_meta.return_value = ("model", "my-model", "1.0", MagicMock())
        mock_exists.return_value = None # Does not exist
        mock_create_db.return_value = 1
        mock_rate.return_value = ({}, 0.8, True, {}) # Passes threshold
        mock_dl.return_value = {"file_count": 5}
        mock_zip.return_value = {"file_count": 1, "zip_size_bytes": 100}
        mock_url.return_value = "http://dl"
        
        # Mock DB context manager for the update step
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor

        response = client.post("/artifact/model", json={"url": "http://github.com/a/b"})
        
        assert response.status_code == 201
        assert response.json()["metadata"]["name"] == "my-model"

def test_create_artifact_type_mismatch(client):
    with patch("fastapi_app.services.rating_service.get_artifact_metadata") as mock_meta:
        mock_meta.return_value = ("dataset", "my-data", "1.0", None)
        
        response = client.post("/artifact/model", json={"url": "http://u"})
        
        assert response.status_code == 400
        assert "mismatch" in response.json()["detail"]

def test_create_artifact_already_exists(client):
    with patch("fastapi_app.services.rating_service.get_artifact_metadata") as mock_meta, \
         patch("fastapi_app.services.artifact_service.check_artifact_exists") as mock_exists:
        
        mock_meta.return_value = ("model", "my-model", "1.0", None)
        mock_exists.return_value = 101 # Exists
        
        response = client.post("/artifact/model", json={"url": "http://u"})
        
        assert response.status_code == 409
        assert "already exists" in response.json()["detail"]

def test_create_artifact_rating_fail_threshold(client):
    with patch("fastapi_app.services.rating_service.get_artifact_metadata") as mock_meta, \
         patch("fastapi_app.services.artifact_service.check_artifact_exists") as mock_exists, \
         patch("fastapi_app.services.artifact_service.create_artifact") as mock_create_db, \
         patch("fastapi_app.services.rating_service.rate_artifact") as mock_rate, \
         patch("fastapi_app.services.artifact_service.delete_artifact") as mock_del:
        
        mock_meta.return_value = ("model", "bad-model", "1.0", None)
        mock_exists.return_value = None
        mock_create_db.return_value = 1
        # Rating < 0.5, fails
        mock_rate.return_value = ({}, 0.3, False, {})
        
        response = client.post("/artifact/model", json={"url": "http://u"})
        
        assert response.status_code == 424
        assert "below threshold" in response.json()["detail"]
        mock_del.assert_called_with(1)

def test_create_artifact_rating_exception(client):
    with patch("fastapi_app.services.rating_service.get_artifact_metadata") as mock_meta, \
         patch("fastapi_app.services.artifact_service.check_artifact_exists") as mock_exists, \
         patch("fastapi_app.services.artifact_service.create_artifact") as mock_create_db, \
         patch("fastapi_app.services.rating_service.rate_artifact") as mock_rate, \
         patch("fastapi_app.services.artifact_service.delete_artifact") as mock_del:
        
        mock_meta.return_value = ("model", "bad-model", "1.0", None)
        mock_exists.return_value = None
        mock_create_db.return_value = 1
        mock_rate.side_effect = Exception("Rating crashed")
        
        response = client.post("/artifact/model", json={"url": "http://u"})
        
        assert response.status_code == 400
        assert "Failed to rate" in response.json()["detail"]
        mock_del.assert_called_with(1)

def test_create_artifact_dataset_skip_rating(client):
    with patch("fastapi_app.services.rating_service.get_artifact_metadata") as mock_meta, \
         patch("fastapi_app.services.artifact_service.check_artifact_exists") as mock_exists, \
         patch("fastapi_app.services.artifact_service.create_artifact") as mock_create_db, \
         patch("fastapi_app.services.rating_service.rate_artifact") as mock_rate, \
         patch("fastapi_app.services.download_service.download_artifact_to_s3") as mock_dl, \
         patch("fastapi_app.services.zip_service.create_zip_from_storage") as mock_zip, \
         patch("fastapi_app.services.storage_adapter.generate_download_url") as mock_url, \
         patch("fastapi_app.services.storage_adapter.list_objects", return_value=[]), \
         patch("fastapi_app.database.get_db") as mock_db:
        
        mock_meta.return_value = ("dataset", "my-data", "1.0", None)
        mock_exists.return_value = None
        mock_create_db.return_value = 1
        
        # Mock DB
        mock_conn = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = MagicMock()
        
        # Mock storage returns
        mock_dl.return_value = {"file_count": 10}
        mock_zip.return_value = {"file_count": 1, "zip_size_bytes": 100}
        mock_url.return_value = "http://dl"

        response = client.post("/artifact/dataset", json={"url": "http://u"})
        
        assert response.status_code == 201
        mock_rate.assert_not_called()

# === 3. Get Artifact (/artifacts/{type}/{id}) ===

def test_get_artifact_success(client):
    with patch("fastapi_app.database.get_db") as mock_db, \
         patch("fastapi_app.services.storage_adapter.generate_download_url") as mock_url:
        
        # Setup DB row
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        # id, name, version, type, url, s3_prefix, zip_key
        mock_cursor.fetchone.return_value = (1, "m", "1.0", "model", "url", "pre", "key.zip")
        mock_url.return_value = "http://dl"
        
        response = client.get("/artifacts/model/1")
        assert response.status_code == 200
        assert response.json()["data"]["download_url"] == "http://dl"

def test_get_artifact_not_found(client):
    with patch("fastapi_app.database.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value.fetchone.return_value = None
        
        response = client.get("/artifacts/model/99")
        assert response.status_code == 404

def test_get_artifact_type_mismatch(client):
    with patch("fastapi_app.database.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        # Return a 'code' artifact
        mock_conn.cursor.return_value.fetchone.return_value = (1, "m", "1.0", "code", "url", "pre", "key")
        
        # Request 'model'
        response = client.get("/artifacts/model/1")
        assert response.status_code == 404

# === 4. Update Artifact (/artifacts/{type}/{id}) ===

def test_update_artifact_success(client):
    with patch("fastapi_app.database.get_db") as mock_db, \
         patch("fastapi_app.services.storage_adapter.delete_objects") as mock_del_obj, \
         patch("fastapi_app.services.storage_adapter.delete_from_storage") as mock_del_file, \
         patch("fastapi_app.services.rating_service.get_artifact_metadata") as mock_meta, \
         patch("fastapi_app.services.download_service.download_artifact_to_storage") as mock_dl, \
         patch("fastapi_app.services.zip_service.create_zip_from_storage") as mock_zip, \
         patch("fastapi_app.services.artifact_service.update_artifact") as mock_update:
        
        # Mock DB for initial fetch
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        mock_cursor.fetchone.return_value = (1, "my-model", "model", "old-prefix", "old.zip")
        
        # Mock new metadata from URL
        mock_meta.return_value = ("model", "my-model", "2.0", None)
        mock_zip.return_value = {"file_count": 1}
        mock_update.return_value = True
        mock_dl.return_value = {"file_count": 5}
        
        payload = {
            "metadata": {"name": "my-model", "id": 1, "type": "model"},
            "data": {"url": "http://new"}
        }
        
        response = client.put("/artifacts/model/1", json=payload)
        
        assert response.status_code == 200
        mock_del_obj.assert_called() # Should delete old prefix
        mock_del_file.assert_called() # Should delete old zip

def test_update_artifact_id_mismatch(client):
    payload = {"metadata": {"name": "n", "id": 2, "type": "model"}, "data": {"url": "u"}}
    response = client.put("/artifacts/model/1", json=payload)
    assert response.status_code == 400
    assert "id in the request body" in response.json()["detail"]

def test_update_artifact_name_mismatch(client):
    with patch("fastapi_app.database.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value.fetchone.return_value = (1, "stored-name", "model", "p", "z")
        
        payload = {"metadata": {"name": "diff-name", "id": 1, "type": "model"}, "data": {"url": "u"}}
        response = client.put("/artifacts/model/1", json=payload)
        
        assert response.status_code == 400
        assert "name in the request body" in response.json()["detail"]

# === 5. List Artifacts (/artifacts) ===

def test_list_artifacts_success(client):
    with patch("fastapi_app.services.artifact_service.search_artifacts") as mock_search:
        mock_search.return_value = ([{"id": 1, "name": "a", "type": "model", "version": "1"}], 1)
        
        query = [{"name": "a"}]
        response = client.post("/artifacts", json=query)
        
        assert response.status_code == 200
        assert len(response.json()) == 1

def test_list_artifacts_too_many(client):
    with patch("fastapi_app.services.artifact_service.search_artifacts") as mock_search:
        # Return 1001 items
        items = [{"id": i, "name": str(i), "type": "model"} for i in range(1001)]
        mock_search.return_value = (items, 1001)
        
        response = client.post("/artifacts", json=[{"name": "*"}])
        
        assert response.status_code == 413
        assert "too many results" in response.json()["detail"]

# === 6. Rate Model (/artifact/model/{id}/rate) ===

def test_rate_model_success(client):
    # rate_model imports these internally
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id") as mock_get, \
         patch("fastapi_app.services.artifact_service.get_rating") as mock_rate:
        
        mock_get.return_value = {"id": 1, "type": "model"}
        mock_rate.return_value = {
            "name": "m", "category": "model", "net_score": 0.9, "net_score_latency": 0.1,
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
            "computed_at": "2023-01-01"
        }
        
        response = client.get("/artifact/model/1/rate")
        assert response.status_code == 200
        assert response.json()["net_score"] == 0.9

def test_rate_model_not_found(client):
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id") as mock_get:
        mock_get.return_value = None
        response = client.get("/artifact/model/1/rate")
        assert response.status_code == 404

def test_rate_model_bad_type(client):
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id") as mock_get:
        mock_get.return_value = {"id": 1, "type": "dataset"}
        response = client.get("/artifact/model/1/rate")
        assert response.status_code == 400

# === 7. Lineage (/artifact/model/{id}/lineage) ===

def test_lineage_success(client):
    # get_lineage imports these internally
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id") as mock_get, \
         patch("fastapi_app.services.lineage_service.get_lineage_from_db") as mock_get_lineage:
        
        mock_get.return_value = {"id": 1, "type": "model"}
        mock_get_lineage.return_value = MagicMock(nodes=[], edges=[])
        
        response = client.get("/artifact/model/1/lineage")
        assert response.status_code == 200

# === 8. License Check (/artifact/model/{id}/license-check) ===

def test_license_check_success(client):
    # check_license imports these internally
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id") as mock_get, \
         patch("fastapi_app.services.license_service.get_model_license_from_db") as mock_get_lic, \
         patch("fastapi_app.services.license_service.detect_license_from_github") as mock_detect, \
         patch("fastapi_app.services.license_service.check_compatibility") as mock_check:
        
        mock_get.return_value = {"id": 1, "type": "model"}
        mock_get_lic.return_value = "mit"
        mock_detect.return_value = "mit"
        mock_check.return_value = (True, "Compatible")
        
        response = client.post("/artifact/model/1/license-check", json={"github_url": "https://github.com/a/b"})
        
        assert response.status_code == 200
        assert response.json() is True

def test_license_check_unknown_model_license(client):
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id") as mock_get, \
         patch("fastapi_app.services.license_service.get_model_license_from_db") as mock_get_lic:
        
        mock_get.return_value = {"id": 1, "type": "model"}
        mock_get_lic.return_value = "unknown"
        
        response = client.post("/artifact/model/1/license-check", json={"github_url": "https://github.com/a/b"})
        assert response.json() is False

# === 9. Not Implemented / Audit / Cost / Reset ===

def test_not_implemented_endpoints(client):
    # These endpoints are either partially implemented or returning 501
    # Adjust expectations based on current implementation status
    assert client.delete("/artifacts/model/1").status_code in [200, 404, 501]
    assert client.get("/artifact/model/1/cost").status_code in [200, 404, 501]
    assert client.get("/artifact/byName/foo").status_code in [200, 404, 501]
    assert client.get("/artifact/model/1/audit").status_code == 501

def test_reset_registry(client):
    with patch("fastapi_app.database.reset_db"), \
         patch("fastapi_app.services.storage_adapter.USE_LOCAL_STORAGE", True), \
         patch("os.path.exists", return_value=True), \
         patch("shutil.rmtree"):
        
        response = client.delete("/reset")
        assert response.status_code == 200