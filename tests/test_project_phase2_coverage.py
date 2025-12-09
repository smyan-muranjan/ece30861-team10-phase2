"""
Tests for Phase 2 Coverage
"""
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException
from fastapi.testclient import TestClient

from fastapi_app.main import app
from fastapi_app.models import Artifact, ArtifactMetadata, ArtifactType

client = TestClient(app)


def test_create_artifact_success_patched():
    """Test basic success path"""
    with patch("fastapi_app.services.ingestion_service.ingest_artifact",
               new_callable=AsyncMock) as mock_ingest:
        mock_ingest.return_value = Artifact(
            metadata=ArtifactMetadata(name="p2-model", id=99,
                                      type=ArtifactType.model, version="1.0"),
            data={"url": "http://p2-url"}
        )

        response = client.post("/artifact/model", json={"url": "http://p2-url"})
        assert response.status_code == 201
        assert response.json()["metadata"]["id"] == 99


def test_create_artifact_rating_failure():
    """Test failure during rating process (simulated via ingest_artifact raising HTTPException)"""
    with patch("fastapi_app.services.ingestion_service.ingest_artifact",
               new_callable=AsyncMock) as mock_ingest:
        # Ingestion service raises 424 or 400 when rating fails
        mock_ingest.side_effect = HTTPException(status_code=400, detail="Rating failed")

        response = client.post("/artifact/model", json={"url": "http://bad-url"})

        assert response.status_code == 400
        assert "Rating failed" in response.json()["detail"]
