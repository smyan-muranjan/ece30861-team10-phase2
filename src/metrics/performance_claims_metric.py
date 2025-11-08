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
        if not isinstance(repo_context, dict):
            return 0.0
        
        ctx_obj = repo_context.get("_ctx_obj")
        if not isinstance(ctx_obj, RepoContext):
            return 0.0

        # Check for linked GitHub
        linked_code = getattr(ctx_obj, 'linked_code', [])
        if linked_code:
            for code_ctx in linked_code:
                if hasattr(code_ctx, 'readme_content'):
                    logger.info("PerformanceClaims: Using linked GitHub context")
                    return self._evaluate_github_claims(code_ctx, repo_context)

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
            (r'accuracy.*?[\d.]+', 'accuracy'),
            (r'f1.*?[\d.]+', 'f1_score'),
            (r'bleu.*?[\d.]+', 'bleu'),
            (r'perplexity.*?[\d.]+', 'perplexity'),
            (r'rouge.*?[\d.]+', 'rouge'),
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
        
        # Look for performance-related keywords (more comprehensive)
        perf_keywords = {
            'performance': 1,
            'benchmark': 2,  # Higher weight
            'accuracy': 1,
            'results': 1,
            'evaluation': 1,
            'baseline': 1,
            'state-of-the-art': 2,
            'sota': 2,
            'metrics': 1
        }
        
        for keyword, weight in perf_keywords.items():
            if keyword in readme_lower:
                claim_indicators += weight
                claim_types.append(keyword)
        
        # Look for numeric metrics (comprehensive patterns)
        metric_patterns = [
            (r'\d+\.?\d*\s*%\s*(accuracy|precision|recall|f1)', 'percentage_metric'),
            (r'f1[:\s-]+[\d.]+', 'f1_score'),
            (r'precision[:\s-]+[\d.]+', 'precision'),
            (r'recall[:\s-]+[\d.]+', 'recall'),
            (r'bleu[:\s-]+[\d.]+', 'bleu'),
            (r'accuracy[:\s-]+[\d.]+%?', 'accuracy_score'),
            (r'score[:\s-]+[\d.]+', 'generic_score'),
            (r'error\s+rate[:\s-]+[\d.]+%?', 'error_rate'),
        ]
        
        for pattern, metric_name in metric_patterns:
            if re.search(pattern, readme_lower):
                claim_indicators += 2  # Numeric metrics are strong evidence
                claim_types.append(metric_name)
        
        # Look for tables (common in benchmark results)
        if '|' in readme:
            # Count markdown tables
            table_count = readme.count('|---')
            if table_count > 0:
                claim_indicators += min(3, table_count)  # Up to 3 points for tables
                claim_types.append(f'markdown_tables_{table_count}')
        
        # Look for research paper references
        research_patterns = [
            (r'arxiv\.org', 'arxiv_paper'),
            (r'@inproceedings|@article|@misc', 'bibtex_citation'),
            (r'\bpaper\b.*\blink\b', 'paper_link'),
            (r'published\s+(?:in|at)', 'publication'),
            (r'cite\s+this', 'citation_request'),
        ]
        
        for pattern, indicator in research_patterns:
            if re.search(pattern, readme_lower):
                claim_indicators += 2
                claim_types.append(indicator)
        
        # Look for specific benchmark names (GLUE, SQuAD, etc.)
        benchmark_names = [
            'glue', 'squad', 'superglue', 'imagenet', 'coco', 
            'mnli', 'qnli', 'qqp', 'sst', 'cola', 'mrpc', 'rte'
        ]
        
        for benchmark in benchmark_names:
            if benchmark in readme_lower:
                claim_indicators += 2
                claim_types.append(f'benchmark_{benchmark}')
        
        # Calculate score
        # More generous scoring: 0.2 base + indicators contribute more
        score = min(1.0, 0.2 + (claim_indicators * 0.08))
        
        repo_context["_performanceclaims_details"] = {
            "type": "github_readme",
            "claims_found": claim_indicators,
            "claim_types": list(set(claim_types))  # Remove duplicates
        }
        
        return score

    def get_description(self) -> str:
        return "Evaluates presence and quality of performance claims"
