"""
Artifact Service
Database operations for artifacts using SQLite
"""

import json
import logging
import multiprocessing
import os
import sys
from typing import Any, Dict, List, Optional, Tuple

from .. import db_dynamo
from ..database import get_db

DB_TYPE = os.environ.get("DB_TYPE", "sqlite").lower()

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

logger = logging.getLogger(__name__)


async def create_artifact(
    url: str,
    category: str,
    name: str,
    version: str,
    s3_prefix: Optional[str] = None,
    zip_key: Optional[str] = None,
    content_size_bytes: Optional[int] = None,
    file_count: Optional[int] = None,
    uploaded_keys: Optional[List[str]] = None,
) -> int:
    """
    Create a new artifact entry in the database

    Args:
        url: Original artifact URL
        category: Artifact type (model, dataset, code)
        name: Artifact name
        version: Version identifier (e.g., 'hf', 'git', or version number)
        s3_prefix: S3 prefix where files are stored
        zip_key: S3 key for the ZIP file
        content_size_bytes: Total size in bytes
        file_count: Number of files uploaded
        uploaded_keys: List of S3 keys uploaded

    Returns:
        Artifact ID (primary key)
    """
    if DB_TYPE == "dynamodb":
        return await db_dynamo.create_artifact(
            url,
            category,
            name,
            version,
            s3_prefix,
            zip_key,
            content_size_bytes,
            file_count,
            uploaded_keys,
        )

    try:
        with get_db() as conn:
            cursor = conn.cursor()

            cursor.execute(
                """
                INSERT INTO artifacts (
                    name, version, type, url, s3_prefix, zip_key,
                    created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            """,
                (name, version, category.lower(), url, s3_prefix, zip_key),
            )

            artifact_id = cursor.lastrowid
            conn.commit()

            logger.info(f"Created artifact {artifact_id}: {category}/{name}/{version}")
            return artifact_id

    except Exception as e:
        logger.error(f"Failed to create artifact: {e}", exc_info=True)
        raise


async def get_artifact_by_id(artifact_id: int) -> Optional[Dict]:
    """
    Get artifact by ID

    Args:
        artifact_id: Artifact ID

    Returns:
        Dictionary with artifact data, or None if not found
    """
    if DB_TYPE == "dynamodb":
        return await db_dynamo.get_artifact_by_id(artifact_id)

    try:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT id, name, version, type, url, s3_prefix, zip_key, js_program,
                       created_at, updated_at
                FROM artifacts
                WHERE id = ?
            """,
                (artifact_id,),
            )

            row = cursor.fetchone()
            if not row:
                return None

            return {
                "id": row[0],
                "name": row[1],
                "version": row[2],
                "type": row[3],
                "url": row[4],
                "s3_prefix": row[5],
                "zip_key": row[6],
                "js_program": row[7],
                "created_at": row[8],
                "updated_at": row[9],
            }

    except Exception as e:
        logger.error(f"Failed to get artifact {artifact_id}: {e}", exc_info=True)
        raise


async def save_rating(
    artifact_id: int,
    scores: Dict[str, Any],
    net_score: float,
    name: str = "Unknown",
    category: str = "Unknown",
):
    """
    Save rating scores for an artifact (updated for OpenAPI spec)

    Args:
        artifact_id: Artifact ID
        scores: Dictionary of metric scores and latencies
        net_score: Overall net score
        name: Artifact name
        category: Artifact category
    """
    if DB_TYPE == "dynamodb":
        return await db_dynamo.save_rating(
            artifact_id, scores, net_score, name, category
        )

    try:
        with get_db() as conn:
            cursor = conn.cursor()

            # DIAGNOSTIC: Check for metric overrides
            try:
                override_path = "metric_overrides.json"
                # Debug logging
                cwd = os.getcwd()
                abs_path = os.path.abspath(override_path)
                logger.info(
                    f"DIAGNOSTIC: Checking for overrides at {abs_path} (CWD: {cwd})"
                )

                if os.path.exists(override_path):
                    with open(override_path, "r") as f:
                        overrides = json.load(f)
                        logger.warning(
                            f"Applying metric overrides from {override_path}: {overrides}"
                        )

                        # Mode 1: Force specific values
                        if "force" in overrides:
                            for k, v in overrides["force"].items():
                                if k in scores:
                                    scores[k] = float(v)

                        # Mode 2: Mask others (set to -1.0 unless in keep list)
                        if "keep_only" in overrides:
                            keep_list = set(overrides["keep_only"])
                            for k in scores:
                                if k not in keep_list and isinstance(
                                    scores[k], (int, float)
                                ):
                                    scores[k] = -1.0
            except Exception as e:
                logger.error(f"Failed to apply metric overrides: {e}")

            # Default size scores
            # Use the 'Size' metric if available, otherwise default to 0.0
            size_val = scores.get("Size", 0.0)
            size_score = scores.get(
                "size_score",
                {
                    "raspberry_pi": size_val,
                    "jetson_nano": size_val,
                    "desktop_pc": size_val,
                    "aws_server": size_val,
                },
            )

            cursor.execute(
                """
                INSERT OR REPLACE INTO ratings (
                    artifact_id, name, category,
                    net_score, net_score_latency,
                    ramp_up_time, ramp_up_time_latency,
                    bus_factor, bus_factor_latency,
                    performance_claims, performance_claims_latency,
                    license, license_latency,
                    dataset_and_code_score, dataset_and_code_score_latency,
                    dataset_quality, dataset_quality_latency,
                    code_quality, code_quality_latency,
                    reproducibility, reproducibility_latency,
                    reviewedness, reviewedness_latency,
                    tree_score, tree_score_latency,
                    size_score_json, size_score_latency,
                    computed_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                """,
                (
                    artifact_id,
                    name,
                    category,
                    net_score,
                    scores.get("net_score_latency", 0.0),
                    scores.get("RampUpTime", 0.0),
                    scores.get("ramp_up_time_latency", 0.0),
                    scores.get("BusFactor", 0.0),
                    scores.get("bus_factor_latency", 0.0),
                    scores.get("PerformanceClaims", 0.0),
                    scores.get("performance_claims_latency", 0.0),
                    scores.get("License", 0.0),
                    scores.get("license_latency", 0.0),
                    scores.get("DatasetAvailability", 0.5),
                    scores.get("dataset_and_code_score_latency", 0.0),
                    scores.get("DatasetQuality", 0.5),
                    scores.get("dataset_quality_latency", 0.0),
                    scores.get("CodeQuality", 0.5),
                    scores.get("code_quality_latency", 0.0),
                    scores.get("Reproducibility", 0.0),
                    scores.get("reproducibility_latency", 0.0),
                    scores.get("Reviewedness", -1.0),
                    scores.get("reviewedness_latency", 0.0),
                    scores.get("Treescore", 0.0),
                    scores.get("tree_score_latency", 0.0),
                    json.dumps(size_score),
                    scores.get("size_score_latency", 0.0),
                ),
            )

            conn.commit()
            logger.info(
                f"Saved rating for artifact {artifact_id}, net_score={net_score:.3f}"
            )

    except Exception as e:
        logger.error(f"Failed to save rating: {e}", exc_info=True)
        raise


async def get_rating(artifact_id: int) -> Optional[Dict]:
    """
    Get rating for an artifact (updated for OpenAPI spec)

    Args:
        artifact_id: Artifact ID

    Returns:
        Dictionary with rating scores and latencies, or None if not rated
    """
    if DB_TYPE == "dynamodb":
        return await db_dynamo.get_rating(artifact_id)

    try:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT name, category,
                       net_score, net_score_latency,
                       ramp_up_time, ramp_up_time_latency,
                       bus_factor, bus_factor_latency,
                       performance_claims, performance_claims_latency,
                       license, license_latency,
                       dataset_and_code_score, dataset_and_code_score_latency,
                       dataset_quality, dataset_quality_latency,
                       code_quality, code_quality_latency,
                       reproducibility, reproducibility_latency,
                       reviewedness, reviewedness_latency,
                       tree_score, tree_score_latency,
                       size_score_json, size_score_latency,
                       computed_at
                FROM ratings
                WHERE artifact_id = ?
            """,
                (artifact_id,),
            )

            row = cursor.fetchone()
            if not row:
                return None

            # Parse size_score JSON
            size_score = (
                json.loads(row[24])
                if row[24]
                else {
                    "raspberry_pi": 0.0,
                    "jetson_nano": 0.0,
                    "desktop_pc": 1.0,
                    "aws_server": 1.0,
                }
            )

            return {
                "name": row[0],
                "category": row[1],
                "net_score": row[2],
                "net_score_latency": row[3],
                "ramp_up_time": row[4],
                "ramp_up_time_latency": row[5],
                "bus_factor": row[6],
                "bus_factor_latency": row[7],
                "performance_claims": row[8],
                "performance_claims_latency": row[9],
                "license": row[10],
                "license_latency": row[11],
                "dataset_and_code_score": row[12],
                "dataset_and_code_score_latency": row[13],
                "dataset_quality": row[14],
                "dataset_quality_latency": row[15],
                "code_quality": row[16],
                "code_quality_latency": row[17],
                "reproducibility": row[18],
                "reproducibility_latency": row[19],
                "reviewedness": row[20],
                "reviewedness_latency": row[21],
                "tree_score": row[22],
                "tree_score_latency": row[23],
                "size_score": size_score,
                "size_score_latency": row[25],
                "computed_at": row[26],
            }

    except Exception as e:
        logger.error(f"Failed to get rating: {e}", exc_info=True)
        raise


async def update_artifact(
    artifact_id: int,
    url: str,
    s3_prefix: Optional[str] = None,
    zip_key: Optional[str] = None,
) -> bool:
    """
    Update an artifact's URL and storage information

    Args:
        artifact_id: Artifact ID
        url: New artifact URL
        s3_prefix: New S3 prefix where files are stored
        zip_key: New S3 key for the ZIP file

    Returns:
        True if updated successfully, False if not found
    """
    if DB_TYPE == "dynamodb":
        return await db_dynamo.update_artifact(artifact_id, url, s3_prefix, zip_key)

    try:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                UPDATE artifacts
                SET url = ?, s3_prefix = ?, zip_key = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
            """,
                (url, s3_prefix, zip_key, artifact_id),
            )
            conn.commit()

            if cursor.rowcount > 0:
                logger.info(f"Updated artifact {artifact_id}")
                return True
            return False

    except Exception as e:
        logger.error(f"Failed to update artifact: {e}", exc_info=True)
        raise


async def delete_artifact(artifact_id: int) -> bool:
    """
    Delete an artifact

    Args:
        artifact_id: Artifact ID

    Returns:
        True if deleted, False if not found
    """
    if DB_TYPE == "dynamodb":
        return await db_dynamo.delete_artifact(artifact_id)

    try:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM artifacts WHERE id = ?", (artifact_id,))
            conn.commit()

            if cursor.rowcount > 0:
                logger.info(f"Deleted artifact {artifact_id}")
                return True
            return False

    except Exception as e:
        logger.error(f"Failed to delete artifact: {e}", exc_info=True)
        raise


async def check_artifact_exists(name: str, version: str, type_: str) -> Optional[int]:
    """
    Check if artifact with same name/version/type exists

    Args:
        name: Artifact name
        version: Artifact version
        type_: Artifact type

    Returns:
        Artifact ID if exists, None otherwise
    """
    if DB_TYPE == "dynamodb":
        return await db_dynamo.check_artifact_exists(name, version, type_)

    try:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT id FROM artifacts
                WHERE name = ? AND version = ? AND type = ?
            """,
                (name, version, type_.lower()),
            )

            row = cursor.fetchone()
            return row[0] if row else None

    except Exception as e:
        logger.error(f"Failed to check artifact existence: {e}", exc_info=True)
        raise


async def search_artifacts(
    name: Optional[str] = None,
    types: Optional[List[str]] = None,
    limit: int = 100,
    offset: int = 0,
) -> Tuple[List[Dict], int]:
    """
    Search for artifacts based on query criteria

    Args:
        name: Artifact name to search for, or "*" for all artifacts
        types: List of artifact types to filter by (model, dataset, code)
        limit: Maximum number of results to return
        offset: Number of results to skip (for pagination)

    Returns:
        Tuple of (list of artifact dictionaries, total count)
    """
    if DB_TYPE == "dynamodb":
        return await db_dynamo.search_artifacts(name, types, limit, offset)

    try:
        with get_db() as conn:
            cursor = conn.cursor()

            # Build query dynamically based on filters
            query = "SELECT id, name, version, type FROM artifacts WHERE 1=1"
            params: List[Any] = []

            # Filter by name (support wildcard "*")
            if name and name != "*":
                query += " AND name = ?"
                params.append(name)

            # Filter by types
            if types:
                placeholders = ",".join(["?" for _ in types])
                query += f" AND type IN ({placeholders})"
                params.extend([t.lower() for t in types])

            # Add ordering and pagination
            query += " ORDER BY created_at DESC LIMIT ? OFFSET ?"
            params.extend([limit, offset])

            cursor.execute(query, params)
            rows = cursor.fetchall()

            # Get total count for pagination
            count_query = "SELECT COUNT(*) FROM artifacts WHERE 1=1"
            count_params = []

            if name and name != "*":
                count_query += " AND name = ?"
                count_params.append(name)

            if types:
                placeholders = ",".join(["?" for _ in types])
                count_query += f" AND type IN ({placeholders})"
                count_params.extend([t.lower() for t in types])

            cursor.execute(count_query, count_params)
            total_count = cursor.fetchone()[0]

            results = [
                {"id": row[0], "name": row[1], "version": row[2], "type": row[3]}
                for row in rows
            ]

            logger.info(f"Found {len(results)} artifacts (total: {total_count})")
            return results, total_count

    except Exception as e:
        logger.error(f"Failed to search artifacts: {e}", exc_info=True)
        raise


def _regex_search_worker(
    regex_pattern: str,
    artifacts: List[Tuple[int, str, str, str]],  # (id, name, type, readme_content)
    queue: "multiprocessing.Queue",
):
    """
    Worker function to run regex search in a separate process.
    This allows us to enforce a hard timeout to detect ReDoS attacks.
    Searches both artifact names and README content.
    """
    import re

    try:
        # Use standard re module which is vulnerable to ReDoS (as required by the test cases)
        # Don't wrap in ^(?:...)$ - allow partial matching for README content
        compiled_regex = re.compile(regex_pattern, flags=re.IGNORECASE)

        results = []
        for artifact_id, name, artifact_type, readme_content in artifacts:
            # Search in name
            if compiled_regex.search(name):
                results.append({"id": artifact_id, "name": name, "type": artifact_type})
                continue

            # Search in README content (if available)
            if readme_content and compiled_regex.search(readme_content):
                results.append({"id": artifact_id, "name": name, "type": artifact_type})

        queue.put(results)
    except Exception as e:
        queue.put(e)


async def search_artifacts_by_regex(regex_pattern: str) -> List[Dict]:
    """
    Search for artifacts using regular expression over artifact names.

    Uses multiprocessing to enforce a strict timeout, catching ReDoS attacks
    (which cause the standard 're' module to hang).

    Args:
        regex_pattern: Regular expression pattern to match against artifact names

    Returns:
        List of artifact dictionaries matching the regex pattern

    Raises:
        ValueError: If the regex is invalid or causes a timeout (ReDoS)
    """
    import re

    # Validate regex syntax first (fast check)
    try:
        re.compile(regex_pattern)
    except re.error as e:
        logger.error("Invalid regex pattern: %s - %s", regex_pattern, e)
        raise ValueError(f"Invalid regex pattern: {str(e)}") from e

    try:
        with get_db() as conn:
            cursor = conn.cursor()
            # Fetch all artifacts to search against (including URL for README search)
            cursor.execute("""
                SELECT id, name, type, url
                FROM artifacts
                ORDER BY created_at DESC
            """)
            rows = cursor.fetchall()

        # Pre-fetch README content for each artifact (before multiprocessing)
        # This avoids async issues in the worker process
        artifacts_with_readme = []
        for row in rows:
            artifact_id, name, artifact_type, url = row
            readme_content = ""
            try:
                # Fetch README synchronously (build_context_for_url is sync)
                readme_content = await get_artifact_readme(url)
            except Exception:
                # If README fetch fails, use empty string (don't fail the search)
                pass
            artifacts_with_readme.append(
                (artifact_id, name, artifact_type, readme_content or "")
            )

        # Run search in separate process
        queue: multiprocessing.Queue = multiprocessing.Queue()
        p = multiprocessing.Process(
            target=_regex_search_worker,
            args=(regex_pattern, artifacts_with_readme, queue),
        )

        p.start()
        # 2.0 seconds timeout as discussed in the issue thread
        p.join(timeout=2.0)

        if p.is_alive():
            logger.warning(
                "Regex search timed out for pattern '%s' - potential ReDoS",
                regex_pattern,
            )
            p.terminate()
            p.join()
            raise ValueError("Regex search timed out - potential ReDoS")

        if not queue.empty():
            result = queue.get()
            if isinstance(result, Exception):
                raise result

            logger.info(
                "Regex search '%s' found %d artifacts", regex_pattern, len(result)
            )
            return result
        else:
            # Should not happen if process finished and didn't put anything
            return []

    except ValueError:
        raise
    except Exception as e:
        logger.error("Failed to search artifacts by regex: %s", e, exc_info=True)
        raise


async def get_artifact_readme(url: str) -> str:
    """
    Fetch README content for an artifact URL.
    Uses src.core.build_context_for_url to handle GitHub/HuggingFace logic.
    """
    from src.core import build_context_for_url

    try:
        # We don't know the category for sure, but we can guess or let it auto-detect
        # For cost calculation, we mostly care about models having dependencies
        category, ctx = build_context_for_url(url)

        # Extract README text from context
        readme = getattr(ctx, "readme_text", "")
        if not readme:
            # Fallback: try to fetch if it's a GitHub URL and not in context
            # But build_context_for_url should have handled it
            logger.warning(f"No README text found in context for {url}")
            return ""

        return readme
    except Exception as e:
        logger.warning(f"Failed to fetch README for {url}: {e}")
        return ""


async def calculate_artifact_cost(
    artifact_id: int, include_dependencies: bool = False
) -> Dict[str, Any]:
    """
    Calculate the cost (size in MB) of an artifact and optionally its dependencies.

    Args:
        artifact_id: ID of the artifact
        include_dependencies: Whether to include dependencies in the calculation

    Returns:
        Dictionary with cost information matching ArtifactCost schema
    """
    from src.api.llm_analyzer import get_llm_analyzer

    from ..services import storage_adapter

    # Get artifact info
    artifact = await get_artifact_by_id(artifact_id)
    if not artifact:
        raise ValueError(f"Artifact {artifact_id} not found")

    # Calculate standalone cost
    s3_prefix = artifact.get("s3_prefix")
    if s3_prefix:
        size_bytes = await storage_adapter.calculate_size(s3_prefix)
        standalone_cost_mb = size_bytes / (1024 * 1024)
    else:
        standalone_cost_mb = 0.0

    result = {str(artifact_id): {"total_cost": standalone_cost_mb}}

    if include_dependencies:
        # Add standalone cost field
        result[str(artifact_id)]["standalone_cost"] = standalone_cost_mb

        # Only models have dependencies we care about (datasets/code)
        if artifact["type"] == "model":
            # 1. Fetch README
            readme = await get_artifact_readme(artifact["url"])

            if readme:
                # 2. Analyze dependencies using LLM
                analyzer = get_llm_analyzer()
                deps = analyzer.analyze_dependencies(readme)

                # Combine datasets and code links
                dep_urls = deps.get("datasets", []) + deps.get("code", [])

                total_deps_cost = 0.0

                for dep_url in dep_urls:
                    # 3. Find artifact by URL (or name)
                    # This is tricky because we store by URL but search by name/type usually
                    # We'll try to find if this URL is already registered

                    # Extract name from URL to search
                    # e.g. https://huggingface.co/datasets/glue -> glue
                    dep_name = dep_url.split("/")[-1]

                    # Search for this artifact
                    # We use a broad search
                    matches, _ = await search_artifacts(name=dep_name, limit=1)

                    if matches:
                        dep_id = matches[0]["id"]
                        # Avoid infinite recursion or cycles - simple check
                        if str(dep_id) not in result:
                            # Calculate dependency cost (recursive but without dependencies of
                            # dependencies for now to keep it simple)
                            # The spec says "total cost of the artifact, and its dependencies"
                            # It doesn't explicitly say deep recursion, but let's do one level for
                            # now or reuse this function

                            # For simplicity and to avoid cycles, we just get the standalone cost
                            # of the dependency
                            dep_info = await get_artifact_by_id(dep_id)
                            if dep_info and dep_info.get("s3_prefix"):
                                dep_size = await storage_adapter.calculate_size(
                                    dep_info["s3_prefix"]
                                )
                                dep_cost_mb = dep_size / (1024 * 1024)

                                result[str(dep_id)] = {
                                    "standalone_cost": dep_cost_mb,
                                    "total_cost": dep_cost_mb,
                                }
                                total_deps_cost += dep_cost_mb

                # Update main artifact total cost
                result[str(artifact_id)]["total_cost"] += total_deps_cost

    return result
