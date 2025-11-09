"""
Shared utility functions for Lambda handlers.
This module contains common helper functions used across multiple Lambda functions.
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
