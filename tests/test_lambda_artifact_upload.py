# tests/test_lambda_artifact_upload.py
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch, MagicMock, ANY

import pytest
from moto import mock_aws

LAMBDA_APP_DIR = Path(__file__).parent.parent / "lambdas" / "artifactUpload"
SRC_PATH = Path(__file__).parent.parent / "src"
if str(LAMBDA_APP_DIR) not in sys.path: sys.path.insert(0, str(LAMBDA_APP_DIR))
if str(SRC_PATH) not in sys.path: sys.path.insert(0, str(SRC_PATH))

# Import the handler function: 'app' now refers to lambdas/artifactUpload/app.py
import app as upload_handler
import boto3

try: from repo_context import RepoContext
except ImportError: from src.repo_context import RepoContext

@pytest.fixture(autouse=True)
def mock_upload_dependencies():
    # Patch targets relative to 'app' (the lambda handler module)
    with patch('app.build_context_for_url') as mock_build, \
         patch('app.evaluate_metrics') as mock_eval, \
         patch('app.check_ingest_threshold') as mock_check, \
         patch('app.open_db') as mock_open_db, \
         patch('app.upsert_resource') as mock_upsert, \
         patch('app.resource_id_by_key') as mock_res_id, \
         patch('app.s3_client') as mock_s3_client_instance, \
         patch('app.tempfile.NamedTemporaryFile') as mock_temp_file, \
         patch('app.os.remove') as mock_os_remove, \
         patch('app.resolve_db_path', return_value=Path('/tmp/upload_test.db')):

        # Configure mocks
        mock_open_db.return_value = MagicMock()
        mock_res_id.return_value = None; mock_upsert.return_value = 123
        mock_check.return_value = True
        mock_eval.return_value = ({'NetScore': 0.8}, 0.8, {'NetScore': 50})
        # Mock the method on the INSTANCE mock
        mock_s3_client_instance.upload_file.return_value = None
        mock_file_handle = MagicMock(); mock_file_handle.__enter__.return_value = MagicMock(name='/tmp/dummyfile', write=MagicMock()); mock_file_handle.__exit__.return_value = None
        mock_temp_file.return_value = mock_file_handle

        yield { "build": mock_build, "eval": mock_eval, "check": mock_check, "open_db": mock_open_db,
                "upsert": mock_upsert, "res_id": mock_res_id, "s3_client": mock_s3_client_instance, # Yield instance
                "temp_file": mock_temp_file, "os_remove": mock_os_remove }

# --- Test Cases ---
@mock_aws
def test_upload_success_model(mock_upload_dependencies):
    # ... (Arrange mocks, context, event as before) ...
    mock_ctx = RepoContext(hf_id="org/model", files=[], url="http://hf.co/org/model"); mock_ctx.__dict__ = dict(mock_ctx.__dict__) # Ensure dict exists
    mock_upload_dependencies["build"].return_value = ("MODEL", mock_ctx)
    s3 = boto3.client("s3", region_name="us-east-1"); bucket_name = "test-bucket"; s3.create_bucket(Bucket=bucket_name)
    os.environ["S3_BUCKET_NAME"] = bucket_name; os.environ["DB_PATH"] = "/tmp/test_upload.db"
    event = { "pathParameters": {"artifact_type": "model"}, "body": json.dumps({"url": "http://hf.co/org/model"}), "requestContext": {"requestId": "test-req-id"} }
    context = MagicMock(aws_request_id="test-req-id")

    response = upload_handler.lambda_handler(event, context)

    assert response['statusCode'] == 201
    # ... other assertions ...
    # Assert upload_file was called on the mocked s3_client INSTANCE
    mock_upload_dependencies["s3_client"].upload_file.assert_called_once()
    mock_upload_dependencies["eval"].assert_called_once()


@mock_aws
def test_upload_success_dataset(mock_upload_dependencies):
    # ... (Arrange mocks, context, event as before) ...
    mock_ctx = RepoContext(hf_id="datasets/org/ds", files=[], url="http://hf.co/datasets/org/ds"); mock_ctx.__dict__ = dict(mock_ctx.__dict__)
    mock_upload_dependencies["build"].return_value = ("DATASET", mock_ctx)
    s3 = boto3.client("s3", region_name="us-east-1"); bucket_name = "test-bucket-ds"; s3.create_bucket(Bucket=bucket_name)
    os.environ["S3_BUCKET_NAME"] = bucket_name; os.environ["DB_PATH"] = "/tmp/test_upload_ds.db"
    event = { "pathParameters": {"artifact_type": "dataset"}, "body": json.dumps({"url": "http://hf.co/datasets/org/ds"}), "requestContext": {"requestId": "test-req-ds"} }
    context = MagicMock(aws_request_id="test-req-ds")

    response = upload_handler.lambda_handler(event, context)

    assert response['statusCode'] == 201
    # ... other assertions ...
    mock_upload_dependencies["s3_client"].upload_file.assert_called_once() # Check instance mock
    mock_upload_dependencies["eval"].assert_not_called()

# ... (Keep other upload tests: invalid_type, missing_url, build_fails, exists, below_threshold) ...
# Ensure they use the corrected fixture name 'mock_upload_dependencies' and correct mock access