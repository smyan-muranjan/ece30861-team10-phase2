"""
Local Download Service (OPTIMIZED)
Downloads artifacts from GitHub/HuggingFace/Kaggle to local storage (no S3).
Refactored to match high-throughput streaming architecture.
"""

import logging
import os
import struct
import time
import zlib
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict
from urllib.parse import urlparse

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

logger = logging.getLogger(__name__)

# Global Connection Optimization
session = requests.Session()
retries = Retry(total=3, backoff_factor=0.5, status_forcelist=[500, 502, 503, 504])
adapter = HTTPAdapter(pool_connections=100, pool_maxsize=100, max_retries=retries)
session.mount("https://", adapter)
session.mount("http://", adapter)

LOCAL_STORAGE_DIR = os.environ.get("LOCAL_STORAGE_DIR", "./local_storage")
MAX_WORKERS = 16

# --- Zip Streaming Utilities ---


class ZipStreamReader:
    """
    Reads a Zip stream from a file-like object (e.g. response.raw)
    and yields (filename, file_obj) tuples.
    """

    def __init__(self, stream):
        self.stream = stream
        self.buffer = b""
        self.eof = False
        self.position = 0

    def _read_exact(self, n):
        while len(self.buffer) < n and not self.eof:
            chunk = self.stream.read(65536)
            if not chunk:
                self.eof = True
                break
            self.buffer += chunk

        if len(self.buffer) < n:
            raise EOFError("Unexpected EOF in zip stream")

        data = self.buffer[:n]
        self.buffer = self.buffer[n:]
        self.position += n
        return data

    def _peek(self, n):
        while len(self.buffer) < n and not self.eof:
            chunk = self.stream.read(65536)
            if not chunk:
                self.eof = True
                break
            self.buffer += chunk
        return self.buffer[:n]

    def _push_back(self, data):
        self.buffer = data + self.buffer
        self.position -= len(data)

    def iter_files(self):
        while True:
            try:
                sig = self._peek(4)
            except EOFError:
                break

            if len(sig) < 4:
                break

            sig_val = struct.unpack("<I", sig)[0]

            if sig_val == 0x04034B50:  # Local File Header
                self._read_exact(4)
                yield self._read_local_file_header()
            elif sig_val == 0x02014B50:  # Central Directory
                break
            else:
                break

    def _read_local_file_header(self):
        data = self._read_exact(26)
        vals = struct.unpack("<HHHHHIIIHH", data)
        flags = vals[1]
        method = vals[2]
        filename_len = vals[8]
        extra_len = vals[9]

        filename = self._read_exact(filename_len).decode("utf-8", "replace")
        if extra_len > 0:
            self._read_exact(extra_len)

        has_data_descriptor = (flags & 0x08) != 0
        return filename, ZipEntryStream(self, method, has_data_descriptor, vals[6])


class ZipEntryStream:
    """
    File-like object that reads a single file from the zip stream.
    """

    def __init__(self, zip_reader, method, has_data_descriptor, compressed_size):
        self.zr = zip_reader
        self.method = method
        self.has_data_descriptor = has_data_descriptor
        self.compressed_size = compressed_size
        self.bytes_read = 0
        self.finished = False

        if method == 8:  # Deflate
            self.decompressor = zlib.decompressobj(-zlib.MAX_WBITS)
        elif method == 0:  # Stored
            self.decompressor = None  # type: ignore
        else:
            raise NotImplementedError(f"Unsupported compression method: {method}")

        self.buffer = b""

    def read(self, n=-1):
        if self.finished and not self.buffer:
            return b""

        if n == -1:
            chunks = []
            while True:
                chunk = self.read(8192)
                if not chunk:
                    break
                chunks.append(chunk)
            return b"".join(chunks)

        if len(self.buffer) >= n:
            ret = self.buffer[:n]
            self.buffer = self.buffer[n:]
            return ret

        while len(self.buffer) < n and not self.finished:
            if self.method == 0:
                if not self.has_data_descriptor:
                    remaining = self.compressed_size - self.bytes_read
                    if remaining <= 0:
                        self.finished = True
                        break
                    to_read = min(65536, remaining)
                    chunk = self.zr._read_exact(to_read)
                    self.bytes_read += len(chunk)
                    self.buffer += chunk
                else:
                    raise NotImplementedError(
                        "Stored with Data Descriptor not supported"
                    )

            elif self.method == 8:
                if self.zr.buffer:
                    chunk = self.zr.buffer
                    self.zr.buffer = b""
                else:
                    chunk = self.zr.stream.read(65536)
                    if not chunk:
                        if not self.decompressor.eof:
                            raise EOFError("Unexpected EOF in zip stream")
                        self.finished = True
                        break

                decompressed = self.decompressor.decompress(chunk)
                if decompressed:
                    self.buffer += decompressed

                if self.decompressor.unused_data:
                    self.zr._push_back(self.decompressor.unused_data)

                if self.decompressor.eof:
                    self.finished = True
                    self._consume_data_descriptor()

        ret = self.buffer[:n]
        self.buffer = self.buffer[n:]
        return ret

    def _consume_data_descriptor(self):
        if self.has_data_descriptor:
            sig = self.zr._peek(4)
            if len(sig) == 4:
                val = struct.unpack("<I", sig)[0]
                if val == 0x08074B50:
                    self.zr._read_exact(16)
                else:
                    self.zr._read_exact(12)


def stream_to_file(stream, file_path: str, chunk_size=1024 * 1024):
    """Helper to write a stream to a local file."""
    Path(file_path).parent.mkdir(parents=True, exist_ok=True)
    with open(file_path, "wb") as f:
        while True:
            chunk = stream.read(chunk_size)
            if not chunk:
                break
            f.write(chunk)


# --- Implementations ---


def download_github_repo_local(url: str, storage_prefix: str) -> Dict[str, Any]:
    """
    Download a GitHub repository to local storage using streaming unzip.
    """
    start_time = time.time()
    logger.info(f"⬇️  Streaming GitHub repo {url} to local storage")

    parts = url.rstrip("/").split("/")
    owner, repo = parts[-2], parts[-1]
    if repo.endswith(".git"):
        repo = repo[:-4]

    # Use GitHub API zipball endpoint
    zip_url = f"https://api.github.com/repos/{owner}/{repo}/zipball"

    headers = {}
    if "GITHUB_TOKEN" in os.environ:
        headers["Authorization"] = f"token {os.environ['GITHUB_TOKEN']}"

    storage_base = os.path.join(LOCAL_STORAGE_DIR, storage_prefix)
    file_count = 0
    total_size = 0

    try:
        with session.get(
            zip_url, headers=headers, stream=True, timeout=300
        ) as response:
            response.raise_for_status()
            response.raw.decode_content = True

            zip_reader = ZipStreamReader(response.raw)

            for filename, stream in zip_reader.iter_files():
                # Remove top-level directory
                parts = filename.split("/", 1)
                if len(parts) > 1:
                    clean_filename = parts[1]
                else:
                    clean_filename = filename

                if not clean_filename or clean_filename.endswith("/"):
                    while stream.read(65536):
                        pass
                    continue

                file_path = os.path.join(storage_base, clean_filename)

                try:
                    stream_to_file(stream, file_path)
                    file_size = os.path.getsize(file_path)
                    total_size += file_size
                    file_count += 1
                except Exception as e:
                    logger.error(f"Failed to write {clean_filename}: {e}")
                    while stream.read(65536):
                        pass

        download_time = time.time() - start_time
        logger.info(
            f"✅ Downloaded {file_count} files ({total_size / 1024 / 1024:.2f} MB) "
            f"in {download_time:.1f}s"
        )

        return {
            "file_count": file_count,
            "content_size_bytes": total_size,
            "storage_path": storage_base,
            "download_time_seconds": download_time,
            "total_time_seconds": download_time,
        }

    except Exception as e:
        logger.error(f"Failed to download GitHub repo: {e}", exc_info=True)
        raise


def download_huggingface_model_local(url: str, storage_prefix: str) -> Dict[str, Any]:
    """
    Download HuggingFace model/dataset to local storage using parallel streaming.
    """
    start_time = time.time()
    logger.info(f"Downloading HuggingFace repo {url} to local storage")

    try:
        from huggingface_hub import hf_hub_url, list_repo_files
    except ImportError:
        raise Exception("huggingface_hub is required.")

    # Parse URL
    path_parts = urlparse(url).path.strip("/").split("/")
    repo_id = ""
    repo_type = "model"

    if path_parts and path_parts[0].lower() == "datasets":
        repo_type = "dataset"
        remaining = path_parts[1:]
        if len(remaining) >= 2:
            repo_id = "/".join(remaining[:2])
        elif len(remaining) == 1:
            repo_id = remaining[0]
    else:
        tail = path_parts[-2:] if len(path_parts) >= 2 else path_parts
        repo_id = "/".join(tail)

    storage_base = os.path.join(LOCAL_STORAGE_DIR, storage_prefix)

    # List files
    files = list_repo_files(repo_id=repo_id, repo_type=repo_type)
    logger.info(f"Found {len(files)} files in {repo_id}")

    def download_file(file_path: str) -> int:
        try:
            file_url = hf_hub_url(
                repo_id=repo_id, filename=file_path, repo_type=repo_type
            )
            local_path = os.path.join(storage_base, file_path)

            with session.get(file_url, stream=True, timeout=60) as response:
                response.raise_for_status()
                Path(local_path).parent.mkdir(parents=True, exist_ok=True)
                with open(local_path, "wb") as f:
                    for chunk in response.iter_content(chunk_size=1024 * 1024):
                        if chunk:
                            f.write(chunk)
                return os.path.getsize(local_path)
        except Exception as err:
            logger.warning(f"Failed to download {file_path}: {err}")
            return 0

    total_size = 0
    file_count = 0

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        future_to_file = {executor.submit(download_file, f): f for f in files}

        for future in as_completed(future_to_file):
            size = future.result()
            if size > 0:
                total_size += size
                file_count += 1

    total_time = time.time() - start_time
    logger.info(
        f"Downloaded {file_count} files ({total_size / 1024 / 1024:.1f} MB) "
        f"to {storage_base} in {total_time:.2f}s"
    )

    return {
        "file_count": file_count,
        "content_size_bytes": total_size,
        "storage_path": storage_base,
        "download_time_seconds": total_time,
        "total_time_seconds": total_time,
    }


def download_kaggle_to_local(url: str, storage_prefix: str) -> Dict[str, Any]:
    """
    Download Kaggle dataset to local storage using streaming unzip.
    """
    start_time = time.time()
    logger.info(f"Downloading Kaggle dataset {url} to local storage")

    try:
        parsed_url = urlparse(url)
        path_parts = parsed_url.path.strip("/").split("/")
        if len(path_parts) >= 3 and path_parts[0] == "datasets":
            kaggle_id = f"{path_parts[1]}/{path_parts[2]}"
        else:
            raise ValueError(f"Invalid Kaggle dataset URL: {url}")

        # Get Credentials
        username = os.environ.get("KAGGLE_USERNAME")
        key = os.environ.get("KAGGLE_KEY")

        if not username or not key:
            kaggle_json_path = os.path.expanduser("~/.kaggle/kaggle.json")
            if os.path.exists(kaggle_json_path):
                import json

                with open(kaggle_json_path) as f:
                    creds = json.load(f)
                    username = creds.get("username")
                    key = creds.get("key")

        if not username or not key:
            raise Exception("Kaggle credentials not found")

        api_url = f"https://www.kaggle.com/api/v1/datasets/download/{kaggle_id}"
        auth = requests.auth.HTTPBasicAuth(username, key)

        storage_base = os.path.join(LOCAL_STORAGE_DIR, storage_prefix)
        file_count = 0
        total_size = 0

        with session.get(api_url, auth=auth, stream=True, timeout=300) as response:
            response.raise_for_status()
            response.raw.decode_content = True

            zip_reader = ZipStreamReader(response.raw)

            for filename, stream in zip_reader.iter_files():
                if filename.endswith("/"):
                    while stream.read(65536):
                        pass
                    continue

                file_path = os.path.join(storage_base, filename)

                try:
                    stream_to_file(stream, file_path)
                    file_size = os.path.getsize(file_path)
                    total_size += file_size
                    file_count += 1
                except Exception as e:
                    logger.error(f"Failed to write {filename}: {e}")
                    while stream.read(65536):
                        pass

        total_time = time.time() - start_time
        logger.info(
            f"Downloaded {file_count} files ({total_size / 1024 / 1024:.1f} MB) "
            f"to {storage_base} in {total_time:.2f}s"
        )

        return {
            "file_count": file_count,
            "content_size_bytes": total_size,
            "storage_path": storage_base,
            "download_time_seconds": total_time,
            "total_time_seconds": total_time,
        }

    except Exception as e:
        logger.error(f"Failed to download Kaggle dataset: {e}", exc_info=True)
        raise


def download_artifact_to_local(url: str, storage_prefix: str) -> Dict[str, Any]:
    """
    Download artifact from GitHub or HuggingFace to local storage
    """
    if "github.com" in url:
        return download_github_repo_local(url, storage_prefix)
    elif "huggingface.co" in url:
        return download_huggingface_model_local(url, storage_prefix)
    elif "kaggle.com" in url:
        return download_kaggle_to_local(url, storage_prefix)
    else:
        raise ValueError(
            f"Unsupported URL: {url}. Must be GitHub, HuggingFace, or Kaggle."
        )
