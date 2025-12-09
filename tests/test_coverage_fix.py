"""
Tests specifically targeting uncovered lines in artifact creation
"""
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from fastapi_app.main import app
from fastapi_app.models import Artifact, ArtifactMetadata, ArtifactType

client = TestClient(app)


def test_create_artifact_success_fixed():
    """Test successful creation pathway"""
    with patch("fastapi_app.services.ingestion_service.ingest_artifact",
               new_callable=AsyncMock) as mock_ingest:

        mock_ingest.return_value = Artifact(
            metadata=ArtifactMetadata(name="fixed-model", id=1,
                                      type=ArtifactType.model, version="1.0"),
            data={"url": "http://url"}
        )

        response = client.post("/artifact/model", json={"url": "http://url"})

        assert response.status_code == 201
        assert response.json()["metadata"]["name"] == "fixed-model"
