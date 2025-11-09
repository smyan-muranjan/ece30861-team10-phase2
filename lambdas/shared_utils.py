"""
Shared utility functions for Lambda handlers.
This module contains common helper functions used across multiple Lambda functions.

Database Schema Note (Updated):
================================
As of this refactoring, the DynamoDB table stores artifact metadata with a FLATTENED structure.
Individual fields are stored as top-level attributes instead of being nested in a 'base' JSON column.

Top-level attributes now include:
- resource_id (primary key, number)
- canonical_key (GSI key, string)
- category (string: MODEL, DATASET, CODE)
- url (string: source URL)
- s3_bucket (string: S3 bucket name)
- s3_prefix (string: S3 object prefix)
- name (string: artifact name)
- version (string: version identifier like 'git', 'hf')
- content_size_bytes (number: total size in bytes)
- file_count (number: number of files)
- is_github (boolean)
- is_huggingface (boolean)
- pending_upload (boolean: true during rating, false after upload)

JSON/Complex attributes (kept as maps/lists for structural reasons):
- files (list: array of file objects with path, ext, size_bytes)
- metric_data (map: metric_name -> {value, latency_ms, aux, metric_version, input_fingerprint})
- uploaded_keys (list: array of S3 keys for cleanup operations)
- aux (map: optional auxiliary metadata)

This flattened structure improves query performance, enables filtering on individual fields,
and makes the schema more maintainable while keeping structured data as JSON where appropriate.
"""

from typing import Any, Dict


def get_api_endpoint_from_event(event: Dict[str, Any]) -> str:
    """
    Extract the API Gateway endpoint URL from the Lambda event context.
    
    This avoids circular dependencies in CloudFormation by determining
    the API endpoint at runtime instead of from environment variables.
    
    Args:
        event: The Lambda event dictionary containing request context
        
    Returns:
        The API Gateway endpoint URL (e.g., "https://xxx.execute-api.us-east-1.amazonaws.com/Prod")
    """
    # Try to get from request context
    request_context = event.get('requestContext', {})
    domain_name = request_context.get('domainName')
    stage = request_context.get('stage', 'Prod')
    
    if domain_name:
        return f"https://{domain_name}/{stage}"
    
    # Fallback: construct from headers
    headers = event.get('headers') or {}
    host = headers.get('Host') or headers.get('host')
    if host:
        return f"https://{host}/{stage}"
    
    # Ultimate fallback - should rarely be used
    return "https://api.example.com"
