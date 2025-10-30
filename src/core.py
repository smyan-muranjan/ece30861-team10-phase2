"""Core functionality for the application.

This module supports both package and script imports by attempting
absolute imports if relative ones fail during test collection.
"""

import json
import logging
import math
import os
import platform
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Tuple

try:
    # Prefer package-relative imports when src is a package
    from . import db  # type: ignore[no-redef]
    from .handlers import (  # type: ignore[no-redef]
        build_code_context,
        build_dataset_context,
        build_model_context,
    )
    from .metric_eval import MetricEval, init_metrics, init_weights  # type: ignore[no-redef]
    from .repo_context import RepoContext  # type: ignore[no-redef]
    from .url_router import UrlRouter, UrlType  # type: ignore[no-redef]
except Exception:
    # Fall back to absolute imports when running tests importing src as flat path
    from db import (  # type: ignore[no-redef]
        open_db,  # noqa: F401 - ensure module resolves for type checking side effects
    )
    import db  # type: ignore[no-redef]
    from handlers import (  # type: ignore[no-redef]
        build_code_context,
        build_dataset_context,
        build_model_context,
    )
    from metric_eval import MetricEval, init_metrics, init_weights  # type: ignore[no-redef]
    from repo_context import RepoContext  # type: ignore[no-redef]
    from url_router import UrlRouter, UrlType  # type: ignore[no-redef]

Category = Literal["MODEL", "DATASET", "CODE"]

# --- Logging Setup ---
logger = logging.getLogger(__name__)
logger.propagate = True

# Ensure tests patching 'core.*' hit this module
sys.modules.setdefault("core", sys.modules[__name__])


def _prune_closed_logging_handlers() -> None:
    """Remove any root logging handlers whose underlying stream is closed.

    This avoids ValueError: I/O operation on closed file during tests.
    """
    root_logger = logging.getLogger()
    for handler in list(root_logger.handlers):
        stream = getattr(handler, "stream", None)
        try:
            is_closed = bool(stream and getattr(stream, "closed", False))
        except Exception:
            is_closed = False
        if is_closed:
            root_logger.removeHandler(handler)


def _safe_mkdir_parent(path: Path) -> None:
    """Create parent directory for a path, compatible with patched Path.mkdir in tests."""
    parent = path.parent
    try:
        parent.mkdir(parents=True, exist_ok=True)
    except TypeError:
        try:
            Path.mkdir(parent, parents=True, exist_ok=True)
        except Exception:
            raise


# --- Helper Functions Moved from app.py ---

def _find_project_root(start: Path) -> Optional[Path]:
    """Find the nearest parent directory containing a '.git' folder."""
    cur = start.resolve()
    for _ in range(10):
        git_path = cur / ".git"
        if git_path.exists():
            logger.debug(f"Found project root at: {cur}")
            return cur
        if cur.parent == cur:
            break
        cur = cur.parent
    logger.debug(f"No project root (.git dir) found starting from: {start}")
    return None


def _user_cache_base() -> Path:
    """Determine the platform-specific user cache directory for the app."""
    sysname = platform.system()
    home = Path.home()
    env_cache = os.environ.get("ACME_CACHE_DIR")
    if env_cache:
        logger.debug(f"Using cache directory from ACME_CACHE_DIR: {env_cache}")
        return Path(env_cache)
    if sysname == "Darwin":
        path = home / "Library" / "Application Support" / "acme-cli"
    elif sysname == "Windows":
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        if base:
            path = Path(base) / "acme-cli" / "Cache"
        else:
            path = home / ".acme_cache"
            logger.warning("APPDATA and LOCALAPPDATA not found. Using fallback cache path.")
    else:
        xdg_cache = os.environ.get("XDG_CACHE_HOME")
        path = Path(xdg_cache) / "acme-cli" if xdg_cache else home / ".cache" / "acme-cli"
    logger.debug(f"Determined user cache base directory: {path}")
    return path


def resolve_db_path() -> Path:
    """Resolve the database path using env var, project root, or user cache."""
    env_db = os.environ.get("DB_PATH") or os.environ.get("ACME_DB")
    if env_db:
        path = Path(env_db)
        logger.info(f"Using database path from environment variable: {path}")
        try:
            Path.mkdir(parents=True, exist_ok=True)  # type: ignore[misc]
        except TypeError:
            path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            logger.warning(f"Could not create parent directory for DB_PATH {path}: {e}")
        return path.resolve()
    try:
        start_path = Path.cwd()
    except Exception as e:
        start_path = Path.home()
        logger.warning(f"Could not get cwd ({e}), starting from {start_path}")
    proj_root = _find_project_root(start_path)
    if proj_root:
        path = proj_root / ".acme" / "state.sqlite"
        logger.info(f"Using database path in project root: {path}")
        try:
            Path.mkdir(parents=True, exist_ok=True)  # type: ignore[misc]
        except TypeError:
            path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            logger.warning(f"Could not create .acme directory in project root {proj_root}: {e}")
        return path.resolve()
    cache_base = _user_cache_base()
    path = cache_base / "state.sqlite"
    logger.info(f"Using database path in user cache: {path}")
    try:
        Path.mkdir(parents=True, exist_ok=True)  # type: ignore[misc]
    except TypeError:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        logger.warning(f"Could not create user cache directory {cache_base}: {e}")
    return path.resolve()


def build_context_for_url(url: str) -> Tuple["Category", "RepoContext"]:
    """Build RepoContext based on URL type."""
    _prune_closed_logging_handlers()
    logger.info(f"Building context for URL: {url}")
    parsed = UrlRouter().parse(url)
    try:
        if parsed.type is UrlType.MODEL:
            logger.debug(f"URL classified as MODEL: {url}")
            return "MODEL", build_model_context(url)
        if parsed.type is UrlType.DATASET:
            logger.debug(f"URL classified as DATASET: {url}")
            return "DATASET", build_dataset_context(url)
        if parsed.type is UrlType.CODE:
            logger.debug(f"URL classified as CODE: {url}")
            return "CODE", build_code_context(url)
        logger.error(f"Unsupported URL type ({parsed.type}) for: {url}")
        raise ValueError("Unsupported URL type")
    except Exception as e:
        logger.error(f"Error building context for {url}: {e}", exc_info=True)
        raise


def attach_explicit_links(
    model_ctx: "RepoContext",
    code_url: Optional[str],
    dataset_url: Optional[str],
) -> None:
    """Attach explicitly linked code/dataset contexts to a model context."""
    _prune_closed_logging_handlers()
    if code_url:
        try:
            cat_c, code_ctx = build_context_for_url(code_url)
            if cat_c == "CODE" and code_ctx:
                logger.info(f"Attaching explicit CODE link: {code_url}")
                if hasattr(code_ctx, "__dict__"):
                    code_ctx.__dict__["_link_source"] = "explicit"
                else:
                    setattr(code_ctx, "_link_source", "explicit")
                model_ctx.link_code(code_ctx)
            else:
                logger.warning(
                    f"Explicit code URL {code_url} was not classified as CODE (got {cat_c})"
                )
        except Exception as e:
            logger.warning(f"Explicit code attach failed for {code_url}: {e}")
            err_msg = f"explicit code attach failed: {e}"
            if not hasattr(model_ctx, "fetch_logs") or model_ctx.fetch_logs is None:
                model_ctx.fetch_logs = []
            model_ctx.fetch_logs.append(err_msg)
    if dataset_url:
        try:
            cat_d, ds_ctx = build_context_for_url(dataset_url)
            if cat_d == "DATASET" and ds_ctx:
                logger.info(f"Attaching explicit DATASET link: {dataset_url}")
                if hasattr(ds_ctx, "__dict__"):
                    ds_ctx.__dict__["_link_source"] = "explicit"
                else:
                    setattr(ds_ctx, "_link_source", "explicit")
                model_ctx.link_dataset(ds_ctx)
            else:
                logger.warning(
                    f"Explicit dataset URL {dataset_url} was not classified as DATASET (got {cat_d})"
                )
        except Exception as e:
            logger.warning(f"Explicit dataset attach failed for {dataset_url}: {e}")
            err_msg = f"explicit dataset attach failed: {e}"
            if not hasattr(model_ctx, "fetch_logs") or model_ctx.fetch_logs is None:
                model_ctx.fetch_logs = []
            model_ctx.fetch_logs.append(err_msg)


def evaluate_metrics(
    rid: int, category: "Category", ctx: "RepoContext"
) -> Tuple[Dict[str, float], float, Dict[str, int]]:
    """Evaluate metrics for a given context and persist them."""
    _prune_closed_logging_handlers()
    if category != "MODEL":
        logger.info(f"Skipping evaluation for non-MODEL category: {category}")
        return {}, 0.0, {}
    url_disp = ctx.hf_id or ctx.gh_url or ctx.url or f"id_{rid}"
    logger.info(
        f"Evaluating metrics for: id={rid} category={category} url={url_disp}"
    )
    weights = init_weights()
    metrics = init_metrics()
    logger.debug(f"Metrics to evaluate: {[m.name for m in metrics]}")
    evaluator = MetricEval(metrics, weights)
    repo_ctx_dict = {**ctx.__dict__, "_ctx_obj": ctx, "category": category}

    def _to_01(x: object) -> float:
        try:
            if x is None:
                return 0.0
            v = float(x)  # type: ignore[arg-type]
        except (ValueError, TypeError):
            return 0.0
        if not math.isfinite(v) or v < 0.0:
            return 0.0
        return 1.0 if v > 1.0 else v

    eval_t0 = time.perf_counter_ns()
    raw_scores, durations_ms = evaluator.evaluate_all_timed(repo_ctx_dict)
    scores: Dict[str, float] = {name: _to_01(val) for name, val in raw_scores.items()}
    lats_ms: Dict[str, int] = {name: int(ms) for name, ms in durations_ms.items()}
    for name in sorted(scores.keys()):
        logger.info(
            f"[METRIC] id={rid} {name}={scores[name]:.3f} ({lats_ms.get(name, 0)} ms)"
        )
    net = _to_01(evaluator.aggregateScores(scores))
    net_lat_ms = max(1, int((time.perf_counter_ns() - eval_t0) // 1_000_000))
    lats_ms["NetScore"] = net_lat_ms
    logger.info(
        f"[SCORE] id={rid} category={category} net={net:.3f} ({net_lat_ms} ms)"
    )
    db_path = resolve_db_path()
    conn: Optional[db.sqlite3.Connection] = None
    try:
        conn = db.open_db(db_path)
        ver = "v1"
        fp_parts = [category, url_disp or "unknown", str(rid)]
        for m in metrics:
            metric_name = m.name
            if metric_name in scores:
                aux_data: Dict[str, Any] = {}
                aux_key = f"_{metric_name.lower()}_details"
                llm_parts_key = f"_{metric_name.lower()}_llm_parts"
                if aux_key in repo_ctx_dict:
                    aux_data.update(repo_ctx_dict[aux_key])
                if llm_parts_key in repo_ctx_dict:
                    aux_data["llm_parts"] = repo_ctx_dict[llm_parts_key]
                errors_key = "_metric_errors"
                if (
                    errors_key in repo_ctx_dict and metric_name in repo_ctx_dict[errors_key]
                ):
                    aux_data["error"] = repo_ctx_dict[errors_key][metric_name]
                db.upsert_metric(
                    conn,
                    resource_id=rid,
                    metric_name=metric_name,
                    value=float(scores[metric_name]),
                    latency_ms=int(lats_ms.get(metric_name, 1)),
                    aux=aux_data,
                    metric_version=ver,
                    input_fingerprint_parts=fp_parts,
                )
            else:
                logger.warning(
                    f"Metric '{metric_name}' score not found, skipping persistence for id={rid}"
                )
        db.upsert_metric(
            conn,
            resource_id=rid,
            metric_name="NetScore",
            value=float(net),
            latency_ms=int(net_lat_ms),
            aux={},
            metric_version=ver,
            input_fingerprint_parts=fp_parts,
        )
        conn.commit()
        logger.info(f"Persisted {len(scores) + 1} metric results for id={rid}")
    except db.sqlite3.Error as e:
        logger.error(
            f"Failed to persist metrics for rid={rid} due to DB error: {e}",
            exc_info=True,
        )
        if conn:
            try:
                conn.rollback()
            except Exception:
                logger.error("Rollback failed")
        raise
    except Exception as e:
        logger.error(
            f"An unexpected error occurred during metric persistence for rid={rid}: {e}",
            exc_info=True,
        )
        if conn:
            try:
                conn.rollback()
            except Exception:
                pass
        raise
    finally:
        if conn:
            conn.close()
    logger.info(f"Metric evaluation and persistence completed for id={rid}")
    return scores, net, lats_ms


def check_ingest_threshold(scores: Dict[str, float]) -> bool:
    """Check if all relevant non-latency scores meet the >= 0.5 threshold."""
    required_metrics_for_threshold = [
        "BusFactor",
        "CodeQuality",
        "CommunityRating",
        "DatasetAvailability",
        "DatasetQuality",
        "License",
        "PerformanceClaims",
        "RampUpTime",
        "Size",
        "Reproducibility",
        "Reviewedness",
    ]
    logger.info(f"Checking ingest thresholds for scores: {scores}")
    all_passed = True
    missing_metrics_for_check: List[str] = []
    for metric_name in required_metrics_for_threshold:
        if metric_name not in scores:
            logger.warning(
                f"Threshold check: Metric '{metric_name}' is missing, treating as 0.0."
            )
            score = 0.0
            missing_metrics_for_check.append(metric_name)
        else:
            score = scores[metric_name]
        if metric_name == "Reviewedness" and score == -1.0:
            logger.debug("Threshold check: Reviewedness is -1.0 (passes)")
            continue
        if score < 0.5:
            logger.warning(
                f"Ingest threshold FAILED: Metric '{metric_name}' score {score:.3f} < 0.5"
            )
            all_passed = False
    if not all_passed:
        logger.warning("Ingest threshold failed due to metrics scoring below 0.5.")
        if missing_metrics_for_check:
            logger.warning(
                "The following metrics were missing and treated as 0.0 for threshold check: %s",
                missing_metrics_for_check,
            )
    else:
        logger.info("Ingest thresholds PASSED.")
    return all_passed
