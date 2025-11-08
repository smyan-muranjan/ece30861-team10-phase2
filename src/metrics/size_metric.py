"""
Size Metric.
"""

from __future__ import annotations

import logging
from typing import Any, Dict

from src.repo_context import RepoContext
from .base_metric import BaseMetric

logger = logging.getLogger(__name__)


class SizeMetric(BaseMetric):
    def __init__(self, weight: float = 0.04):
        super().__init__(name="Size", weight=weight)

    def evaluate(self, repo_context: dict) -> float:
        if not isinstance(repo_context, dict):
            return 0.0
        
        ctx_obj = repo_context.get("_ctx_obj")
        if not isinstance(ctx_obj, RepoContext):
            return 0.0

        files = getattr(ctx_obj, 'files', []) or []
        
        if not files:
            # For HF models without file info, give moderate score
            is_hf = bool(getattr(ctx_obj, 'hf_id', None))
            if is_hf:
                repo_context["_size_details"] = {"type": "hf_no_files"}
                return 0.7
            return 0.0
        
        total_size = 0
        file_count = len(files)
        
        for f in files:
            size = getattr(f, 'size', 0) or getattr(f, 'size_bytes', 0) or 0
            try:
                total_size += int(size)
            except (ValueError, TypeError):
                pass
        
        # Score based on reasonable size (not too small, not too large)
        # Optimal range: 1KB - 100MB
        if total_size == 0:
            score = 0.3
        elif total_size < 1000:  # < 1KB
            score = 0.4
        elif total_size < 100_000_000:  # < 100MB
            score = 1.0
        elif total_size < 1_000_000_000:  # < 1GB
            score = 0.8
        else:  # >= 1GB
            score = 0.6
        
        repo_context["_size_details"] = {
            "type": "size_analysis",
            "total_bytes": total_size,
            "file_count": file_count
        }
        
        return score

    def get_description(self) -> str:
        return "Evaluates artifact size appropriateness"
