from unittest.mock import AsyncMock, MagicMock, patch

from fastapi_app.models import Artifact, ArtifactMetadata, ArtifactType

# === 1. Search by Regex (/artifact/byRegEx) ===


def test_search_regex_success(client):
    with patch("fastapi_app.services.artifact_service.search_artifacts_by_regex",
               new_callable=AsyncMock) as mock_search:
        mock_search.return_value = [{"id": 1, "name": "found-model",
                                     "type": "model", "version": "1.0"}]

        response = client.post("/artifact/byRegEx", json={"regex": "^found.*"})

        assert response.status_code == 200
        assert len(response.json()) == 1
        assert response.json()[0]["name"] == "found-model"


def test_search_regex_empty(client):
    response = client.post("/artifact/byRegEx", json={"regex": "   "})
    assert response.status_code == 400
    assert "empty regex" in response.json()["detail"]


def test_search_regex_not_found(client):
    with patch("fastapi_app.services.artifact_service.search_artifacts_by_regex",
               new_callable=AsyncMock) as mock_search:
        mock_search.return_value = []

        response = client.post("/artifact/byRegEx", json={"regex": "missing"})

        assert response.status_code == 404
        assert "No artifact found" in response.json()["detail"]


def test_search_regex_invalid_pattern(client):
    with patch("fastapi_app.services.artifact_service.search_artifacts_by_regex",
               new_callable=AsyncMock) as mock_search:
        mock_search.side_effect = ValueError("Bad regex")

        response = client.post("/artifact/byRegEx", json={"regex": "["})

        assert response.status_code == 400
        assert "Bad regex" in response.json()["detail"]

# === 2. Create Artifact (/artifact/{type}) ===


def test_create_artifact_success(client):
    # The API now delegates to ingestion_service.ingest_artifact
    with patch("fastapi_app.services.ingestion_service.ingest_artifact",
               new_callable=AsyncMock) as mock_ingest:

        # Mock successful return
        mock_ingest.return_value = Artifact(
            metadata=ArtifactMetadata(name="my-model", id=1,
                                      type=ArtifactType.model, version="1.0"),
            data={"url": "http://github.com/a/b"}
        )

        response = client.post("/artifact/model",
                               json={"url": "http://github.com/a/b", "name": "my-model"})

        assert response.status_code == 201
        assert response.json()["metadata"]["name"] == "my-model"


def test_create_artifact_type_mismatch(client):
    # This logic is handled inside ingest_artifact, so we mock it raising HTTPException
    from fastapi import HTTPException
    with patch("fastapi_app.services.ingestion_service.ingest_artifact",
               new_callable=AsyncMock) as mock_ingest:
        mock_ingest.side_effect = HTTPException(status_code=400, detail="Type mismatch")

        response = client.post("/artifact/model", json={"url": "http://u"})

        assert response.status_code == 400
        assert "mismatch" in response.json()["detail"]


def test_create_artifact_already_exists(client):
    from fastapi import HTTPException
    with patch("fastapi_app.services.ingestion_service.ingest_artifact",
               new_callable=AsyncMock) as mock_ingest:
        mock_ingest.side_effect = HTTPException(status_code=409, detail="Artifact already exists")

        response = client.post("/artifact/model", json={"url": "http://u"})

        assert response.status_code == 409
        assert "already exists" in response.json()["detail"]


def test_create_artifact_rating_fail_threshold(client):
    from fastapi import HTTPException
    with patch("fastapi_app.services.ingestion_service.ingest_artifact",
               new_callable=AsyncMock) as mock_ingest:
        mock_ingest.side_effect = HTTPException(status_code=424,
                                                detail="Artifact rating below threshold")

        response = client.post("/artifact/model", json={"url": "http://u"})

        assert response.status_code == 424
        assert "below threshold" in response.json()["detail"]


def test_create_artifact_rating_exception(client):
    from fastapi import HTTPException
    with patch("fastapi_app.services.ingestion_service.ingest_artifact",
               new_callable=AsyncMock) as mock_ingest:
        mock_ingest.side_effect = HTTPException(status_code=400, detail="Failed to rate artifact")

        response = client.post("/artifact/model", json={"url": "http://u"})

        assert response.status_code == 400
        assert "Failed to rate" in response.json()["detail"]


def test_create_artifact_dataset_skip_rating(client):
    with patch("fastapi_app.services.ingestion_service.ingest_artifact",
               new_callable=AsyncMock) as mock_ingest:
        mock_ingest.return_value = Artifact(
            metadata=ArtifactMetadata(name="my-data", id=1,
                                      type=ArtifactType.dataset, version="1.0"),
            data={"url": "http://u"}
        )

        response = client.post("/artifact/dataset", json={"url": "http://u"})

        assert response.status_code == 201

# === 3. Get Artifact (/artifacts/{type}/{id}) ===


def test_get_artifact_success(client):
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id",
               new_callable=AsyncMock) as mock_get, \
         patch("fastapi_app.services.storage_adapter.generate_download_url") as mock_url:

        # Return dict as expected by the service
        mock_get.return_value = {
            "id": 1, "name": "m", "version": "1.0", "type": "model",
            "url": "url", "s3_prefix": "pre", "zip_key": "key.zip"
        }
        mock_url.return_value = "http://dl"

        response = client.get("/artifacts/model/1")
        assert response.status_code == 200
        assert response.json()["data"]["download_url"] == "http://dl"


def test_get_artifact_not_found(client):
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id",
               new_callable=AsyncMock) as mock_get:
        mock_get.return_value = None

        response = client.get("/artifacts/model/99")
        assert response.status_code == 404


def test_get_artifact_type_mismatch(client):
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id",
               new_callable=AsyncMock) as mock_get:
        # Return a 'code' artifact
        mock_get.return_value = {
            "id": 1, "name": "m", "version": "1.0", "type": "code",
            "url": "url"
        }

        # Request 'model'
        response = client.get("/artifacts/model/1")
        assert response.status_code == 404

# === 4. Update Artifact (/artifacts/{type}/{id}) ===


def test_update_artifact_success(client):
    # Update uses several services
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id",
               new_callable=AsyncMock) as mock_get, \
         patch("fastapi_app.services.storage_adapter.delete_objects") as mock_del_obj, \
         patch("fastapi_app.services.rating_service.get_artifact_metadata",
               new_callable=AsyncMock) as mock_meta, \
         patch("fastapi_app.services.download_service.download_artifact_to_storage",
               new_callable=AsyncMock) as mock_dl, \
         patch("fastapi_app.services.zip_service.create_zip_from_storage",
               new_callable=AsyncMock) as mock_zip, \
         patch("fastapi_app.services.artifact_service.update_artifact",
               new_callable=AsyncMock) as mock_update, \
         patch("fastapi_app.services.storage_adapter.object_exists") as mock_exists:

        # Mock initial fetch
        mock_get.return_value = {
            "id": 1, "name": "my-model", "type": "model",
            "s3_prefix": "old-prefix", "zip_key": "old.zip"
        }

        # Mock new metadata from URL
        mock_meta.return_value = ("model", "my-model", "2.0", None)
        mock_zip.return_value = {"file_count": 1}
        mock_update.return_value = True
        mock_dl.return_value = {"file_count": 5}
        mock_exists.return_value = False

        payload = {
            "metadata": {"name": "my-model", "id": 1, "type": "model"},
            "data": {"url": "http://new"}
        }

        response = client.put("/artifacts/model/1", json=payload)

        assert response.status_code == 200
        mock_del_obj.assert_called()   # Should delete old prefix


def test_update_artifact_id_mismatch(client):
    payload = {"metadata": {"name": "n", "id": 2, "type": "model"}, "data": {"url": "u"}}
    response = client.put("/artifacts/model/1", json=payload)
    assert response.status_code == 400
    assert "id in the request body" in response.json()["detail"]


def test_update_artifact_name_mismatch(client):
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id",
               new_callable=AsyncMock) as mock_get:
        mock_get.return_value = {
            "id": 1, "name": "stored-name", "type": "model",
            "s3_prefix": "p", "zip_key": "z"
        }

        payload = {"metadata": {"name": "diff-name", "id": 1, "type": "model"},
                   "data": {"url": "u"}}
        response = client.put("/artifacts/model/1", json=payload)

        assert response.status_code == 400
        assert "name in the request body" in response.json()["detail"]

# === 5. List Artifacts (/artifacts) ===


def test_list_artifacts_success(client):
    with patch("fastapi_app.services.artifact_service.search_artifacts",
               new_callable=AsyncMock) as mock_search:
        mock_search.return_value = ([{"id": 1, "name": "a", "type": "model", "version": "1"}], 1)

        query = [{"name": "a"}]
        response = client.post("/artifacts", json=query)

        assert response.status_code == 200
        assert len(response.json()) == 1


def test_list_artifacts_too_many(client):
    with patch("fastapi_app.services.artifact_service.search_artifacts",
               new_callable=AsyncMock) as mock_search:
        # Return 1001 items
        items = [{"id": i, "name": str(i), "type": "model"} for i in range(1001)]
        mock_search.return_value = (items, 1001)

        response = client.post("/artifacts", json=[{"name": "*"}])

        assert response.status_code == 413
        assert "too many results" in response.json()["detail"]

# === 6. Rate Model (/artifact/model/{id}/rate) ===


def test_rate_model_success(client):
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id",
               new_callable=AsyncMock) as mock_get, \
         patch("fastapi_app.services.artifact_service.get_rating",
               new_callable=AsyncMock) as mock_rate:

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
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id",
               new_callable=AsyncMock) as mock_get:
        mock_get.return_value = None
        response = client.get("/artifact/model/1/rate")
        assert response.status_code == 404


def test_rate_model_bad_type(client):
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id",
               new_callable=AsyncMock) as mock_get:
        mock_get.return_value = {"id": 1, "type": "dataset"}
        response = client.get("/artifact/model/1/rate")
        assert response.status_code == 400

# === 7. Lineage (/artifact/model/{id}/lineage) ===


def test_lineage_success(client):
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id",
               new_callable=AsyncMock) as mock_get, \
         patch("fastapi_app.services.lineage_service.get_lineage_from_db",
               new_callable=AsyncMock) as mock_get_lineage:

        mock_get.return_value = {"id": 1, "type": "model"}
        mock_get_lineage.return_value = MagicMock(nodes=[], edges=[])

        response = client.get("/artifact/model/1/lineage")
        assert response.status_code == 200

# === 8. License Check (/artifact/model/{id}/license-check) ===


def test_license_check_success(client):
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id",
               new_callable=AsyncMock) as mock_get, \
         patch("fastapi_app.services.license_service.get_model_license_from_db",
               new_callable=AsyncMock) as mock_get_lic, \
         patch("fastapi_app.services.license_service.detect_license_from_github") as mock_detect, \
         patch("fastapi_app.services.license_service.check_compatibility") as mock_check:

        mock_get.return_value = {"id": 1, "type": "model"}
        mock_get_lic.return_value = "mit"
        mock_detect.return_value = "mit"
        mock_check.return_value = (True, "Compatible")

        response = client.post("/artifact/model/1/license-check",
                               json={"github_url": "https://github.com/a/b"})

        assert response.status_code == 200
        assert response.json() is True


def test_license_check_unknown_model_license(client):
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id",
               new_callable=AsyncMock) as mock_get, \
         patch("fastapi_app.services.license_service.get_model_license_from_db",
               new_callable=AsyncMock) as mock_get_lic:

        mock_get.return_value = {"id": 1, "type": "model"}
        mock_get_lic.return_value = "unknown"

        response = client.post("/artifact/model/1/license-check",
                               json={"github_url": "https://github.com/a/b"})
        assert response.json() is False

# === 9. Not Implemented / Audit / Cost / Reset ===


def test_not_implemented_endpoints(client):
    # Depending on implementation state, these might be 200, 404 or 501
    # We just check it doesn't crash
    client.delete("/artifacts/model/1")
    client.get("/artifact/model/1/cost")
    client.get("/artifact/byName/foo")
    assert client.get("/artifact/model/1/audit").status_code == 501


def test_reset_registry(client):
    with patch("fastapi_app.database.reset_db"), \
         patch("fastapi_app.services.storage_adapter.USE_LOCAL_STORAGE", True), \
         patch("os.path.exists", return_value=True), \
         patch("shutil.rmtree"):

        response = client.delete("/reset")
        assert response.status_code == 200
