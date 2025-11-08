# File: tests/test_community_rating_metric.py
"""Tests for refactored CommunityRatingMetric."""

import pytest
from unittest.mock import MagicMock
from src.metrics.community_rating_metric import CommunityRatingMetric
from src.repo_context import RepoContext

def make_ctx(hf_id=None, gh_url=None, linked_code=None):
    """Create a mock repository context for testing."""
    ctx = MagicMock(spec=RepoContext)
    ctx.hf_id = hf_id
    ctx.gh_url = gh_url
    ctx.linked_code = linked_code if linked_code is not None else []
    return ctx

class TestCommunityRatingMetric:

    def test_community_rating_bad_input(self):
        """Test that bad inputs return 0.0."""
        metric = CommunityRatingMetric()
        # FIX: Assert 0.0 instead of expecting an error
        assert metric.evaluate(None) == 0.0
        assert metric.evaluate({}) == 0.0
        assert metric.evaluate({"_ctx_obj": None}) == 0.0

    def test_community_rating_direct_github(self):
        """Test a direct GitHub repo scores 0.7."""
        metric = CommunityRatingMetric()
        ctx = make_ctx(gh_url="github.com/org/repo")
        repo_context = {"_ctx_obj": ctx}
        assert metric.evaluate(repo_context) == 0.7

    def test_community_rating_hf_model_with_linked_github(self):
        """Test an HF model with linked GitHub scores 0.7."""
        metric = CommunityRatingMetric()
        linked_ctx = make_ctx(gh_url="github.com/org/repo")
        base_ctx = make_ctx(hf_id="org/model", linked_code=[linked_ctx])
        repo_context = {"_ctx_obj": base_ctx}
        assert metric.evaluate(repo_context) == 0.7

    def test_community_rating_hf_model_major_org(self):
        """Test an HF model from a major org (e.g., google) scores 0.8."""
        metric = CommunityRatingMetric()
        ctx = make_ctx(hf_id="google/bert")
        repo_context = {"_ctx_obj": ctx}
        assert metric.evaluate(repo_context) == 0.8
        
        ctx_gpt = make_ctx(hf_id="openai/gpt-2")
        repo_context_gpt = {"_ctx_obj": ctx_gpt}
        assert metric.evaluate(repo_context_gpt) == 0.8

    def test_community_rating_hf_model_minor_org(self):
        """Test an HF model from a minor org scores 0.6."""
        metric = CommunityRatingMetric()
        ctx = make_ctx(hf_id="some_user/my_model")
        repo_context = {"_ctx_obj": ctx}
        assert metric.evaluate(repo_context) == 0.6

    def test_community_rating_no_context(self):
        """Test a context with no hf_id or gh_url scores 0.0."""
        metric = CommunityRatingMetric()
        ctx = make_ctx()
        repo_context = {"_ctx_obj": ctx}
        assert metric.evaluate(repo_context) == 0.0

    def test_community_rating_get_description(self):
        """Test description method."""
        metric = CommunityRatingMetric()
        desc = metric.get_description()
        assert isinstance(desc, str)
        assert "community" in desc.lower()
