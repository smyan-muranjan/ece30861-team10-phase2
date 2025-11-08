"""
Artifact Upload Lambda Handler
Handles uploading MODEL, CODE, and DATASET artifacts.
Enhanced to stream files to S3 and zip files in S3 without hitting disk limits.
"""

import json
import logging
import os
import sys
import tempfile
import time
import traceback
from pathlib import Path
from typing import Any, Dict, Optional, List
from urllib.parse import urlparse

import boto3
import requests

# CRITICAL: Set Hugging Face cache directories to /tmp BEFORE any imports
os.environ["HF_HOME"] = "/tmp/huggingface"
os.environ["HF_HUB_CACHE"] = "/tmp/huggingface/hub"
os.environ["TRANSFORMERS_CACHE"] = "/tmp/huggingface/transformers"
os.environ["HF_DATASETS_CACHE"] = "/tmp/huggingface/datasets"

sys.path.insert(0, str(Path(__file__).parent.parent.parent))
from src.core import build_context_for_url, check_ingest_threshold, evaluate_metrics
from src.db import open_db, upsert_resource
from lambdas.artifactUpload.s3_zip import zip_s3_files_streaming

logger = logging.getLogger()
logger.setLevel(getattr(logging, os.environ.get("LOG_LEVEL", "INFO").upper(), logging.INFO))
S3_BUCKET_NAME = os.environ.get("S3_BUCKET_NAME")


def download_and_zip_streaming(url: str, s3_bucket: str, s3_key: str) -> Dict[str, Any]:
    logger.info("Starting streaming download_and_zip for URL: %s", url)
    s3_client = boto3.client("s3")
    parsed_url = urlparse(url)
    is_github = "github.com" in parsed_url.netloc
    is_huggingface = "huggingface.co" in parsed_url.netloc
    artifact_name = url.split("/")[-1].replace(".git", "")
    temp_prefix = f"tmp_artifacts/{artifact_name}/{int(time.time())}/"
    streamed_s3_keys = []
    content_size = 0

    if is_huggingface:
        try:
            from huggingface_hub import snapshot_download
        except ImportError:
            raise Exception("huggingface_hub is required for streaming mode.")
        from huggingface_hub import hf_hub_download, list_repo_files
        # Get repo_id
        repo_id = "/".join(urlparse(url).path.strip("/").split("/")[-2:])
        try:
            files = list_repo_files(repo_id=repo_id)
            for file_key in files:
                local_file_stream = None
                try:
                    local_file_stream = hf_hub_download(repo_id=repo_id, filename=file_key, cache_dir="/tmp/huggingface/hub", force_download=True, local_dir=None, local_dir_use_symlinks=False, resume_download=True)
                    with open(local_file_stream, 'rb') as fdata:
                        s3_key_full = f"{temp_prefix}{file_key}"
                        s3_client.upload_fileobj(fdata, s3_bucket, s3_key_full)
                        content_size += os.path.getsize(local_file_stream)
                        streamed_s3_keys.append(s3_key_full)
                except Exception as err:
                    logger.exception(f"Failed to stream file {file_key} from HF to S3 (skipping): {err}")
                    continue
        except Exception as e:
            logger.error("HF streaming download failed: %s", e)
            raise Exception(f"Hugging Face download failed (streaming): {e}")
    elif is_github:
        # Clone repo and upload individual files to S3 (still uses /tmp but doesn't zip until S3)
        import subprocess
        import shutil
        try:
            with tempfile.TemporaryDirectory(dir="/tmp") as tmpdir:
                parsed_url = urlparse(url)
                path_parts = parsed_url.path.strip('/').split('/')
                owner, repo = path_parts[0], path_parts[1]
                repo_git_url = f"https://github.com/{owner}/{repo}.git"
                repo_path = os.path.join(tmpdir, repo)
                result = subprocess.run(['git', 'clone', '--depth', '1', repo_git_url, repo_path], capture_output=True, text=True, timeout=300, check=True)
                # Remove .git
                git_dir = os.path.join(repo_path, '.git')
                if os.path.exists(git_dir):
                    shutil.rmtree(git_dir)
                # For each file, stream upload to S3
                for root, dirs, files in os.walk(repo_path):
                    for filename in files:
                        file_path = os.path.join(root, filename)
                        arcname = os.path.relpath(file_path, repo_path)
                        s3_key_full = f"{temp_prefix}{arcname}"
                        with open(file_path, 'rb') as fdata:
                            s3_client.upload_fileobj(fdata, s3_bucket, s3_key_full)
                            content_size += os.path.getsize(file_path)
                            streamed_s3_keys.append(s3_key_full)
        except Exception as ex:
            logger.error("GitHub streaming download failed: %s", ex)
            raise Exception(f"GitHub streaming download failed: {ex}")
    else:
        # Fallback for anything else: just download one file and stream to s3
        response = requests.get(url, stream=True, timeout=60)
        response.raise_for_status()
        s3_key_full = f"{temp_prefix}{artifact_name}"
        s3_client.upload_fileobj(response.raw, s3_bucket, s3_key_full)
        streamed_s3_keys.append(s3_key_full)
        content_size = int(response.headers.get('content-length', 0))

    # Now zip all files in temp_prefix and stream to S3
    zip_key = s3_key
    from lambdas.artifactUpload.s3_zip import zip_s3_files_streaming
    zip_s3_files_streaming(s3_bucket, streamed_s3_keys, zip_key)

    # Optionally remove temp S3 files (not implemented here)
    logger.info("Zip archive uploaded: %s", zip_key)
    return {
        "artifact_name": artifact_name,
        "content_size_bytes": content_size,
        "zip_size_bytes": None,  # Could fetch if needed
        "s3_bucket": s3_bucket,
        "s3_key": zip_key,
        "is_github": is_github,
        "is_huggingface": is_huggingface
    }


def lambda_handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    request_id = context.aws_request_id if context else "local"
    start_time = time.time()
    logger.info("[%s] Starting artifact creation request. Event: %s", request_id, json.dumps(event))
    try:
        path_params = event.get("pathParameters", {})
        artifact_type = path_params.get("artifact_type", "").upper()
        body = event.get("body", "{}")
        if isinstance(body, str):
            body = json.loads(body)
        url = body.get("url")
        if not url:
            return {"statusCode": 400, "body": json.dumps({"error": "Missing 'url' in request body"})}
        logger.info("[%s] Request details: Type=%s, URL=%s", request_id, artifact_type, url)
        try:
            category, ctx = build_context_for_url(url)
            logger.info("[%s] Built context: category=%s", request_id, category)
        except Exception as e:
            logger.error("[%s] Failed to build context: %s", request_id, e, exc_info=True)
            return {"statusCode": 400, "body": json.dumps({"error": f"Invalid or unsupported URL: {str(e)}"})}
        if artifact_type and artifact_type != category:
            logger.warning("[%s] URL type mismatch: Path specified %s, but URL parsed as %s. Proceeding with parsed type %s.", request_id, artifact_type, category, category)
            artifact_type = category
        else:
            artifact_type = category
        name = getattr(ctx, 'hf_id', None) or getattr(ctx, 'name', None) or url.split('/')[-1]
        version = 'hf' if getattr(ctx, 'hf_id', None) else 'git'
        canonical_key = f"{artifact_type.lower()}::{name}::{version}"
        s3_key = f"{artifact_type.lower()}/{name}/{version}/artifact_bundle.zip"
        logger.info("[%s] Preparing to store artifact content in s3://%s/%s", request_id, S3_BUCKET_NAME, s3_key)
        try:
            download_metadata = download_and_zip_streaming(url, S3_BUCKET_NAME, s3_key)
            logger.info("[%s] Successfully uploaded artifact to s3://%s/%s", request_id, S3_BUCKET_NAME, s3_key)
        except Exception as e:
            logger.error("[%s] Failed to download/zip artifact: %s", request_id, e, exc_info=True)
            return {"statusCode": 500, "body": json.dumps({"error": f"Failed to process artifact: {str(e)}"})}
        if artifact_type == "DATASET":
            logger.info("[%s] DATASET category - skipping metric evaluation and rating", request_id)
            db_conn = open_db()
            try:
                base_dict = {"url": url, "s3_bucket": S3_BUCKET_NAME, "s3_key": s3_key, "category": artifact_type, "name": name, "version": version, "download_metadata": download_metadata}
                rid = upsert_resource(db_conn, category=artifact_type, canonical_key=canonical_key, base=base_dict, files=[])
                db_conn.commit()
                logger.info("[%s] Stored DATASET metadata with resource_id=%s", request_id, rid)
                elapsed = time.time() - start_time
                return {"statusCode": 201, "body": json.dumps({"message": "Dataset uploaded successfully (no rating applied)", "resource_id": rid, "canonical_key": canonical_key, "s3_key": s3_key, "content_size_bytes": download_metadata.get("content_size_bytes"), "zip_size_bytes": download_metadata.get("zip_size_bytes"), "elapsed_time_seconds": round(elapsed, 2)})}
            except Exception as e:
                logger.error("[%s] Database error for DATASET: %s", request_id, e, exc_info=True)
                db_conn.rollback()
                return {"statusCode": 500, "body": json.dumps({"error": "Database error saving dataset metadata."})}
            finally:
                db_conn.close()
        logger.info("[%s] Artifact is a %s. Proceeding with evaluation and rating.", request_id, artifact_type)
        db_conn = open_db()
        try:
            base_dict = {"url": url, "s3_bucket": S3_BUCKET_NAME, "s3_key": s3_key, "category": artifact_type, "name": name, "version": version, "download_metadata": download_metadata}
            rid = upsert_resource(db_conn, category=artifact_type, canonical_key=canonical_key, base=base_dict, files=getattr(ctx, 'files', []))
            db_conn.commit()
            logger.info("[%s] Inserted artifact %s with ID %s for evaluation.", request_id, canonical_key, rid)
        except Exception as e:
            logger.error("[%s] Database error during insert: %s", request_id, e, exc_info=True)
            db_conn.rollback()
            return {"statusCode": 500, "body": json.dumps({"error": "Database error during initial save."})}
        finally:
            db_conn.close()
        try:
            scores, net_score, latencies = evaluate_metrics(rid, artifact_type, ctx)
            logger.info("[%s] Metrics evaluation complete: net_score=%.3f", request_id, net_score)
        except Exception as e:
            logger.error("[%s] Metric evaluation failed: %s", request_id, e, exc_info=True)
            return {"statusCode": 400, "body": json.dumps({"error": f"Metric evaluation failed: {str(e)}"})}
        from src.db import delete_resource
        if not check_ingest_threshold(scores, ctx):
            logger.warning("[%s] Ingest rejected for %s due to low score.", request_id, canonical_key)
            try:
                delete_resource(rid)
            except Exception:
                pass
            return {"statusCode": 424, "body": json.dumps({"error": "Artifact is not registered due to disqualified rating."})}
        logger.info("[%s] Ingest approved for %s", request_id, canonical_key)
        elapsed = time.time() - start_time
        return {"statusCode": 201, "body": json.dumps({"message": "Artifact uploaded and evaluated successfully", "resource_id": rid, "canonical_key": canonical_key, "s3_key": s3_key, "content_size_bytes": download_metadata.get("content_size_bytes"), "zip_size_bytes": download_metadata.get("zip_size_bytes"), "net_score": round(net_score, 3), "metrics": {k: round(v, 3) for k, v in scores.items()}, "elapsed_time_seconds": round(elapsed, 2)})}
    except Exception as e:
        logger.error("[%s] Unexpected error: %s\n%s", request_id, e, traceback.format_exc())
        return {"statusCode": 500, "body": json.dumps({"error": f"Internal server error: {str(e)}"})}
