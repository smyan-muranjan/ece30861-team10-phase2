# File: tests/test_ramp_up_time_metric.py
"""Tests for refactored RampUpTimeMetric."""

import pytest
from unittest.mock import MagicMock, patch
from src.metrics.ramp_up_time_metric import RampUpTimeMetric
from src.repo_context import RepoContext

def make_ctx(hf_id=None, gh_url=None, card_data=None, readme_content=None, linked_code=None):
    """Create a mock repository context for testing."""
    ctx = MagicMock(spec=RepoContext)
    ctx.hf_id = hf_id
    ctx.gh_url = gh_url
    ctx.card_data = card_data if card_data is not None else {}
    ctx.readme_content = readme_content if readme_content is not None else ""
    ctx.linked_code = linked_code if linked_code is not None else []
    return ctx

class TestRampUpTimeMetric:

    def test_rampup_bad_input(self):
        """Test bad inputs return 0.0."""
        metric = RampUpTimeMetric()
        assert metric.evaluate(None) == 0.0
        assert metric.evaluate({}) == 0.0
        assert metric.evaluate({"_ctx_obj": None}) == 0.0

    def test_rampup_no_docs(self):
        """Test no docs returns 0.0."""
        metric = RampUpTimeMetric()
        ctx = make_ctx(hf_id="m")
        repo_context = {"_ctx_obj": ctx}
        assert metric.evaluate(repo_context) == 0.0

    def test_rampup_all_signals(self):
        """Test all signals present scores 1.0."""
        metric = RampUpTimeMetric()
        readme = """
        # My Project
        ## Installation
        `pip install transformers`
        ## Quickstart
        `from transformers import pipeline`
        ## Usage
        Here is how to use it.
        ## API
        See the docs.
        ## Tutorial
        A full guide.
        ## Requirements
        requirements.txt
        ## Citation
        Please cite our paper @arxiv
        ... (imagine 10000 chars of text) ...
        """ + ("a" * 10001) # For length bonus
        
        # Add headers to trigger max bonus
        readme_full = readme + "\n## H8\n## H9\n## H10\n## H11"
        ctx = make_ctx(gh_url="g", readme_content=readme_full)
        repo_context = {"_ctx_obj": ctx}
        
        # 8 indicators * 0.10 = 0.8
        # + 0.15 (code)
        # + 0.10 (len > 10k)
        # + 0.05 (headers > 10)
        # TOTAL = 1.1, clamped to 1.0
        score = metric.evaluate(repo_context)
        assert score == 1.0
        
        details = repo_context["_rampuptime_details"]
        assert details["indicator_count"] == 8
        assert details["has_code_examples"] is True
        assert details["header_count"] > 10
        assert details["readme_length"] > 10000

    def test_rampup_some_signals(self):
        """Test a few signals and length bonus."""
        metric = RampUpTimeMetric()
        readme = """
        # My Project
        ## Install
        `pip install .`
        ## Usage
        `python run.py`
        """ + ("a" * 5001) # For length bonus
        
        ctx = make_ctx(gh_url="g", readme_content=readme)
        repo_context = {"_ctx_obj": ctx}
        
        # 2 indicators (installation, usage) * 0.10 = 0.2
        # + 0.15 (code)
        # + 0.07 (len > 5k)
        # + 0.0 (headers = 3)
        # TOTAL = 0.42
        assert abs(metric.evaluate(repo_context) - 0.42) < 0.001

    def test_rampup_hf_with_linked_github(self):
        """Test HF model with linked GitHub uses GitHub logic."""
        metric = RampUpTimeMetric()
        linked_ctx = make_ctx(gh_url="g", readme_content="## Quickstart\nRun this.")
        base_ctx = make_ctx(hf_id="m", linked_code=[linked_ctx])
        repo_context = {"_ctx_obj": base_ctx}
        
        # 1 indicator (quickstart) * 0.10 = 0.1
        # + 0.0 (code)
        # + 0.0 (len)
        # + 0.0 (headers = 1)
        # TOTAL = 0.1
        assert abs(metric.evaluate(repo_context) - 0.1) < 0.001

    def test_rampup_get_description(self):
        """Test description method."""
        metric = RampUpTimeMetric()
        desc = metric.get_description()
        assert isinstance(desc, str)
        assert "documentation" in desc.lower()
