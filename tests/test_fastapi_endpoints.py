from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from fastapi_app.main import app
from fastapi_app.models import Artifact, ArtifactMetadata, ArtifactType


@pytest.fixture
def client():
    return TestClient(app)

# === 1. Create Artifact Tests ===


def test_create_artifact_success(client):
    # Use ingestion_service.ingest_artifact mocking
    with patch("fastapi_app.services.ingestion_service.ingest_artifact",
               new_callable=AsyncMock) as mock_ingest:

        # Setup returns
        mock_ingest.return_value = Artifact(
            metadata=ArtifactMetadata(name="my-model", id=1,
                                      type=ArtifactType.model, version="1.0"),
            data={"url": "http://github.com/user/repo"}
        )

        response = client.post("/artifact/model", json={"url": "http://github.com/user/repo"})

        assert response.status_code == 201
        assert response.json()["metadata"]["name"] == "my-model"


def test_create_artifact_dataset_no_rating(client):
    with patch("fastapi_app.services.ingestion_service.ingest_artifact",
               new_callable=AsyncMock) as mock_ingest:

        mock_ingest.return_value = Artifact(
            metadata=ArtifactMetadata(name="my-data", id=1,
                                      type=ArtifactType.dataset, version="1.0"),
            data={"url": "http://url"}
        )

        response = client.post("/artifact/dataset", json={"url": "http://url"})

        assert response.status_code == 201


def test_create_artifact_exists(client):
    from fastapi import HTTPException
    with patch("fastapi_app.services.ingestion_service.ingest_artifact",
               new_callable=AsyncMock) as mock_ingest:

        mock_ingest.side_effect = HTTPException(status_code=409, detail="Exists")

        response = client.post("/artifact/model", json={"url": "http://url"})
        assert response.status_code == 409


def test_create_artifact_low_rating(client):
    from fastapi import HTTPException
    with patch("fastapi_app.services.ingestion_service.ingest_artifact",
               new_callable=AsyncMock) as mock_ingest:

        mock_ingest.side_effect = HTTPException(status_code=424, detail="Low rating")

        response = client.post("/artifact/model", json={"url": "http://url"})
        assert response.status_code == 424


def test_create_artifact_type_mismatch(client):
    from fastapi import HTTPException
    with patch("fastapi_app.services.ingestion_service.ingest_artifact",
               new_callable=AsyncMock) as mock_ingest:

        mock_ingest.side_effect = HTTPException(status_code=400, detail="Type mismatch")
        response = client.post("/artifact/model", json={"url": "http://url"})
        assert response.status_code == 400

# === 2. Get Artifact Tests ===


def test_get_artifact_success(client):
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id",
               new_callable=AsyncMock) as mock_get, \
         patch("fastapi_app.services.storage_adapter.generate_download_url",
               return_value="http://dl"):

        mock_get.return_value = {
            "id": 1, "name": "name", "version": "1.0", "type": "model",
            "url": "url", "s3_prefix": "prefix", "zip_key": "key"
        }

        response = client.get("/artifacts/model/1")
        assert response.status_code == 200
        assert response.json()["data"]["download_url"] == "http://dl"


def test_get_artifact_no_zip(client):
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id",
               new_callable=AsyncMock) as mock_get:

        # zip_key is None
        mock_get.return_value = {
            "id": 1, "name": "name", "version": "1.0", "type": "model",
            "url": "url", "s3_prefix": "prefix", "zip_key": None
        }

        response = client.get("/artifacts/model/1")
        assert response.status_code == 200

        # When zip_key is None, download_url is None
        data = response.json()["data"]
        assert "download_url" not in data


def test_get_artifact_type_mismatch(client):
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id",
               new_callable=AsyncMock) as mock_get:

        # Stored as dataset, requested as model
        mock_get.return_value = {
            "id": 1, "name": "name", "version": "1.0", "type": "dataset",
            "url": "url"
        }

        response = client.get("/artifacts/model/1")
        assert response.status_code == 404

# === 3. Update & List Tests ===


def test_update_artifact_success(client):
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id",
               new_callable=AsyncMock) as mock_get, \
         patch("fastapi_app.services.rating_service.get_artifact_metadata",
               new_callable=AsyncMock) as mock_meta, \
         patch("fastapi_app.services.download_service.download_artifact_to_storage",
               new_callable=AsyncMock) as mock_dl, \
         patch("fastapi_app.services.zip_service.create_zip_from_storage",
               new_callable=AsyncMock) as mock_zip, \
         patch("fastapi_app.services.artifact_service.update_artifact",
               new_callable=AsyncMock) as mock_update, \
         patch("fastapi_app.services.storage_adapter.object_exists", return_value=False), \
         patch("fastapi_app.services.storage_adapter.delete_objects"), \
         patch("fastapi_app.services.storage_adapter.delete_from_storage"):

        mock_get.return_value = {
            "id": 1, "name": "name", "type": "model", "s3_prefix": "old_p", "zip_key": "old_z"
        }

        mock_meta.return_value = ("model", "name", "2.0", None)
        mock_dl.return_value = {"file_count": 1}
        mock_zip.return_value = {"file_count": 1, "zip_size_bytes": 1024}
        mock_update.return_value = True

        response = client.put("/artifacts/model/1", json={
            "metadata": {"name": "name", "id": 1, "type": "model"},
            "data": {"url": "http://new"}
        })
        assert response.status_code == 200


def test_list_artifacts(client):
    with patch("fastapi_app.services.artifact_service.search_artifacts",
               new_callable=AsyncMock) as mock_search:
        mock_search.return_value = ([{"id": 1, "name": "a", "type": "model"}], 1)
        response = client.post("/artifacts", json=[{"name": "a"}])
        assert response.status_code == 200
        assert len(response.json()) == 1


def test_search_by_regex_success(client):
    with patch("fastapi_app.services.artifact_service.search_artifacts_by_regex",
               new_callable=AsyncMock) as mock_search:
        mock_search.return_value = [{"id": 1, "name": "found", "type": "model"}]
        response = client.post("/artifact/byRegEx", json={"regex": "found"})
        assert response.status_code == 200
        assert len(response.json()) == 1

# === 4. Logic & Metrics Tests ===


def test_check_license_success(client):
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id",
               new_callable=AsyncMock) as mock_get, \
         patch("fastapi_app.services.license_service.get_model_license_from_db",
               return_value="mit"), \
         patch("fastapi_app.services.license_service.detect_license_from_github",
               return_value="mit"), \
         patch("fastapi_app.services.license_service.check_compatibility",
               return_value=(True, "ok")):

        mock_get.return_value = {"id": 1, "type": "model"}
        response = client.post("/artifact/model/1/license-check",
                               json={"github_url": "https://github.com/a/b"})
        assert response.status_code == 200
        assert response.json() is True


def test_check_license_not_model(client):
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id",
               new_callable=AsyncMock) as mock_get:
        mock_get.return_value = {"id": 1, "type": "dataset"}
        response = client.post("/artifact/model/1/license-check",
                               json={"github_url": "https://github.com/a/b"})
        assert response.status_code == 400


def test_rate_model_success(client):
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id",
               new_callable=AsyncMock) as mock_get, \
         patch("fastapi_app.services.artifact_service.get_rating",
               new_callable=AsyncMock) as mock_rate:

        mock_get.return_value = {"id": 1, "type": "model"}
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
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id",
               new_callable=AsyncMock) as mock_get, \
         patch("fastapi_app.services.lineage_service.get_lineage_from_db",
               new_callable=AsyncMock) as mock_graph:

        mock_get.return_value = {"id": 1, "type": "model"}
        mock_graph.return_value = MagicMock(nodes=[], edges=[])
        response = client.get("/artifact/model/1/lineage")
        assert response.status_code == 200
