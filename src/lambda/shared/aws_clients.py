"""
AWS client utilities for Lambda functions
"""
import boto3
import json
from typing import Dict, Any, BinaryIO
from datetime import datetime

class S3Client:
    def __init__(self, bucket_name: str):
        self.s3 = boto3.client('s3')
        self.bucket = bucket_name
    
    def upload_model(self, key: str, file_data: bytes) -> str:
        """Upload model file to S3"""
        self.s3.put_object(
            Bucket=self.bucket,
            Key=key,
            Body=file_data
        )
        return key
    
    def download_model(self, key: str) -> bytes:
        """Download model file from S3"""
        response = self.s3.get_object(Bucket=self.bucket, Key=key)
        return response['Body'].read()
    
    def generate_presigned_url(self, key: str, expiration: int = 3600) -> str:
        """Generate pre-signed URL for download"""
        return self.s3.generate_presigned_url(
            'get_object',
            Params={'Bucket': self.bucket, 'Key': key},
            ExpiresIn=expiration
        )
    
    def list_objects(self, prefix: str = "", max_keys: int = 1000) -> list:
        """List objects in S3 bucket with prefix"""
        response = self.s3.list_objects_v2(
            Bucket=self.bucket,
            Prefix=prefix,
            MaxKeys=max_keys
        )
        return response.get('Contents', [])

class DynamoDBClient:
    def __init__(self, table_name: str):
        self.dynamodb = boto3.resource('dynamodb')
        self.table = self.dynamodb.Table(table_name)
    
    def store_evaluation(self, model_id: str, s3_key: str, scores: Dict[str, float], metadata: Dict[str, Any]):
        """Store model evaluation results"""
        item = {
            'model_id': model_id,
            'timestamp': int(datetime.now().timestamp()),
            's3_key': s3_key,
            'scores': scores,
            'metadata': metadata,
            'created_at': datetime.now().isoformat()
        }
        
        self.table.put_item(Item=item)
        return item
    
    def get_evaluation(self, model_id: str) -> Dict[str, Any]:
        """Get model evaluation results"""
        response = self.table.get_item(
            Key={'model_id': model_id}
        )
        return response.get('Item', {})
    
    def list_models(self, limit: int = 100, last_key: str = None) -> Dict[str, Any]:
        """List all models with pagination"""
        scan_kwargs = {
            'Limit': limit
        }
        
        if last_key:
            scan_kwargs['ExclusiveStartKey'] = {'model_id': last_key}
        
        response = self.table.scan(**scan_kwargs)
        return {
            'items': response.get('Items', []),
            'last_evaluated_key': response.get('LastEvaluatedKey')
        }
    
    def delete_model(self, model_id: str) -> bool:
        """Delete model evaluation from DynamoDB"""
        try:
            self.table.delete_item(Key={'model_id': model_id})
            return True
        except Exception as e:
            print(f"Error deleting model {model_id}: {e}")
            return False

class BedrockClient:
    def __init__(self):
        self.bedrock = boto3.client('bedrock-runtime')
        self.model_id = 'anthropic.claude-3-sonnet-20240229-v1:0'
    
    def analyze_text(self, system_prompt: str, user_prompt: str, max_tokens: int = 1000) -> Dict[str, Any]:
        """Analyze text using Bedrock Claude"""
        try:
            response = self.bedrock.invoke_model(
                modelId=self.model_id,
                body=json.dumps({
                    'prompt': f"{system_prompt}\n\nHuman: {user_prompt}\n\nAssistant:",
                    'max_tokens_to_sample': max_tokens,
                    'temperature': 0.0
                })
            )
            
            result = json.loads(response['body'].read())
            return {
                'success': True,
                'content': result.get('completion', ''),
                'error': None
            }
        except Exception as e:
            return {
                'success': False,
                'content': '',
                'error': str(e)
            }
