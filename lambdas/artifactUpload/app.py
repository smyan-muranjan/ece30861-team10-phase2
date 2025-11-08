import json
import logging
import os
import sys
import time
import traceback
from pathlib import Path
from typing import Any, Dict
from urllib.parse import urlparse

import boto3

os.environ["HF_HOME"] = "/tmp/huggingface"
os.environ["HF_HUB_CACHE"] = "/tmp/huggingface/hub"
os.environ["TRANSFORMERS_CACHE"] = "/tmp/huggingface/transformers"
os.environ["HF_DATASETS_CACHE"] = "/tmp/huggingface/datasets"

sys.path.insert(0, str(Path(__file__).parent.parent.parent))
from src.core import build_context_for_url, check_ingest_threshold, evaluate_metrics
from src.db import open_db, upsert_resource, delete_resource
from lambdas.artifactUpload.s3_zip import zip_s3_files_streaming
from lambdas.artifactUpload.s3_streaming import (
    download_huggingface_to_s3_streaming,
    download_github_to_s3_streaming,
    S3StreamUploader
)

logger = logging.getLogger()
logger.setLevel(getattr(logging, os.environ.get("LOG_LEVEL", "INFO").upper(), logging.INFO))
S3_BUCKET_NAME = os.environ.get("S3_BUCKET_NAME")


def stream_files_only(url: str, s3_bucket: str) -> Dict[str, Any]:
    """
    Streams raw files to S3 (no zipping). Returns list of temp files, total size, etc.
    """
    logger.info("Starting memory-efficient streaming download for URL: %s", url)
    parsed_url = urlparse(url)
    is_github = "github.com" in parsed_url.netloc
    is_huggingface = "huggingface.co" in parsed_url.netloc
    artifact_name = url.split("/")[-1].replace(".git", "")
    temp_prefix = f"tmp_artifacts/{artifact_name}/{int(time.time())}"
    uploaded_keys = []
    content_size = 0
    try:
        if is_huggingface:
            repo_id = "/".join(urlparse(url).path.strip("/").split("/")[-2:])
            result = download_huggingface_to_s3_streaming(
                repo_id=repo_id,
                s3_bucket=s3_bucket,
                s3_prefix=temp_prefix
            )
            uploaded_keys = result["uploaded_keys"]
            content_size = result["total_size_bytes"]
        elif is_github:
            result = download_github_to_s3_streaming(
                url=url,
                s3_bucket=s3_bucket,
                s3_prefix=temp_prefix
            )
            uploaded_keys = result["uploaded_keys"]
            content_size = result["total_size_bytes"]
        else:
            uploader = S3StreamUploader(s3_bucket)
            s3_key_full = f"{temp_prefix}/{artifact_name}"
            uploader.stream_url_to_s3(url, s3_key_full)
            uploaded_keys = [s3_key_full]
            s3_client = boto3.client('s3')
            head = s3_client.head_object(Bucket=s3_bucket, Key=s3_key_full)
            content_size = head['ContentLength']
        logger.info(f"Successfully streamed {len(uploaded_keys)} files to S3 ({content_size} bytes total)")
        return {
            "artifact_name": artifact_name,
            "content_size_bytes": content_size,
            "s3_bucket": s3_bucket,
            "temp_prefix": temp_prefix,
            "uploaded_keys": uploaded_keys,
            "is_github": is_github,
            "is_huggingface": is_huggingface,
            "file_count": len(uploaded_keys)
        }
    except Exception as e:
        logger.error(f"Streaming download failed: {e}", exc_info=True)
        raise Exception(f"Failed to stream files to S3: {str(e)}")


def lambda_handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    request_id = context.aws_request_id if context else "local"
    start_time = time.time()
    logger.info(f"[{request_id}] Starting artifact creation request. Event: {json.dumps(event)}")
    try:
        path_params = event.get("pathParameters", {})
        artifact_type = (path_params.get("artifact_type", "") or "").upper()
        body = event.get("body", "{}")
        if isinstance(body, str):
            body = json.loads(body)
        url = body.get("url")
        if not url:
            return {"statusCode": 400, "body": json.dumps({"error": "Missing 'url' in request body"})}
        logger.info(f"[{request_id}] Request details: Type={artifact_type}, URL={url}")
        # === 1. Stream the raw files up (no zip yet) ===
        try:
            staged = stream_files_only(url, S3_BUCKET_NAME)
        except Exception as e:
            logger.error(f"[{request_id}] Failed streaming: {e}", exc_info=True)
            return {"statusCode": 500, "body": json.dumps({"error": f"Failed to stream: {str(e)}"})}
        artifact_name = staged["artifact_name"]
        temp_prefix = staged["temp_prefix"]
        uploaded_keys = staged["uploaded_keys"]
        content_size = staged["content_size_bytes"]
        # === 2. Build context for rating, before making zip ===
        try:
            category, ctx = build_context_for_url(url)
        except Exception as e:
            logger.error(f"[{request_id}] Build context error: {e}", exc_info=True)
            # Cleanup staged files
            s3_client = boto3.client("s3")
            for key in uploaded_keys:
                try: s3_client.delete_object(Bucket=S3_BUCKET_NAME, Key=key)
                except: pass
            return {"statusCode": 400, "body": json.dumps({"error": f"Invalid or unsupported URL: {str(e)}"})}
        # === 3. Evaluate metrics and threshold BEFORE zip/upload ===
        db_conn = open_db()
        try:
            name = getattr(ctx, 'hf_id', None) or getattr(ctx, 'name', None) or url.split('/')[-1]
            version = 'hf' if getattr(ctx, 'hf_id', None) else 'git'
            canonical_key = f"{category.lower()}::{name}::{version}"
            base_dict = {
                "url": url,
                "s3_bucket": S3_BUCKET_NAME,
                "category": category,
                "name": name,
                "version": version,
                "download_metadata": staged
            }
            rid = upsert_resource(
                db_conn,
                category=category,
                canonical_key=canonical_key,
                base=base_dict,
                files=getattr(ctx, 'files', [])
            )
            db_conn.commit()
        except Exception as e:
            logger.error(f"[{request_id}] DB insert error: {e}", exc_info=True)
            # Cleanup staged files
            s3_client = boto3.client("s3")
            for key in uploaded_keys:
                try: s3_client.delete_object(Bucket=S3_BUCKET_NAME, Key=key)
                except: pass
            db_conn.rollback()
            return {"statusCode": 500, "body": json.dumps({"error": "Database error during insert."})}
        finally:
            db_conn.close()
        # Evaluate metrics
        try:
            scores, net_score, latencies = evaluate_metrics(rid, category, ctx)
        except Exception as e:
            logger.error(f"[{request_id}] Metric eval failed: {e}", exc_info=True)
            s3_client = boto3.client("s3")
            for key in uploaded_keys:
                try: s3_client.delete_object(Bucket=S3_BUCKET_NAME, Key=key)
                except: pass
            return {"statusCode": 400, "body": json.dumps({"error": f"Metric evaluation failed: {str(e)}"})}
        # Threshold check
        if not check_ingest_threshold(scores, ctx):
            logger.warning(f"[{request_id}] Ingest rejected by rating, cleaning up staged files...")
            try: delete_resource(rid)
            except Exception: pass
            s3_client = boto3.client("s3")
            for key in uploaded_keys:
                try: s3_client.delete_object(Bucket=S3_BUCKET_NAME, Key=key)
                except: pass
            return {"statusCode": 424, "body": json.dumps({"error": "Artifact not registered due to rating."})}
        # === 4. If passed, do the final zip/upload step ===
        s3_key = f"{category.lower()}/{name}/{version}/artifact_bundle.zip"
        try:
            zip_s3_files_streaming(S3_BUCKET_NAME, uploaded_keys, s3_key)
            s3_client = boto3.client('s3')
            zip_head = s3_client.head_object(Bucket=S3_BUCKET_NAME, Key=s3_key)
            zip_size = zip_head['ContentLength']
        except Exception as e:
            logger.error(f"[{request_id}] ZIP upload failed: {e}", exc_info=True)
            return {"statusCode": 500, "body": json.dumps({"error": f"Failed ZIP/upload: {str(e)}"})}
        # Clean up temp pieces
        for key in uploaded_keys:
            try: s3_client.delete_object(Bucket=S3_BUCKET_NAME, Key=key)
            except: pass
        # === 5. Final DB update if needed and return ===
        elapsed = time.time() - start_time
        return {
            "statusCode": 201,
            "body": json.dumps({
                "message": "Artifact uploaded and rated successfully",
                "resource_id": rid,
                "canonical_key": canonical_key,
                "s3_key": s3_key,
                "content_size_bytes": content_size,
                "zip_size_bytes": zip_size,
                "file_count": len(uploaded_keys),
                "net_score": round(net_score, 3),
                "metrics": {k: round(v, 3) for k, v in scores.items()},
                "elapsed_time_seconds": round(elapsed, 2)
            })
        }
    except Exception as e:
        logger.error(f"[{request_id}] Top-level error: {e}\n{traceback.format_exc()}")
        return {"statusCode": 500, "body": json.dumps({"error": f"Internal server error: {str(e)}"})}
