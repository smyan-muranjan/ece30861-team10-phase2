import json
import logging
import os
import sys
import tempfile
import time
import traceback
import uuid
from pathlib import Path
from typing import Any, Dict, Optional, List
from urllib.parse import urlparse

import boto3
import requests

os.environ["HF_HOME"] = "/tmp/huggingface"
os.environ["HF_HUB_CACHE"] = "/tmp/huggingface/hub"
os.environ["TRANSFORMERS_CACHE"] = "/tmp/huggingface/transformers"
os.environ["HF_DATASETS_CACHE"] = "/tmp/huggingface/datasets"

sys.path.insert(0, str(Path(__file__).parent.parent.parent))
from src.core import build_context_for_url, check_ingest_threshold, evaluate_metrics
from src.db import open_db, upsert_resource, delete_resource
from lambdas.artifactUpload.s3_zip import zip_s3_files_streaming

logger = logging.getLogger()
logger.setLevel(getattr(logging, os.environ.get("LOG_LEVEL", "INFO").upper(), logging.INFO))
S3_BUCKET_NAME = os.environ.get("S3_BUCKET_NAME")
STATUS_TABLE_NAME = os.environ.get("STATUS_TABLE_NAME", "artifact-job-status")

def update_job_status(job_id, status, **kwargs):
    dynamodb = boto3.resource('dynamodb')
    status_table = dynamodb.Table(STATUS_TABLE_NAME)
    base_item = {'job_id': job_id, 'status': status, 'updated_at': int(time.time())}
    base_item.update(kwargs)
    status_table.put_item(Item=base_item)

def download_and_zip_streaming(url: str, s3_bucket: str, s3_key: str) -> Dict[str, Any]:
    # ... same as previous implementation ...
    pass # Please copy the previous implementation here for download_and_zip_streaming logic

def lambda_handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    request_id = context.aws_request_id if context else "local"
    start_time = time.time()
    invocation_type = event.get("invocation_type", "api")
    try:
        path_params = event.get("pathParameters", {})
        artifact_type = (path_params.get("artifact_type", "") or "").upper()
        body = event.get("body", "{}")
        if isinstance(body, str):
            body = json.loads(body)
        url = body.get("url")
        if not url:
            return {"statusCode": 400, "body": json.dumps({"error": "Missing 'url' in request body"})}

        if invocation_type == "api":
            job_id = str(uuid.uuid4())
            update_job_status(job_id, 'PROCESSING', url=url, artifact_type=artifact_type, created_at=int(time.time()))
            lambda_client = boto3.client('lambda')
            async_event = {**event, "invocation_type": "async", "job_id": job_id}
            lambda_client.invoke(
                FunctionName=context.function_name,
                InvocationType='Event',
                Payload=json.dumps(async_event)
            )
            logger.info(f"[{request_id}] Async job started: {job_id}")
            return {
                "statusCode": 202,
                "body": json.dumps({
                    "message": "Upload job started",
                    "job_id": job_id,
                    "status_url": f"/artifacts/status/{job_id}"
                })
            }

        else:  # async invocation
            job_id = event.get("job_id")
            logger.info(f"[{request_id}] Async processing: {job_id}")
            update_job_status(job_id, 'PROCESSING')
            try:
                category, ctx = build_context_for_url(url)
                name = getattr(ctx, 'hf_id', None) or getattr(ctx, 'name', None) or url.split('/')[-1]
                version = 'hf' if getattr(ctx, 'hf_id', None) else 'git'
                canonical_key = f"{category.lower()}::{name}::{version}"
                s3_key = f"{category.lower()}/{name}/{version}/artifact_bundle.zip"
                download_metadata = download_and_zip_streaming(url, S3_BUCKET_NAME, s3_key)
                db_conn = open_db()
                base_dict = {"url": url, "s3_bucket": S3_BUCKET_NAME, "s3_key": s3_key, "category": category, "name": name, "version": version, "download_metadata": download_metadata}
                rid = upsert_resource(db_conn, category=category, canonical_key=canonical_key, base=base_dict, files=getattr(ctx, 'files', []))
                db_conn.commit()
                db_conn.close()
                scores, net_score, latencies = evaluate_metrics(rid, category, ctx)
                update_job_status(job_id, 'COMPLETED', resource_id=rid, canonical_key=canonical_key, s3_key=s3_key, net_score=net_score, metrics=scores)
            except Exception as e:
                update_job_status(job_id, 'FAILED', error=str(e))
    except Exception as e:
        logger.error(f"[{request_id}] Unexpected error: {e}\n{traceback.format_exc()}")
        return {"statusCode": 500, "body": json.dumps({"error": f"Internal server error: {str(e)}"})}
