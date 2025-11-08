"""Tests for artifactUpload lambda handler."""

import json
import os
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from moto import mock_aws

LAMBDA_APP_DIR = Path(__file__).parent.parent / "lambdas" / "artifactUpload"
SRC_PATH = Path(__file__).parent.parent / "src"

if str(LAMBDA_APP_DIR) not in sys.path:
    sys.path.insert(0, str(LAMBDA_APP_DIR))
if str(SRC_PATH) not in sys.path:
    sys.path.insert(0, str(SRC_PATH))

# DON'T import app here - we'll reference it through the module path
# This ensures we import the LAMBDA app, not src/app.py

try:
    from repo_context import RepoContext
except ImportError:
    from src.repo_context import RepoContext


@pytest.fixture(autouse=True)
def mock_upload_dependencies():
    """Mock all dependencies - patch where they are USED in the lambda handler."""
    # The lambda handler imports from src.core and src.db, so we patch those locations
    with patch("src.core.build_context_for_url") as mock_build, \
         patch("src.core.evaluate_metrics") as mock_eval, \
         patch("src.core.check_ingest_threshold") as mock_check, \
         patch("src.db.open_db") as mock_open_db, \
         patch("src.db.upsert_resource") as mock_upsert, \
         patch("src.db.delete_resource") as mock_delete, \
         patch("lambdas.artifactUpload.app.download_and_zip_streaming") as mock_download, \
         patch("lambdas.artifactUpload.app.boto3.client") as mock_boto_client:
        
        # Setup DB mocks
        mock_conn = MagicMock()
        mock_open_db.return_value = mock_conn
        mock_upsert.return_value = 123
        mock_check.return_value = True
        mock_eval.return_value = ({"NetScore": 0.8}, 0.8, {"NetScore": 50})
        mock_delete.return_value = None
        
        # Setup S3 mock
        mock_s3 = MagicMock()
        mock_boto_client.return_value = mock_s3
        
        # Setup download_and_zip mock
        mock_download.return_value = {
            "artifact_name": "test_artifact",
            "content_size_bytes": 1024,
            "zip_size_bytes": 1024,
            "s3_bucket": "test-bucket",
            "s3_key": "test/key.zip",
            "is_github": False,
            "is_huggingface": True
        }
        
        yield {
            "build": mock_build,
            "eval": mock_eval,
            "check": mock_check,
            "open_db": mock_open_db,
            "upsert": mock_upsert,
            "delete": mock_delete,
            "s3_client": mock_s3,
            "boto_client": mock_boto_client,
            "download": mock_download,
        }


@mock_aws
def test_upload_success_model(mock_upload_dependencies):
    # Import here to ensure mocks are in place
    from lambdas.artifactUpload import app as upload_handler
    
    mock_ctx = RepoContext(hf_id="org/model", files=[], url="http://hf.co/org/model")
    mock_ctx.__dict__ = dict(mock_ctx.__dict__)
    mock_upload_dependencies["build"].return_value = ("MODEL", mock_ctx)

    os.environ["S3_BUCKET_NAME"] = "test-bucket"
    os.environ["DB_PATH"] = "/tmp/test_upload.db"

    event = {
        "pathParameters": {"artifact_type": "model"},
        "body": json.dumps({"url": "http://hf.co/org/model"}),
        "requestContext": {"requestId": "test-req-id"},
    }
    context = MagicMock(aws_request_id="test-req-id")

    response = upload_handler.lambda_handler(event, context)
    assert response["statusCode"] == 201


@mock_aws
def test_upload_success_dataset(mock_upload_dependencies):
    from lambdas.artifactUpload import app as upload_handler
    
    mock_ctx = RepoContext(hf_id="datasets/org/ds", files=[], url="http://hf.co/datasets/org/ds")
    mock_ctx.__dict__ = dict(mock_ctx.__dict__)
    mock_upload_dependencies["build"].return_value = ("DATASET", mock_ctx)

    os.environ["S3_BUCKET_NAME"] = "test-bucket-ds"
    os.environ["DB_PATH"] = "/tmp/test_upload_ds.db"

    event = {
        "pathParameters": {"artifact_type": "dataset"},
        "body": json.dumps({"url": "http://hf.co/datasets/org/ds"}),
        "requestContext": {"requestId": "test-req-ds"},
    }
    context = MagicMock(aws_request_id="test-req-ds")

    response = upload_handler.lambda_handler(event, context)
    assert response["statusCode"] == 201


@mock_aws
def test_upload_invalid_artifact_type(mock_upload_dependencies):
    from lambdas.artifactUpload import app as upload_handler
    
    mock_upload_dependencies["build"].side_effect = Exception("Invalid type")
    event = {
        "pathParameters": {"artifact_type": "junktype"},
        "body": json.dumps({"url": "http://hf.co/foo"}),
    }
    context = MagicMock(aws_request_id="test-req-junk")
    response = upload_handler.lambda_handler(event, context)
    assert response["statusCode"] == 400


def test_upload_missing_url(mock_upload_dependencies):
    from lambdas.artifactUpload import app as upload_handler
    
    event = {"pathParameters": {"artifact_type": "model"}, "body": "{}"}
    context = MagicMock(aws_request_id="test-req-missing")
    response = upload_handler.lambda_handler(event, context)
    assert response["statusCode"] == 400


def test_upload_build_fails(mock_upload_dependencies):
    from lambdas.artifactUpload import app as upload_handler
    
    mock_upload_dependencies["build"].side_effect = Exception("fail build")
    event = {
        "pathParameters": {"artifact_type": "model"},
        "body": json.dumps({"url": "http://hf.co/org/model"})
    }
    context = MagicMock(aws_request_id="test-req-fail")
    response = upload_handler.lambda_handler(event, context)
    assert response["statusCode"] == 400


def test_upload_already_exists(mock_upload_dependencies):
    from lambdas.artifactUpload import app as upload_handler
    
    mock_ctx = RepoContext(hf_id="org/model", files=[], url="http://hf.co/org/model")
    mock_ctx.__dict__ = dict(mock_ctx.__dict__)
    mock_upload_dependencies["build"].return_value = ("MODEL", mock_ctx)
    os.environ["S3_BUCKET_NAME"] = "test-bucket"
    os.environ["DB_PATH"] = "/tmp/test_upload.db"
    
    event = {
        "pathParameters": {"artifact_type": "model"},
        "body": json.dumps({"url": "http://hf.co/org/model"})
    }
    context = MagicMock(aws_request_id="test-req-exists")
    response = upload_handler.lambda_handler(event, context)
    assert response["statusCode"] == 201


def test_upload_below_threshold(mock_upload_dependencies):
    from lambdas.artifactUpload import app as upload_handler
    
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
    from lambdas.artifactUpload import app as upload_handler
    
    mock_upload_dependencies["download"].side_effect = Exception("S3 fail")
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
    assert response["statusCode"] == 500
