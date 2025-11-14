"""
Community Rating Metric - evaluates community engagement.
"""

from __future__ import annotations

import logging

from src.repo_context import RepoContext

from .base_metric import BaseMetric

logger = logging.getLogger(__name__)


class CommunityRatingMetric(BaseMetric):
    def __init__(self, weight: float = 0.10):
        super().__init__(name="CommunityRating", weight=weight)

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
                gh_url = getattr(code_ctx, "gh_url", None)
                if gh_url:
                    logger.info("CommunityRating: Using linked GitHub context")
                    return self._evaluate_github_community(code_ctx, repo_context)

        # Check if this is direct GitHub
        if hasattr(ctx_obj, "gh_url") and ctx_obj.gh_url:
            return self._evaluate_github_community(ctx_obj, repo_context)

        # Check if HF model
        is_hf = bool(getattr(ctx_obj, "hf_id", None))
        if is_hf:
            return self._evaluate_hf_community(ctx_obj, repo_context)

        return 0.0

    def _evaluate_github_community(self, ctx: RepoContext, repo_context: dict) -> float:
        """Evaluate GitHub community metrics."""
        # This is simplified - in reality you'd query GitHub API
        # For now, return a moderate score
        repo_context["_communityrating_details"] = {
            "type": "github",
            "note": "placeholder",
        }
        return 0.7

    def _evaluate_hf_community(self, ctx: RepoContext, repo_context: dict) -> float:
        """Evaluate HF model community metrics."""
        hf_id = getattr(ctx, "hf_id", "")

        # For well-known models/orgs, give higher scores
        major_orgs = [
            "google",
            "microsoft",
            "facebook",
            "huggingface",
            "openai",
            "nvidia",
            "meta",
            "bert",
            "gpt",
        ]

        if any(org in hf_id.lower() for org in major_orgs):
            repo_context["_communityrating_details"] = {
                "type": "hf_major",
                "model": hf_id,
            }
            return 0.8

        repo_context["_communityrating_details"] = {
            "type": "hf_standard",
            "model": hf_id,
        }
        return 0.6

    def get_description(self) -> str:
        return "Evaluates community engagement and popularity"
