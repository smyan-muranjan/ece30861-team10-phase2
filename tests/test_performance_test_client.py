import sys
from itertools import count
from unittest.mock import MagicMock, mock_open, patch

import pytest

from fastapi_app import performance_test_client


# Helper for time mocking to avoid StopIteration
@pytest.fixture
def mock_time():
    # Returns 100.0, 100.1, 100.2, ... indefinitely
    return count(100.0, 0.1)

# ========== get_artifact_metadata Tests ==========


def test_get_artifact_metadata_success(mock_time):
    with patch("requests.get") as mock_get, \
         patch("time.time", side_effect=mock_time):

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"id": 1, "data": {}}
        mock_get.return_value = mock_response

        data, latency = performance_test_client.get_artifact_metadata(
            "http://base", 1, {}
        )

        assert data == {"id": 1, "data": {}}
        assert latency > 0
        mock_get.assert_called_with("http://base/artifacts/model/1", headers={})


def test_get_artifact_metadata_failure(mock_time):
    with patch("requests.get") as mock_get, \
         patch("time.time", side_effect=mock_time):

        mock_response = MagicMock()
        mock_response.status_code = 404
        mock_get.return_value = mock_response

        data, latency = performance_test_client.get_artifact_metadata(
            "http://base", 1, {}
        )

        assert data is None
        assert latency > 0

# ========== download_artifact Tests ==========


def test_download_artifact_http_success(mock_time):
    with patch("requests.get") as mock_get, \
         patch("time.time", side_effect=mock_time):

        mock_response = MagicMock()
        mock_response.status_code = 200
        # Mock iter_content to yield some bytes
        mock_response.iter_content.return_value = [b"chunk1", b"chunk2"]
        mock_get.return_value = mock_response

        success, latency = performance_test_client.download_artifact(
            "http://download.com/file", {}
        )

        assert success is True
        assert latency > 0


def test_download_artifact_http_failure(mock_time):
    with patch("requests.get") as mock_get, \
         patch("time.time", side_effect=mock_time):

        mock_response = MagicMock()
        mock_response.status_code = 500
        mock_get.return_value = mock_response

        success, latency = performance_test_client.download_artifact(
            "http://download.com/file", {}
        )

        assert success is False


def test_download_artifact_local_file_success(mock_time):
    with patch("builtins.open", mock_open(read_data=b"content")), \
         patch("time.time", side_effect=mock_time):

        success, latency = performance_test_client.download_artifact(
            "file:///tmp/test.zip", {}
        )
        assert success is True
        assert latency > 0


def test_download_artifact_local_file_failure(mock_time):
    with patch("builtins.open", side_effect=Exception("File not found")), \
         patch("time.time", side_effect=mock_time):

        success, latency = performance_test_client.download_artifact(
            "file:///missing", {}
        )
        assert success is False

# ========== simulate_client Tests ==========


def test_simulate_client_success():
    with patch("fastapi_app.performance_test_client.get_artifact_metadata") as mock_meta, \
         patch("fastapi_app.performance_test_client.download_artifact") as mock_dl:

        mock_meta.return_value = ({"data": {"download_url": "http://url"}}, 0.1)
        mock_dl.return_value = (True, 0.2)

        result = performance_test_client.simulate_client(
            client_id=1, base_url="http://base", artifact_ids=[100], headers={}
        )

        assert result["success"] is True
        assert result["total_latency"] == pytest.approx(0.3)
        assert result["artifact_id"] == 100


def test_simulate_client_metadata_fail():
    with patch("fastapi_app.performance_test_client.get_artifact_metadata") as mock_meta:
        mock_meta.return_value = (None, 0.1)

        result = performance_test_client.simulate_client(1, "http://base", [100], {})

        assert result["success"] is False
        assert result["error"] == "metadata_failed"


def test_simulate_client_no_download_url():
    with patch("fastapi_app.performance_test_client.get_artifact_metadata") as mock_meta:
        # Metadata exists but has no download_url
        mock_meta.return_value = ({"data": {}}, 0.1)

        result = performance_test_client.simulate_client(1, "http://base", [100], {})

        assert result["success"] is False
        assert result["error"] == "no_download_url"

# ========== run_load_test Tests ==========


def test_run_load_test_metrics(mock_time):
    # Mock simulate_client to return specific results without threading issues
    with patch("fastapi_app.performance_test_client.simulate_client") as mock_sim, \
         patch("time.time", side_effect=mock_time):

        # Return one success (0.1s) and one failure
        mock_sim.side_effect = [
                                    {
                                        "success": True,
                                        "total_latency": 0.1,
                                        "meta_latency": 0.05,
                                        "download_latency": 0.05
                                    },
                                    {
                                        "success": False
                                    }
                                ]

        metrics = performance_test_client.run_load_test(
            base_url="http://base", clients=2, artifact_ids=[1], headers={}
        )

        assert metrics["total_requests"] == 2
        assert metrics["successful"] == 1
        assert metrics["failed"] == 1
        assert metrics["mean_latency"] == 0.1
        assert metrics["throughput"] > 0


def test_run_load_test_p99_calculation_small_sample(mock_time):
    """Test p99 calculation logic when samples < 100"""
    with patch("fastapi_app.performance_test_client.simulate_client") as mock_sim, \
         patch("time.time", side_effect=mock_time):

        mock_sim.return_value = {"success": True, "total_latency": 0.5}

        metrics = performance_test_client.run_load_test(
            base_url="http://base", clients=5, artifact_ids=[1], headers={}
        )

        assert metrics["successful"] == 5
        assert metrics["p99_latency"] == 0.5  # Should be max(latencies)

# ========== main() Tests ==========


def test_main_execution_flow():
    """Test the full main execution flow with mocked args and network calls"""
    test_args = ["prog", "--url", "http://test", "--clients", "2", "--iterations", "1", "--setup"]

    with patch.object(sys, 'argv', test_args), \
         patch("requests.post") as mock_post, \
         patch("fastapi_app.performance_test_client.run_load_test") as mock_run_test, \
         patch("time.sleep"):  # Skip sleep

        # 1. Mock Setup response
        mock_setup_resp = MagicMock()
        mock_setup_resp.status_code = 201
        mock_setup_resp.json.return_value = {"status": "ok"}

        # 2. Mock Artifact List response
        mock_list_resp = MagicMock()
        mock_list_resp.status_code = 200
        mock_list_resp.json.return_value = [{"id": 1, "name": "Tiny-LLM"}]

        # Set side effects for sequential calls to requests.post
        mock_post.side_effect = [mock_setup_resp, mock_list_resp]

        # 3. Mock load test metrics
        mock_run_test.return_value = {
            "throughput": 10.0,
            "mean_latency": 0.1,
            "median_latency": 0.1,
            "p99_latency": 0.2
        }

        # Run main
        performance_test_client.main()

        # Verify setup called
        assert mock_post.call_count == 2
        mock_run_test.assert_called_once()


def test_main_setup_failure():
    test_args = ["prog", "--setup"]
    with patch.object(sys, 'argv', test_args), \
         patch("requests.post") as mock_post, \
         pytest.raises(SystemExit) as exc:

        mock_resp = MagicMock()
        mock_resp.status_code = 500
        mock_post.return_value = mock_resp

        performance_test_client.main()

    assert exc.value.code == 1


def test_main_no_artifacts_found():
    test_args = ["prog"]
    with patch.object(sys, 'argv', test_args), \
         patch("requests.post") as mock_post, \
         pytest.raises(SystemExit) as exc:

        # Artifact list returns empty
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = []
        mock_post.return_value = mock_resp

        performance_test_client.main()

    assert exc.value.code == 1
