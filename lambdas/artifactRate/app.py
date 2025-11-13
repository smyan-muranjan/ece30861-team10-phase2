# lambdas/artifactRate/app.py
import json
import logging
import os
import re  # Import re
import sys
import time
import uuid
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Dict
from urllib.parse import urlparse  # Import urlparse

# --- Add src directory to Python path ---
LAMBDA_TASK_ROOT = os.environ.get(
    "LAMBDA_TASK_ROOT", os.path.dirname(os.path.abspath(__file__))
)
SRC_PATH = os.path.join(LAMBDA_TASK_ROOT, "..", "..", "src")
if SRC_PATH not in sys.path:
    sys.path.insert(0, SRC_PATH)
# --- End Path Setup ---

# --- Corrected Imports ---
try:
    from core import init_weights  # Import from core module
    from core import resolve_db_path  # Import from core module
    from db import latest_metric, open_db  # Import from db module
except ImportError as e:
    logging.critical(f"Failed to import core/db modules: {e}", exc_info=True)
    # For testing, provide fallback implementations
    if os.environ.get("PYTEST_CURRENT_TEST"):

        def open_db(path):
            return None

        def latest_metric(conn, resource_id, metric_name):
            return None

        def resolve_db_path():
            return Path("/tmp/test.db")

        def init_weights():
            return {}
    else:
        sys.exit(f"Import Error: {e}")

# Ensure logger setup uses logging.getLogger() without arguments for root logger config if needed
# --- Logging Setup ---
logger = logging.getLogger(__name__)
logger.setLevel(os.environ.get("LOG_LEVEL", "INFO").upper())


# --- Environment Variables ---
DB_PATH = resolve_db_path()


# --- Helper to convert metric name to schema key ---
def metric_name_to_schema_key(metric_name: str) -> str:
    """Converts CamelCase metric name to snake_case schema key."""
    if not metric_name:
        return ""
    # Handle specific known keys first
    if metric_name == "NetScore":
        return "net_score"
    if metric_name == "Size":
        return "size_score"  # Special handling below
    if metric_name == "DatasetAvailability":
        return "dataset_and_code_score"  # Mapping per spec/plan

    # General conversion: Add underscore before caps, lower all
    s1 = re.sub("(.)([A-Z][a-z]+)", r"\1_\2", metric_name)
    return re.sub("([a-z0-9])([A-Z])", r"\1_\2", s1).lower()


# --- Lambda Handler ---
def lambda_handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """Handles GET /artifact/model/{id}/rate requests."""
    start_time = time.time()
    request_id = context.aws_request_id if context else str(uuid.uuid4())
    logger.info(
        f"[{request_id}] Starting artifact rating request. Event: {json.dumps(event)}"
    )

    # --- 1. Parse Input ---
    try:
        # ID MUST be validated as it's used in SQL directly
        artifact_id_str = event.get("pathParameters", {}).get("id")
        if not artifact_id_str:
            logger.error(
                f"[{request_id}] Missing artifact ID in path parameters.")
            return {
                "statusCode": 400,
                "body": json.dumps({"error": "Missing artifact ID"}),
            }
        # Attempt conversion, ensure it's a valid integer ID
        try:
            artifact_id = int(artifact_id_str)
        except ValueError:
            logger.error(
                f"[{request_id}] Invalid artifact ID format: {artifact_id_str}"
            )
            return {
                "statusCode": 400,
                "body": json.dumps({"error": "Invalid artifact ID format"}),
            }

        logger.info(
            f"[{request_id}] Request details: Artifact ID={artifact_id}")

        # Authentication check (placeholder)
        auth_token = event.get("headers", {}).get("X-Authorization")
        if not auth_token:
            logger.warning(f"[{request_id}] Missing X-Authorization header.")
            # return {'statusCode': 403, 'body': json.dumps({"error": "Authentication required"})}

    except Exception as e:
        logger.error(f"[{request_id}] Error parsing input: {e}", exc_info=True)
        return {"statusCode": 400, "body": json.dumps({"error": "Bad request format"})}

    # --- 2. Fetch Resource and Metrics from DB ---
    conn = open_db(DB_PATH)
    if not conn:  # Handle case where open_db returns None (in tests)
        return {
            "statusCode": 500,
            "body": json.dumps({"error": "Database connection failed"}),
        }

    try:
        # Check if artifact exists and is specifically a MODEL
        resource = conn.execute(
            """
            SELECT id, category, canonical_key, hf_id, url
            FROM resources
            WHERE id = ? AND category = 'MODEL'
            """,
            (artifact_id,),
        ).fetchone()

        if resource is None:
            logger.warning(
                f"[{request_id}] Artifact ID {artifact_id} not found or is not a MODEL."
            )
            return {
                "statusCode": 404,
                "body": json.dumps({"error": "Model artifact does not exist."}),
            }

        # Extract name for the response (use hf_id or parse canonical_key/url)
        resource_dict = dict(resource) if hasattr(
            resource, "keys") else resource
        name = resource_dict.get("hf_id") or "unknown"
        if name == "unknown" and resource_dict.get("canonical_key"):
            parts = resource_dict["canonical_key"].split("::")
            if len(parts) > 1:
                name = parts[1]
        elif name == "unknown" and resource_dict.get("url"):
            name = (
                urlparse(resource_dict["url"]).path.strip("/").split("/")[-1]
                or "unknown"
            )

        logger.info(
            f"[{request_id}] Found model artifact: ID={artifact_id}, Name={name}"
        )

        # --- Fetch all latest metrics for this resource ---
        # Get expected metric names from Phase 1 + Phase 2
        p1_metric_names = list(init_weights().keys())
        p2_metric_names = [
            "Reproducibility",
            "Reviewedness",
            "TreeScore",
        ]  # Names must match metric classes
        all_expected_metrics = p1_metric_names + p2_metric_names + ["NetScore"]
        logger.debug(
            f"[{request_id}] Expected metrics: {all_expected_metrics}")

        ratings: Dict[str, Any] = {
            "name": name,
            "category": "MODEL",
        }  # Start building response
        missing_metrics = []
        metrics_found_count = 0

        for metric_name in all_expected_metrics:
            logger.debug(
                f"[{request_id}] Fetching latest metric: {metric_name}")
            metric_row = latest_metric(
                conn, resource_id=artifact_id, metric_name=metric_name
            )

            if metric_row:
                metrics_found_count += 1
                metric_dict = (
                    dict(metric_row) if hasattr(
                        metric_row, "keys") else metric_row
                )
                logger.debug(
                    f"[{request_id}] Found metric {metric_name}: "
                    f"value={metric_dict.get('value_float')}, "
                    f"latency={metric_dict.get('latency_ms')}ms"
                )
                schema_key = metric_name_to_schema_key(metric_name)
                latency_schema_key = f"{schema_key}_latency"

                value = metric_dict.get("value_float")
                latency_ms = metric_dict.get("latency_ms")

                # Convert latency from ms to seconds (float)
                latency_s = (
                    max(0.001, round(latency_ms / 1000.0, 3)
                        ) if latency_ms else 0.0
                )

                # Special handling for Size score structure
                if schema_key == "size_score":
                    try:
                        aux_data = json.loads(
                            metric_dict.get("aux_json") or "{}")
                        # Check if the specific device scores dict is present (adjust key if needed)
                        device_scores_key = (
                            "_size_device_scores"  # Based on SizeMetric code
                        )
                        if device_scores_key in aux_data and isinstance(
                            aux_data[device_scores_key], dict
                        ):
                            ratings[schema_key] = aux_data[device_scores_key]
                            logger.debug(
                                f"Populated size_score from aux: {ratings[schema_key]}"
                            )
                        else:
                            # Fallback if aux structure is wrong/missing
                            logger.warning(
                                f"[{request_id}] Size aux_json missing "
                                f"'{device_scores_key}', using default structure."
                            )
                            ratings[schema_key] = {
                                "raspberry_pi": 0.0,
                                "jetson_nano": 0.0,
                                "desktop_pc": 0.0,
                                "aws_server": 0.0,
                            }
                    except json.JSONDecodeError:
                        logger.error(
                            f"[{request_id}] Failed to parse aux_json for Size metric."
                        )
                        ratings[schema_key] = {
                            "raspberry_pi": 0.0,
                            "jetson_nano": 0.0,
                            "desktop_pc": 0.0,
                            "aws_server": 0.0,
                        }
                    ratings[latency_schema_key] = latency_s
                # Special handling for Reviewedness (-1 case)
                elif schema_key == "reviewedness":
                    # Value should be -1.0 if stored correctly, or potentially 0.0 if error occurred
                    # The spec expects a number, so -1.0 is valid. Round to 1 decimal place?
                    ratings[schema_key] = round(
                        value, 1) if value is not None else -1.0
                    ratings[latency_schema_key] = latency_s
                elif schema_key and value is not None:
                    # Round float scores to 2 decimal places per spec example
                    try:
                        # Use Decimal for potentially more accurate rounding
                        ratings[schema_key] = float(
                            Decimal(str(value)).quantize(Decimal("0.01"))
                        )
                    except (InvalidOperation, TypeError):
                        logger.warning(
                            f"[{request_id}] Could not round value for "
                            f"{metric_name}, using raw float."
                        )
                        ratings[schema_key] = value  # Fallback to raw float
                    ratings[latency_schema_key] = latency_s
                else:
                    # Metric row exists but value is null or key mapping failed?
                    logger.warning(
                        f"[{request_id}] Metric row found for {metric_name} but "
                        f"value is missing or key mapping failed."
                    )
                    # Add placeholder to ensure key exists, mark as missing
                    if schema_key:
                        # Or appropriate default/error
                        ratings[schema_key] = 0.0
                        ratings[latency_schema_key] = 0.0
                    missing_metrics.append(metric_name)

            else:
                logger.warning(
                    f"[{request_id}] Metric result not found in DB for: {metric_name}"
                )
                missing_metrics.append(metric_name)
                # Add placeholders for missing metrics required by OpenAPI spec
                schema_key = metric_name_to_schema_key(metric_name)
                latency_schema_key = f"{schema_key}_latency"
                if schema_key == "size_score":
                    ratings[schema_key] = {
                        "raspberry_pi": 0.0,
                        "jetson_nano": 0.0,
                        "desktop_pc": 0.0,
                        "aws_server": 0.0,
                    }
                elif schema_key == "reviewedness":
                    ratings[
                        schema_key
                    ] = -1.0  # Default if not found (assuming no repo)
                elif schema_key:
                    ratings[schema_key] = 0.0
                if latency_schema_key:
                    ratings[latency_schema_key] = 0.0

        # --- 3. Validate Completeness and Return ---
        # Check if ALL required metrics were actually found (even if default values were added)
        if missing_metrics:
            error_msg = (
                f"Rating incomplete for artifact ID {artifact_id}. Missing metrics: "
                f"{', '.join(sorted(list(set(missing_metrics))))}"
            )
            logger.error(f"[{request_id}] {error_msg}")
            # Return 500 status code as per OpenAPI spec
            return {"statusCode": 500, "body": json.dumps({"error": error_msg})}

        # Ensure dataset_and_code_score exists (mapped from DatasetAvailability)
        if "dataset_and_code_score" not in ratings:
            logger.warning(
                f"[{request_id}] dataset_and_code_score mapping failed, adding default."
            )
            ratings["dataset_and_code_score"] = 0.0
            ratings["dataset_and_code_score_latency"] = 0.0
            # Mark as technically missing
            missing_metrics.append("DatasetAvailability")

        # Final check if essential scores like net_score are present
        if "net_score" not in ratings:
            error_msg = (
                f"Critical error: NetScore is missing for artifact ID {artifact_id}."
            )
            logger.error(f"[{request_id}] {error_msg}")
            return {"statusCode": 500, "body": json.dumps({"error": error_msg})}

        total_time = time.time() - start_time
        logger.info(
            f"[{request_id}] Successfully retrieved ratings for ID {artifact_id}. "
            f"Total time: {total_time:.2f}s"
        )
        # Return the complete ratings dictionary
        return {"statusCode": 200, "body": json.dumps(ratings)}

    except Exception as e:
        logger.error(
            f"[{request_id}] Error fetching ratings for artifact ID "
            f"{artifact_id_str}: {e}",
            exc_info=True,
        )
        return {
            "statusCode": 500,
            "body": json.dumps({"error": "Internal server error retrieving ratings"}),
        }
    finally:
        if "conn" in locals() and conn:
            try:
                conn.close()
            except Exception as e:
                logger.error(f"Error closing database connection: {e}", exc_info=True)
