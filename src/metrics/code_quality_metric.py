"""
Code Quality Metric - evaluates code quality through various signals.
"""

from __future__ import annotations

import logging

from src.repo_context import RepoContext

from .base_metric import BaseMetric

logger = logging.getLogger(__name__)


class CodeQualityMetric(BaseMetric):
    def __init__(self, weight: float = 0.12):
        super().__init__(name="CodeQuality", weight=weight)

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
                if hasattr(code_ctx, "files") and code_ctx.files:
                    logger.info("CodeQuality: Using linked GitHub context")
                    return self._evaluate_from_github(code_ctx, repo_context)

        # Check if this is direct GitHub
        if hasattr(ctx_obj, "gh_url") and ctx_obj.gh_url:
            return self._evaluate_from_github(ctx_obj, repo_context)

        # For pure HF models without GitHub
        is_hf = bool(getattr(ctx_obj, "hf_id", None))
        if is_hf:
            logger.info("CodeQuality: Pure HF model without GitHub, returning -1")
            repo_context["_codequality_details"] = {"type": "hf_no_github"}
            return -1.0

        return 0.0

    def _evaluate_from_github(self, ctx: RepoContext, repo_context: dict) -> float:
        """Evaluate code quality from GitHub repository."""
        files = getattr(ctx, "files", []) or []

        if not files:
            return 0.0

        quality_signals = {
            "has_tests": 0,
            "has_ci": 0,
            "has_linting": 0,
            "has_docs": 0,
            "has_type_hints": 0,
        }

        test_indicators = ["test", "spec", "__tests__"]
        ci_indicators = [
            ".github/workflows",
            ".travis.yml",
            ".circleci",
            "jenkinsfile",
            ".gitlab-ci",
        ]
        lint_indicators = [
            ".pylintrc",
            ".flake8",
            ".eslintrc",
            "tslint.json",
            ".rubocop.yml",
        ]
        doc_indicators = ["docs/", "documentation/", "readme.md", "api.md"]
        type_indicators = [".pyi", "py.typed", "tsconfig.json"]

        for f in files:
            path = str(getattr(f, "path", "")).lower()

            if any(indicator in path for indicator in test_indicators):
                quality_signals["has_tests"] = 1
            if any(indicator in path for indicator in ci_indicators):
                quality_signals["has_ci"] = 1
            if any(indicator in path for indicator in lint_indicators):
                quality_signals["has_linting"] = 1
            if any(indicator in path for indicator in doc_indicators):
                quality_signals["has_docs"] = 1
            if any(indicator in path for indicator in type_indicators):
                quality_signals["has_type_hints"] = 1

        # Calculate score based on signals
        signal_count = sum(quality_signals.values())
        score = min(
            1.0, 0.3 + (signal_count * 0.14)
        )  # 0.3 base + up to 0.7 from signals

        repo_context["_codequality_details"] = {
            "type": "github_analysis",
            "signals": quality_signals,
            "signal_count": signal_count,
        }

        return score

    def get_description(self) -> str:
        return "Evaluates code quality through tests, CI, linting, docs, and type hints"
