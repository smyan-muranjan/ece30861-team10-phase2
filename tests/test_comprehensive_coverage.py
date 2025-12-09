"""
Comprehensive tests for create_artifact
"""
from unittest.mock import MagicMock, patch, AsyncMock
from fastapi.testclient import TestClient
from fastapi_app.main import app
from fastapi_app.models import Artifact, ArtifactMetadata, ArtifactType

client = TestClient(app)

def test_create_artifact_success_patched():
    """Test artifact creation with mocked service layer"""
    with patch("fastapi_app.services.ingestion_service.ingest_artifact", new_callable=AsyncMock) as mock_ingest:
        
        # Mock the return value of ingest_artifact
        mock_ingest.return_value = Artifact(
            metadata=ArtifactMetadata(
                name="test-model",
                id=123,
                type=ArtifactType.model,
                version="1.0"
            ),
            data={"url": "https://github.com/user/repo"}
        )

        response = client.post(
            "/artifact/model", 
            json={"url": "https://github.com/user/repo", "name": "test-model"}
        )

        assert response.status_code == 201
        assert response.json()["metadata"]["name"] == "test-model"
        assert response.json()["metadata"]["id"] == 123
        
        # Verify service called correctly
        mock_ingest.assert_called_once()
        call_args = mock_ingest.call_args
        assert call_args.kwargs["url"] == "https://github.com/user/repo"
        assert call_args.kwargs["artifact_type"] == ArtifactType.model