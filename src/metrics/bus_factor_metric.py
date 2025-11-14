"""
Bus Factor Metric for evaluating project sustainability.
"""

from __future__ import annotations

import logging
from typing import List

from src.repo_context import RepoContext

from .base_metric import BaseMetric

logger = logging.getLogger(__name__)


class BusFactorMetric(BaseMetric):
    def __init__(self, weight: float = 0.12):
        super().__init__(name="BusFactor", weight=weight)

    def evaluate(self, repo_context: dict) -> float:
        if not isinstance(repo_context, dict):
            return 0.0

        ctx_obj = repo_context.get("_ctx_obj")
        if not isinstance(ctx_obj, RepoContext):
            return 0.0

        # Check for linked GitHub code context first
        linked_code = getattr(ctx_obj, "linked_code", [])
        if linked_code:
            for code_ctx in linked_code:
                if hasattr(code_ctx, "contributors") and code_ctx.contributors:
                    logger.info("BusFactor: Using linked GitHub context")
                    return self._evaluate_from_contributors(
                        code_ctx.contributors, repo_context
                    )

        # Check if this is pure GitHub
        if hasattr(ctx_obj, "contributors") and ctx_obj.contributors:
            logger.info("BusFactor: Using direct GitHub contributors")
            return self._evaluate_from_contributors(ctx_obj.contributors, repo_context)

        # Fallback to HF-specific logic
        is_hf = bool(getattr(ctx_obj, "hf_id", None))
        if is_hf:
            return self._evaluate_hf_bus_factor(ctx_obj, repo_context)

        return 0.0

    def _evaluate_from_contributors(
        self, contributors: list, repo_context: dict
    ) -> float:
        """Evaluate from GitHub contributors list."""
        if not contributors:
            return 0.0

        counts: List[int] = []
        for c in contributors:
            try:
                if isinstance(c, dict):
                    v = c.get("contributions", 0)
                else:
                    v = getattr(c, "contributions", 0)
                v = int(v) if v is not None else 0
            except Exception:
                v = 0
            if v > 0:
                counts.append(v)

        n = len(counts)
        if n == 0:
            return 0.0

        total = sum(counts)
        if total <= 0:
            return 0.0

        max_share = max(counts) / float(total)
        fairness = 1.0 - max_share  # 0..1
        size_norm = min(1.0, max(0.0, (n - 1) / 9.0))
        blended = 0.6 * fairness + 0.4 * size_norm
        score = max(0.33, blended)

        repo_context["_busfactor_details"] = {
            "type": "github_contributors",
            "contributor_count": n,
            "total_contributions": total,
            "fairness": fairness,
        }

        return float(score)

    def _evaluate_hf_bus_factor(self, ctx: RepoContext, repo_context: dict) -> float:
        """For HF models without GitHub link, use organization heuristic."""
        hf_id = getattr(ctx, "hf_id", "")

        if "/" in hf_id:
            org_name = hf_id.split("/")[0]

            # Well-known organizations with multiple contributors
            major_orgs = [
                "google",
                "microsoft",
                "facebook",
                "huggingface",
                "openai",
                "nvidia",
                "meta",
                "ibm",
                "apple",
                "amazon",
                "bert",
            ]

            if any(org.lower() in org_name.lower() for org in major_orgs):
                repo_context["_busfactor_details"] = {
                    "type": "hf_major_org",
                    "org": org_name,
                }
                return 0.8
            else:
                repo_context["_busfactor_details"] = {
                    "type": "hf_small_org",
                    "org": org_name,
                }
                return 0.5

        repo_context["_busfactor_details"] = {"type": "hf_no_org"}
        return 0.3

    def get_description(self) -> str:
        return (
            "Bus Factor: Evaluates project sustainability"
            "from contributor dominance and team size"
        )
