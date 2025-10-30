"""Tests for artifactRate lambda handler.

Lines kept under 100 characters, no multiple statements per line,
unused imports removed, and behavior preserved.
"""

import json
import sqlite3
import sys
from pathlib import Path
from unittest.mock import ANY, MagicMock, patch

import pytest

LAMBDA_APP_DIR = Path(__file__).parent.parent / "lambdas" / "artifactRate"
SRC_PATH = Path(__file__).parent.parent / "src"

if str(LAMBDA_APP_DIR) not in sys.path:
    sys.path.insert(0, str(LAMBDA_APP_DIR))
if str(SRC_PATH) not in sys.path:
    sys.path.insert(0, str(SRC_PATH))

import app as rate_handler  # noqa: E402


@pytest.fixture(autouse=True)
def mock_rate_dependencies():
    """Patch dependencies as imported in the lambda module."""
    with patch(
        "app.init_weights",
        return_value={
            "BusFactor": 0.1,
            "CodeQuality": 0.1,
            "CommunityRating": 0.1,
            "DatasetAvailability": 0.1,
            "DatasetQuality": 0.1,
            "License": 0.1,
            "PerformanceClaims": 0.1,
            "RampUpTime": 0.1,
            "Size": 0.1,
            "Reproducibility": 0.05,
            "Reviewedness": 0.05,
            "TreeScore": 0.0,
        },
    ) as mock_init_weights, patch("app.open_db") as mock_open_db, patch(
        "app.latest_metric"
    ) as mock_latest_metric, patch(
        "app.resolve_db_path", return_value=Path("/tmp/rate_test.db")
    ):
        mock_conn = MagicMock()
        mock_open_db.return_value = mock_conn
        metric_results = {}

        def latest_metric_side_effect(conn, resource_id, metric_name):  # noqa: ANN001
            return metric_results.get(metric_name)

        mock_latest_metric.side_effect = latest_metric_side_effect
        yield {
            "open_db": mock_open_db,
            "latest_metric": mock_latest_metric,
            "metric_results": metric_results,
            "conn": mock_conn,
        }


def create_mock_row(data):  # noqa: ANN001
    """Build a sqlite Row-like object backed by a dict."""
    row = MagicMock(spec=sqlite3.Row)
    row.keys.return_value = list(data.keys())

    def getitem_safe(key):  # noqa: ANN001
        return data.get(key)

    row.__getitem__.side_effect = getitem_safe
    return row


def test_rate_success(mock_rate_dependencies):
    artifact_id = 42
    resource_row = create_mock_row(
        {"id": artifact_id, "category": "MODEL", "hf_id": "test/model"}
    )
    mock_execute = MagicMock()
    mock_execute.fetchone.return_value = resource_row
    mock_rate_dependencies["conn"].execute.return_value = mock_execute

    mock_rate_dependencies["metric_results"].update(
        {
            "NetScore": create_mock_row({"value_float": 0.85, "latency_ms": 50}),
            "RampUpTime": create_mock_row({"value_float": 0.7, "latency_ms": 10}),
            "BusFactor": create_mock_row({"value_float": 0.6, "latency_ms": 5}),
            "PerformanceClaims": create_mock_row({"value_float": 0.9, "latency_ms": 8}),
            "License": create_mock_row({"value_float": 1.0, "latency_ms": 2}),
            "DatasetAvailability": create_mock_row({"value_float": 0.5, "latency_ms": 3}),
            "DatasetQuality": create_mock_row({"value_float": 0.75, "latency_ms": 12}),
            "CodeQuality": create_mock_row({"value_float": 0.65, "latency_ms": 20}),
            "Size": create_mock_row(
                {
                    "value_float": 0.95,
                    "latency_ms": 1,
                    "aux_json": '{"_size_device_scores": {"desktop_pc": 0.9}}',
                }
            ),
            "CommunityRating": create_mock_row({"value_float": 0.8, "latency_ms": 4}),
            "Reproducibility": create_mock_row({"value_float": 0.5, "latency_ms": 6}),
            "Reviewedness": create_mock_row({"value_float": 0.9, "latency_ms": 7}),
            "TreeScore": create_mock_row({"value_float": 0.0, "latency_ms": 9}),
        }
    )

    event = {"pathParameters": {"id": str(artifact_id)}}
    context = MagicMock(aws_request_id="test-rate-succ")

    response = rate_handler.lambda_handler(event, context)
    assert response["statusCode"] == 200
    body = json.loads(response["body"])
    assert body["net_score"] == 0.85
    assert body["reproducibility"] == 0.50


def test_rate_artifact_not_found(mock_rate_dependencies):
    artifact_id = 999
    mock_execute = MagicMock()
    mock_execute.fetchone.return_value = None
    mock_rate_dependencies["conn"].execute.return_value = mock_execute

    event = {"pathParameters": {"id": str(artifact_id)}}
    response = rate_handler.lambda_handler(event, MagicMock(aws_request_id="test-rate-404"))
    assert response["statusCode"] == 404


def test_rate_artifact_not_model(mock_rate_dependencies):
    artifact_id = 100
    resource_row = create_mock_row({"id": artifact_id, "category": "DATASET"})
    mock_execute = MagicMock()
    mock_execute.fetchone.return_value = resource_row
    mock_rate_dependencies["conn"].execute.return_value = mock_execute

    event = {"pathParameters": {"id": str(artifact_id)}}
    response = rate_handler.lambda_handler(event, MagicMock(aws_request_id="test-rate-notmodel"))
    assert response["statusCode"] == 404


def test_rate_missing_metrics(mock_rate_dependencies):
    artifact_id = 50
    resource_row = create_mock_row({"id": artifact_id, "category": "MODEL"})
    mock_execute = MagicMock()
    mock_execute.fetchone.return_value = resource_row
    mock_rate_dependencies["conn"].execute.return_value = mock_execute

    mock_rate_dependencies["metric_results"].update(
        {"NetScore": create_mock_row({"value_float": 0.8, "latency_ms": 50})}
    )

    event = {"pathParameters": {"id": str(artifact_id)}}
    response = rate_handler.lambda_handler(event, MagicMock(aws_request_id="test-rate-miss"))
    assert response["statusCode"] == 500
    body = json.loads(response["body"])
    assert "Missing metrics:" in body["error"]


def test_rate_invalid_id(mock_rate_dependencies):
    event = {"pathParameters": {"id": "invalid-id"}}
    response = rate_handler.lambda_handler(event, MagicMock(aws_request_id="test-rate-invid"))
    assert response["statusCode"] == 400
