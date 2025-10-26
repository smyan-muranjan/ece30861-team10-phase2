"""
Lambda function for model upload and evaluation
"""
import json
import base64
import os
import sys
from pathlib import Path
from typing import Dict, Any, Tuple

# Add the shared directory to Python path
current_dir = Path(__file__).parent
shared_dir = current_dir.parent / "shared"
sys.path.insert(0, str(shared_dir))

from aws_clients import S3Client, DynamoDBClient, BedrockClient
from model_processor import ModelProcessor

def lambda_handler(event, context):
    """
    Handle model upload and evaluation
    """
    try:
        print(f"Received event: {json.dumps(event, default=str)}")
        
        # Parse the multipart form data
        model_data, metadata = parse_upload_request(event)
        
        if not model_data:
            return create_error_response("No file data found in request", 400)
        
        # Initialize AWS clients
        bucket_name = os.environ.get('S3_BUCKET', 'ece461-model-eval-bucket')
        table_name = os.environ.get('DYNAMODB_TABLE', 'ModelEvaluations')
        
        s3_client = S3Client(bucket_name=bucket_name)
        dynamodb_client = DynamoDBClient(table_name=table_name)
        bedrock_client = BedrockClient() if os.environ.get('USE_BEDROCK', 'false').lower() == 'true' else None
        
        # Generate unique model ID
        model_id = f"model_{context.aws_request_id}"
        s3_key = f"models/{model_id}/model.zip"
        
        print(f"Uploading model {model_id} to S3 key: {s3_key}")
        
        # Upload to S3
        s3_client.upload_model(s3_key, model_data)
        
        # Process and evaluate the model
        processor = ModelProcessor(s3_client, dynamodb_client, bedrock_client)
        scores = processor.evaluate_model(s3_key, model_id)
        
        print(f"Evaluation completed. Scores: {scores}")
        
        # Store results in DynamoDB
        result = dynamodb_client.store_evaluation(model_id, s3_key, scores, metadata)
        
        return create_success_response({
            'model_id': model_id,
            's3_key': s3_key,
            'scores': scores,
            'metadata': metadata,
            'status': 'success'
        })
        
    except Exception as e:
        print(f"Error processing upload: {str(e)}")
        import traceback
        traceback.print_exc()
        return create_error_response(str(e), 500)

def parse_upload_request(event: Dict[str, Any]) -> Tuple[bytes, Dict[str, Any]]:
    """
    Parse multipart form data from API Gateway
    """
    try:
        # Handle different event formats
        if 'body' in event:
            body = event['body']
            
            # Decode if base64 encoded
            if event.get('isBase64Encoded', False):
                body = base64.b64decode(body)
            else:
                body = body.encode('utf-8')
            
            # Parse multipart form data
            boundary = None
            content_type = event.get('headers', {}).get('content-type', '')
            if 'boundary=' in content_type:
                boundary = content_type.split('boundary=')[1]
            
            if boundary:
                return parse_multipart_data(body, boundary)
            else:
                # Simple file upload without multipart
                return body, {}
        
        # Handle direct binary data
        elif 'body' in event and isinstance(event['body'], str):
            try:
                # Try to decode as base64
                return base64.b64decode(event['body']), {}
            except:
                return event['body'].encode('utf-8'), {}
        
        else:
            raise ValueError("No body found in event")
            
    except Exception as e:
        print(f"Error parsing upload request: {e}")
        raise ValueError(f"Failed to parse upload request: {e}")

def parse_multipart_data(body: bytes, boundary: str) -> Tuple[bytes, Dict[str, Any]]:
    """
    Parse multipart form data
    """
    boundary_bytes = f"--{boundary}".encode('utf-8')
    parts = body.split(boundary_bytes)
    
    model_data = None
    metadata = {}
    
    for part in parts:
        if b'filename=' in part:
            # Find the file data section
            header_end = part.find(b'\r\n\r\n')
            if header_end != -1:
                file_data = part[header_end + 4:]
                # Remove trailing boundary markers
                if file_data.endswith(b'\r\n'):
                    file_data = file_data[:-2]
                model_data = file_data
                break
    
    return model_data, metadata

def create_success_response(data: Dict[str, Any]) -> Dict[str, Any]:
    """Create a successful API Gateway response"""
    return {
        'statusCode': 200,
        'headers': {
            'Content-Type': 'application/json',
            'Access-Control-Allow-Origin': '*',
            'Access-Control-Allow-Headers': 'Content-Type,X-Amz-Date,Authorization,X-Api-Key,X-Amz-Security-Token',
            'Access-Control-Allow-Methods': 'POST,OPTIONS'
        },
        'body': json.dumps(data, default=str)
    }

def create_error_response(error_message: str, status_code: int = 500) -> Dict[str, Any]:
    """Create an error API Gateway response"""
    return {
        'statusCode': status_code,
        'headers': {
            'Content-Type': 'application/json',
            'Access-Control-Allow-Origin': '*',
            'Access-Control-Allow-Headers': 'Content-Type,X-Amz-Date,Authorization,X-Api-Key,X-Amz-Security-Token',
            'Access-Control-Allow-Methods': 'POST,OPTIONS'
        },
        'body': json.dumps({
            'error': error_message,
            'status': 'error'
        })
    }