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
from typing import TYPE_CHECKING, Any, Dict, List, Literal, Optional, Tuple, Union

if TYPE_CHECKING:
    from . import db
    from .handlers import (
        build_code_context,
        build_dataset_context,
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
    ...

def _find_project_root(start: Path) -> Optional[Path]:
    ...

def _user_cache_base() -> Path:
    ...

def resolve_db_path() -> Path:
    """Resolve the database path using env var, project root, or user cache."""
    env_db = os.environ.get("DB_PATH") or os.environ.get("ACME_DB")
    if env_db:
        path = Path(env_db)
        logger.info("Using database path from environment variable: %s", path)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            logger.warning("Could not create parent directory for DB_PATH %s: %s", path, e)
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
    ...

def build_context_for_url(url: str) -> Tuple["Category", "RepoContext"]:
    ...

def attach_explicit_links(
    model_ctx: "RepoContext",
    code_url: Optional[str],
    dataset_url: Optional[str],
) -> None:
    ...

def evaluate_metrics(
    rid: int, category: "Category", ctx: "RepoContext"
) -> Tuple[Dict[str, float], float, Dict[str, int]]:
    ...

def check_ingest_threshold(scores: Dict[str, float], ctx: Optional["RepoContext"] = None) -> bool:
    ...
