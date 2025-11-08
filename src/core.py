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

# ... rest of the functions including resolve_db_path() ...
