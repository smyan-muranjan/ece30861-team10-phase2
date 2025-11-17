"""Performance Claims Metric - evaluates presence and quality of performance claims."""

from __future__ import annotations

import logging
import re

from src.api.llm_analyzer import get_llm_analyzer
from src.repo_context import RepoContext

from .base_metric import BaseMetric

logger = logging.getLogger(__name__)


class PerformanceClaimsMetric(BaseMetric):
    def __init__(self, weight: float = 0.08):
        super().__init__(name="PerformanceClaims", weight=weight)
        self.use_ai = True

    def evaluate(self, repo_context: dict) -> float:
        if not isinstance(repo_context, dict):
            return 0.0

        ctx_obj = repo_context.get("_ctx_obj")
        if not isinstance(ctx_obj, RepoContext):
            return 0.0

        # Check for linked GitHub
        linked_code = getattr(ctx_obj, "linked_code", [])
        if linked_code:
            for code_ctx in linked_code:
                if hasattr(code_ctx, "readme_text"):
                    logger.info("PerformanceClaims: Using linked GitHub context")
                    return self._evaluate_with_context(code_ctx, repo_context)

        # Evaluate based on context type
        return self._evaluate_with_context(ctx_obj, repo_context)

    def _evaluate_with_context(
        self, ctx: RepoContext, repo_context: dict
    ) -> float:
        """Evaluate performance claims using AI + heuristics."""
        readme = getattr(ctx, "readme_text", "") or ""
        card_data = getattr(ctx, "card_data", {}) or {}
        
        # Safely convert card_data to string
        try:
            card_data_str = str(card_data) if card_data else ""
        except Exception as e:
            logger.warning(f"PerformanceClaims: Failed to convert card_data to string: {e}")
            card_data_str = ""
        
        is_hf = bool(getattr(ctx, "hf_id", None))

        combined_docs = readme + "\n" + card_data_str

        if not combined_docs.strip() or combined_docs.strip() == "{}":
            return 0.0

        # Try AI-enhanced analysis first
        if self.use_ai:
            try:
                ai_score = self._evaluate_with_ai(readme, card_data_str, repo_context)
                if ai_score >= 0.0:
                    return ai_score
            except Exception as e:
                logger.warning(f"PerformanceClaims: AI analysis exception: {e}")

        # Fallback to rule-based heuristics
        logger.info("PerformanceClaims: Using rule-based fallback")
        if is_hf:
            return self._evaluate_hf_heuristic(card_data_str, repo_context)
        else:
            return self._evaluate_github_heuristic(readme, repo_context)

    def _evaluate_with_ai(
        self, readme: str, docs: str, repo_context: dict
    ) -> float:
        """Evaluate using LLM analyzer."""
        try:
            analyzer = get_llm_analyzer()
            score, details = analyzer.analyze_performance_claims(readme, docs)

            if score >= 0.0:
                logger.info(
                    f"PerformanceClaims: AI analysis successful, score={score:.3f}"
                )
                repo_context["_performanceclaims_details"] = {
                    "type": "ai_analysis",
                    "score": score,
                    **details,
                }
                return score

        except Exception as e:
            logger.warning(f"PerformanceClaims: AI analysis failed: {e}")

        return -1.0

    def _evaluate_hf_heuristic(self, card_data_str: str, repo_context: dict) -> float:
        """Rule-based evaluation for HF model cards."""
        if not card_data_str or card_data_str == "{}":
            return 0.3  # Default score for models without card data

        card_text = card_data_str.lower()

        claim_indicators = 0
        claim_types = []

        metrics_patterns = [
            (r"accuracy.*?[\d.]+", "accuracy"),
            (r"f1.*?[\d.]+", "f1_score"),
            (r"bleu.*?[\d.]+", "bleu"),
            (r"perplexity.*?[\d.]+", "perplexity"),
            (r"rouge.*?[\d.]+", "rouge"),
        ]

        for pattern, metric_name in metrics_patterns:
            if re.search(pattern, card_text):
                claim_indicators += 1
                claim_types.append(metric_name)

        if "benchmark" in card_text or "evaluation" in card_text:
            claim_indicators += 1
            claim_types.append("benchmark")

        score = min(1.0, 0.3 + (claim_indicators * 0.15))

        repo_context["_performanceclaims_details"] = {
            "type": "hf_heuristic",
            "claims_found": claim_indicators,
            "claim_types": claim_types,
        }

        return score

    def _evaluate_github_heuristic(self, readme: str, repo_context: dict) -> float:
        """Rule-based evaluation for GitHub README."""
        if not readme:
            return 0.0

        readme_lower = readme.lower()
        claim_indicators = 0
        claim_types = []

        # Keywords with weights
        perf_keywords = {
            "performance": 1,
            "benchmark": 2,
            "accuracy": 1,
            "results": 1,
            "evaluation": 1,
            "baseline": 1,
            "state-of-the-art": 2,
            "sota": 2,
            "metrics": 1,
        }

        for keyword, weight in perf_keywords.items():
            if keyword in readme_lower:
                claim_indicators += weight
                claim_types.append(keyword)

        # Numeric metrics
        metric_patterns = [
            (r"\d+\.?\d*\s*%\s*(accuracy|precision|recall|f1)", "percentage_metric"),
            (r"f1[:\s-]+[\d.]+", "f1_score"),
            (r"precision[:\s-]+[\d.]+", "precision"),
            (r"recall[:\s-]+[\d.]+", "recall"),
            (r"bleu[:\s-]+[\d.]+", "bleu"),
            (r"accuracy[:\s-]+[\d.]+%?", "accuracy_score"),
        ]

        for pattern, metric_name in metric_patterns:
            if re.search(pattern, readme_lower):
                claim_indicators += 2
                claim_types.append(metric_name)

        # Tables
        if "|" in readme:
            table_count = readme.count("|---")
            if table_count > 0:
                claim_indicators += min(3, table_count)
                claim_types.append(f"tables_{table_count}")

        # Research references
        research_patterns = [
            (r"arxiv\.org", "arxiv"),
            (r"@inproceedings|@article", "citation"),
            (r"published\s+(?:in|at)", "publication"),
        ]

        for pattern, indicator in research_patterns:
            if re.search(pattern, readme_lower):
                claim_indicators += 2
                claim_types.append(indicator)

        score = min(1.0, 0.2 + (claim_indicators * 0.08))

        repo_context["_performanceclaims_details"] = {
            "type": "github_heuristic",
            "claims_found": claim_indicators,
            "claim_types": list(set(claim_types)),
        }

        return score

    def get_description(self) -> str:
        return (
            "Evaluates presence and quality of performance claims using AI "
            "and pattern matching"
        )
