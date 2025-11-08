# File: tests/test_dataset_availability_metric.py
"""Tests for DatasetAvailabilityMetric."""

import pytest
from unittest.mock import MagicMock
from src.metrics.dataset_availability_metric import DatasetAvailabilityMetric
from src.repo_context import RepoContext, FileInfo

def make_ctx(hf_id=None, gh_url=None, files=None, linked_dataset=None, linked_code=None):
    """Create a mock repository context for testing."""
    ctx = MagicMock(spec=RepoContext)
    ctx.hf_id = hf_id
    ctx.gh_url = gh_url
    ctx.files = files if files is not None else []
    ctx.linked_dataset = linked_dataset if linked_dataset is not None else []
    ctx.linked_code = linked_code if linked_code is not None else []
    return ctx

class TestDatasetAvailabilityMetric:

    def test_availability_bad_input(self):
        """Test that bad inputs return 0.0."""
        metric = DatasetAvailabilityMetric()
        assert metric.evaluate(None) == 0.0
        assert metric.evaluate({}) == 0.0
        assert metric.evaluate({"_ctx_obj": None}) == 0.0

    def test_availability_with_linked_dataset(self):
        """Test context with a linked_dataset scores 1.0."""
        metric = DatasetAvailabilityMetric()
        linked_ds_ctx = make_ctx()
        base_ctx = make_ctx(linked_dataset=[linked_ds_ctx])
        repo_context = {"_ctx_obj": base_ctx}
        assert metric.evaluate(repo_context) == 1.0

    def test_availability_with_linked_code_with_data(self):
        """Test context with linked_code containing data files."""
        metric = DatasetAvailabilityMetric()
        files = [FileInfo(path="data/train.csv", size_bytes=100, ext="csv")]
        linked_code_ctx = make_ctx(files=files)
        base_ctx = make_ctx(linked_code=[linked_code_ctx])
        repo_context = {"_ctx_obj": base_ctx}
        # Score = 0.5 (base) + 1 * 0.05 = 0.55
        assert abs(metric.evaluate(repo_context) - 0.55) < 0.001

    def test_availability_direct_github_with_data(self):
        """Test a direct GitHub repo with data files."""
        metric = DatasetAvailabilityMetric()
        files = [
            FileInfo(path="dataset/data.jsonl", size_bytes=100, ext="jsonl"),
            FileInfo(path="my_data.parquet", size_bytes=100, ext="parquet")
        ]
        ctx = make_ctx(gh_url="github.com/org/repo", files=files)
        repo_context = {"_ctx_obj": ctx}
        # Score = 0.5 (base) + 2 * 0.05 = 0.6
        assert abs(metric.evaluate(repo_context) - 0.6) < 0.001

    def test_availability_pure_hf_model(self):
        """Test a pure HF model (no links, no files) scores 0.6."""
        metric = DatasetAvailabilityMetric()
        ctx = make_ctx(hf_id="org/model")
        repo_context = {"_ctx_obj": ctx}
        assert metric.evaluate(repo_context) == 0.6

    def test_availability_no_files_no_links(self):
        """Test a context with no files, links, or hf_id scores 0.0."""
        metric = DatasetAvailabilityMetric()
        ctx = make_ctx()
        repo_context = {"_ctx_obj": ctx}
        assert metric.evaluate(repo_context) == 0.0

    def test_availability_get_description(self):
        """Test description method."""
        metric = DatasetAvailabilityMetric()
        desc = metric.get_description()
        assert isinstance(desc, str)
        assert "availability" in desc.lower()
