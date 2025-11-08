"""
Ramp Up Time Metric.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Dict

from src.repo_context import RepoContext
from .base_metric import BaseMetric

logger = logging.getLogger(__name__)


class RampUpTimeMetric(BaseMetric):
    def __init__(self, weight: float = 0.08):
        super().__init__(name="RampUpTime", weight=weight)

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
                    logger.info("RampUpTime: Using linked GitHub context")
                    return self._evaluate_documentation(code_ctx, repo_context)
        
        # Direct evaluation
        return self._evaluate_documentation(ctx_obj, repo_context)

    def _evaluate_documentation(self, ctx: RepoContext, repo_context: dict) -> float:
        """Evaluate documentation quality for ramp-up."""
        readme = getattr(ctx, 'readme_content', '') or ''
        card_data = getattr(ctx, 'card_data', {}) or {}
        
        # Combine README and model card
        doc_content = readme + str(card_data)
        doc_lower = doc_content.lower()
        
        if not doc_content.strip() or doc_content.strip() == "{}":
            return 0.0
        
        rampup_indicators = {
            'installation': False,
            'quickstart': False,
            'examples': False,
            'api_docs': False,
            'tutorial': False,
            'usage': False,
            'requirements': False,
            'citation': False
        }
        
        # Comprehensive checks with multiple patterns
        if re.search(r'install|setup|pip\s+install|requirements|dependencies|conda\s+install', doc_lower):
            rampup_indicators['installation'] = True
        
        if re.search(r'quickstart|getting\s+started|quick\s+start|first\s+steps', doc_lower):
            rampup_indicators['quickstart'] = True
        
        if re.search(r'example|demo|sample|illustration', doc_lower):
            rampup_indicators['examples'] = True
        
        if re.search(r'\bapi\b|reference|documentation|docs', doc_lower):
            rampup_indicators['api_docs'] = True
        
        if re.search(r'tutorial|guide|walkthrough|how\s+to', doc_lower):
            rampup_indicators['tutorial'] = True
        
        if re.search(r'usage|using|how\s+to\s+use', doc_lower):
            rampup_indicators['usage'] = True
        
        if re.search(r'requirements\.txt|setup\.py|pyproject\.toml|package\.json', doc_lower):
            rampup_indicators['requirements'] = True
        
        if re.search(r'citation|cite|bibtex|arxiv|paper', doc_lower):
            rampup_indicators['citation'] = True
        
        # Code examples boost score significantly
        has_code_blocks = '```' in doc_lower
        has_imports = re.search(r'\bimport\s+\w+|\bfrom\s+\w+', doc_content)
        has_code = bool(has_code_blocks or has_imports)
        
        # Calculate score
        indicator_count = sum(rampup_indicators.values())
        base_score = indicator_count * 0.10  # Each indicator worth 0.10 (up to 0.80)
        
        if has_code:
            base_score += 0.15  # Big bonus for code examples
        
        # README length bonus (longer = more detailed)
        readme_len = len(readme)
        if readme_len > 10000:
            base_score += 0.10
        elif readme_len > 5000:
            base_score += 0.07
        elif readme_len > 2000:
            base_score += 0.05
        
        # Bonus for well-structured docs (multiple headers)
        header_count = len(re.findall(r'^#+\s+', doc_content, re.MULTILINE))
        if header_count > 10:
            base_score += 0.05
        elif header_count > 5:
            base_score += 0.03
        
        score = min(1.0, base_score)
        
        repo_context["_rampuptime_details"] = {
            "type": "documentation_analysis",
            "indicators": rampup_indicators,
            "indicator_count": indicator_count,
            "has_code_examples": has_code,
            "readme_length": readme_len,
            "header_count": header_count
        }
        
        return score

    def get_description(self) -> str:
        return "Evaluates ease of onboarding through documentation quality"
