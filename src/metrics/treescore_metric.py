from __future__ import annotations

import logging
from typing import Any, Dict, List

from src.repo_context import RepoContext
from .base_metric import BaseMetric

logger = logging.getLogger(__name__)

class TreescoreMetric(BaseMetric):
    """
    Average of total model scores of all parents according to lineage graph.
    Currently returns 0.5 as placeholder until lineage system is implemented.
    """

    def __init__(self, weight: float = 0.1):
        super().__init__(name="Treescore", weight=weight)

    def evaluate(self, repo_context: dict) -> float:
        ctx_obj = repo_context.get("_ctx_obj")
        if not isinstance(ctx_obj, RepoContext):
            return 0.0

        # TODO: Implement lineage graph lookup
        # For now, return neutral score since lineage system isn't built yet
        parent_scores = self._get_parent_model_scores(ctx_obj, repo_context)
        
        if not parent_scores:
            # No parents found - this is a base model
            repo_context["_treescore_details"] = {
                "type": "base_model",
                "parent_count": 0,
                "average_score": 0.5  # Neutral for base models
            }
            return 0.5
            
        avg_score = sum(parent_scores) / len(parent_scores)
        repo_context["_treescore_details"] = {
            "type": "derived_model",
            "parent_count": len(parent_scores),
            "parent_scores": parent_scores,
            "average_score": avg_score
        }
        
        return min(1.0, max(0.0, avg_score))

    def _get_parent_model_scores(self, ctx: RepoContext, repo_context: dict) -> List[float]:
        """
        TODO: Implement lineage graph lookup.
        This should query your database/system to find parent models and their scores.
        """
        # Placeholder implementation
        # In a real system, this would:
        # 1. Parse model card for parent/base model references
        # 2. Query your database for those models' NetScores  
        # 3. Return list of parent scores
        
        model_name = getattr(ctx, 'hf_id', None) or getattr(ctx, 'name', '')
        
        # Simple heuristic: if model name contains "fine-tuned" or "based-on"
        # assume it has a parent with score 0.7 (placeholder)
        if any(term in str(model_name).lower() for term in ['fine-tuned', 'finetuned', 'based-on', 'distil']):
            return [0.7]  # Placeholder parent score
            
        return []  # No parents detected

    def get_description(self) -> str:
        return ("Average NetScore of all parent models in lineage graph. "
                "Returns 0.5 for base models. Requires lineage system implementation.")
