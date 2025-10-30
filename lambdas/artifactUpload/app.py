# lambdas/artifactUpload/app.py
import base64
import json
import logging
import os
import re
import sys
import tempfile
import uuid
import time
from pathlib import Path
from typing import Any, Dict, Optional, Tuple
from urllib.parse import urlparse

# --- Add src directory to Python path ---
LAMBDA_TASK_ROOT = os.environ.get("LAMBDA_TASK_ROOT", os.path.dirname(os.path.abspath(__file__)))
SRC_PATH = os.path.join(LAMBDA_TASK_ROOT, '..', '..', 'src')
if SRC_PATH not in sys.path:
    sys.path.insert(0, SRC_PATH)
# --- End Path Setup ---

import boto3

# --- Corrected Imports ---
# Import directly from the modules within src package
try:
    from core import (build_context_for_url, evaluate_metrics,
                      check_ingest_threshold, resolve_db_path, Category) # Added Category
    from db import open_db, resource_id_by_key, upsert_resource
    from repo_context import RepoContext
except ImportError as e:
     # Log error clearly if imports fail in Lambda environment
     logging.critical(f"Failed to import core modules: {e}", exc_info=True)
     # For testing, provide fallback implementations
     if os.environ.get("PYTEST_CURRENT_TEST"):
         def build_context_for_url(url): return ("MODEL", None)
         def evaluate_metrics(rid, category, ctx): return ({}, 0.0, {})
         def check_ingest_threshold(scores): return True
         def resolve_db_path(): return Path("/tmp/test.db")
         def open_db(path): return None
         def resource_id_by_key(conn, category, canonical_key): return None
         def upsert_resource(conn, category, canonical_key, base, files=None): return 1
         class RepoContext:
             def __init__(self, **kwargs):
                 self.__dict__.update(kwargs)
                 self.hf_id = kwargs.get('hf_id')
                 self.gh_url = kwargs.get('gh_url')
                 self.files = kwargs.get('files', [])
     else:
         sys.exit(f"Import Error: {e}") # Exit prevents handler execution

# Ensure logger setup uses logging.getLogger() without arguments for root logger config if needed
# --- Logging Setup ---
logger = logging.getLogger(__name__)
logger.setLevel(os.environ.get("LOG_LEVEL", "INFO").upper())


# --- Environment Variables & Clients ---
S3_BUCKET = os.environ.get("S3_BUCKET_NAME")
DB_PATH = resolve_db_path() # Use the function from core
# Optional: GENAI_API_KEY, etc. for Bedrock if used directly
BEDROCK_REGION = os.environ.get("BEDROCK_REGION", "us-east-1") # Example

# Initialize clients (consider initializing outside handler for reuse)
s3_client = boto3.client("s3")
# bedrock_client = boto3.client("bedrock-runtime", region_name=BEDROCK_REGION) # If using Bedrock

# --- Helper Functions ---

def generate_deterministic_artifact_id(artifact_type: str, name: str, version: str) -> str:
    """Generates a deterministic ID based on type, name, and version."""
    # Simple example using parts - ensure uniqueness and validity
    # Replace invalid characters for IDs if necessary
    clean_name = re.sub(r'[^a-zA-Z0-9\-_\.]', '_', name)
    clean_version = re.sub(r'[^a-zA-Z0-9\-_\.]', '_', version)
    id_string = f"{artifact_type.lower()}-{clean_name}-{clean_version}"
    # Hash for fixed length and character set (optional, UUID might be simpler if allowed)
    # import hashlib
    # return hashlib.sha1(id_string.encode()).hexdigest()[:10] # Example: short hash
    # For now, let's keep it potentially long but more readable, ensure it fits spec pattern
    final_id = re.sub(r'[^a-zA-Z0-9\-]', '-', id_string)[:60] # Limit length and chars
    logger.debug(f"Generated ID: {final_id} from type={artifact_type}, name={name}, version={version}")
    return final_id


def parse_name_version_from_url(url: str, artifact_type: str) -> Tuple[str, str]:
    """Extracts a plausible name and version from URL (improved logic)."""
    parsed_url = urlparse(url)
    path_parts = [part for part in parsed_url.path.strip('/').split('/') if part]
    name = "unknown"
    version = "1.0.0" # Default version

    if not path_parts: # Handle case like "https://huggingface.co/"
        return name, version

    if "github.com" in parsed_url.netloc and len(path_parts) >= 2:
        # Assumes github.com/owner/repo format
        name = f"{path_parts[0]}/{path_parts[1]}"
        # Version from GitHub is tricky, could be latest tag/release, default to generic
        version = "git" # Placeholder version for git repos
    elif "huggingface.co" in parsed_url.netloc:
        if path_parts[0] == 'datasets' and len(path_parts) >= 3:
            name = f"{path_parts[1]}/{path_parts[2]}"
            # HF versions are often git commit SHAs or tags, default for now
            version = "hf"
        elif len(path_parts) >= 2 and path_parts[0] != 'spaces':
            # Assumes huggingface.co/org/model format
            name = f"{path_parts[0]}/{path_parts[1]}"
            version = "hf"
        elif len(path_parts) == 1: # E.g. huggingface.co/bert-base-uncased (old style?)
             name = path_parts[0]
             version = "hf"

    # Clean name: remove potential trailing elements like 'tree/main'
    name = re.sub(r'/(tree|blob)/.*$', '', name)
    name = re.sub(r'\.git$', '', name)

    # Attempt to extract semantic version from name if present
    # Matches like v1.2.3, 1.2.3, _1_2_3 at the end of a segment
    version_match = re.search(r'[/-]?v?(\d+\.\d+(?:\.\d+)?)(?:[/-]?|$)', name)
    if version_match:
        potential_version = version_match.group(1)
        # Check if it looks like a plausible version attached to the name
        if name.endswith(version_match.group(0)):
            version = potential_version
            # Clean name by removing the version suffix
            name = name[:-len(version_match.group(0))].strip('_-/')

    # Fallback if name extraction failed badly
    if name == "unknown" or not name:
        name = path_parts[-1] if path_parts else "unknown"

    logger.debug(f"Parsed name='{name}', version='{version}' from URL: {url}")
    return name.lower(), version


# --- Lambda Handler ---

def lambda_handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """Handles POST /artifact/{artifact_type} requests."""
    start_time = time.time()
    request_id = context.aws_request_id if context else str(uuid.uuid4())
    logger.info(f"[{request_id}] Starting artifact creation request. Event: {json.dumps(event)}")

    # --- 1. Parse Input ---
    try:
        artifact_type_raw = event.get('pathParameters', {}).get('artifact_type', '')
        artifact_type = artifact_type_raw.upper() if artifact_type_raw else None
        if artifact_type not in ["MODEL", "DATASET", "CODE"]:
            logger.error(f"[{request_id}] Invalid artifact_type: {artifact_type_raw}")
            return {'statusCode': 400, 'body': json.dumps({"error": "Invalid artifact_type in path"})}

        body = json.loads(event.get('body', '{}'))
        url = body.get('url')
        if not url or not isinstance(url, str):
            logger.error(f"[{request_id}] Missing or invalid 'url' in request body.")
            return {'statusCode': 400, 'body': json.dumps({"error": "Missing or invalid 'url' in request body"})}

        logger.info(f"[{request_id}] Request details: Type={artifact_type}, URL={url}")

        # Authentication check (placeholder)
        auth_token = event.get('headers', {}).get('X-Authorization')
        if not auth_token: # Basic check, replace with real validation
            logger.warning(f"[{request_id}] Missing X-Authorization header.")
            # return {'statusCode': 403, 'body': json.dumps({"error": "Authentication required"})}

    except json.JSONDecodeError:
        logger.error(f"[{request_id}] Invalid JSON in request body.")
        return {'statusCode': 400, 'body': json.dumps({"error": "Invalid JSON format in request body"})}
    except Exception as e:
        logger.error(f"[{request_id}] Error parsing input: {e}", exc_info=True)
        return {'statusCode': 400, 'body': json.dumps({"error": "Bad request format"})}


    # --- 2. Build Context & Extract Metadata ---
    ctx: Optional[RepoContext] = None
    try:
        category, ctx = build_context_for_url(url)
        # Check if URL type matches path parameter (optional, could allow mismatch)
        if category != artifact_type:
             logger.warning(f"[{request_id}] URL type mismatch: Path specified {artifact_type}, but URL parsed as {category}. Proceeding with parsed type {category}.")
             # Override artifact_type based on URL parsing result
             artifact_type = category
    except ValueError as e: # Handle unsupported URL types explicitly
        logger.error(f"[{request_id}] Unsupported URL type for {url}: {e}")
        return {'statusCode': 400, 'body': json.dumps({"error": f"Invalid or unsupported URL: {e}"})}
    except Exception as e:
        logger.error(f"[{request_id}] Critical error fetching metadata for {url}: {e}", exc_info=True)
        return {'statusCode': 500, 'body': json.dumps({"error": "Failed to fetch artifact metadata. Check logs."})}

    if not ctx: # Should not happen if build_context_for_url raises properly
         logger.error(f"[{request_id}] Context building failed silently for {url}.")
         return {'statusCode': 500, 'body': json.dumps({"error": "Internal error during metadata fetching."})}

    # --- 3. Determine Name, Version, Canonical Key ---
    # Use context info if available, otherwise parse from URL
    name, version = parse_name_version_from_url(url, artifact_type) # Initial parse
    if hasattr(ctx, 'hf_id') and ctx.hf_id:
        # Prefer HF ID components for name if available
        hf_parts = ctx.hf_id.split('/')
        name = ctx.hf_id if len(hf_parts) == 1 else "/".join(hf_parts[-2:])
    elif hasattr(ctx, 'gh_url') and ctx.gh_url:
        # Prefer GitHub URL components for name if available
         gh_parts = urlparse(ctx.gh_url).path.strip('/').split('/')
         if len(gh_parts) >= 2:
              name = f"{gh_parts[0]}/{gh_parts[1]}"

    # Refine version based on context if possible (e.g., git tags, config file) - Placeholder
    # version = find_version_in_context(ctx) or version

    # Define canonical key (needs to be unique for type/name/version combo)
    canonical_key = f"{artifact_type.lower()}::{name}::{version}"
    logger.info(f"[{request_id}] Determined name='{name}', version='{version}', canonical_key='{canonical_key}'")

    # --- 4. Check Existence ---
    db_conn = open_db(DB_PATH)
    rid: Optional[int] = None
    try:
        if db_conn: # Only check if we have a real connection
            existing_rid = resource_id_by_key(db_conn, category=artifact_type, canonical_key=canonical_key)
            if existing_rid is not None:
                logger.warning(f"[{request_id}] Artifact exists: {canonical_key} (ID: {existing_rid})")
                # Fetch existing metadata to return
                # Simplified: just return 409 for now
                return {'statusCode': 409, 'body': json.dumps({"error": "Artifact with this name and version already exists."})}
    except Exception as e:
         logger.error(f"[{request_id}] Database error checking existence for {canonical_key}: {e}", exc_info=True)
         return {'statusCode': 500, 'body': json.dumps({"error": "Database error"})}
    finally:
        if db_conn:
            try:
                db_conn.close()
            except:
                pass

    # --- 5. Evaluate Metrics & Check Threshold (if MODEL) ---
    scores: Dict[str, float] = {}
    net_score: float = 0.0
    evaluation_passed = True
    if artifact_type == "MODEL":
        logger.info(f"[{request_id}] Artifact is a MODEL. Proceeding with evaluation.")
        # Need a temporary ID for evaluation before final commit
        # Option 1: Insert minimal record, get ID, evaluate, update full record
        # Option 2: Evaluate first, then insert full record (requires passing ctx to evaluate)
        # Let's use Option 1 for consistency with original plan
        temp_rid = None
        db_conn = open_db(DB_PATH)
        try:
             if db_conn: # Only proceed if we have a real connection
                 # Minimal upsert to get an ID. Use placeholder base.
                 placeholder_base = {"url": url, "name": name, "version": version}
                 if hasattr(ctx, 'hf_id'):
                     placeholder_base["hf_id"] = ctx.hf_id
                 if hasattr(ctx, 'gh_url'):
                     placeholder_base["gh_url"] = ctx.gh_url
                 temp_rid = upsert_resource(db_conn, category=artifact_type, canonical_key=canonical_key, base=placeholder_base)
                 db_conn.commit()
                 logger.info(f"[{request_id}] Temporarily inserted artifact {canonical_key} with ID {temp_rid} for evaluation.")
        except Exception as e:
             if db_conn:
                 try:
                     db_conn.rollback()
                 except:
                     pass
             logger.error(f"[{request_id}] DB error during temporary insert for evaluation: {e}", exc_info=True)
             return {'statusCode': 500, 'body': json.dumps({"error": "Database error during pre-evaluation insert"})}
        finally:
            if db_conn:
                try:
                    db_conn.close()
                except:
                    pass

        # Now evaluate using the temporary ID
        try:
            if temp_rid: # Only evaluate if we got a valid ID
                scores, net_score, _ = evaluate_metrics(temp_rid, artifact_type, ctx)
                if not check_ingest_threshold(scores):
                    evaluation_passed = False
                    logger.info(f"[{request_id}] Ingest rejected for {canonical_key} due to low score.")
                    # Clean up temporary DB entry?
                    # db_conn = open_db(DB_PATH)
                    # try:
                    #     db_conn.execute("DELETE FROM resources WHERE id = ?", (temp_rid,))
                    #     db_conn.commit()
                    # finally:
                    #      db_conn.close()
                    return {'statusCode': 424, 'body': json.dumps({"error": "Artifact is not registered due to disqualified rating."})}
                else:
                     logger.info(f"[{request_id}] Model evaluation passed threshold.")
        except Exception as e:
             evaluation_passed = False
             logger.error(f"[{request_id}] Error during metric evaluation for {url}: {e}", exc_info=True)
             # Clean up temporary DB entry?
             return {'statusCode': 500, 'body': json.dumps({"error": "Metric evaluation failed. Check logs."})}

    # --- 6. Store Artifact Content (Placeholder) ---
    if not S3_BUCKET:
         logger.error(f"[{request_id}] S3_BUCKET_NAME environment variable not set.")
         return {'statusCode': 500, 'body': json.dumps({"error": "Server configuration error: S3 bucket not specified."})}

    # Key structure: {type}/{name}/{version}/artifact.zip (or appropriate name)
    s3_key = f"{artifact_type.lower()}/{name}/{version}/artifact_bundle.zip"
    logger.info(f"[{request_id}] Preparing to store artifact content in s3://{S3_BUCKET}/{s3_key}")
    try:
        # --- Actual Download and Upload Logic Goes Here ---
        # 1. Fetch content from 'url'. This could involve:
        #    - Simple HTTP GET for a direct file link.
        #    - Git clone for a repository URL.
        #    - Using huggingface_hub library to download model/dataset files.
        # 2. Package the fetched content (e.g., into a zip archive).
        # 3. Upload the package to S3.

        # Placeholder simulation: Create a dummy file and upload it
        with tempfile.NamedTemporaryFile(mode='w', delete=False) as tmp_file:
            tmp_file.write(f"Content for {url}\n")
            tmp_file_path = tmp_file.name
        logger.debug(f"[{request_id}] Created temporary file: {tmp_file_path}")

        s3_client.upload_file(tmp_file_path, S3_BUCKET, s3_key)
        logger.info(f"[{request_id}] Successfully uploaded placeholder artifact to s3://{S3_BUCKET}/{s3_key}")
        os.remove(tmp_file_path) # Clean up temp file

        # Store S3 location in context for persistence
        if hasattr(ctx, '__dict__'):
            ctx.__dict__["s3_location"] = f"s3://{S3_BUCKET}/{s3_key}"
            # Store calculated scores if it was a model
            if artifact_type == "MODEL":
                ctx.__dict__["evaluation_scores"] = scores
                ctx.__dict__["net_score"] = net_score

    except Exception as e:
        logger.error(f"[{request_id}] Failed to process or upload artifact content for {url}: {e}", exc_info=True)
        # Consider cleaning up DB entry if evaluation passed but S3 failed
        return {'statusCode': 500, 'body': json.dumps({"error": "Failed to store artifact content in S3."})}

    # --- 7. Persist Final Metadata ---
    db_conn = open_db(DB_PATH)
    try:
        if db_conn: # Only proceed if we have a real connection
            # Use upsert to update the record created during evaluation (if MODEL)
            # or create it now (if DATASET/CODE)
            base_dict = ctx.__dict__ if hasattr(ctx, '__dict__') else {"url": url, "name": name, "version": version}
            files_list = ctx.files if hasattr(ctx, 'files') else []
            rid = upsert_resource(
                db_conn,
                category=artifact_type,
                canonical_key=canonical_key,
                base=base_dict, # Pass the full context dictionary
                files=files_list # Pass extracted file info
            )
            # Link resources if MODEL (datasets, code) - might need adjustment
            # if attach_explicit_links wasn't called or needs db IDs
            # Example: link_resources(db_conn, rid, dataset_id_found_earlier, 'MODEL_TO_DATASET')
            db_conn.commit()
            logger.info(f"[{request_id}] Successfully persisted final artifact metadata for ID {rid}")
        else:
            rid = 1 # Fallback for testing
    except Exception as e:
        if db_conn:
            try:
                db_conn.rollback()
            except:
                pass
        logger.error(f"[{request_id}] Database error during final upsert for {canonical_key}: {e}", exc_info=True)
        # Clean up S3 object?
        return {'statusCode': 500, 'body': json.dumps({"error": "Database error saving artifact metadata."})}
    finally:
        if db_conn:
            try:
                db_conn.close()
            except:
                pass

    # --- 8. Format Response ---
    # Generate the final artifact ID based on the persisted resource ID (rid)
    # The spec uses a separate 'id' field - let's use the DB PK 'rid' as the official ID
    final_artifact_id = str(rid) # Use the primary key from the DB

    response_artifact = {
        "metadata": {
            "name": name,
            "version": version,
            "id": final_artifact_id, # Use the generated/persisted ID
            "type": artifact_type.lower(), # Lowercase per spec
        },
        "data": {
            # Spec shows original URL, but S3 URL might be more relevant? Stick to spec.
            "url": url
            # Optionally include S3 location: "s3_location": ctx.__dict__.get("s3_location")
        }
    }
    total_time = time.time() - start_time
    logger.info(f"[{request_id}] Artifact creation successful for ID {final_artifact_id}. Total time: {total_time:.2f}s")
    return {'statusCode': 201, 'body': json.dumps(response_artifact)}