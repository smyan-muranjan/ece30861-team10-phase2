"""Tests for artifactUpload lambda handler.

Lines kept under 100 characters, no multiple statements per line,
unused imports removed, and behavior preserved.
"""

import json
import os
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import boto3
import pytest
from moto import mock_aws

LAMBDA_APP_DIR = Path(__file__).parent.parent / "lambdas" / "artifactUpload"
SRC_PATH = Path(__file__).parent.parent / "src"

if str(LAMBDA_APP_DIR) not in sys.path:
    sys.path.insert(0, str(LAMBDA_APP_DIR))
if str(SRC_PATH) not in sys.path:
    sys.path.insert(0, str(SRC_PATH))

import app as upload_handler  # noqa: E402

try:
    from repo_context import RepoContext
except ImportError:  # pragma: no cover
    from src.repo_context import RepoContext  # type: ignore


@pytest.fixture(autouse=True)
def mock_upload_dependencies():
    """Patch targets relative to the lambda handler module."""
    with patch("app.build_context_for_url") as mock_build, patch(
        "app.evaluate_metrics"
    ) as mock_eval, patch(
        "app.check_ingest_threshold"
    ) as mock_check, patch(
        "app.open_db"
    ) as mock_open_db, patch(
        "app.upsert_resource"
    ) as mock_upsert, patch(
        "app.resource_id_by_key"
    ) as mock_res_id, patch(
        "app.s3_client"
    ) as mock_s3_client_instance, patch(
        "app.tempfile.NamedTemporaryFile"
    ) as mock_temp_file, patch(
        "app.os.remove"
    ) as mock_os_remove, patch(
        "app.resolve_db_path", return_value=Path("/tmp/upload_test.db")
    ), patch(
        "app.download_and_zip"
    ) as mock_download_and_zip:
        mock_open_db.return_value = MagicMock()
        mock_res_id.return_value = None
        mock_upsert.return_value = 123
        mock_check.return_value = True
        mock_eval.return_value = ({"NetScore": 0.8}, 0.8, {"NetScore": 50})

        mock_s3_client_instance.upload_file.return_value = None
        
        mock_download_and_zip.return_value = {
            "artifact_name": "test_artifact",
            "zip_size_bytes": 1024,
            "s3_bucket": "test-bucket",
            "s3_key": "model/test/v1/artifact_bundle.zip"
        }

        mock_file_handle = MagicMock()
        mock_file_handle.__enter__.return_value = MagicMock(
            name="/tmp/dummyfile", write=MagicMock()
        )
        mock_file_handle.__exit__.return_value = None
        mock_temp_file.return_value = mock_file_handle

        yield {
            "build": mock_build,
            "eval": mock_eval,
            "check": mock_check,
            "open_db": mock_open_db,
            "upsert": mock_upsert,
            "res_id": mock_res_id,
            "s3_client": mock_s3_client_instance,
            "temp_file": mock_temp_file,
            "os_remove": mock_os_remove,
            "download_and_zip": mock_download_and_zip,
        }


@mock_aws
def test_upload_success_model(mock_upload_dependencies):
    mock_ctx = RepoContext(
        hf_id="org/model", files=[], url="http://hf.co/org/model"
    )
    mock_ctx.__dict__ = dict(mock_ctx.__dict__)
    mock_upload_dependencies["build"].return_value = ("MODEL", mock_ctx)

    s3 = boto3.client("s3", region_name="us-east-1")
    bucket_name = "test-bucket"
    s3.create_bucket(Bucket=bucket_name)

    os.environ["S3_BUCKET_NAME"] = bucket_name
    os.environ["DB_PATH"] = "/tmp/test_upload.db"

    event = {
        "pathParameters": {"artifact_type": "model"},
        "body": json.dumps({"url": "http://hf.co/org/model"}),
        "requestContext": {"requestId": "test-req-id"},
    }
    context = MagicMock(aws_request_id="test-req-id")

    response = upload_handler.lambda_handler(event, context)

    assert response["statusCode"] == 201
    mock_upload_dependencies["download_and_zip"].assert_called_once()
    mock_upload_dependencies["eval"].assert_called_once()


@mock_aws
def test_upload_success_dataset(mock_upload_dependencies):
    mock_ctx = RepoContext(
        hf_id="datasets/org/ds", files=[], url="http://hf.co/datasets/org/ds"
    )
    mock_ctx.__dict__ = dict(mock_ctx.__dict__)
    mock_upload_dependencies["build"].return_value = ("DATASET", mock_ctx)

    s3 = boto3.client("s3", region_name="us-east-1")
    bucket_name = "test-bucket-ds"
    s3.create_bucket(Bucket=bucket_name)

    os.environ["S3_BUCKET_NAME"] = bucket_name
    os.environ["DB_PATH"] = "/tmp/test_upload_ds.db"

    event = {
        "pathParameters": {"artifact_type": "dataset"},
        "body": json.dumps({"url": "http://hf.co/datasets/org/ds"}),
        "requestContext": {"requestId": "test-req-ds"},
    }
    context = MagicMock(aws_request_id="test-req-ds")

    response = upload_handler.lambda_handler(event, context)

    assert response["statusCode"] == 201
    mock_upload_dependencies["download_and_zip"].assert_called_once()
    mock_upload_dependencies["eval"].assert_not_called()

@mock_aws
def test_upload_invalid_artifact_type(mock_upload_dependencies):
    event = {
        "pathParameters": {"artifact_type": "junktype"},
        "body": json.dumps({"url": "http://hf.co/foo"}),
    }
    context = MagicMock(aws_request_id="test-req-junk")
    response = upload_handler.lambda_handler(event, context)
    assert response["statusCode"] == 400

def test_upload_missing_url(mock_upload_dependencies):
    event = {"pathParameters": {"artifact_type": "model"}, "body": "{}"}
    context = MagicMock(aws_request_id="test-req-missing")
    response = upload_handler.lambda_handler(event, context)
    assert response["statusCode"] == 400

def test_upload_build_fails(mock_upload_dependencies):
    mock_upload_dependencies["build"].side_effect = Exception("fail build")
    event = {
        "pathParameters": {"artifact_type": "model"},
        "body": json.dumps({"url": "http://hf.co/org/model"})
    }
    context = MagicMock(aws_request_id="test-req-fail")
    response = upload_handler.lambda_handler(event, context)
    assert response["statusCode"] == 400

def test_upload_already_exists(mock_upload_dependencies):
    mock_upload_dependencies["res_id"].return_value = 234
    mock_ctx = RepoContext(hf_id="org/model", files=[], url="http://hf.co/org/model")
    mock_ctx.__dict__ = dict(mock_ctx.__dict__)
    mock_upload_dependencies["build"].return_value = ("MODEL", mock_ctx)
    
    event = {
        "pathParameters": {"artifact_type": "model"},
        "body": json.dumps({"url": "http://hf.co/org/model"})
    }
    context = MagicMock(aws_request_id="test-req-exists")
    response = upload_handler.lambda_handler(event, context)
    assert response["statusCode"] in (400, 409)

def test_upload_below_threshold(mock_upload_dependencies):
    mock_upload_dependencies["check"].return_value = False
    mock_ctx = RepoContext(hf_id="org/model", files=[], url="http://hf.co/org/model")
    mock_ctx.__dict__ = dict(mock_ctx.__dict__)
    mock_upload_dependencies["build"].return_value = ("MODEL", mock_ctx)
    os.environ["S3_BUCKET_NAME"] = "test-bucket"
    os.environ["DB_PATH"] = "/tmp/test_upload.db"
    
    event = {
        "pathParameters": {"artifact_type": "model"},
        "body": json.dumps({"url": "http://hf.co/org/model"})
    }
    context = MagicMock(aws_request_id="test-req-thresh")
    response = upload_handler.lambda_handler(event, context)
    assert response["statusCode"] == 424

def test_upload_s3_upload_fails(mock_upload_dependencies):
    mock_upload_dependencies["download_and_zip"].side_effect = Exception("fail")
    mock_ctx = RepoContext(hf_id="org/model", files=[], url="http://hf.co/org/model")
    mock_ctx.__dict__ = dict(mock_ctx.__dict__)
    mock_upload_dependencies["build"].return_value = ("MODEL", mock_ctx)
    os.environ["S3_BUCKET_NAME"] = "test-bucket"
    os.environ["DB_PATH"] = "/tmp/test_upload.db"
    event = {
        "pathParameters": {"artifact_type": "model"},
        "body": json.dumps({"url": "http://hf.co/org/model"}),
        "requestContext": {"requestId": "test-req-fail-s3"},
    }
    context = MagicMock(aws_request_id="test-req-fail-s3")
    response = upload_handler.lambda_handler(event, context)
    assert response["statusCode"] in (500, 400)
