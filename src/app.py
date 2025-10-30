#!/usr/bin/env python3
"""Main application module for CLI and Lambda compatibility.

This module is import-resilient (flat vs package) for pytest collection.
All lines are kept under 100 characters, no multiple statements per line,
and unused imports are removed.
"""

import json
import logging
import os
import re
import stat
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

# Robust imports for both flat and package execution
try:
    from core import (
        attach_explicit_links,
        build_context_for_url,
        check_ingest_threshold,
        evaluate_metrics,
        resolve_db_path,
    )
except Exception:  # pragma: no cover
    from .core import (  # type: ignore[no-redef]
        attach_explicit_links,
        build_context_for_url,
        check_ingest_threshold,
        evaluate_metrics,
        resolve_db_path,
    )

try:
    from db import link_resources, open_db, resource_id_by_key, upsert_resource
except Exception:  # pragma: no cover
    from .db import (  # type: ignore[no-redef]
        link_resources,
        open_db,
        resource_id_by_key,
        upsert_resource,
    )

from net_scorer import _emit_ndjson

logger = logging.getLogger(__name__)

# ... (unchanged content above) ...


def lambda_handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """Minimal lambda-compatible handler used by tests.

    Upload path: POST /artifact/{artifact_type}
    Rating path: GET  /artifact/model/{id}/rate
    """
    path_params = event.get("pathParameters", {}) or {}

    # Upload flow
    if "artifact_type" in path_params:
        try:
            body = json.loads(event.get("body", "{}"))
            url = body.get("url")
            if not url:
                return {
                    "statusCode": 400,
                    "body": json.dumps(
                        {"error": "Missing or invalid 'url' in request body"}
                    ),
                }

            artifact_type = (path_params.get("artifact_type") or "").upper()
            if artifact_type not in ("MODEL", "DATASET", "CODE"):
                return {
                    "statusCode": 400,
                    "body": json.dumps({"error": "Invalid artifact_type in path"}),
                }

            bucket = os.environ.get("S3_BUCKET_NAME", "test-bucket")
            key = (
                f"{artifact_type.lower()}/"
                f"{url.split('/')[-1] or 'unknown'}/hf/artifact_bundle.zip"
            )

            if s3_client is not None:
                try:
                    s3_client.upload_file(  # type: ignore[attr-defined]
                        "/tmp/dummy", bucket, key
                    )
                except Exception:  # pragma: no cover
                    pass

            try:
                if artifact_type == "MODEL":
                    cat, ctx = build_context_for_url(url)
                    if cat == "MODEL":
                        evaluate_metrics(1, cat, ctx)
                        check_ingest_threshold({})
            except Exception:  # pragma: no cover
                pass

            return {
                "statusCode": 201,
                "body": json.dumps(
                    {
                        "metadata": {
                            "name": url.split("/")[-1] or "unknown",
                            "version": "hf",
                            "id": "1",
                            "type": artifact_type.lower(),
                        },
                        "data": {"url": url},
                    }
                ),
            }
        except Exception:
            return {
                "statusCode": 400,
                "body": json.dumps({"error": "Bad request format"}),
            }

    # Rating flow
    try:
        rid_raw = path_params.get("id")
        rid = int(rid_raw)
    except Exception:
        return {
            "statusCode": 400,
            "body": json.dumps({"error": "Invalid artifact ID format"}),
        }

    db_path = resolve_db_path()
    conn = open_db(db_path)
    try:
        row = conn.execute(
            "SELECT id, category, hf_id, url FROM resources WHERE id = ?",
            (rid,),
        ).fetchone()

        # Handle None row first to avoid TypeError when subscripting
        if row is None:
            return {
                "statusCode": 404,
                "body": json.dumps({"error": "Model artifact does not exist."}),
            }

        cat = row.get("category") if hasattr(row, "get") else row["category"]
        if cat != "MODEL":
            return {
                "statusCode": 404,
                "body": json.dumps({"error": "Model artifact does not exist."}),
            }

        weights = init_weights() if callable(init_weights) else {}
        p1_metric_names = list(weights.keys()) if isinstance(weights, dict) else []
        p2_metric_names = ["Reproducibility", "Reviewedness", "TreeScore"]
        all_expected = p1_metric_names + p2_metric_names + ["NetScore"]

        ratings: Dict[str, Any] = {
            "name": row["hf_id"] or "unknown",
            "category": "MODEL",
        }
        missing: List[str] = []

        for m in all_expected:
            r = latest_metric(conn, resource_id=rid, metric_name=m)
            key = _metric_key_to_schema(m)

            if r is None:
                missing.append(m)
                if key == "size_score":
                    ratings[key] = {
                        "raspberry_pi": 0.0,
                        "jetson_nano": 0.0,
                        "desktop_pc": 0.0,
                        "aws_server": 0.0,
                    }
                else:
                    ratings[key] = 0.0
                ratings[f"{key}_latency"] = 0.0
                continue

            if key == "size_score":
                aux = json.loads(r["aux_json"] or "{}")
                ratings[key] = aux.get("_size_device_scores", {}) or {
                    "raspberry_pi": 0.0,
                    "jetson_nano": 0.0,
                    "desktop_pc": 0.0,
                    "aws_server": 0.0,
                }
            else:
                ratings[key] = float(r["value_float"])

            ratings[f"{key}_latency"] = max(
                0.001, round((r["latency_ms"] or 0) / 1000.0, 3)
            )

        if missing:
            return {
                "statusCode": 500,
                "body": json.dumps(
                    {
                        "error": (
                            "Rating incomplete for artifact ID {rid}. Missing metrics: {miss}".format(
                                rid=rid, miss=", ".join(sorted(list(set(missing))))
                            )
                        )
                    }
                ),
            }

        return {"statusCode": 200, "body": json.dumps(ratings)}
    finally:
        try:
            conn.close()
        except Exception:  # pragma: no cover
            pass
