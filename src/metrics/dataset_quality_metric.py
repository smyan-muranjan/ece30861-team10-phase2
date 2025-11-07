"""
Dataset Quality Metric.
"""

from __future__ import annotations

import logging
from typing import Any, Dict

from src.repo_context import RepoContext
from .base_metric import BaseMetric

logger = logging.getLogger(__name__)


class DatasetQualityMetric(BaseMetric):
    def __init__(self, weight: float = 0.08):
        super().__init__(name="DatasetQuality", weight=weight)

    def evaluate(self, repo_context: dict) -> float:
        ctx_obj = repo_context.get("_ctx_obj")
        if not isinstance(ctx_obj, RepoContext):
            return 0.0

        # Check for linked contexts
        linked_code = getattr(ctx_obj, 'linked_code', [])
        linked_dataset = getattr(ctx_obj, 'linked_dataset', [])
        
        if linked_dataset:
            logger.info("DatasetQuality: Using linked dataset context")
            repo_context["_datasetquality_details"] = {"type": "linked_dataset"}
            return 0.8
        
        if linked_code:
            for code_ctx in linked_code:
                result = self._evaluate_dataset_quality(code_ctx, repo_context)
                if result > 0:
                    return result
        
        return self._evaluate_dataset_quality(ctx_obj, repo_context)

    def _evaluate_dataset_quality(self, ctx: RepoContext, repo_context: dict) -> float:
        """Evaluate dataset quality."""
        files = getattr(ctx, 'files', []) or []
        
        quality_indicators = {
            'has_readme': False,
            'has_schema': False,
            'has_validation': False,
            'documented': False
        }
        
        for f in files:
            path = str(getattr(f, 'path', '')).lower()
            
            if 'readme' in path or 'data_card' in path:
                quality_indicators['has_readme'] = True
            if 'schema' in path or '.xsd' in path or 'metadata' in path:
                quality_indicators['has_schema'] = True
            if 'validation' in path or 'verify' in path:
                quality_indicators['has_validation'] = True
            if 'docs' in path and 'data' in path:
                quality_indicators['documented'] = True
        
        score = sum(quality_indicators.values()) * 0.25
        
        repo_context["_datasetquality_details"] = {
            "type": "quality_analysis",
            "indicators": quality_indicators
        }
        
        # For HF models without dataset info, give moderate score
        is_hf = bool(getattr(ctx, 'hf_id', None))
        if is_hf and score == 0:
            repo_context["_datasetquality_details"] = {"type": "hf_default"}
            return 0.5
        
        return score

    def get_description(self) -> str:
        return "Evaluates dataset documentation and validation quality"
