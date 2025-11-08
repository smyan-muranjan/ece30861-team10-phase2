def lambda_handler(event, context):
    import json
    import logging
    import os
    import sys
    import time
    import traceback
    from src.core import build_context_for_url, check_ingest_threshold, evaluate_metrics
    from src.db import open_db, upsert_resource, delete_resource
    from lambdas.artifactUpload.app import download_and_zip_streaming

    logger = logging.getLogger()
    request_id = context.aws_request_id if context else "local"
    start_time = time.time()
    S3_BUCKET_NAME = os.environ.get("S3_BUCKET_NAME")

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
        # Extra hard check: if path artifact_type is not equal to category, reject early
        if artifact_type and artifact_type != category:
            logger.warning("[%s] Artifact type mismatch: Got path %s, url resolved %s", request_id, artifact_type, category)
            return {"statusCode": 400, "body": json.dumps({"error": f"Artifact type mismatch: {artifact_type} vs {category}"})}
        name = getattr(ctx, 'hf_id', None) or getattr(ctx, 'name', None) or url.split('/')[-1]
        version = 'hf' if getattr(ctx, 'hf_id', None) else 'git'
        canonical_key = f"{category.lower()}::{name}::{version}"
        s3_key = f"{category.lower()}/{name}/{version}/artifact_bundle.zip"
        logger.info("[%s] Preparing to store artifact content in s3://%s/%s", request_id, S3_BUCKET_NAME, s3_key)
        try:
            download_metadata = download_and_zip_streaming(url, S3_BUCKET_NAME, s3_key)
            logger.info("[%s] Successfully uploaded artifact to s3://%s/%s", request_id, S3_BUCKET_NAME, s3_key)
        except Exception as e:
            logger.error("[%s] Failed to download/zip artifact: %s", request_id, e, exc_info=True)
            return {"statusCode": 500, "body": json.dumps({"error": f"Failed to process artifact: {str(e)}"})}
        if category == "DATASET":
            logger.info("[%s] DATASET category - skipping metric evaluation and rating", request_id)
            db_conn = open_db()
            try:
                base_dict = {"url": url, "s3_bucket": S3_BUCKET_NAME, "s3_key": s3_key, "category": category, "name": name, "version": version, "download_metadata": download_metadata}
                rid = upsert_resource(db_conn, category=category, canonical_key=canonical_key, base=base_dict, files=[])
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
        logger.info("[%s] Artifact is a %s. Proceeding with evaluation and rating.", request_id, category)
        db_conn = open_db()
        try:
            base_dict = {"url": url, "s3_bucket": S3_BUCKET_NAME, "s3_key": s3_key, "category": category, "name": name, "version": version, "download_metadata": download_metadata}
            rid = upsert_resource(db_conn, category=category, canonical_key=canonical_key, base=base_dict, files=getattr(ctx, 'files', []))
            db_conn.commit()
            logger.info("[%s] Inserted artifact %s with ID %s for evaluation.", request_id, canonical_key, rid)
        except Exception as e:
            logger.error("[%s] Database error during insert: %s", request_id, e, exc_info=True)
            db_conn.rollback()
            return {"statusCode": 500, "body": json.dumps({"error": "Database error during initial save."})}
        finally:
            db_conn.close()
        try:
            scores, net_score, latencies = evaluate_metrics(rid, category, ctx)
            logger.info("[%s] Metrics evaluation complete: net_score=%.3f", request_id, net_score)
        except Exception as e:
            logger.error("[%s] Metric evaluation failed: %s", request_id, e, exc_info=True)
            return {"statusCode": 400, "body": json.dumps({"error": f"Metric evaluation failed: {str(e)}"})}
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
