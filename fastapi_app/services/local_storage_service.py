"""
Local Storage Service
Provides local file storage for development (no S3 required)
Mirrors the S3 service interface for easy swapping
"""
import os
import shutil
import logging
from pathlib import Path
from typing import List, Dict

logger = logging.getLogger(__name__)

# Local storage configuration
LOCAL_STORAGE_DIR = os.environ.get("LOCAL_STORAGE_DIR", "./local_storage")


def _ensure_storage_dir():
    """Create local storage directory if it doesn't exist"""
    Path(LOCAL_STORAGE_DIR).mkdir(parents=True, exist_ok=True)


def _get_local_path(key: str) -> str:
    """Convert S3 key to local file path"""
    return os.path.join(LOCAL_STORAGE_DIR, key)


def save_file(key: str, content: bytes) -> None:
    """
    Save file to local storage
    
    Args:
        key: Storage key (like S3 key, e.g., "model/bert/file.bin")
        content: File content as bytes
    """
    _ensure_storage_dir()
    local_path = _get_local_path(key)
    
    # Create parent directories
    Path(local_path).parent.mkdir(parents=True, exist_ok=True)
    
    # Write file
    with open(local_path, 'wb') as f:
        f.write(content)
    
    logger.info(f"Saved file to local storage: {local_path} ({len(content)} bytes)")


def get_file(key: str) -> bytes:
    """
    Retrieve file from local storage
    
    Args:
        key: Storage key
        
    Returns:
        File content as bytes
    """
    local_path = _get_local_path(key)
    
    if not os.path.exists(local_path):
        raise FileNotFoundError(f"File not found in local storage: {key}")
    
    with open(local_path, 'rb') as f:
        content = f.read()
    
    logger.info(f"Retrieved file from local storage: {local_path} ({len(content)} bytes)")
    return content


def delete_file(key: str) -> None:
    """
    Delete file from local storage
    
    Args:
        key: Storage key
    """
    local_path = _get_local_path(key)
    
    if os.path.exists(local_path):
        os.remove(local_path)
        logger.info(f"Deleted file from local storage: {local_path}")
    else:
        logger.warning(f"File not found for deletion: {local_path}")


def list_files(prefix: str) -> List[str]:
    """
    List all files under a prefix
    
    Args:
        prefix: Key prefix (like S3 prefix)
        
    Returns:
        List of file keys
    """
    _ensure_storage_dir()
    prefix_path = _get_local_path(prefix)
    
    if not os.path.exists(prefix_path):
        return []
    
    files = []
    for root, _, filenames in os.walk(prefix_path):
        for filename in filenames:
            full_path = os.path.join(root, filename)
            # Convert back to key format (relative to LOCAL_STORAGE_DIR)
            rel_path = os.path.relpath(full_path, LOCAL_STORAGE_DIR)
            files.append(rel_path)
    
    logger.info(f"Listed {len(files)} files under prefix: {prefix}")
    return files


def delete_prefix(prefix: str) -> int:
    """
    Delete all files under a prefix
    
    Args:
        prefix: Key prefix
        
    Returns:
        Number of files deleted
    """
    prefix_path = _get_local_path(prefix)
    
    if not os.path.exists(prefix_path):
        return 0
    
    # Count files before deletion
    file_count = sum(1 for _ in Path(prefix_path).rglob('*') if _.is_file())
    
    # Remove directory tree
    shutil.rmtree(prefix_path)
    
    logger.info(f"Deleted {file_count} files under prefix: {prefix}")
    return file_count


def calculate_prefix_size(prefix: str) -> int:
    """
    Calculate total size of all files under a prefix
    
    Args:
        prefix: Key prefix
        
    Returns:
        Total size in bytes
    """
    prefix_path = _get_local_path(prefix)
    
    if not os.path.exists(prefix_path):
        return 0
    
    total_size = 0
    for root, _, filenames in os.walk(prefix_path):
        for filename in filenames:
            file_path = os.path.join(root, filename)
            total_size += os.path.getsize(file_path)
    
    return total_size


def generate_download_url(key: str, expiration: int = 3600) -> str:
    """
    Generate a download URL for a file
    
    For local storage, this returns a file:// URL
    In production with S3, this would be a presigned URL
    
    Args:
        key: Storage key
        expiration: Not used for local storage (included for API compatibility)
        
    Returns:
        File URL
    """
    local_path = _get_local_path(key)
    
    if not os.path.exists(local_path):
        raise FileNotFoundError(f"File not found: {key}")
    
    # Return absolute file path as URL
    abs_path = os.path.abspath(local_path)
    file_url = f"file://{abs_path}"
    
    logger.info(f"Generated local download URL: {file_url}")
    return file_url


def file_exists(key: str) -> bool:
    """
    Check if file exists in local storage
    
    Args:
        key: Storage key
        
    Returns:
        True if file exists
    """
    local_path = _get_local_path(key)
    return os.path.exists(local_path)
