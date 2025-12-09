import os
import sys
from itertools import chain, count
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from fastapi_app.api import health
from fastapi_app.main import app

client = TestClient(app)

# === Legacy Endpoint Tests ===


def test_legacy_health_check():
    """Test the legacy /health endpoint"""
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "healthy"

# === Database Health Tests ===


def test_check_database_health_success():
    """Test database check returning OK"""
    # 100.0 start, 100.1 end (0.1s elapsed), then infinite
    time_gen = chain([100.0, 100.1], count(100.2, 0.1))

    with patch("fastapi_app.api.health.get_db") as mock_get_db, \
         patch("time.time", side_effect=time_gen):

        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_get_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        mock_cursor.fetchone.side_effect = [
            (1,),  # SELECT 1
            (42,)  # COUNT(*)
        ]

        status, issues, metrics = health.check_database_health()

        assert status == "ok"
        assert len(issues) == 0
        assert metrics["artifact_count"] == 42
        assert metrics["response_time_ms"] == 100.0


def test_check_database_health_slow():
    """Test database check returning DEGRADED due to latency"""
    # 100.0 start, 101.5 end (1.5s elapsed), then infinite
    time_gen = chain([100.0, 101.5], count(101.6, 0.1))

    with patch("fastapi_app.api.health.get_db") as mock_get_db, \
         patch("time.time", side_effect=time_gen):

        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_get_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        mock_cursor.fetchone.side_effect = [(1,), (10,)]

        status, issues, metrics = health.check_database_health()

        assert status == "degraded"
        assert len(issues) == 1
        assert issues[0].code == "DB_SLOW"


def test_check_database_health_exception():
    """Test database check returning CRITICAL on connection error"""
    with patch("fastapi_app.api.health.get_db") as mock_get_db:
        mock_get_db.return_value.__enter__.side_effect = Exception("Connection refused")

        status, issues, metrics = health.check_database_health()

        assert status == "critical"
        assert issues[0].code == "DB_CONNECTION_FAILED"

# === Storage Health Tests (Local) ===


@patch.dict(os.environ, {"USE_LOCAL_STORAGE": "true", "LOCAL_STORAGE_DIR": "/tmp/test"})
def test_check_local_storage_missing_dir():
    """Test local storage when directory does not exist"""
    # Patch the imported Path in health module
    with patch("fastapi_app.api.health.Path") as mock_path_cls:
        mock_path = MagicMock()
        mock_path.exists.return_value = False
        mock_path_cls.return_value = mock_path

        status, issues, metrics = health.check_storage_health()
        assert status == "critical"
        assert issues[0].code == "STORAGE_DIR_MISSING"


@patch.dict(os.environ, {"USE_LOCAL_STORAGE": "true"})
def test_check_local_storage_not_a_dir():
    """Test local storage when path exists but isn't a directory"""
    with patch("fastapi_app.api.health.Path") as mock_path_cls:
        mock_path = MagicMock()
        mock_path.exists.return_value = True
        mock_path.is_dir.return_value = False
        mock_path_cls.return_value = mock_path

        status, issues, metrics = health.check_storage_health()
        assert status == "critical"
        assert issues[0].code == "STORAGE_NOT_DIR"


@patch.dict(os.environ, {"USE_LOCAL_STORAGE": "true"})
def test_check_local_storage_write_failure():
    """Test local storage write permission failure"""
    with patch("fastapi_app.api.health.Path") as mock_path_cls:
        mock_path = MagicMock()
        mock_path.exists.return_value = True
        mock_path.is_dir.return_value = True
        # Mock file write raising error
        test_file = MagicMock()
        test_file.write_text.side_effect = PermissionError("Denied")
        # Ensure path division returns test_file mock
        mock_path.__truediv__.return_value = test_file
        mock_path_cls.return_value = mock_path

        status, issues, metrics = health.check_storage_health()
        assert status == "critical"
        assert issues[0].code == "STORAGE_WRITE_FAILED"


@patch.dict(os.environ, {"USE_LOCAL_STORAGE": "true"})
def test_check_local_storage_success_with_size():
    """Test local storage success and size calculation"""
    with patch("fastapi_app.api.health.Path") as mock_path_cls:
        mock_path = MagicMock()
        mock_path.exists.return_value = True
        mock_path.is_dir.return_value = True

        # Mock successful write/unlink
        test_file = MagicMock()
        mock_path.__truediv__.return_value = test_file

        # Mock rglob for size calculation
        mock_file_item = MagicMock()
        mock_file_item.is_file.return_value = True
        mock_file_item.stat.return_value.st_size = 1024
        mock_path.rglob.return_value = [mock_file_item, mock_file_item]

        mock_path_cls.return_value = mock_path

        status, issues, metrics = health.check_storage_health()

        assert status == "ok"
        assert metrics["total_size_bytes"] == 2048

# === Storage Health Tests (S3) ===


@patch.dict(os.environ, {"USE_LOCAL_STORAGE": "false", "AWS_BUCKET": "test-bucket"})
def test_check_s3_health_success():
    """Test S3 check success"""
    # 100.0 start, 100.2 end (0.2s elapsed)
    time_gen = chain([100.0, 100.2], count(100.3, 0.1))

    # Mock boto3 in sys.modules to ensure import succeeds inside function
    mock_boto3 = MagicMock()
    with patch.dict(sys.modules, {"boto3": mock_boto3}), \
         patch("time.time", side_effect=time_gen):

        status, issues, metrics = health.check_storage_health()
        assert status == "ok"
        mock_boto3.client.assert_called_with("s3")
        mock_boto3.client.return_value.head_bucket.assert_called_with(Bucket="test-bucket")


@patch.dict(os.environ, {"USE_LOCAL_STORAGE": "false"})
def test_check_s3_health_slow():
    """Test S3 check slow response"""
    # 100.0 start, 103.0 end (3.0s elapsed > 2.0s threshold)
    time_gen = chain([100.0, 103.0], count(103.1, 0.1))

    mock_boto3 = MagicMock()
    with patch.dict(sys.modules, {"boto3": mock_boto3}), \
         patch("time.time", side_effect=time_gen):

        status, issues, metrics = health.check_storage_health()
        assert status == "degraded"
        assert issues[0].code == "S3_SLOW"


@patch.dict(os.environ, {"USE_LOCAL_STORAGE": "false"})
def test_check_s3_health_failure():
    """Test S3 connection failure"""
    mock_boto3 = MagicMock()
    mock_boto3.client.return_value.head_bucket.side_effect = Exception("AWS Down")

    with patch.dict(sys.modules, {"boto3": mock_boto3}):
        status, issues, metrics = health.check_storage_health()
        assert status == "critical"
        assert issues[0].code == "S3_CONNECTION_FAILED"


def test_check_storage_general_exception():
    """Test unexpected exception during storage check setup"""
    # Force error by making Path constructor fail
    # We patch the imported name in the module, not the pathlib source
    with patch.dict(os.environ, {"USE_LOCAL_STORAGE": "true"}), \
         patch("fastapi_app.api.health.Path", side_effect=Exception("Unexpected")):

        status, issues, metrics = health.check_storage_health()
        assert status == "unknown"
        assert issues[0].code == "STORAGE_CHECK_ERROR"

# === API Server Health Tests ===


def test_check_api_server_health_success():
    """Test API server health OK"""
    # Create a mock for the psutil module
    mock_psutil = MagicMock()
    mock_process = MagicMock()
    # Configure the Process instance
    mock_process.memory_info.return_value.rss = 500 * 1024 * 1024
    # Configure Process class to return the instance
    mock_psutil.Process.return_value = mock_process

    # Inject the mock module into sys.modules so 'import psutil' finds it
    with patch.dict("sys.modules", {"psutil": mock_psutil}):
        status, issues, metrics = health.check_api_server_health()
        assert status == "ok"
        assert metrics["memory_usage_mb"] == 500.0


def test_check_api_server_health_high_memory():
    """Test API server health degraded due to high memory"""
    mock_psutil = MagicMock()
    mock_process = MagicMock()
    mock_process.memory_info.return_value.rss = 3 * 1024 * 1024 * 1024  # 3GB
    mock_psutil.Process.return_value = mock_process

    with patch.dict("sys.modules", {"psutil": mock_psutil}):
        status, issues, metrics = health.check_api_server_health()
        assert status == "degraded"
        assert issues[0].code == "HIGH_MEMORY"


def test_check_api_server_health_no_psutil():
    """Test graceful degradation when psutil is missing"""
    with patch.dict("sys.modules", {"psutil": None}):
        status, issues, metrics = health.check_api_server_health()
        # Should return OK but empty metrics for memory
        assert status == "ok"
        assert "memory_usage_mb" not in metrics

# === Components Endpoint Integration Tests ===


def test_health_components_endpoint():
    """Test the aggregated components endpoint"""
    with patch("fastapi_app.api.health.check_database_health") as mock_db, \
         patch("fastapi_app.api.health.check_storage_health") as mock_storage, \
         patch("fastapi_app.api.health.check_api_server_health") as mock_api:

        mock_db.return_value = ("ok", [], {})
        mock_storage.return_value = ("ok", [], {})
        mock_api.return_value = ("ok", [], {})

        response = client.get("/health/components")

        assert response.status_code == 200
        data = response.json()
        assert len(data["components"]) == 3
        ids = [c["id"] for c in data["components"]]
        assert "database" in ids
        assert "api_server" in ids


def test_health_components_with_timeline():
    """Test components endpoint with timeline included"""
    with patch("fastapi_app.api.health.check_database_health", return_value=("ok", [], {})), \
         patch("fastapi_app.api.health.check_storage_health", return_value=("ok", [], {})), \
         patch("fastapi_app.api.health.check_api_server_health", return_value=("ok", [], {})), \
         patch("fastapi_app.services.cloudwatch_service.get_request_metrics") as mock_metrics:

        mock_metrics.return_value = {
            "data": [],
            "window_start": "2023-01-01",
            "window_end": "2023-01-02",
            "period_minutes": 5
        }

        response = client.get("/health/components?includeTimeline=true")

        assert response.status_code == 200
        assert response.json()["request_metrics"] is not None


def test_health_components_timeline_failure():
    """Test graceful failure when fetching CloudWatch metrics"""
    with patch("fastapi_app.api.health.check_database_health", return_value=("ok", [], {})), \
         patch("fastapi_app.api.health.check_storage_health", return_value=("ok", [], {})), \
         patch("fastapi_app.api.health.check_api_server_health", return_value=("ok", [], {})), \
         patch("fastapi_app.services.cloudwatch_service.get_request_metrics",
               side_effect=Exception("CW Fail")):

        response = client.get("/health/components?includeTimeline=true")

        # Should still succeed, just without request_metrics
        assert response.status_code == 200
        assert response.json()["request_metrics"] is None
