"""SQLite-based database operations for artifact metadata (Phase 1 compatibility)."""

from __future__ import annotations

import json
import logging
import os
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# Database configuration
DB_DIR = os.environ.get("DB_DIR", "./data")
DB_PATH = os.path.join(DB_DIR, "phase1_resources.db")

# Lazy initialization
_db_initialized = False


def _get_db_path() -> str:
    """Get the database file path and ensure directory exists."""
    Path(DB_DIR).mkdir(parents=True, exist_ok=True)
    return DB_PATH


def _init_db():
    """Initialize the database schema if needed."""
    global _db_initialized
    if _db_initialized:
        return

    db_path = _get_db_path()
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    # Resources table (replaces DynamoDB table)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS resources (
            resource_id INTEGER PRIMARY KEY,
            canonical_key TEXT UNIQUE NOT NULL,
            category TEXT NOT NULL,
            url TEXT,
            s3_bucket TEXT,
            s3_prefix TEXT,
            name TEXT,
            version TEXT,
            pending_upload INTEGER DEFAULT 0,
            content_size_bytes INTEGER,
            file_count INTEGER,
            is_github INTEGER DEFAULT 0,
            is_huggingface INTEGER DEFAULT 0,
            uploaded_keys TEXT,
            zip_key TEXT,
            zip_status TEXT,
            files TEXT,
            aux TEXT
        )
    """)

    # Metrics table (replaces metric_data map in DynamoDB)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS metrics (
            resource_id INTEGER NOT NULL,
            metric_name TEXT NOT NULL,
            value REAL NOT NULL,
            latency_ms INTEGER,
            aux TEXT,
            metric_version TEXT,
            input_fingerprint TEXT,
            PRIMARY KEY (resource_id, metric_name),
            FOREIGN KEY (resource_id) REFERENCES resources(resource_id) ON DELETE CASCADE
        )
    """)

    # Counter table for auto-increment
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS counters (
            name TEXT PRIMARY KEY,
            value INTEGER NOT NULL DEFAULT 0
        )
    """)
    cursor.execute(
        "INSERT OR IGNORE INTO counters (name, value) VALUES ('resource_id', 0)"
    )

    conn.commit()
    conn.close()
    _db_initialized = True
    logger.info("Phase 1 database initialized at %s", db_path)


def _get_connection():
    """Get a database connection."""
    _init_db()
    conn = sqlite3.connect(_get_db_path())
    conn.row_factory = sqlite3.Row
    return conn


# For backwards compatibility
def table():
    """Compatibility function - not needed for SQLite."""
    return None


def convert_decimals(obj: Any) -> Any:
    """Compatibility function - SQLite doesn't use Decimal types."""
    return obj


def python_to_dynamodb(obj: Any) -> Any:
    """Compatibility function - no conversion needed for SQLite."""
    return obj


def upsert_resource(
    conn: Any, category: str, canonical_key: str, base: Dict[str, Any], files: List[Any]
) -> int:
    """
    Insert or update resource metadata in SQLite.
    Returns resource_id (auto-incremented).

    Args:
        conn: Ignored (for API compatibility)
        category: Resource category (MODEL, DATASET, CODE)
        canonical_key: Unique identifier
        base: Dictionary with resource metadata
        files: List of file metadata
    """
    db_conn = _get_connection()
    cursor = db_conn.cursor()

    try:
        # Check if resource exists by canonical_key
        cursor.execute(
            "SELECT resource_id FROM resources WHERE canonical_key = ?",
            (canonical_key,),
        )
        existing = cursor.fetchone()

        if existing:
            # Update existing
            resource_id = existing["resource_id"]
            logger.info("Updating existing resource_id=%s", resource_id)
        else:
            # Create new with auto-increment ID
            cursor.execute(
                "UPDATE counters SET value = value + 1 WHERE name = 'resource_id'"
            )
            cursor.execute("SELECT value FROM counters WHERE name = 'resource_id'")
            resource_id = cursor.fetchone()["value"]
            logger.info("Creating new resource_id=%s", resource_id)

        # Prepare files data as JSON
        files_data = []
        for f in files:

            def _get(obj: Any, key: str, default: Any = None) -> Any:
                if isinstance(obj, dict):
                    return obj.get(key, default)
                return getattr(obj, key, default)

            path = _get(f, "path")
            if path:
                files_data.append(
                    {
                        "path": str(path),
                        "ext": _get(f, "ext"),
                        "size_bytes": int(_get(f, "size_bytes", 0) or 0),
                    }
                )

        # Prepare values for INSERT/UPDATE
        url = base.get("url")
        s3_bucket = base.get("s3_bucket")
        s3_prefix = base.get("s3_prefix")
        name = base.get("name")
        version = base.get("version")
        pending_upload = 1 if base.get("pending_upload") else 0
        content_size_bytes = base.get("content_size_bytes")
        file_count = base.get("file_count")
        is_github = 1 if base.get("is_github") else 0
        is_huggingface = 1 if base.get("is_huggingface") else 0
        uploaded_keys = json.dumps(base.get("uploaded_keys", []))
        zip_key = base.get("zip_key")
        zip_status = base.get("zip_status")
        files_json = json.dumps(files_data)
        aux = json.dumps(base.get("aux", {}))

        # INSERT OR REPLACE
        cursor.execute(
            """
            INSERT OR REPLACE INTO resources (
                resource_id, canonical_key, category, url, s3_bucket, s3_prefix,
                name, version, pending_upload, content_size_bytes, file_count,
                is_github, is_huggingface, uploaded_keys, zip_key, zip_status,
                files, aux
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
            (
                resource_id,
                canonical_key,
                category,
                url,
                s3_bucket,
                s3_prefix,
                name,
                version,
                pending_upload,
                content_size_bytes,
                file_count,
                is_github,
                is_huggingface,
                uploaded_keys,
                zip_key,
                zip_status,
                files_json,
                aux,
            ),
        )

        db_conn.commit()
        logger.info("Upserted resource_id=%s to SQLite", resource_id)

        return resource_id

    except Exception as e:
        logger.error("Error in upsert_resource: %s", e)
        db_conn.rollback()
        raise
    finally:
        db_conn.close()


def upsert_metric(
    conn: Any,
    resource_id: int,
    metric_name: str,
    value: float,
    latency_ms: int,
    aux: Dict[str, Any],
    metric_version: str,
    input_fingerprint_parts: List[str],
) -> None:
    """Store metric data in SQLite."""
    db_conn = _get_connection()
    cursor = db_conn.cursor()

    try:
        aux_json = json.dumps(aux)
        fingerprint = "::".join(input_fingerprint_parts)

        cursor.execute(
            """
            INSERT OR REPLACE INTO metrics (
                resource_id, metric_name, value, latency_ms, aux,
                metric_version, input_fingerprint
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
            (
                resource_id,
                metric_name,
                value,
                latency_ms,
                aux_json,
                metric_version,
                fingerprint,
            ),
        )

        db_conn.commit()
        logger.debug("Stored metric %s for resource_id=%s", metric_name, resource_id)

    except Exception as e:
        logger.error("Error in upsert_metric: %s", e)
        db_conn.rollback()
        raise
    finally:
        db_conn.close()


def get_resource_by_id(resource_id: int) -> Optional[Dict[str, Any]]:
    """Retrieve resource by ID."""
    db_conn = None
    try:
        db_conn = _get_connection()
        cursor = db_conn.cursor()

        cursor.execute("SELECT * FROM resources WHERE resource_id = ?", (resource_id,))
        row = cursor.fetchone()

        if not row:
            return None

        # Convert SQLite Row to dict
        result = dict(row)

        # Parse JSON fields
        if result.get("files"):
            result["files"] = json.loads(result["files"])
        if result.get("uploaded_keys"):
            result["uploaded_keys"] = json.loads(result["uploaded_keys"])
        if result.get("aux"):
            result["aux"] = json.loads(result["aux"])

        # Convert boolean integers back to bool
        result["is_github"] = bool(result.get("is_github"))
        result["is_huggingface"] = bool(result.get("is_huggingface"))
        result["pending_upload"] = bool(result.get("pending_upload"))

        # Get metrics for this resource
        cursor.execute("SELECT * FROM metrics WHERE resource_id = ?", (resource_id,))
        metric_rows = cursor.fetchall()

        result["metric_data"] = {}
        for metric_row in metric_rows:
            metric_dict = dict(metric_row)
            metric_name = metric_dict["metric_name"]
            result["metric_data"][metric_name] = {
                "value": metric_dict["value"],
                "latency_ms": metric_dict["latency_ms"],
                "aux": json.loads(metric_dict["aux"]) if metric_dict.get("aux") else {},
                "metric_version": metric_dict["metric_version"],
                "input_fingerprint": metric_dict["input_fingerprint"],
            }

        return result

    except Exception as e:
        logger.error("Error in get_resource_by_id: %s", e)
        return None
    finally:
        if db_conn:
            db_conn.close()


def get_resource_by_canonical_key(canonical_key: str) -> Optional[Dict[str, Any]]:
    """Retrieve resource by canonical key."""
    db_conn = _get_connection()
    cursor = db_conn.cursor()

    try:
        cursor.execute(
            "SELECT resource_id FROM resources WHERE canonical_key = ?",
            (canonical_key,),
        )
        row = cursor.fetchone()

        if not row:
            return None

        # Use the same conversion logic
        resource_id = row["resource_id"]
        return get_resource_by_id(resource_id)

    except Exception as e:
        logger.error("Error in get_resource_by_canonical_key: %s", e)
        return None
    finally:
        db_conn.close()


def delete_resource(resource_id: int) -> None:
    """Delete resource and its metrics."""
    db_conn = _get_connection()
    cursor = db_conn.cursor()

    try:
        cursor.execute("DELETE FROM metrics WHERE resource_id = ?", (resource_id,))
        cursor.execute("DELETE FROM resources WHERE resource_id = ?", (resource_id,))
        db_conn.commit()
        logger.info("Deleted resource_id=%s", resource_id)
    except Exception as e:
        logger.error("Error deleting resource: %s", e)
        db_conn.rollback()
        raise
    finally:
        db_conn.close()


def query_resources(filters: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Query resources with optional filters."""
    db_conn = None
    try:
        db_conn = _get_connection()
        cursor = db_conn.cursor()

        query = "SELECT resource_id FROM resources"
        params = []

        if filters:
            conditions = []
            if "category" in filters:
                conditions.append("category = ?")
                params.append(filters["category"])
            if "name" in filters:
                conditions.append("name = ?")
                params.append(filters["name"])

            if conditions:
                query += " WHERE " + " AND ".join(conditions)

        cursor.execute(query, params)
        rows = cursor.fetchall()

        results = []
        for row in rows:
            resource_id = row["resource_id"]
            resource = get_resource_by_id(resource_id)
            if resource:
                results.append(resource)

        return results

    except Exception as e:
        logger.error("Error querying resources: %s", e)
        return []
    finally:
        if db_conn:
            db_conn.close()


def latest_metric(resource_id: int, metric_name: str) -> Optional[Dict[str, Any]]:
    """Get the latest metric value for a resource."""
    resource = get_resource_by_id(resource_id)
    if resource and "metric_data" in resource:
        return resource["metric_data"].get(metric_name)
    return None


def link_resources(conn: Any, parent_id: int, child_id: int, link_type: str) -> None:
    """Compatibility function - linking handled separately."""
    logger.warning("link_resources not implemented in Phase 1 SQLite db")


def resource_id_by_key(canonical_key: str) -> Optional[int]:
    """Get resource ID by canonical key."""
    resource = get_resource_by_canonical_key(canonical_key)
    if resource:
        return resource.get("resource_id")
    return None


# Compatibility shims
def get_db():
    """Get database connection - compatibility function."""
    return _get_connection()


def close_db(conn):
    """Close database connection."""
    if conn:
        conn.close()
