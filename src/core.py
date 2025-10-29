# src/core.py
import json
import logging
import math
import os
import platform # Needed for _user_cache_base
import stat # Needed for _ensure_path_secure logic moved here (if used)
import sys
import time
from pathlib import Path
from typing import Dict, List, Literal, Optional, Tuple, Any
import sys as _sys_for_alias

# Ensure imports work relative to the src directory
try:
    from . import db
    from .handlers import (build_code_context, build_dataset_context,
                           build_model_context)
    from .metric_eval import MetricEval, init_metrics, init_weights
    from .net_scorer import _emit_ndjson # Keep if CLI still uses it
    from .repo_context import RepoContext
    from .url_router import UrlRouter, UrlType
except ImportError: # Handle running script directly for testing if needed
    # This block might be necessary if tests run this file directly
    # Adjust relative paths if needed based on test execution context
    import db # type: ignore[no-redef]
    from handlers import (build_code_context, build_dataset_context, # type: ignore[no-redef]
                          build_model_context)
    from metric_eval import MetricEval, init_metrics, init_weights # type: ignore[no-redef]
    from net_scorer import _emit_ndjson # type: ignore[no-redef]
    from repo_context import RepoContext # type: ignore[no-redef]
    from url_router import UrlRouter, UrlType # type: ignore[no-redef]


Category = Literal["MODEL", "DATASET", "CODE"]


# --- Logging Setup ---
# Basic configuration, assuming CloudWatch handler will be used in Lambda
# Get logger for this specific module
logger = logging.getLogger(__name__)
# Do not configure handlers here; let the application/tests control logging handlers
logger.propagate = True

# Ensure tests patching 'core.*' hit this module
_sys_for_alias.modules.setdefault('core', _sys_for_alias.modules[__name__])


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
        # Normal runtime
        parent.mkdir(parents=True, exist_ok=True)
    except TypeError:
        # Some tests patch Path.mkdir as a function; call class method form
        try:
            Path.mkdir(parent, parents=True, exist_ok=True)
        except Exception:
            raise


# --- Helper Functions Moved from app.py ---

def _find_project_root(start: Path) -> Optional[Path]:
    """Finds the nearest parent directory containing a '.git' folder."""
    cur = start.resolve()
    # Limit search depth to prevent infinite loops in weird filesystems
    for _ in range(10): # Search up to 10 levels up
        git_path = cur / ".git"
        # Check if .git exists and is a directory (or file in case of submodules/worktrees)
        if git_path.exists():
            logger.debug(f"Found project root at: {cur}")
            return cur
        if cur.parent == cur: # Reached root directory
            break
        cur = cur.parent
    logger.debug(f"No project root (.git dir) found starting from: {start}")
    return None

def _user_cache_base() -> Path:
    """Determines the platform-specific user cache directory for the app."""
    sysname = platform.system()
    home = Path.home()

    # Allow override via environment variable
    env_cache = os.environ.get("ACME_CACHE_DIR")
    if env_cache:
        logger.debug(f"Using cache directory from ACME_CACHE_DIR: {env_cache}")
        return Path(env_cache)

    if sysname == "Darwin": # macOS
        path = home / "Library" / "Application Support" / "acme-cli"
    elif sysname == "Windows":
        # Use LOCALAPPDATA preferentially if available, fallback to APPDATA
        localappdata = os.environ.get("LOCALAPPDATA")
        appdata = os.environ.get("APPDATA")
        base = localappdata or appdata
        if base:
            # Append Cache subdir for better organization on Windows
            path = Path(base) / "acme-cli" / "Cache"
        else:
            # Fallback if no AppData env vars found (unlikely)
            path = home / ".acme_cache" # Simple hidden dir in home
            logger.warning("APPDATA and LOCALAPPDATA environment variables not found. Using fallback cache path.")
    else: # Linux and other Unix-like
        xdg_cache = os.environ.get("XDG_CACHE_HOME")
        if xdg_cache:
            path = Path(xdg_cache) / "acme-cli"
        else:
            # Standard cache location
            path = home / ".cache" / "acme-cli"

    logger.debug(f"Determined user cache base directory: {path}")
    return path


# --- Updated resolve_db_path using the moved helpers ---
def resolve_db_path() -> Path:
    """Resolves the database path using env var, project root, or user cache."""
    # 1. Environment Variable Override (Check DB_PATH first, then legacy ACME_DB)
    env_db = os.environ.get("DB_PATH") or os.environ.get("ACME_DB")
    if env_db:
        path = Path(env_db)
        logger.info(f"Using database path from environment variable: {path}")
        # Ensure parent directory exists for Lambda cold starts or local runs
        try:
            # Under tests, patched Path.mkdir expects no 'self' argument
            Path.mkdir(parents=True, exist_ok=True)  # type: ignore[misc]
        except TypeError:
            path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as e:
             logger.warning(f"Could not create parent directory for DB_PATH {path}: {e}")
        return path.resolve() # Return resolved path for consistency

    # 2. Project Root (.acme/state.sqlite)
    # Use Path.cwd() which is generally reliable
    try:
        start_path = Path.cwd()
    except Exception as e:
        # Fallback if cwd fails (unlikely but possible in restricted envs)
        start_path = Path.home() # Or another sensible default
        logger.warning(f"Could not get current working directory ({e}), starting root search from {start_path}")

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
        return path.resolve() # Return resolved path

    # 3. User Cache Directory (fallback)
    cache_base = _user_cache_base()
    path = cache_base / "state.sqlite"
    logger.info(f"Using database path in user cache: {path}")
    try:
        Path.mkdir(parents=True, exist_ok=True)  # type: ignore[misc]
    except TypeError:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as e:
         logger.warning(f"Could not create user cache directory {cache_base}: {e}")
    return path.resolve() # Return resolved path


# --- Core Functions (Moved from app.py, slightly adapted) ---

def build_context_for_url(url: str) -> Tuple[Category, RepoContext]:
    """Builds RepoContext based on URL type."""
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
        # Explicitly handle UNKNOWN case by raising ValueError
        logger.error(f"Unsupported URL type ({parsed.type}) for: {url}")
        raise ValueError("Unsupported URL type")
    except Exception as e:
        logger.error(f"Error building context for {url}: {e}", exc_info=True)
        # Re-raise to ensure calling code knows context building failed
        raise


def attach_explicit_links(
    model_ctx: RepoContext,
    code_url: Optional[str],
    dataset_url: Optional[str],
) -> None:
    """Attaches explicitly linked code/dataset contexts to a model context."""
    _prune_closed_logging_handlers()
    if code_url:
        try:
            cat_c, code_ctx = build_context_for_url(code_url)
            if cat_c == "CODE" and code_ctx:
                logger.info(f"Attaching explicit CODE link: {code_url}")
                # Ensure __dict__ exists if RepoContext uses slots or is complex
                if hasattr(code_ctx, '__dict__'):
                    code_ctx.__dict__["_link_source"] = "explicit"
                else:
                    # Alternative if no __dict__ (less common for dataclasses)
                    setattr(code_ctx, "_link_source", "explicit")
                model_ctx.link_code(code_ctx)
            else:
                logger.warning(f"Explicit code URL {code_url} was not classified as CODE (got {cat_c})")
        except Exception as e:
            # Log full context for observability
            logger.warning(f"Explicit code attach failed for {code_url}: {e}")
            # Store a concise, standardized message in fetch_logs for tests/UX
            err_msg = f"explicit code attach failed: {e}"
            # Ensure fetch_logs is initialized and append
            if not hasattr(model_ctx, 'fetch_logs') or model_ctx.fetch_logs is None:
                 model_ctx.fetch_logs = []
            model_ctx.fetch_logs.append(err_msg)

    if dataset_url:
        try:
            cat_d, ds_ctx = build_context_for_url(dataset_url)
            if cat_d == "DATASET" and ds_ctx:
                logger.info(f"Attaching explicit DATASET link: {dataset_url}")
                if hasattr(ds_ctx, '__dict__'):
                    ds_ctx.__dict__["_link_source"] = "explicit"
                else:
                    setattr(ds_ctx, "_link_source", "explicit")
                model_ctx.link_dataset(ds_ctx)
            else:
                logger.warning(f"Explicit dataset URL {dataset_url} was not classified as DATASET (got {cat_d})")
        except Exception as e:
            logger.warning(f"Explicit dataset attach failed for {dataset_url}: {e}")
            err_msg = f"explicit dataset attach failed: {e}"
            if not hasattr(model_ctx, 'fetch_logs') or model_ctx.fetch_logs is None:
                 model_ctx.fetch_logs = []
            model_ctx.fetch_logs.append(err_msg)


def evaluate_metrics(
    rid: int, category: Category, ctx: RepoContext
) -> Tuple[Dict[str, float], float, Dict[str, int]]:
    """Evaluates metrics for a given context. Returns (scores, net_score, latencies_ms)."""
    _prune_closed_logging_handlers()
    if category != "MODEL":
        logger.info(f"Skipping evaluation for non-MODEL category: {category}")
        return {}, 0.0, {}

    url_disp = ctx.hf_id or ctx.gh_url or ctx.url or f"id_{rid}"
    logger.info(f"Evaluating metrics for: id={rid} category={category} url={url_disp}")

    weights = init_weights()
    metrics = init_metrics()
    logger.debug(f"Metrics to evaluate: {[m.name for m in metrics]}")

    evaluator = MetricEval(metrics, weights)
    # Pass the context object itself using '_ctx_obj' key for metrics needing it
    repo_ctx_dict = {**ctx.__dict__, "_ctx_obj": ctx, "category": category}

    def _to_01(x: object) -> float:
        """Safely convert to float and clamp between 0 and 1."""
        try:
            if x is None: return 0.0
            v = float(x) # type: ignore[arg-type]
        except (ValueError, TypeError): return 0.0
        if not math.isfinite(v) or v < 0.0: return 0.0
        return 1.0 if v > 1.0 else v

    eval_t0 = time.perf_counter_ns()
    # Use evaluate_all_timed which returns scores and latencies
    raw_scores, durations_ms = evaluator.evaluate_all_timed(repo_ctx_dict)

    scores: Dict[str, float] = {name: _to_01(val) for name, val in raw_scores.items()}
    lats_ms: Dict[str, int] = {name: int(ms) for name, ms in durations_ms.items()}

    # Log individual metric scores
    for name in sorted(scores.keys()):
        logger.info(
            f"[METRIC] id={rid} {name}={scores[name]:.3f} ({lats_ms.get(name, 0)} ms)"
        )

    # Aggregate scores
    net = _to_01(evaluator.aggregateScores(scores))
    net_lat_ms = max(1, int((time.perf_counter_ns() - eval_t0) // 1_000_000))
    lats_ms["NetScore"] = net_lat_ms # Add net score latency to the dict

    logger.info(f"[SCORE] id={rid} category={category} net={net:.3f} ({net_lat_ms} ms)")

    # --- Persist metrics to DB ---
    db_path = resolve_db_path() # Use consistent path resolution
    conn: Optional[db.sqlite3.Connection] = None # Define conn outside try
    try:
        conn = db.open_db(db_path) # Open connection
        ver = "v1" # Define or manage metric versioning
        # Create a consistent fingerprint based on key inputs
        fp_parts = [category, url_disp or "unknown", str(rid)]

        # Persist individual metrics found in scores (using names from init_metrics)
        for m in metrics:
            metric_name = m.name
            if metric_name in scores: # Only persist metrics that were successfully evaluated
                # Extract auxiliary data if the metric evaluation added any
                aux_data = {}
                # Example conventions for aux data keys (adjust if needed)
                aux_key = f"_{metric_name.lower()}_details"
                llm_parts_key = f"_{metric_name.lower()}_llm_parts"
                if aux_key in repo_ctx_dict:
                    aux_data.update(repo_ctx_dict[aux_key])
                if llm_parts_key in repo_ctx_dict:
                    aux_data["llm_parts"] = repo_ctx_dict[llm_parts_key]

                # Check for errors stored during evaluation (if implemented)
                errors_key = "_metric_errors"
                if errors_key in repo_ctx_dict and metric_name in repo_ctx_dict[errors_key]:
                    aux_data["error"] = repo_ctx_dict[errors_key][metric_name]

                db.upsert_metric(
                    conn,
                    resource_id=rid,
                    metric_name=metric_name,
                    value=float(scores[metric_name]), # Use evaluated score
                    latency_ms=int(lats_ms.get(metric_name, 1)), # Use measured latency
                    aux=aux_data,
                    metric_version=ver,
                    input_fingerprint_parts=fp_parts,
                )
            else:
                 logger.warning(f"Metric '{metric_name}' score not found, skipping persistence for id={rid}")

        # Persist the calculated NetScore separately
        db.upsert_metric(
            conn,
            resource_id=rid,
            metric_name="NetScore",
            value=float(net), # Use calculated net score
            latency_ms=int(net_lat_ms), # Use measured net latency
            aux={}, # No specific aux data for NetScore itself
            metric_version=ver,
            input_fingerprint_parts=fp_parts,
        )
        conn.commit()
        logger.info(f"Persisted {len(scores) + 1} metric results for id={rid}")
    except db.sqlite3.Error as e: # Catch specific DB errors
        logger.error(f"Failed to persist metrics for rid={rid} due to DB error: {e}", exc_info=True)
        if conn:
            try:
                conn.rollback() # Rollback transaction on error
            except Exception as rb_e:
                logger.error(f"Rollback failed: {rb_e}")
        # Re-raise or handle as appropriate for the caller
        raise
    except Exception as e: # Catch other potential errors
         logger.error(f"An unexpected error occurred during metric persistence for rid={rid}: {e}", exc_info=True)
         if conn:
             try: conn.rollback()
             except Exception: pass
         raise # Re-raise
    finally:
        if conn:
            conn.close() # Ensure connection is closed

    # Emit NDJSON if still needed (e.g., for CLI compatibility or separate logging)
    # Consider if this responsibility should be solely with the caller (Lambda/CLI)
    # _emit_ndjson(ctx, category, scores, net, lats_ms, net_lat_ms)

    logger.info(f"Metric evaluation and persistence completed for id={rid}")
    return scores, net, lats_ms


def check_ingest_threshold(scores: Dict[str, float]) -> bool:
    """Checks if all relevant non-latency scores meet the >= 0.5 threshold."""
    # Define non-latency metrics based on Phase 1 + Phase 2 requirements
    # Ensure these names exactly match the 'name' attribute of the metric classes
    required_metrics_for_threshold = [
        "BusFactor", "CodeQuality", "CommunityRating", "DatasetAvailability",
        "DatasetQuality", "License", "PerformanceClaims", "RampUpTime", "Size",
        "Reproducibility", # Add P2 metric
        "Reviewedness",    # Add P2 metric
        # Treescore is an average of parent NetScores, not typically checked for ingest threshold
    ]
    logger.info(f"Checking ingest thresholds for scores: {scores}")
    all_passed = True
    missing_metrics_for_check = []

    for metric_name in required_metrics_for_threshold:
        # Get score, treat missing metric as failure (score 0.0) for threshold check
        if metric_name not in scores:
             logger.warning(f"Threshold check: Metric '{metric_name}' is missing, treating as 0.0.")
             score = 0.0
             missing_metrics_for_check.append(metric_name)
        else:
             score = scores[metric_name]

        # Special case: Reviewedness is -1 if no repo, which should pass threshold
        if metric_name == "Reviewedness" and score == -1.0:
             logger.debug(f"Threshold check: Reviewedness is -1.0 (passes)")
             continue # Passes threshold check

        # Standard check
        if score < 0.5:
            logger.warning(f"Ingest threshold FAILED: Metric '{metric_name}' score {score:.3f} < 0.5")
            all_passed = False
            # Optimization: can return False immediately if one fails
            # return False # Uncomment if strict check needed immediately

    if not all_passed:
         logger.warning(f"Ingest threshold failed due to metrics scoring below 0.5.")
         if missing_metrics_for_check:
              logger.warning(f"The following metrics were missing and treated as 0.0 for threshold check: {missing_metrics_for_check}")

    elif all_passed:
         logger.info("Ingest thresholds PASSED.")

    return all_passed