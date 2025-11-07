"""
Performance Claims Metric.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Dict

from src.repo_context import RepoContext
from .base_metric import BaseMetric

logger = logging.getLogger(__name__)


class PerformanceClaimsMetric(BaseMetric):
    def __init__(self, weight: float = 0.08):
        super().__init__(name="PerformanceClaims", weight=weight)

    def evaluate(self, repo_context: dict) -> float:
        ctx_obj = repo_context.get("_ctx_obj")
        if not isinstance(ctx_obj, RepoContext):
            return 0.0

        # For HF models, check model card
        is_hf = bool(getattr(ctx_obj, 'hf_id', None))
        if is_hf:
            return self._evaluate_hf_claims(ctx_obj, repo_context)
        
        # For GitHub, check README and docs
        return self._evaluate_github_claims(ctx_obj, repo_context)

    def _evaluate_hf_claims(self, ctx: RepoContext, repo_context: dict) -> float:
        """Evaluate performance claims in HF model card."""
        card_data = getattr(ctx, 'card_data', {}) or {}
        
        claim_indicators = 0
        claim_types = []
        
        # Check for common performance metrics in card
        card_text = str(card_data).lower()
        
        metrics_patterns = [
            (r'accuracy[:\s]+[\d.]+', 'accuracy'),
            (r'f1[:\s]+[\d.]+', 'f1_score'),
            (r'bleu[:\s]+[\d.]+', 'bleu'),
            (r'perplexity[:\s]+[\d.]+', 'perplexity'),
            (r'rouge[:\s]+[\d.]+', 'rouge'),
        ]
        
        for pattern, metric_name in metrics_patterns:
            if re.search(pattern, card_text):
                claim_indicators += 1
                claim_types.append(metric_name)
        
        # Check for benchmark results
        if 'benchmark' in card_text or 'evaluation' in card_text:
            claim_indicators += 1
            claim_types.append('benchmark')
        
        score = min(1.0, 0.3 + (claim_indicators * 0.15))
        
        repo_context["_performanceclaims_details"] = {
            "type": "hf_model_card",
            "claims_found": claim_indicators,
            "claim_types": claim_types
        }
        
        return score

    def _evaluate_github_claims(self, ctx: RepoContext, repo_context: dict) -> float:
        """Evaluate performance claims in GitHub README."""
        readme = getattr(ctx, 'readme_content', '') or ''
        
        if not readme:
            return 0.0
        
        readme_lower = readme.lower()
        
        claim_indicators = 0
        claim_types = []
        
        # Look for performance-related keywords
        perf_keywords = ['performance', 'benchmark', 'accuracy', 'results', 'evaluation']
        for keyword in perf_keywords:
            if keyword in readme_lower:
                claim_indicators += 1
                claim_types.append(keyword)
        
        # Look for numeric metrics
        metric_patterns = [
            (r'\d+\.?\d*\s*%\s*accuracy', 'accuracy_percentage'),
            (r'f1[:\s-]+[\d.]+', 'f1_score'),
            (r'precision[:\s-]+[\d.]+', 'precision'),
            (r'recall[:\s-]+[\d.]+', 'recall'),
            (r'bleu[:\s-]+[\d.]+', 'bleu'),
            (r'score[:\s-]+[\d.]+', 'generic_score'),
        ]
        
        for pattern, metric_name in metric_patterns:
            if re.search(pattern, readme_lower):
                claim_indicators += 1
                claim_types.append(metric_name)
        
        # Look for tables (common in benchmark results)
        if '|' in readme and '---' in readme:  # Markdown table indicators
            claim_indicators += 1
            claim_types.append('table_results')
        
        # Look for citations/papers (indicates research backing)
        if 'arxiv' in readme_lower or 'paper' in readme_lower or 'cite' in readme_lower:
            claim_indicators += 1
            claim_types.append('research_paper')
        
        # Calculate score
        score = min(1.0, 0.2 + (claim_indicators * 0.15))
        
        repo_context["_performanceclaims_details"] = {
            "type": "github_readme",
            "claims_found": claim_indicators,
            "claim_types": list(set(claim_types))
        }
        
        return score

    def get_description(self) -> str:
        return "Evaluates presence and quality of performance claims"
