import os
import sys
from unittest.mock import MagicMock, Mock, patch

import pytest
from fastapi.testclient import TestClient

# Force local storage mode for tests
os.environ["USE_LOCAL_STORAGE"] = "true"
os.environ["LOCAL_STORAGE_DIR"] = "./test_storage"
os.environ["AWS_BUCKET"] = "test-bucket"

# Add project root to sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from fastapi_app.database import get_db
from fastapi_app.main import app


@pytest.fixture
def client():
    """Returns a TestClient with authentication headers mocked if needed."""
    # Override get_db to prevent actual DB connection attempts during simple API tests
    app.dependency_overrides[get_db] = MagicMock()
    
    with TestClient(app) as c:
        yield c
    
    app.dependency_overrides.clear()

@pytest.fixture
def mock_requests():
    with patch('requests.get') as mock_get:
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.iter_content = lambda chunk_size: [b'test data']
        mock_response.json.return_value = {}
        mock_get.return_value = mock_response
        yield mock_get
