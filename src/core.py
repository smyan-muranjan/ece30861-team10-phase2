"""Core functionality for the application.

Import-resilient for pytest (flat vs package). Lines <100 chars, no multi-statements,
no unused imports. Behavior preserved.
"""

import logging
import math
import os
import platform
import re
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, List, Literal, Optional, Tuple

if TYPE_CHECKING:
    from . import db
    from .handlers import (
        build_code_context,
        build_dataset_context,
        build_kaggle_context,
        build_model_context,
    )
    from .metric_eval import MetricEval, init_metrics, init_weights
    from .repo_context import RepoContext
    from .url_router import UrlRouter, UrlType
else:
    try:
        from . import db  # type: ignore[no-redef]
        from .handlers import (  # type: ignore[no-redef]
            build_code_context,
            build_dataset_context,
            build_kaggle_context,
            build_model_context,
        )
        from .metric_eval import (  # type: ignore[no-redef]
            MetricEval,
            init_metrics,
            init_weights,
        )
        from .repo_context import RepoContext  # type: ignore[no-redef]
        from .url_router import UrlRouter, UrlType  # type: ignore[no-redef]
    except Exception:  # pragma: no cover
        import db  # type: ignore[no-redef,import-not-found]
        from handlers import (  # type: ignore[no-redef,import-not-found]
            build_code_context,
            build_dataset_context,
            build_kaggle_context,
            build_model_context,
        )
        from metric_eval import (  # type: ignore[no-redef,import-not-found]
            MetricEval,
            init_metrics,
            init_weights,
        )
        from repo_context import RepoContext  # type: ignore[no-redef,import-not-found]
        from url_router import (  # type: ignore[no-redef,import-not-found]
            UrlRouter,
            UrlType,
        )

Category = Literal["MODEL", "DATASET", "CODE"]

logger = logging.getLogger(__name__)
logger.propagate = True

# Ensure tests patching 'core.*' hit this module
sys.modules.setdefault("core", sys.modules[__name__])


def _prune_closed_logging_handlers() -> None:
    """Remove any root logging handlers whose underlying stream is closed."""
    root_logger = logging.getLogger()
    for handler in list(root_logger.handlers):
        stream = getattr(handler, "stream", None)
        try:
            is_closed = bool(stream and getattr(stream, "closed", False))
        except Exception:
            is_closed = False
        if is_closed:
            root_logger.removeHandler(handler)


def _find_project_root(start: Path) -> Optional[Path]:
    """Find nearest parent containing a '.git' folder."""
    cur = start.resolve()
    for _ in range(10):
        git_path = cur / ".git"
        if git_path.exists():
            logger.debug("Found project root at: %s", cur)
            return cur
        if cur.parent == cur:
            break
        cur = cur.parent
    logger.debug("No project root (.git) found from: %s", start)
    return None


def _user_cache_base() -> Path:
    """Determine platform-specific user cache directory for the app."""
    sysname = platform.system()
    home = Path.home()

    env_cache = os.environ.get("ACME_CACHE_DIR")
    if env_cache:
        logger.debug("Using cache directory from ACME_CACHE_DIR: %s", env_cache)
        return Path(env_cache)

    if sysname == "Darwin":
        return home / "Library" / "Application Support" / "acme-cli"

    if sysname == "Windows":
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        if base:
            return Path(base) / "acme-cli" / "Cache"
        logger.warning("APPDATA/LOCALAPPDATA not found. Using fallback cache path.")
        return home / ".acme_cache"

    xdg_cache = os.environ.get("XDG_CACHE_HOME")
    return Path(xdg_cache) / "acme-cli" if xdg_cache else home / ".cache" / "acme-cli"


def resolve_db_path() -> Path:
    """Resolve the database path using env var, project root, or user cache."""
    env_db = os.environ.get("DB_PATH") or os.environ.get("ACME_DB")
    if env_db:
        path = Path(env_db)
        logger.info("Using database path from environment variable: %s", path)
        try:
            # Correct usage: mkdir on instance, not class
            path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            logger.warning(
                "Could not create parent directory for DB_PATH %s: %s", path, e
            )
        return path.resolve()
    try:
        start_path = Path.cwd()
    except Exception as e:
        start_path = Path.home()
        logger.warning("Could not get cwd (%s), starting from %s", e, start_path)
    proj_root = _find_project_root(start_path)
    if proj_root:
        path = proj_root / ".acme" / "state.sqlite"
        logger.info("Using database path in project root: %s", path)
        try:
            db_path_str = os.getenv("DB_PATH", "./data/packages.db")
            db_path = Path(db_path_str)
            db_path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            logger.warning("Could not create .acme directory in %s: %s", proj_root, e)
        return path.resolve()
    cache_base = _user_cache_base()
    path = cache_base / "state.sqlite"
    logger.info("Using database path in user cache: %s", path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        logger.warning("Could not create user cache directory %s: %s", cache_base, e)
    return path.resolve()


def extract_github_url_from_model_card(model_ctx: "RepoContext") -> Optional[str]:
    """Extract GitHub repository URL from Hugging Face model card metadata."""
    try:
        # Check if gh_url is already set
        if hasattr(model_ctx, "gh_url") and model_ctx.gh_url:
            logger.info("GitHub URL already set on context: %s", model_ctx.gh_url)
            return model_ctx.gh_url

        card_data = getattr(model_ctx, "card_data", {}) or {}
        logger.info(f"DEBUG: card_data keys: {list(card_data.keys())}")

        # Convert entire card_data to string for pattern matching
        card_text = str(card_data)
        if hasattr(model_ctx, "readme_text") and model_ctx.readme_text:
            card_text += "\n" + model_ctx.readme_text

        # Look for GitHub URLs in the text
        github_pattern = r"https?://github\.com/([a-zA-Z0-9_-]+)/([a-zA-Z0-9_-]+)"
        matches = re.findall(github_pattern, card_text, re.IGNORECASE)

        if matches:
            # Return first match, clean it up
            owner, repo = matches[0]
            url = f"https://github.com/{owner}/{repo}"
            # Remove common suffixes
            if url.endswith(".git"):
                url = url[:-4]
            logger.info("Found GitHub URL in card text: %s", url)
            return url

        # Check specific fields
        github_fields: List[str] = [
            "github",
            "code_repository",
            "source",
            "repository",
            "original_repository",
            "repo",
            "code_url",
            "source_code",
        ]

        for field in github_fields:
            value = card_data.get(field)
            if value and isinstance(value, str) and "github.com" in value.lower():
                logger.info("Found GitHub URL in field '%s': %s", field, value)
                return value

        # Check tags
        tags = getattr(model_ctx, "tags", []) or []
        for tag in tags:
            if isinstance(tag, str) and "github.com" in tag.lower():
                match = re.search(r"https?://github\.com/[^/\s]+/[^/\s]+", tag)
                if match:
                    logger.info("Found GitHub URL in tags: %s", match.group(0))
                    return match.group(0)

        logger.debug("No GitHub URL found in model card metadata")
        return None

    except Exception as e:
        logger.warning("Error extracting GitHub URL from model card: %s", e)
        return None


def build_context_for_url(
    url: str, expected_category: Optional[str] = None
) -> Tuple["Category", "RepoContext"]:
    """Build RepoContext based on URL type."""
    _prune_closed_logging_handlers()
    logger.info("Building context for URL: %s", url)

    # Convert expected_category string to UrlType if provided
    expected_type = None
    if expected_category:
        try:
            expected_type = UrlType[expected_category.upper()]
        except KeyError:
            logger.warning("Invalid expected category: %s", expected_category)

    parsed = UrlRouter().parse(url, expected_type=expected_type)

    try:
        if parsed.type is UrlType.MODEL:
            logger.debug("URL classified as MODEL: %s", url)
            model_ctx = build_model_context(url)
            logger.info("DEBUG: model_ctx attributes: %s", dir(model_ctx))
            if hasattr(model_ctx, "card_data"):
                string = list(getattr(model_ctx, "card_data", {}).keys())
            else:
                string = ["NO CARD_DATA"]
            logger.info("DEBUG: card_data keys: %s", string)

            # After building model context, NOW try to find GitHub link
            gh_url = extract_github_url_from_model_card(model_ctx)

            # Also check if there's already a gh_url attribute set by build_model_context
            if not gh_url and hasattr(model_ctx, "gh_url") and model_ctx.gh_url:
                gh_url = model_ctx.gh_url

            if gh_url:
                try:
                    logger.info("Attempting to link GitHub repo for model: %s", gh_url)
                    code_ctx = build_code_context(gh_url)
                    model_ctx.link_code(code_ctx)
                    # Store the GitHub URL for metrics to use
                    model_ctx.gh_url = gh_url
                    logger.info("Successfully linked GitHub repo to HF model")
                except Exception as e:
                    logger.warning("Failed to link GitHub repo %s: %s", gh_url, e)
            else:
                logger.info("No GitHub repository link found for HuggingFace model")

            return "MODEL", model_ctx

        if parsed.type is UrlType.DATASET:
            logger.debug("URL classified as DATASET: %s", url)
            # If it's a GitHub URL (has gh_owner_repo), use code context builder
            if parsed.gh_owner_repo:
                logger.info("Using code context for GitHub dataset: %s", url)
                return "DATASET", build_code_context(url)
            
            # If it's a Kaggle URL, use kaggle context builder
            if parsed.kaggle_id:
                logger.info("Using kaggle context for Kaggle dataset: %s", url)
                return "DATASET", build_kaggle_context(url)
                
            return "DATASET", build_dataset_context(url)

        if parsed.type is UrlType.CODE:
            logger.debug("URL classified as CODE: %s", url)
            return "CODE", build_code_context(url)

        logger.error("Unsupported URL type (%s) for: %s", parsed.type, url)
        raise ValueError("Unsupported URL type")
    except Exception as e:
        logger.error("Error building context for %s: %s", url, e, exc_info=True)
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
                logger.info("Attaching explicit CODE link: %s", code_url)
                if hasattr(code_ctx, "__dict__"):
                    code_ctx.__dict__["_link_source"] = "explicit"
                else:
                    setattr(code_ctx, "_link_source", "explicit")
                model_ctx.link_code(code_ctx)
            else:
                logger.warning(
                    "Explicit code URL %s was not classified as CODE (got %s)",
                    code_url,
                    cat_c,
                )
        except Exception as e:
            logger.warning("Explicit code attach failed for %s: %s", code_url, e)
            err_msg = f"explicit code attach failed: {e}"
            # Fix line 240: Use list comprehension to ensure fetch_logs is always a list
            if not hasattr(model_ctx, "fetch_logs") or model_ctx.fetch_logs is None:
                model_ctx.fetch_logs = []
            if isinstance(model_ctx.fetch_logs, list):
                model_ctx.fetch_logs.append(err_msg)

    if dataset_url:
        try:
            cat_d, ds_ctx = build_context_for_url(dataset_url)
            if cat_d == "DATASET" and ds_ctx:
                logger.info("Attaching explicit DATASET link: %s", dataset_url)
                if hasattr(ds_ctx, "__dict__"):
                    ds_ctx.__dict__["_link_source"] = "explicit"
                else:
                    setattr(ds_ctx, "_link_source", "explicit")
                model_ctx.link_dataset(ds_ctx)
            else:
                logger.warning(
                    "Explicit dataset URL %s was not DATASET (got %s)",
                    dataset_url,
                    cat_d,
                )
        except Exception as e:
            logger.warning("Explicit dataset attach failed for %s: %s", dataset_url, e)
            err_msg = f"explicit dataset attach failed: {e}"
            if not hasattr(model_ctx, "fetch_logs") or model_ctx.fetch_logs is None:
                model_ctx.fetch_logs = []
            if isinstance(model_ctx.fetch_logs, list):
                model_ctx.fetch_logs.append(err_msg)


def evaluate_metrics(
    rid: int, category: "Category", ctx: "RepoContext"
) -> Tuple[Dict[str, float], float, Dict[str, int]]:
    """Evaluate metrics for a given context and persist them."""
    _prune_closed_logging_handlers()

    # Skip metrics for DATASET category
    if category == "DATASET":
        logger.info("Skipping metric evaluation for DATASET category")
        return {}, 0.0, {}

    if category != "MODEL" and category != "CODE":
        logger.info("Skipping evaluation for non-MODEL/CODE category: %s", category)
        return {}, 0.0, {}

    url_disp = ctx.hf_id or ctx.gh_url or ctx.url or f"id_{rid}"
    logger.info(
        "Evaluating metrics for: id=%s category=%s url=%s", rid, category, url_disp
    )

    weights = init_weights()
    metrics = init_metrics()
    logger.info("Metrics to evaluate: %s", [m.name for m in metrics])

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
            "[METRIC] id=%s %s=%.3f (%s ms)",
            rid,
            name,
            scores[name],
            lats_ms.get(name, 0),
        )

    net = _to_01(evaluator.aggregateScores(scores))
    net_lat_ms = max(1, int((time.perf_counter_ns() - eval_t0) // 1_000_000))
    lats_ms["NetScore"] = net_lat_ms
    logger.info(
        "[SCORE] id=%s category=%s net=%.3f (%s ms)", rid, category, net, net_lat_ms
    )

    db_path = resolve_db_path()
    conn: Any = None
    try:
        conn = db.open_db(str(db_path))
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
                    errors_key in repo_ctx_dict
                    and metric_name in repo_ctx_dict[errors_key]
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
                    "Metric '%s' score not found, skipping persistence for id=%s",
                    metric_name,
                    rid,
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
        # Fix line 432: Add check for conn before calling commit
        if conn is not None:
            conn.commit()
        logger.info("Persisted %s metric results for id=%s", len(scores) + 1, rid)
    except Exception as e:
        logger.error(
            "Failed to persist metrics for rid=%s due to DB error: %s",
            rid,
            e,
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
            "Unexpected error during metric persistence for rid=%s: %s",
            rid,
            e,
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

    logger.info("Metric evaluation and persistence completed for id=%s", rid)
    return scores, net, lats_ms


def check_ingest_threshold(
    scores: Dict[str, float], ctx: Optional["RepoContext"] = None
) -> bool:
    """
    Check if the weighted net score meets the >= 0.5 threshold.
    Individual metrics are NOT required to be >= 0.5, only the final weighted score.
    """

    # Determine if this should skip threshold checks (datasets always pass)
    if ctx:
        # Datasets always bypass threshold checks
        url = getattr(ctx, "url", "")
        if "huggingface.co/datasets/" in url:
            logger.info("Dataset detected, bypassing threshold checks")
            return True

    # Calculate net score from individual scores
    from .metric_eval import init_weights

    weights = init_weights()

    # Filter out -1.0 scores (not applicable)
    applicable_scores = {k: v for k, v in scores.items() if v != -1.0}

    if not applicable_scores:
        logger.warning("No applicable metrics found")
        return False

    # Calculate weighted net score
    total_weight = sum(weights.get(name, 0.0) for name in applicable_scores)
    if total_weight <= 0.0:
        logger.warning("Total weight is zero or negative")
        return False

    weighted_sum = sum(
        applicable_scores[name] * weights.get(name, 0.0) for name in applicable_scores
    )
    net_score = weighted_sum / total_weight

    logger.info("Ingest threshold check: net_score=%.3f (threshold=0.5)", net_score)
    logger.info("Individual scores: %s", {k: round(v, 3) for k, v in scores.items()})

    # Only check if NET SCORE >= 0.5
    if net_score >= 0.5:
        logger.info("Ingest threshold PASSED: net_score=%.3f >= 0.5", net_score)
        return True
    else:
        logger.warning("Ingest threshold FAILED: net_score=%.3f < 0.5", net_score)
        return False
