import logging
import os
import struct
import time
import zlib
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Dict, Optional
from urllib.parse import urlparse

import boto3
import requests
from boto3.s3.transfer import TransferConfig  # type: ignore
from botocore.config import Config
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

logger = logging.getLogger(__name__)
# Set boto3/s3transfer logs to WARNING to reduce noise
logging.getLogger("boto3").setLevel(logging.WARNING)
logging.getLogger("s3transfer").setLevel(logging.WARNING)
logging.getLogger("urllib3").setLevel(logging.WARNING)

# 1. Global Connection Optimization
session = requests.Session()
retries = Retry(total=3, backoff_factor=0.5, status_forcelist=[500, 502, 503, 504])
adapter = HTTPAdapter(pool_connections=100, pool_maxsize=100, max_retries=retries)
session.mount("https://", adapter)
session.mount("http://", adapter)

# Instantiate boto3 client at module level
# Increase pool size to handle concurrent uploads (default is 10)
config = Config(max_pool_connections=50)
s3_client = boto3.client("s3", config=config)


class S3StreamUploader:
    """Handles streaming uploads directly to S3 with minimal memory usage."""

    def __init__(self, bucket_name: str):
        self.bucket_name = bucket_name
        # 2. S3 Upload Architecture
        self.transfer_config = TransferConfig(
            multipart_threshold=64 * 1024 * 1024,
            multipart_chunksize=64 * 1024 * 1024,
            max_concurrency=10,
            use_threads=True,
        )

    def stream_file_to_s3(
        self, file_stream, s3_key: str, file_size: Optional[int] = None
    ) -> Dict[str, Any]:
        """
        Stream a file directly to S3 using upload_fileobj.
        """
        try:
            s3_client.upload_fileobj(
                file_stream, self.bucket_name, s3_key, Config=self.transfer_config
            )
            return {"s3_key": s3_key, "status": "success"}
        except Exception as e:
            logger.error(f"Failed to upload {s3_key}: {e}")
            raise

    def stream_url_to_s3(self, url: str, s3_key: str) -> Dict[str, Any]:
        """
        Stream a URL directly to S3 without downloading to disk.
        """
        try:
            with session.get(url, stream=True, timeout=60) as response:
                response.raise_for_status()
                content_length = int(response.headers.get("content-length", 0))

                self.stream_file_to_s3(response.raw, s3_key, content_length)

                return {"s3_key": s3_key, "size": content_length}
        except Exception as e:
            logger.error(f"Failed to stream URL {url}: {e}")
            raise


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
            # Read signature
            try:
                sig = self._peek(4)
            except EOFError:
                break

            if len(sig) < 4:
                break

            sig_val = struct.unpack("<I", sig)[0]

            if sig_val == 0x04034B50:  # Local File Header
                self._read_exact(4)  # Consume signature
                yield self._read_local_file_header()
            elif sig_val == 0x02014B50:  # Central Directory
                break  # We are done with files
            else:
                # Unknown signature or end of stream
                break

    def _read_local_file_header(self):
        # Read fixed part of LFH (26 bytes after signature)
        data = self._read_exact(26)
        # version(2), flags(2), method(2), time(2), date(2), crc(4),
        # comp_size(4), uncomp_size(4), fn_len(2), extra_len(2)
        vals = struct.unpack("<HHHHHIIIHH", data)
        flags = vals[1]
        method = vals[2]
        filename_len = vals[8]
        extra_len = vals[9]

        filename = self._read_exact(filename_len).decode("utf-8", "replace")
        if extra_len > 0:
            self._read_exact(extra_len)  # Skip extra field

        # Check for data descriptor (Bit 3)
        has_data_descriptor = (flags & 0x08) != 0

        # Create a file-like object for the content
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
            # Read all (dangerous for memory if large, but allowed by API)
            # We should avoid calling read() without size on large files
            chunks = []
            while True:
                chunk = self.read(8192)
                if not chunk:
                    break
                chunks.append(chunk)
            return b"".join(chunks)

        # Serve from buffer
        if len(self.buffer) >= n:
            ret = self.buffer[:n]
            self.buffer = self.buffer[n:]
            return ret

        # Need more data
        while len(self.buffer) < n and not self.finished:
            if self.method == 0:  # Stored
                # We must know the size if no data descriptor, or if we do?
                # If has_data_descriptor is True for Stored, it's ambiguous without parsing.
                # But standard zipballs usually don't do Stored + DataDescriptor.
                # We assume compressed_size is valid if has_data_descriptor is False.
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
                    # Stored with Data Descriptor is rare.
                    # We would need to scan for signature.
                    # For now, assume not supported or just read until signature (risky).
                    # Let's try to read until we see a signature? No, that's too slow/complex.
                    # GitHub zipballs use Deflate.
                    raise NotImplementedError(
                        "Stored with Data Descriptor not supported"
                    )

            elif self.method == 8:  # Deflate
                # Read raw chunk from stream
                # We read from the underlying stream directly
                # We don't use _read_exact because we don't know how much to read
                # We take what's available in buffer or read new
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
                    # Put back unused data
                    self.zr._push_back(self.decompressor.unused_data)

                if self.decompressor.eof:
                    self.finished = True
                    self._consume_data_descriptor()

        # Return what we have
        ret = self.buffer[:n]
        self.buffer = self.buffer[n:]
        return ret

    def _consume_data_descriptor(self):
        if self.has_data_descriptor:
            # Data Descriptor: Signature(4, opt) + CRC(4) + Comp(4) + Uncomp(4)
            # Signature is 0x08074b50
            sig = self.zr._peek(4)
            if len(sig) == 4:
                val = struct.unpack("<I", sig)[0]
                if val == 0x08074B50:
                    self.zr._read_exact(16)  # Sig + 12 bytes
                else:
                    self.zr._read_exact(12)  # Just 12 bytes


# --- Downloader Functions ---


def download_huggingface_to_s3_streaming(
    repo_id: str, s3_bucket: str, s3_prefix: str, repo_type: str = "model"
) -> Dict[str, Any]:
    """
    Download HuggingFace repo files directly to S3.
    """
    try:
        from huggingface_hub import hf_hub_url, list_repo_files
    except ImportError:
        raise Exception("huggingface_hub is required.")

    MAX_WORKERS = 16  # Optimization 3

    start_time = time.time()
    uploader = S3StreamUploader(s3_bucket)

    files = list_repo_files(repo_id=repo_id, repo_type=repo_type)
    logger.info(f"Found {len(files)} files in {repo_id}")

    def download_file(file_path: str) -> tuple[str, int]:
        try:
            file_url = hf_hub_url(
                repo_id=repo_id, filename=file_path, repo_type=repo_type
            )
            s3_key = f"{s3_prefix}/{file_path}"

            # Optimization 3: Read Content-Length, skip head_object
            with session.get(file_url, stream=True, timeout=60) as response:
                response.raise_for_status()
                response.raw.decode_content = True
                file_size = int(response.headers.get("content-length", 0))

                uploader.stream_file_to_s3(response.raw, s3_key, file_size)
                return (s3_key, file_size)

        except Exception as err:
            logger.warning(f"Failed to stream file {file_path}: {err}")
            return (None, 0)  # type: ignore

    uploaded_keys = []
    total_size = 0

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        future_to_file = {executor.submit(download_file, f): f for f in files}

        completed = 0
        for future in as_completed(future_to_file):
            s3_key, file_size = future.result()
            if s3_key:
                uploaded_keys.append(s3_key)
                total_size += file_size
            completed += 1
            if completed % 10 == 0:
                logger.info(f"Progress: {completed}/{len(files)} files")

    return {
        "uploaded_keys": uploaded_keys,
        "total_size_bytes": total_size,
        "file_count": len(uploaded_keys),
        "download_time_seconds": time.time() - start_time,
    }


def download_github_to_s3_streaming(
    url: str, s3_bucket: str, s3_prefix: str
) -> Dict[str, Any]:
    """
    Stream GitHub repo zipball to S3.
    """
    uploader = S3StreamUploader(s3_bucket)
    uploaded_keys = []
    total_size = 0

    # Construct Zipball URL
    parsed = urlparse(url)
    parts = parsed.path.strip("/").split("/")
    owner, repo = parts[0], parts[1]
    if repo.endswith(".git"):
        repo = repo[:-4]

    # Default to main/master if not specified, but API handles it.
    # We use the default branch zipball
    zip_url = f"https://api.github.com/repos/{owner}/{repo}/zipball"

    headers = {}
    if "GITHUB_TOKEN" in os.environ:
        headers["Authorization"] = f"token {os.environ['GITHUB_TOKEN']}"

    logger.info(f"Streaming GitHub zipball from {zip_url}")

    with session.get(zip_url, headers=headers, stream=True, timeout=60) as response:
        response.raise_for_status()
        response.raw.decode_content = True

        zip_reader = ZipStreamReader(response.raw)

        for filename, stream in zip_reader.iter_files():
            # Remove top-level directory from filename usually present in GitHub zips
            # e.g. owner-repo-ref/path/to/file
            parts = filename.split("/", 1)
            if len(parts) > 1:
                clean_filename = parts[1]
            else:
                clean_filename = filename

            if not clean_filename or clean_filename.endswith("/"):
                # Skip directories
                # Consume stream to advance
                while stream.read(65536):
                    pass
                continue

            s3_key = f"{s3_prefix}/{clean_filename}"

            try:
                uploader.stream_file_to_s3(stream, s3_key)
                uploaded_keys.append(s3_key)
                # We don't know exact size easily without counting,
                # but we can count if needed. For now skip size accumulation or estimate.
                logger.debug(f"Streamed {clean_filename}")
            except Exception as e:
                logger.error(f"Failed to upload {clean_filename}: {e}")
                # Consume rest of stream to continue
                while stream.read(65536):
                    pass

    return {
        "uploaded_keys": uploaded_keys,
        "total_size_bytes": total_size,  # 0 for now as we didn't count
        "file_count": len(uploaded_keys),
    }


def download_kaggle_to_s3_streaming(
    kaggle_id: str, s3_bucket: str, s3_prefix: str
) -> Dict[str, Any]:
    """
    Stream Kaggle dataset zip to S3.
    """
    uploader = S3StreamUploader(s3_bucket)
    uploaded_keys = []

    # Get Credentials
    username = os.environ.get("KAGGLE_USERNAME")
    key = os.environ.get("KAGGLE_KEY")

    if not username or not key:
        # Try ~/.kaggle/kaggle.json
        kaggle_json_path = os.path.expanduser("~/.kaggle/kaggle.json")
        if os.path.exists(kaggle_json_path):
            import json

            with open(kaggle_json_path) as f:
                creds = json.load(f)
                username = creds.get("username")
                key = creds.get("key")

    if not username or not key:
        raise Exception(
            "Kaggle credentials not found (env vars or ~/.kaggle/kaggle.json)"
        )

    # Kaggle API URL
    # https://www.kaggle.com/api/v1/datasets/download/{owner}/{dataset}
    url = f"https://www.kaggle.com/api/v1/datasets/download/{kaggle_id}"

    logger.info(f"Streaming Kaggle dataset from {url}")

    # Kaggle uses Basic Auth
    auth = requests.auth.HTTPBasicAuth(username, key)

    with session.get(url, auth=auth, stream=True, timeout=60) as response:
        response.raise_for_status()
        response.raw.decode_content = True

        # Kaggle returns a zip file
        zip_reader = ZipStreamReader(response.raw)

        for filename, stream in zip_reader.iter_files():
            if filename.endswith("/"):
                while stream.read(65536):
                    pass
                continue

            s3_key = f"{s3_prefix}/{filename}"

            try:
                uploader.stream_file_to_s3(stream, s3_key)
                uploaded_keys.append(s3_key)
                logger.debug(f"Streamed {filename}")
            except Exception as e:
                logger.error(f"Failed to upload {filename}: {e}")
                while stream.read(65536):
                    pass

    return {
        "uploaded_keys": uploaded_keys,
        "total_size_bytes": 0,
        "file_count": len(uploaded_keys),
    }
