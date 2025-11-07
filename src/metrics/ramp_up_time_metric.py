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
        
        if not doc_content:
            return 0.0
        
        rampup_indicators = {
            'installation': False,
            'quickstart': False,
            'examples': False,
            'api_docs': False,
            'tutorial': False,
            'usage': False
        }
        
        # More comprehensive checks
        if re.search(r'install|setup|pip\s+install|requirements|dependencies', doc_lower):
            rampup_indicators['installation'] = True
        if 'quickstart' in doc_lower or 'getting started' in doc_lower or 'quick start' in doc_lower:
            rampup_indicators['quickstart'] = True
        if 'example' in doc_lower or 'demo' in doc_lower:
            rampup_indicators['examples'] = True
        if 'api' in doc_lower or 'reference' in doc_lower or 'documentation' in doc_lower:
            rampup_indicators['api_docs'] = True
        if 'tutorial' in doc_lower or 'guide' in doc_lower or 'how to' in doc_lower:
            rampup_indicators['tutorial'] = True
        if 'usage' in doc_lower or 'using' in doc_lower:
            rampup_indicators['usage'] = True
        
        # Code examples boost score significantly
        has_code_blocks = '```'
        has_imports = 'import ' in doc_content or 'from ' in doc_content
        has_code = has_code_blocks or has_imports
        
        # Calculate score
        indicator_count = sum(rampup_indicators.values())
        base_score = indicator_count * 0.12  # Up to 0.72 from indicators
        
        if has_code:
            base_score += 0.2  # Big bonus for code examples
        
        # README length bonus (longer = more detailed)
        if len(readme) > 5000:
            base_score += 0.1
        elif len(readme) > 2000:
            base_score += 0.05
        
        score = min(1.0, base_score)
        
        repo_context["_rampuptime_details"] = {
            "type": "documentation_analysis",
            "indicators": rampup_indicators,
            "has_code_examples": has_code,
            "readme_length": len(readme)
        }
        
        return score

    def get_description(self) -> str:
        return "Evaluates ease of onboarding through documentation quality"
