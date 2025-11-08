from typing import Dict, Any

# Expose lambda_handler for tests
from .app import lambda_handler

# Also expose previous/legacy download_and_zip for mocks (safety)
try:
    from .app import download_and_zip
except ImportError:
    download_and_zip = None

__all__ = ["lambda_handler", "download_and_zip"]
