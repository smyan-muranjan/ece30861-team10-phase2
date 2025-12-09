"""
Global fixtures for FastAPI tests.
"""
import os
import sys
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from fastapi_app.database import get_db
from fastapi_app.main import app

# 1. SETUP ENVIRONMENT BEFORE IMPORTS
# Default to local storage for most tests
os.environ["USE_LOCAL_STORAGE"] = "true"
os.environ["LOCAL_STORAGE_DIR"] = "./test_local_storage"
os.environ["AWS_BUCKET"] = "test-bucket"
os.environ["LOG_LEVEL"] = "DEBUG"

# Add project root to sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))


@pytest.fixture(scope="session")
def test_db_connection():
    """Create a single in-memory database connection for the session."""
    import sqlite3
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


@pytest.fixture(scope="function")
def override_get_db(test_db_connection):
    """Override the database dependency."""
    # Initialize schema on this connection
    cursor = test_db_connection.cursor()
    # Create tables (same as init_db)
    cursor.execute("CREATE TABLE IF NOT EXISTS artifacts (id INTEGER PRIMARY KEY AUTOINCREMENT, "
                   "name TEXT NOT NULL, version TEXT, type TEXT NOT NULL CHECK(type IN ('model', "
                   "'dataset', 'code')), url TEXT NOT NULL, s3_prefix TEXT, "
                   "zip_key TEXT, js_program "
                   "TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, "
                   "updated_at TIMESTAMP DEFAULT "
                   "CURRENT_TIMESTAMP, UNIQUE(name, version, type, url))")
    cursor.execute("CREATE TABLE IF NOT EXISTS ratings (artifact_id INTEGER PRIMARY KEY, "
                   "name TEXT, "
                   "category TEXT, net_score REAL, net_score_latency REAL, ramp_up_time REAL, "
                   "ramp_up_time_latency REAL, bus_factor REAL, bus_factor_latency REAL, "
                   "performance_claims REAL, performance_claims_latency REAL, license REAL, "
                   "license_latency REAL, "
                   "dataset_and_code_score REAL, dataset_and_code_score_latency REAL, "
                   "dataset_quality REAL, "
                   "dataset_quality_latency REAL, code_quality REAL, code_quality_latency REAL, "
                   "reproducibility REAL, "
                   "reproducibility_latency REAL, reviewedness REAL, reviewedness_latency REAL, "
                   "tree_score REAL, tree_score_latency REAL, size_score_json TEXT, "
                   "size_score_latency REAL, "
                   "computed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, FOREIGN KEY "
                   "(artifact_id) REFERENCES "
                   "artifacts(id) ON DELETE CASCADE)")
    cursor.execute("CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY AUTOINCREMENT, "
                   "username TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL, is_admin BOOLEAN "
                   "DEFAULT 0, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)")
    cursor.execute("CREATE TABLE IF NOT EXISTS auth_tokens (token TEXT "
                   "PRIMARY KEY, user_id INTEGER "
                   "NOT NULL, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, "
                   "expires_at TIMESTAMP NOT NULL, "
                   "interaction_count INTEGER DEFAULT 0, FOREIGN KEY (user_id) "
                   "REFERENCES users(id) ON DELETE CASCADE)")
    cursor.execute("CREATE TABLE IF NOT EXISTS audit_log (id INTEGER "
                   "PRIMARY KEY AUTOINCREMENT, user_id INTEGER, "
                   "artifact_id INTEGER NOT NULL, action TEXT NOT NULL "
                   "CHECK(action IN ('CREATE', 'UPDATE', "
                   "'DOWNLOAD', 'RATE', 'DELETE')), timestamp TIMESTAMP "
                   "DEFAULT CURRENT_TIMESTAMP, FOREIGN KEY "
                   "(user_id) REFERENCES users(id) ON DELETE SET NULL, "
                   "FOREIGN KEY (artifact_id) REFERENCES "
                   "artifacts(id) ON DELETE CASCADE)")
    cursor.execute("CREATE TABLE IF NOT EXISTS lineage (id INTEGER PRIMARY "
                   "KEY AUTOINCREMENT, from_artifact_id "
                   "INTEGER NOT NULL, to_artifact_id INTEGER NOT NULL, "
                   "relationship TEXT NOT NULL, source "
                   "TEXT NOT NULL, FOREIGN KEY (from_artifact_id) "
                   "REFERENCES artifacts(id) ON DELETE CASCADE, "
                   "FOREIGN KEY (to_artifact_id) REFERENCES artifacts(id) ON DELETE CASCADE, "
                   "UNIQUE(from_artifact_id, to_artifact_id, relationship))")
    test_db_connection.commit()

    yield test_db_connection

    # Teardown: Clean data
    cursor.execute("DELETE FROM lineage")
    cursor.execute("DELETE FROM ratings")
    cursor.execute("DELETE FROM artifacts")
    cursor.execute("DELETE FROM auth_tokens")
    cursor.execute("DELETE FROM users")
    test_db_connection.commit()


@pytest.fixture(scope="function")
def client(override_get_db):
    """Test client with overridden database dependency."""
    app.dependency_overrides[get_db] = lambda: override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def mock_services():
    """Mock complex services to isolate endpoint testing."""
    with patch("fastapi_app.services.download_service.download_artifact_to_storage") as mock_dl, \
         patch("fastapi_app.services.zip_service.create_zip_from_storage") as mock_zip, \
         patch("fastapi_app.services.storage_adapter.generate_download_url") as mock_url, \
         patch("fastapi_app.services.artifact_service.delete_artifact") as mock_del, \
         patch("fastapi_app.services.rating_service.rate_artifact") as mock_rate, \
         patch("fastapi_app.services.rating_service.get_artifact_metadata") as mock_meta, \
         patch("fastapi_app.services.lineage_service.build_lineage_graph") as mock_lineage, \
         patch("fastapi_app.services.license_service.check_compatibility") as mock_lic, \
         patch("fastapi_app.services.license_service.get_model_license_from_db") as mock_get_lic, \
         patch("fastapi_app.services.license_service."
               "detect_license_from_github") as mock_detect_lic, \
         patch("fastapi_app.services.storage_adapter.delete_objects") as mock_del_obj:

        # Default Success Returns
        mock_dl.return_value = {"file_count": 5, "content_size_bytes": 1024}
        mock_zip.return_value = {"file_count": 5, "zip_size_bytes": 500, "zip_key": "test.zip"}
        mock_url.return_value = "http://localhost/download/test.zip"
        mock_del.return_value = True
        mock_meta.return_value = ("model", "test-model", "1.0.0", MagicMock())
        mock_rate.return_value = (
            {"BusFactor": 0.8, "net_score_latency": 0.1}, 0.85, True, {"net_score_latency": 0.1}
        )
        mock_lineage.return_value = MagicMock(nodes=[], edges=[])
        mock_lic.return_value = (True, "Compatible")
        mock_get_lic.return_value = "mit"
        mock_detect_lic.return_value = "mit"
        mock_del_obj.return_value = 5

        yield {
            "download": mock_dl,
            "zip": mock_zip,
            "url": mock_url,
            "delete": mock_del,
            "rate": mock_rate,
            "meta": mock_meta,
            "lineage": mock_lineage,
            "check_license": mock_lic,
            "get_license": mock_get_lic,
            "detect_license": mock_detect_lic,
            "delete_objects": mock_del_obj
        }
