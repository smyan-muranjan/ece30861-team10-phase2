"""
Health endpoints
"""

import logging
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Literal

from fastapi import APIRouter, Query

from ..database import get_db
from ..models import (
    HealthComponentCollection,
    HealthComponentDetail,
    HealthIssue,
    HealthRequestMetrics,
)

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/api/health", status_code=200)
async def health_check_api():
    """
    Lightweight liveness probe (BASELINE) - API endpoint
    Returns HTTP 200 when the registry API is reachable

    Use this endpoint for API health checks. The frontend /health route
    is served by React and can call this endpoint for data.
    """
    return {"status": "healthy", "timestamp": datetime.utcnow().isoformat()}


# Legacy /health endpoint - kept for backward compatibility
# Note: This will block the frontend /health route. For frontend, use /health
# which will be served by the catch-all route (but this API route matches first).
# To fix: Use /api/health for API calls, or move this to a different path.
@router.get("/health", status_code=200)
async def health_check():
    """
    Legacy health endpoint - use /api/health for API calls
    This endpoint conflicts with frontend /health route.
    """
    return {"status": "healthy", "timestamp": datetime.utcnow().isoformat()}


def check_database_health() -> tuple[
    Literal["ok", "degraded", "critical", "unknown"],
    list[HealthIssue],
    Dict[str, Any],
]:
    """
    Check database health by attempting a simple query

    Returns:
        Tuple of (status, issues, metrics)
    """
    try:
        start_time = time.time()
        with get_db() as conn:
            cursor = conn.cursor()
            # Simple query to check connectivity
            cursor.execute("SELECT 1")
            cursor.fetchone()

            # Get artifact count
            cursor.execute("SELECT COUNT(*) FROM artifacts")
            artifact_count = cursor.fetchone()[0]
        elapsed = time.time() - start_time

        issues = []
        metrics = {
            "response_time_ms": round(elapsed * 1000, 2),
            "artifact_count": artifact_count,
        }

        if elapsed > 1.0:
            issues.append(
                HealthIssue(
                    code="DB_SLOW",
                    severity="warning",
                    summary=f"Slow response time: {elapsed:.2f}s",
                )
            )
            return ("degraded", issues, metrics)

        return ("ok", issues, metrics)
    except Exception as e:
        logger.error(f"Database health check failed: {e}")
        return (
            "critical",
            [
                HealthIssue(
                    code="DB_CONNECTION_FAILED",
                    severity="error",
                    summary=f"Database connection failed: {str(e)}",
                )
            ],
            {},
        )


def check_storage_health() -> tuple[
    Literal["ok", "degraded", "critical", "unknown"],
    list[HealthIssue],
    Dict[str, Any],
]:
    """
    Check storage health (S3 or local)

    Returns:
        Tuple of (status, issues, metrics)
    """
    try:
        USE_LOCAL_STORAGE = (
            os.environ.get("USE_LOCAL_STORAGE", "false").lower() == "true"
        )

        if USE_LOCAL_STORAGE:
            # Check local storage
            storage_dir = os.environ.get("LOCAL_STORAGE_DIR", "./local_storage")
            storage_path = Path(storage_dir)

            if not storage_path.exists():
                return (
                    "critical",
                    [
                        HealthIssue(
                            code="STORAGE_DIR_MISSING",
                            severity="error",
                            summary=f"Local storage directory does not exist: {storage_dir}",
                        )
                    ],
                    {},
                )

            if not storage_path.is_dir():
                return (
                    "critical",
                    [
                        HealthIssue(
                            code="STORAGE_NOT_DIR",
                            severity="error",
                            summary=f"Storage path is not a directory: {storage_dir}",
                        )
                    ],
                    {},
                )

            # Check if we can write/read
            try:
                test_file = storage_path / ".health_check"
                test_file.write_text("health_check")
                test_file.unlink()
            except Exception as e:
                return (
                    "critical",
                    [
                        HealthIssue(
                            code="STORAGE_WRITE_FAILED",
                            severity="error",
                            summary=f"Cannot write to local storage: {str(e)}",
                        )
                    ],
                    {},
                )

            # Calculate storage size
            try:
                total_size = sum(
                    f.stat().st_size for f in storage_path.rglob("*") if f.is_file()
                )
                metrics: Dict[str, Any] = {"total_size_bytes": total_size}
            except:
                metrics = {}

            return ("ok", [], metrics)
        else:
            # Check S3 storage
            try:
                import boto3

                s3_client = boto3.client("s3")
                bucket = os.environ.get("AWS_BUCKET", "ece461-p2-registry")

                start_time = time.time()
                s3_client.head_bucket(Bucket=bucket)
                elapsed = time.time() - start_time

                metrics = {"response_time_ms": round(elapsed * 1000, 2)}

                if elapsed > 2.0:
                    return (
                        "degraded",
                        [
                            HealthIssue(
                                code="S3_SLOW",
                                severity="warning",
                                summary=f"S3 response time slow: {elapsed:.2f}s",
                            )
                        ],
                        metrics,
                    )

                return ("ok", [], metrics)
            except Exception as e:
                logger.error(f"S3 health check failed: {e}")
                return (
                    "critical",
                    [
                        HealthIssue(
                            code="S3_CONNECTION_FAILED",
                            severity="error",
                            summary=f"S3 connection failed: {str(e)}",
                        )
                    ],
                    {},
                )
    except Exception as e:
        logger.error(f"Storage health check failed: {e}")
        return (
            "unknown",
            [
                HealthIssue(
                    code="STORAGE_CHECK_ERROR",
                    severity="error",
                    summary=f"Storage check error: {str(e)}",
                )
            ],
            {},
        )


def check_api_server_health() -> tuple[
    Literal["ok", "degraded", "critical", "unknown"],
    list[HealthIssue],
    Dict[str, Any],
]:
    """
    Check API server health (basic checks)

    Returns:
        Tuple of (status, issues, metrics)
    """
    issues = []
    metrics = {}

    # Check memory usage (basic)
    try:
        import psutil  # type: ignore

        process = psutil.Process()
        memory_mb = process.memory_info().rss / 1024 / 1024
        metrics["memory_usage_mb"] = round(memory_mb, 2)

        if memory_mb > 2048:  # 2GB threshold
            issues.append(
                HealthIssue(
                    code="HIGH_MEMORY",
                    severity="warning",
                    summary=f"High memory usage: {memory_mb:.0f}MB",
                )
            )
            return ("degraded", issues, metrics)
    except ImportError:
        # psutil not available, skip memory check
        pass
    except Exception as e:
        logger.debug(f"Memory check failed: {e}")

    return ("ok", issues, metrics)


@router.get("/health/components", response_model=HealthComponentCollection)
async def health_components(
    windowMinutes: int = Query(
        60, ge=5, le=1440, description="Observation window in minutes"
    ),
    includeTimeline: bool = Query(False, description="Include activity timelines"),
):
    """
    Get component health details (NON-BASELINE)
    Return per-component health diagnostics with actual health checks
    """
    components = []
    now = datetime.utcnow().isoformat()

    # Check database
    db_status, db_issues, db_metrics = check_database_health()
    components.append(
        HealthComponentDetail(
            id="database",
            display_name="Database",
            status=db_status,
            observed_at=now,
            description="SQLite database for artifact metadata and ratings",
            issues=db_issues if db_issues else None,
            metrics=db_metrics if db_metrics else None,
        )
    )

    # Check storage
    storage_status, storage_issues, storage_metrics = check_storage_health()
    storage_name = (
        "local_storage"
        if os.environ.get("USE_LOCAL_STORAGE", "false").lower() == "true"
        else "s3_storage"
    )
    storage_display = (
        "Local Storage" if storage_name == "local_storage" else "S3 Storage"
    )
    components.append(
        HealthComponentDetail(
            id=storage_name,
            display_name=storage_display,
            status=storage_status,
            observed_at=now,
            description=f"Storage backend ({storage_display}) for artifact files",
            issues=storage_issues if storage_issues else None,
            metrics=storage_metrics if storage_metrics else None,
        )
    )

    # Check API server
    api_status, api_issues, api_metrics = check_api_server_health()
    components.append(
        HealthComponentDetail(
            id="api_server",
            display_name="API Server",
            status=api_status,
            observed_at=now,
            description="FastAPI application server",
            issues=api_issues if api_issues else None,
            metrics=api_metrics if api_metrics else None,
        )
    )

    # Get CloudWatch metrics if timeline requested
    request_metrics = None
    if includeTimeline:
        try:
            from ..services.cloudwatch_service import get_request_metrics

            request_metrics = get_request_metrics(
                window_minutes=windowMinutes, period_minutes=5
            )
        except Exception as e:
            logger.warning(f"Failed to get CloudWatch metrics: {e}")
            # Continue without metrics

    metric_obj = None
    if request_metrics:
        metric_obj = HealthRequestMetrics(**request_metrics)

    return HealthComponentCollection(
        components=components,
        generated_at=now,
        window_minutes=windowMinutes,
        request_metrics=metric_obj,
    )
