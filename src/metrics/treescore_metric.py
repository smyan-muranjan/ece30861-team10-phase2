from __future__ import annotations

import logging
from typing import List

from src.repo_context import RepoContext

from .base_metric import BaseMetric

logger = logging.getLogger(__name__)


class TreescoreMetric(BaseMetric):
    """
    Average of total model scores of all parents according to lineage graph.
    Currently returns moderate score as placeholder until lineage system is implemented.
    """

    def __init__(self, weight: float = 0.04):
        super().__init__(name="Treescore", weight=weight)

    def evaluate(self, repo_context: dict) -> float:
        if not isinstance(repo_context, dict):
            return 0.5

        ctx_obj = repo_context.get("_ctx_obj")
        if not isinstance(ctx_obj, RepoContext):
            return 0.5

        # Get parent model scores (placeholder implementation)
        parent_scores = self._get_parent_model_scores(ctx_obj, repo_context)

        if not parent_scores:
            # No parents found - this is a base model
            repo_context["_treescore_details"] = {
                "type": "base_model",
                "parent_count": 0,
                "average_score": 0.7,  # Higher for base models
            }
            return 0.7

        avg_score = sum(parent_scores) / len(parent_scores)
        repo_context["_treescore_details"] = {
            "type": "derived_model",
            "parent_count": len(parent_scores),
            "parent_scores": parent_scores,
            "average_score": avg_score,
        }

        return min(1.0, max(0.0, avg_score))

    def _get_parent_model_scores(
        self, ctx: RepoContext, repo_context: dict
    ) -> List[float]:
        """
        Placeholder: Parse model card for parent/base model references.
        In production, this would query your database for parent models' NetScores.
        """
        card_data = getattr(ctx, "card_data", {}) or {}
        card_text = str(card_data).lower()
        model_name = str(getattr(ctx, "hf_id", "") or getattr(ctx, "name", "")).lower()

        # Simple heuristics for detecting parent models
        parent_indicators = [
            "fine-tuned",
            "finetuned",
            "based on",
            "built on",
            "distilled",
            "adapted from",
            "derived from",
        ]

        has_parent = any(
            indicator in card_text or indicator in model_name
            for indicator in parent_indicators
        )

        if has_parent:
            # Placeholder: return moderate score for parent
            # In production, look up actual parent model score from database
            return [0.75]

        return []  # No parents detected

    def get_description(self) -> str:
        return (
            "Average NetScore of all parent models in lineage graph. "
            "Returns 0.7 for base models. Requires lineage system implementation."
        )
