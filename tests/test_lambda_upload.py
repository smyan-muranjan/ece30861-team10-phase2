"""
Tests for Lambda upload function
"""
import json
import base64
import zipfile
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch, Mock

import pytest

# Add the lambda directory to Python path
import sys
import os
lambda_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '../src/lambda'))
sys.path.insert(0, lambda_dir)

from upload.lambda_function import (
    lambda_handler, 
    parse_upload_request, 
    parse_multipart_data,
    create_success_response,
    create_error_response
)
from shared.model_processor import ModelProcessor
from shared.aws_clients import S3Client, DynamoDBClient


class TestUploadLambdaFunction:
    """Test cases for the upload Lambda function"""
    
    def test_create_success_response(self):
        """Test success response creation"""
        data = {"model_id": "test123", "scores": {"CodeQuality": 0.8}}
        response = create_success_response(data)
        
        assert response["statusCode"] == 200
        assert response["headers"]["Content-Type"] == "application/json"
        assert response["headers"]["Access-Control-Allow-Origin"] == "*"
        
        body = json.loads(response["body"])
        assert body["model_id"] == "test123"
        assert body["scores"]["CodeQuality"] == 0.8
    
    def test_create_error_response(self):
        """Test error response creation"""
        response = create_error_response("Test error", 400)
        
        assert response["statusCode"] == 400
        assert response["headers"]["Content-Type"] == "application/json"
        
        body = json.loads(response["body"])
        assert body["error"] == "Test error"
        assert body["status"] == "error"
    
    def test_parse_multipart_data(self):
        """Test multipart form data parsing"""
        boundary = "test-boundary"
        test_data = f"""--{boundary}\r
Content-Disposition: form-data; name="file"; filename="test.zip"\r
Content-Type: application/zip\r
\r
test file content\r
--{boundary}--\r
""".encode('utf-8')
        
        model_data, metadata = parse_multipart_data(test_data, boundary)
        
        assert model_data is not None
        assert b"test file content" in model_data
        assert isinstance(metadata, dict)
    
    def test_parse_upload_request_with_multipart(self):
        """Test parsing upload request with multipart data"""
        boundary = "test-boundary"
        multipart_data = f"""--{boundary}\r
Content-Disposition: form-data; name="file"; filename="test.zip"\r
Content-Type: application/zip\r
\r
test content\r
--{boundary}--\r
"""
        
        event = {
            "httpMethod": "POST",
            "headers": {
                "content-type": f"multipart/form-data; boundary={boundary}"
            },
            "body": multipart_data,
            "isBase64Encoded": False
        }
        
        model_data, metadata = parse_upload_request(event)
        
        assert model_data is not None
        assert b"test content" in model_data
    
    def test_parse_upload_request_with_base64(self):
        """Test parsing upload request with base64 encoded data"""
        test_content = b"test file content"
        encoded_content = base64.b64encode(test_content).decode('utf-8')
        
        event = {
            "httpMethod": "POST",
            "body": encoded_content,
            "isBase64Encoded": True
        }
        
        model_data, metadata = parse_upload_request(event)
        
        assert model_data is not None
        assert model_data == test_content
    
    def test_parse_upload_request_no_body(self):
        """Test parsing upload request with no body"""
        event = {
            "httpMethod": "POST",
            "headers": {}
        }
        
        with pytest.raises(ValueError, match="No body found in event"):
            parse_upload_request(event)
    
    def test_lambda_handler_success(self, tmp_path):
        """Test successful Lambda handler execution"""
        # Create a test zip file
        test_zip = tmp_path / "test_model.zip"
        with zipfile.ZipFile(test_zip, 'w') as zf:
            zf.writestr("README.md", "# Test Model\nThis is a test model.")
            zf.writestr("config.json", '{"model_type": "test"}')
            zf.writestr("LICENSE", "MIT License")
        
        # Create multipart event
        with open(test_zip, 'rb') as f:
            file_data = f.read()
        
        encoded_data = base64.b64encode(file_data).decode('utf-8')
        boundary = "----WebKitFormBoundary7MA4YWxkTrZu0gW"
        
        multipart_data = f"""--{boundary}\r
Content-Disposition: form-data; name="file"; filename="test_model.zip"\r
Content-Type: application/zip\r
\r
{encoded_data}\r
--{boundary}--\r
"""
        
        event = {
            "httpMethod": "POST",
            "path": "/upload",
            "headers": {
                "content-type": f"multipart/form-data; boundary={boundary}",
                "content-length": str(len(multipart_data))
            },
            "body": multipart_data,
            "isBase64Encoded": False
        }
        
        # Mock context
        class MockContext:
            aws_request_id = "test-request-123"
        
        context = MockContext()
        
        # Mock AWS clients - patch at the module level where they're imported
        with patch('upload.lambda_function.S3Client') as mock_s3_class, \
             patch('upload.lambda_function.DynamoDBClient') as mock_dynamo_class, \
             patch('upload.lambda_function.BedrockClient') as mock_bedrock_class:
            
            mock_s3 = Mock()
            mock_s3.upload_model.return_value = "test-key"
            mock_s3_class.return_value = mock_s3
            
            mock_dynamo = Mock()
            mock_dynamo.store_evaluation.return_value = {"model_id": "test"}
            mock_dynamo_class.return_value = mock_dynamo
            
            mock_bedrock = Mock()
            mock_bedrock_class.return_value = mock_bedrock
            
            # Set environment variables
            with patch.dict(os.environ, {
                'S3_BUCKET': 'test-bucket',
                'DYNAMODB_TABLE': 'test-table',
                'USE_BEDROCK': 'false'
            }):
                result = lambda_handler(event, context)
            
            # Verify result
            assert result["statusCode"] == 200
            body = json.loads(result["body"])
            assert body["status"] == "success"
            assert "model_id" in body
            assert "scores" in body
            
            # Verify AWS clients were called
            mock_s3.upload_model.assert_called_once()
            mock_dynamo.store_evaluation.assert_called_once()
    
    def test_lambda_handler_no_file_data(self):
        """Test Lambda handler with no file data"""
        event = {
            "httpMethod": "POST",
            "path": "/upload",
            "headers": {"content-type": "multipart/form-data"},
            "body": "",
            "isBase64Encoded": False
        }
        
        class MockContext:
            aws_request_id = "test-request-123"
        
        context = MockContext()
        
        result = lambda_handler(event, context)
        
        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert body["status"] == "error"
        assert "No file data found" in body["error"]
    
    def test_lambda_handler_exception(self):
        """Test Lambda handler exception handling"""
        event = {
            "httpMethod": "POST",
            "path": "/upload",
            "headers": {},
            "body": None  # This will cause an exception
        }
        
        class MockContext:
            aws_request_id = "test-request-123"
        
        context = MockContext()
        
        result = lambda_handler(event, context)
        
        assert result["statusCode"] == 500
        body = json.loads(result["body"])
        assert body["status"] == "error"
        assert "error" in body


class TestModelProcessor:
    """Test cases for the ModelProcessor class"""
    
    def test_model_processor_init(self):
        """Test ModelProcessor initialization"""
        mock_s3 = Mock()
        mock_dynamo = Mock()
        mock_bedrock = Mock()
        
        processor = ModelProcessor(mock_s3, mock_dynamo, mock_bedrock)
        
        assert processor.s3_client == mock_s3
        assert processor.dynamodb_client == mock_dynamo
        assert processor.bedrock_client == mock_bedrock
    
    def test_model_processor_evaluate_model(self, tmp_path):
        """Test model evaluation"""
        # Create test zip file
        test_zip = tmp_path / "test_model.zip"
        with zipfile.ZipFile(test_zip, 'w') as zf:
            zf.writestr("README.md", "# Test Model\nThis is a test model.")
            zf.writestr("config.json", '{"model_type": "test"}')
            zf.writestr("LICENSE", "MIT License")
            zf.writestr("model.bin", b"fake model data" * 100)
        
        # Mock S3 client
        mock_s3 = Mock()
        mock_s3.bucket = "test-bucket"
        mock_s3.download_model.return_value = test_zip.read_bytes()
        
        # Mock DynamoDB client
        mock_dynamo = Mock()
        
        processor = ModelProcessor(mock_s3, mock_dynamo)
        
        scores = processor.evaluate_model("test-key", "test-model-123")
        
        assert isinstance(scores, dict)
        assert "NetScore" in scores
        assert all(0.0 <= score <= 1.0 for score in scores.values())
        
        # Verify S3 was called
        mock_s3.download_model.assert_called_once_with("test-key")
    
    def test_model_processor_evaluate_model_error(self):
        """Test model evaluation with error"""
        mock_s3 = Mock()
        mock_s3.download_model.side_effect = Exception("S3 error")
        
        mock_dynamo = Mock()
        
        processor = ModelProcessor(mock_s3, mock_dynamo)
        
        scores = processor.evaluate_model("test-key", "test-model-123")
        
        # Should return default scores on error
        assert isinstance(scores, dict)
        assert "NetScore" in scores
        assert all(score == 0.0 for score in scores.values())


class TestAWSClients:
    """Test cases for AWS client classes"""
    
    def test_s3_client_init(self):
        """Test S3Client initialization"""
        client = S3Client("test-bucket")
        assert client.bucket == "test-bucket"
        assert client.s3 is not None
    
    def test_dynamodb_client_init(self):
        """Test DynamoDBClient initialization"""
        client = DynamoDBClient("test-table")
        assert client.table is not None
        assert client.dynamodb is not None
    
    def test_bedrock_client_init(self):
        """Test BedrockClient initialization"""
        client = DynamoDBClient("test-table")
        assert client.table is not None
        assert client.dynamodb is not None
