"""
Rating Service
Integrates with existing Phase 1 rating code from src/
"""

import logging
import os
import sys
from typing import Any, Dict, Literal, Optional, Tuple, cast

from src.core import build_context_for_url, check_ingest_threshold, evaluate_metrics

# Add project root and src/ to path for imports
project_root = os.path.join(os.path.dirname(__file__), "..", "..")
sys.path.insert(0, project_root)
sys.path.insert(0, os.path.join(project_root, "src"))

logger = logging.getLogger(__name__)


async def rate_artifact(
    url: str, resource_id: int, category: str, ctx: Any = None
) -> Tuple[Dict[str, float], float, bool, Dict[str, int]]:
    """
    Rate an artifact using Phase 1 metrics

    Args:
        url: URL to the artifact (GitHub or HuggingFace)
        resource_id: Database resource ID (needed for evaluate_metrics)
        category: Artifact category (MODEL, DATASET, CODE)
        ctx: Optional pre-built context (if None, will build from URL)

    Returns:
        Tuple of (scores_dict, net_score, passes_threshold, latencies_dict)

    Raises:
        Exception if rating fails
    """
    try:
        # Build context from URL if not provided
        if ctx is None:
            logger.info(f"Building context for URL: {url}")
            detected_category, ctx = build_context_for_url(url)

            if category.upper() != detected_category.upper():
                logger.warning(
                    f"Category mismatch: requested={category}, detected={detected_category}"
                )
                # Use detected category
                category = detected_category
        else:
            logger.info("Using pre-built context for rating")

        # Evaluate metrics (this calls Phase 1 metric evaluation)
        logger.info(
            f"Evaluating metrics for resource_id={resource_id}, category={category}"
        )
        # Cast category to the expected type for evaluate_metrics
        scores, net_score, latencies = evaluate_metrics(
            resource_id,
            cast(Literal["MODEL", "DATASET", "CODE"], category),
            ctx,  # type: ignore[arg-type]
        )

        logger.info(f"Rating complete: net_score={net_score:.3f}, scores={scores}")

        # Check if meets ingestion threshold (>= 0.5 for each metric)
        passes = check_ingest_threshold(scores, ctx)

        return scores, net_score, passes, latencies

    except Exception as e:
        logger.error(f"Failed to rate artifact: {e}", exc_info=True)
        raise


async def get_artifact_metadata(
    url: str, expected_category: Optional[str] = None
) -> Tuple[str, str, str, Any]:
    """
    Extract metadata from artifact URL without full rating

    Args:
        url: Artifact URL
        expected_category: Optional expected category (MODEL, DATASET, CODE)

    Returns:
        Tuple of (category, name, version, context_object)
    """
    try:
        category, ctx = build_context_for_url(url, expected_category)

        # Extract name and version
        # For HuggingFace URLs, hf_id is like "google-bert/bert-base-uncased"
        # We want just the model name: "bert-base-uncased"
        hf_id = getattr(ctx, "hf_id", None)
        if hf_id:
            # Extract just the repo name (part after the slash)
            hf_id_str = str(hf_id)
            name = hf_id_str.split("/")[-1]
        else:
            name = getattr(ctx, "name", None) or url.split("/")[-1]

        version = "hf" if hf_id else "git"

        logger.info(
            f"Extracted metadata: category={category}, name={name}, version={version}"
        )

        return category, name, version, ctx

    except Exception as e:
        logger.error(f"Failed to extract metadata from URL: {e}", exc_info=True)
        raise
