from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from fastapi_app.main import app


@pytest.fixture
def client():
    return TestClient(app)


def test_create_artifact_success_fixed(client):
    # Fixed: added zip_size_bytes to return_value
    with patch("fastapi_app.api.artifacts.get_artifact_metadata",
               new_callable=AsyncMock) as mock_meta, \
         patch("fastapi_app.api.artifacts.check_artifact_exists",
               new_callable=AsyncMock, return_value=None), \
         patch("fastapi_app.api.artifacts.create_artifact_db",
               new_callable=AsyncMock, return_value=1), \
         patch("fastapi_app.api.artifacts.rate_artifact",
               new_callable=AsyncMock, return_value=({}, 0.8, True, {})), \
         patch("fastapi_app.api.artifacts.save_rating", new_callable=AsyncMock), \
         patch("fastapi_app.api.artifacts.download_artifact_to_s3",
               new_callable=AsyncMock, return_value={"file_count": 5}), \
         patch("fastapi_app.services.zip_service.create_zip_from_storage",
               new_callable=AsyncMock, return_value={"file_count": 1, "zip_size_bytes": 1024}), \
         patch("fastapi_app.database.get_db") as mock_db, \
         patch("fastapi_app.services.storage_adapter.generate_download_url",
               return_value="http://dl"), \
         patch("fastapi_app.services.storage_adapter.list_objects",
               new_callable=AsyncMock, return_value=[]), \
         patch("fastapi_app.services.storage_adapter.object_exists", return_value=False):

        mock_meta.return_value = ("model", "my-model", "1.0", MagicMock())
        mock_db.return_value.__enter__.return_value = MagicMock()

        response = client.post("/artifact/model", json={"url": "http://github.com/a/b"})

        assert response.status_code == 201
