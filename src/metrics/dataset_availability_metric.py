"""
Dataset Availability Metric.
"""

from __future__ import annotations

import logging

from src.repo_context import RepoContext

from .base_metric import BaseMetric

logger = logging.getLogger(__name__)


class DatasetAvailabilityMetric(BaseMetric):
    def __init__(self, weight: float = 0.08):
        super().__init__(name="DatasetAvailability", weight=weight)

    def evaluate(self, repo_context: dict) -> float:
        if not isinstance(repo_context, dict):
            return 0.0

        ctx_obj = repo_context.get("_ctx_obj")
        if not isinstance(ctx_obj, RepoContext):
            return 0.0

        # Check for linked code/dataset contexts
        linked_code = getattr(ctx_obj, "linked_code", [])
        linked_dataset = getattr(ctx_obj, "linked_dataset", [])

        if linked_code:
            for code_ctx in linked_code:
                result = self._check_dataset_files(code_ctx, repo_context)
                if result > 0:
                    return result

        if linked_dataset:
            logger.info("DatasetAvailability: Dataset context linked")
            repo_context["_datasetavailability_details"] = {"type": "linked_dataset"}
            return 1.0

        # Check direct context
        return self._check_dataset_files(ctx_obj, repo_context)

    def _check_dataset_files(self, ctx: RepoContext, repo_context: dict) -> float:
        """Check for dataset files in context."""
        files = getattr(ctx, "files", []) or []

        dataset_extensions = [
            ".csv",
            ".json",
            ".jsonl",
            ".parquet",
            ".tfrecord",
            ".txt",
            ".tsv",
            ".h5",
            ".hdf5",
            ".pkl",
            ".pickle",
        ]
        dataset_dirs = ["data/", "dataset/", "datasets/", "corpus/"]

        dataset_file_count = 0
        for f in files:
            path = str(getattr(f, "path", "")).lower()
            if any(path.endswith(ext) for ext in dataset_extensions):
                dataset_file_count += 1
            if any(dir_name in path for dir_name in dataset_dirs):
                dataset_file_count += 1

        if dataset_file_count > 0:
            score = min(1.0, 0.5 + (dataset_file_count * 0.05))
            repo_context["_datasetavailability_details"] = {
                "type": "files_detected",
                "count": dataset_file_count,
            }
            return score

        # For HF models, check if it's a known model type that doesn't need datasets
        is_hf = bool(getattr(ctx, "hf_id", None))
        if is_hf:
            repo_context["_datasetavailability_details"] = {"type": "hf_model"}
            return 0.6  # Moderate score for HF models

        return 0.0

    def get_description(self) -> str:
        return "Checks for availability of training/evaluation datasets"
