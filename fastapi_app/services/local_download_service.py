"""
Local Download Service
Downloads artifacts from GitHub/HuggingFace to local storage (no S3)
"""
import os
import logging
import requests
import tempfile
import zipfile
from pathlib import Path
from typing import Dict
from github import Github

logger = logging.getLogger(__name__)

LOCAL_STORAGE_DIR = os.environ.get("LOCAL_STORAGE_DIR", "./local_storage")


def download_github_repo_local(url: str, storage_prefix: str) -> Dict[str, any]:
    """
    Download a GitHub repository to local storage
    
    Args:
        url: GitHub URL (e.g., https://github.com/user/repo)
        storage_prefix: Local storage prefix (e.g., "model/bert/")
        
    Returns:
        Dictionary with download metadata
    """
    logger.info(f"Downloading GitHub repo {url} to local storage")
    
    # Extract owner/repo from URL
    parts = url.rstrip('/').split('/')
    owner, repo = parts[-2], parts[-1]
    
    # Use GitHub API to get default branch
    github_token = os.environ.get("GITHUB_TOKEN")
    gh = Github(github_token) if github_token else Github()
    
    try:
        gh_repo = gh.get_repo(f"{owner}/{repo}")
        default_branch = gh_repo.default_branch
        
        # Download ZIP archive
        archive_url = f"https://github.com/{owner}/{repo}/archive/refs/heads/{default_branch}.zip"
        logger.info(f"Downloading from: {archive_url}")
        
        response = requests.get(archive_url, stream=True, timeout=300)
        response.raise_for_status()
        
        # Save to temporary file
        with tempfile.NamedTemporaryFile(delete=False, suffix='.zip') as tmp_file:
            for chunk in response.iter_content(chunk_size=8192):
                tmp_file.write(chunk)
            tmp_path = tmp_file.name
        
        # Extract to local storage
        storage_path = os.path.join(LOCAL_STORAGE_DIR, storage_prefix)
        Path(storage_path).mkdir(parents=True, exist_ok=True)
        
        file_count = 0
        total_size = 0
        
        with zipfile.ZipFile(tmp_path, 'r') as zip_ref:
            # Get list of files (excluding directories)
            files = [f for f in zip_ref.namelist() if not f.endswith('/')]
            file_count = len(files)
            
            for file_info in zip_ref.infolist():
                if not file_info.filename.endswith('/'):
                    # Extract file
                    zip_ref.extract(file_info, storage_path)
                    total_size += file_info.file_size
        
        # Clean up temp file
        os.unlink(tmp_path)
        
        logger.info(f"Downloaded {file_count} files ({total_size} bytes) to {storage_path}")
        
        return {
            'file_count': file_count,
            'content_size_bytes': total_size,
            'storage_path': storage_path
        }
        
    except Exception as e:
        logger.error(f"Failed to download GitHub repo: {e}", exc_info=True)
        raise


def download_huggingface_model_local(url: str, storage_prefix: str) -> Dict[str, any]:
    """
    Download a HuggingFace model to local storage
    
    Args:
        url: HuggingFace URL (e.g., https://huggingface.co/bert-base-uncased)
        storage_prefix: Local storage prefix
        
    Returns:
        Dictionary with download metadata
    """
    logger.info(f"Downloading HuggingFace model {url} to local storage")
    
    # Extract model ID from URL
    model_id = url.split('huggingface.co/')[-1].rstrip('/')
    
    try:
        from huggingface_hub import snapshot_download
        
        # Download to temporary directory first
        cache_dir = snapshot_download(repo_id=model_id, cache_dir=tempfile.mkdtemp())
        
        # Move to local storage
        storage_path = os.path.join(LOCAL_STORAGE_DIR, storage_prefix)
        Path(storage_path).mkdir(parents=True, exist_ok=True)
        
        # Copy files
        file_count = 0
        total_size = 0
        
        for root, _, files in os.walk(cache_dir):
            for file in files:
                src = os.path.join(root, file)
                rel_path = os.path.relpath(src, cache_dir)
                dst = os.path.join(storage_path, rel_path)
                
                Path(dst).parent.mkdir(parents=True, exist_ok=True)
                
                # Copy file
                with open(src, 'rb') as f_src:
                    content = f_src.read()
                    with open(dst, 'wb') as f_dst:
                        f_dst.write(content)
                
                file_count += 1
                total_size += len(content)
        
        logger.info(f"Downloaded {file_count} files ({total_size} bytes) to {storage_path}")
        
        return {
            'file_count': file_count,
            'content_size_bytes': total_size,
            'storage_path': storage_path
        }
        
    except Exception as e:
        logger.error(f"Failed to download HuggingFace model: {e}", exc_info=True)
        raise


def download_artifact_to_local(url: str, storage_prefix: str) -> Dict[str, any]:
    """
    Download artifact from GitHub or HuggingFace to local storage
    
    Args:
        url: Repository URL
        storage_prefix: Local storage prefix
        
    Returns:
        Dictionary with download metadata
    """
    if 'github.com' in url:
        return download_github_repo_local(url, storage_prefix)
    elif 'huggingface.co' in url:
        return download_huggingface_model_local(url, storage_prefix)
    else:
        raise ValueError(f"Unsupported URL: {url}. Must be GitHub or HuggingFace.")
