import sys
import pytest
from unittest.mock import MagicMock, patch
from datetime import datetime, timedelta
from botocore.exceptions import ClientError, BotoCoreError

# Import the module
from fastapi_app.services import cloudwatch_service

# Helper to create a clean state for flags
@pytest.fixture
def enable_cloudwatch():
    original_avail = cloudwatch_service.CLOUDWATCH_AVAILABLE
    original_use = cloudwatch_service.USE_CLOUDWATCH
    
    cloudwatch_service.CLOUDWATCH_AVAILABLE = True
    cloudwatch_service.USE_CLOUDWATCH = True
    yield
    
    cloudwatch_service.CLOUDWATCH_AVAILABLE = original_avail
    cloudwatch_service.USE_CLOUDWATCH = original_use

# ========== Client Creation Tests ==========

def test_get_cloudwatch_client_success(enable_cloudwatch):
    with patch("fastapi_app.services.cloudwatch_service.boto3") as mock_boto3:
        client = cloudwatch_service.get_cloudwatch_client()
        assert client is not None
        mock_boto3.client.assert_called_with("cloudwatch", region_name="us-east-1")

def test_get_cloudwatch_client_not_available():
    # Force flag false
    cloudwatch_service.CLOUDWATCH_AVAILABLE = False
    client = cloudwatch_service.get_cloudwatch_client()
    assert client is None
    # Reset for other tests
    cloudwatch_service.CLOUDWATCH_AVAILABLE = True

def test_get_cloudwatch_client_exception(enable_cloudwatch):
    with patch("fastapi_app.services.cloudwatch_service.boto3") as mock_boto3:
        mock_boto3.client.side_effect = Exception("AWS Error")
        client = cloudwatch_service.get_cloudwatch_client()
        assert client is None

# ========== Publish Metric Tests ==========

def test_publish_metric_success(enable_cloudwatch):
    with patch("fastapi_app.services.cloudwatch_service.get_cloudwatch_client") as mock_get_client:
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client
        
        result = cloudwatch_service.publish_metric(
            metric_name="TestMetric",
            value=42.0,
            unit="Count",
            dimensions={"Environment": "Test"}
        )
        
        assert result is True
        mock_client.put_metric_data.assert_called_once()
        call_args = mock_client.put_metric_data.call_args[1]
        assert call_args["Namespace"] == cloudwatch_service.METRICS_NAMESPACE
        data = call_args["MetricData"][0]
        assert data["MetricName"] == "TestMetric"
        assert data["Value"] == 42.0
        assert data["Dimensions"] == [{"Name": "Environment", "Value": "Test"}]

def test_publish_metric_disabled():
    cloudwatch_service.USE_CLOUDWATCH = False
    result = cloudwatch_service.publish_metric("Test", 1)
    assert result is False
    cloudwatch_service.USE_CLOUDWATCH = True

def test_publish_metric_no_client(enable_cloudwatch):
    with patch("fastapi_app.services.cloudwatch_service.get_cloudwatch_client", return_value=None):
        result = cloudwatch_service.publish_metric("Test", 1)
        assert result is False

def test_publish_metric_client_error(enable_cloudwatch):
    with patch("fastapi_app.services.cloudwatch_service.get_cloudwatch_client") as mock_get:
        mock_client = MagicMock()
        mock_client.put_metric_data.side_effect = ClientError({"Error": {"Code": "AccessDenied"}}, "put_metric_data")
        mock_get.return_value = mock_client
        
        result = cloudwatch_service.publish_metric("Test", 1)
        assert result is False

def test_publish_metric_generic_error(enable_cloudwatch):
    with patch("fastapi_app.services.cloudwatch_service.get_cloudwatch_client") as mock_get:
        mock_client = MagicMock()
        mock_client.put_metric_data.side_effect = Exception("Unexpected")
        mock_get.return_value = mock_client
        
        result = cloudwatch_service.publish_metric("Test", 1)
        assert result is False

# ========== Get Metric Statistics Tests ==========

def test_get_metric_statistics_success(enable_cloudwatch):
    with patch("fastapi_app.services.cloudwatch_service.get_cloudwatch_client") as mock_get:
        mock_client = MagicMock()
        # Return unsorted to test sorting logic
        t1 = datetime.utcnow()
        t2 = t1 - timedelta(minutes=5)
        mock_client.get_metric_statistics.return_value = {
            "Datapoints": [
                {"Timestamp": t1, "Average": 10},
                {"Timestamp": t2, "Average": 5}
            ]
        }
        mock_get.return_value = mock_client
        
        stats = cloudwatch_service.get_metric_statistics(
            "TestMetric", t2, t1, dimensions={"Key": "Val"}
        )
        
        assert len(stats) == 2
        # Should be sorted by timestamp
        assert stats[0]["Average"] == 5
        assert stats[1]["Average"] == 10
        
        # Verify call params
        call_params = mock_client.get_metric_statistics.call_args[1]
        assert call_params["Dimensions"] == [{"Name": "Key", "Value": "Val"}]

def test_get_metric_statistics_disabled():
    cloudwatch_service.USE_CLOUDWATCH = False
    result = cloudwatch_service.get_metric_statistics("M", datetime.now(), datetime.now())
    assert result == []
    cloudwatch_service.USE_CLOUDWATCH = True

def test_get_metric_statistics_no_client(enable_cloudwatch):
    with patch("fastapi_app.services.cloudwatch_service.get_cloudwatch_client", return_value=None):
        result = cloudwatch_service.get_metric_statistics("M", datetime.now(), datetime.now())
        assert result == []

def test_get_metric_statistics_error(enable_cloudwatch):
    with patch("fastapi_app.services.cloudwatch_service.get_cloudwatch_client") as mock_get:
        mock_client = MagicMock()
        mock_client.get_metric_statistics.side_effect = BotoCoreError()
        mock_get.return_value = mock_client
        
        result = cloudwatch_service.get_metric_statistics("M", datetime.now(), datetime.now())
        assert result == []

def test_get_metric_statistics_generic_error(enable_cloudwatch):
    with patch("fastapi_app.services.cloudwatch_service.get_cloudwatch_client") as mock_get:
        mock_client = MagicMock()
        mock_client.get_metric_statistics.side_effect = Exception("Fail")
        mock_get.return_value = mock_client
        
        result = cloudwatch_service.get_metric_statistics("M", datetime.now(), datetime.now())
        assert result == []

# ========== Get Request Metrics Tests ==========

def test_get_request_metrics_aggregation(enable_cloudwatch):
    with patch("fastapi_app.services.cloudwatch_service.get_metric_statistics") as mock_get_stats:
        now = datetime.utcnow()
        t1 = now.replace(minute=0, second=0, microsecond=0)
        t2 = t1 + timedelta(minutes=5)
        
        # Mock data for Requests, Errors, Latency calls in sequence
        mock_get_stats.side_effect = [
            # Requests
            [{"Timestamp": t1, "Sum": 100}, {"Timestamp": t2, "Sum": 200}],
            # Errors
            [{"Timestamp": t1, "Sum": 5}],
            # Latency
            [{"Timestamp": t1, "Average": 50}, {"Timestamp": t2, "Average": 60}]
        ]
        
        result = cloudwatch_service.get_request_metrics()
        data = result["data"]
        
        # Check aggregation
        # t1: 100 req, 5 err, 50 lat
        # t2: 200 req, 0 err, 60 lat
        
        t1_str = t1.strftime("%H:%M")
        t2_str = t2.strftime("%H:%M")
        
        p1 = next(d for d in data if d["time"] == t1_str)
        p2 = next(d for d in data if d["time"] == t2_str)
        
        assert p1["requests"] == 100
        assert p1["errors"] == 5
        assert p1["latency"] == 50.0
        
        assert p2["requests"] == 200
        assert p2["errors"] == 0
        assert p2["latency"] == 60.0

# ========== Convenience Functions Tests ==========

def test_record_api_request(enable_cloudwatch):
    with patch("fastapi_app.services.cloudwatch_service.publish_metric") as mock_pub:
        # Success request
        cloudwatch_service.record_api_request("/home", 200, 100.5)
        
        assert mock_pub.call_count == 2 # Requests count, Latency
        
        # Check Latency call
        latency_call = mock_pub.call_args_list[1]
        assert latency_call[0][0] == "APILatency"
        assert latency_call[0][1] == 100.5
        
        # Error request
        mock_pub.reset_mock()
        cloudwatch_service.record_api_request("/home", 500, 50.0)
        assert mock_pub.call_count == 3 # + Errors count

def test_record_artifact_upload(enable_cloudwatch):
    with patch("fastapi_app.services.cloudwatch_service.publish_metric") as mock_pub:
        cloudwatch_service.record_artifact_upload("model", 1024, 2.5)
        
        assert mock_pub.call_count == 3
        names = [call[0][0] for call in mock_pub.call_args_list]
        assert "ArtifactUploads" in names
        assert "ArtifactUploadSize" in names
        assert "ArtifactUploadDuration" in names

def test_record_database_query(enable_cloudwatch):
    with patch("fastapi_app.services.cloudwatch_service.publish_metric") as mock_pub:
        cloudwatch_service.record_database_query("SELECT", 10.0)
        
        assert mock_pub.call_count == 2
        names = [call[0][0] for call in mock_pub.call_args_list]
        assert "DatabaseQueries" in names
        assert "DatabaseQueryDuration" in names