# File: tests/test_bus_factor_metric.py
"""Tests for refactored BusFactorMetric."""

import pytest
from unittest.mock import MagicMock, patch
from src.metrics.bus_factor_metric import BusFactorMetric
from src.repo_context import RepoContext

def make_ctx(hf_id=None, gh_url=None, contributors=None, linked_code=None):
    """Create a mock repository context for testing."""
    ctx = MagicMock(spec=RepoContext)
    ctx.hf_id = hf_id
    ctx.gh_url = gh_url
    ctx.contributors = contributors if contributors is not None else []
    ctx.linked_code = linked_code if linked_code is not None else []
    return ctx

class TestBusFactorMetric:

    def test_busfactor_bad_input(self):
        """Test bad inputs return 0.0."""
        metric = BusFactorMetric()
        assert metric.evaluate(None) == 0.0
        assert metric.evaluate({}) == 0.0
        assert metric.evaluate({"_ctx_obj": None}) == 0.0

    def test_busfactor_direct_github_repo(self):
        """Test a direct GitHub repo with 3 contributors."""
        metric = BusFactorMetric()
        contribs = [
            {"contributions": 100},
            {"contributions": 50},
            {"contributions": 50},
        ]
        ctx = make_ctx(gh_url="g", contributors=contribs)
        repo_context = {"_ctx_obj": ctx}
        
        # n = 3, total = 200, max_share = 100/200 = 0.5
        # fairness = 1.0 - 0.5 = 0.5
        # size_norm = min(1.0, (3 - 1) / 9.0) = 2/9 = 0.222...
        # blended = 0.6 * 0.5 + 0.4 * 0.222... = 0.3 + 0.088... = 0.388...
        # score = max(0.33, 0.388...) = 0.388...
        score = metric.evaluate(repo_context)
        assert abs(score - 0.3888) < 0.001
        assert "github_contributors" in repo_context["_busfactor_details"]["type"]

    def test_busfactor_github_repo_single_contrib(self):
        """Test a direct GitHub repo with 1 contributor."""
        metric = BusFactorMetric()
        contribs = [{"contributions": 100}]
        ctx = make_ctx(gh_url="g", contributors=contribs)
        repo_context = {"_ctx_obj": ctx}
        
        # n = 1, total = 100, max_share = 100/100 = 1.0
        # fairness = 1.0 - 1.0 = 0.0
        # size_norm = min(1.0, (1 - 1) / 9.0) = 0.0
        # blended = 0.0
        # score = max(0.33, 0.0) = 0.33
        score = metric.evaluate(repo_context)
        assert abs(score - 0.33) < 0.001

    def test_busfactor_github_no_contrib_data(self):
        """Test a direct GitHub repo with empty contributor list."""
        metric = BusFactorMetric()
        contribs = []
        ctx = make_ctx(gh_url="g", contributors=contribs)
        repo_context = {"_ctx_obj": ctx}
        score = metric.evaluate(repo_context)
        assert score == 0.0 # No contributors, scores 0

    def test_busfactor_github_bad_contrib_data(self):
        """Test a direct GitHub repo with invalid contributor data."""
        metric = BusFactorMetric()
        contribs = [
            {"contributions": "one hundred"}, # Not an int
            MagicMock(contributions=None),     # None value
            {"contributions": 50}
        ]
        ctx = make_ctx(gh_url="g", contributors=contribs)
        repo_context = {"_ctx_obj": ctx}
        
        # Only the {"contributions": 50} is valid.
        # n = 1, total = 50, max_share = 1.0
        # fairness = 0.0, size_norm = 0.0, blended = 0.0
        # score = max(0.33, 0.0) = 0.33
        score = metric.evaluate(repo_context)
        assert abs(score - 0.33) < 0.001
        
    def test_busfactor_github_zero_contributions(self):
        """Test a direct GitHub repo with zero total contributions."""
        metric = BusFactorMetric()
        contribs = [{"contributions": 0}, {"contributions": 0}]
        ctx = make_ctx(gh_url="g", contributors=contribs)
        repo_context = {"_ctx_obj": ctx}
        score = metric.evaluate(repo_context)
        assert score == 0.0 # Total is zero, scores 0

    def test_busfactor_hf_with_linked_github(self):
        """Test HF model with linked GitHub uses GitHub logic."""
        metric = BusFactorMetric()
        contribs = [{"contributions": 100}, {"contributions": 100}]
        linked_ctx = make_ctx(gh_url="g", contributors=contribs)
        base_ctx = make_ctx(hf_id="m", linked_code=[linked_ctx])
        repo_context = {"_ctx_obj": base_ctx}
        
        # n = 2, total = 200, max_share = 100/200 = 0.5
        # fairness = 0.5
        # size_norm = (2-1)/9 = 0.111...
        # blended = 0.6 * 0.5 + 0.4 * 0.111... = 0.3 + 0.044... = 0.344...
        # score = max(0.33, 0.344...) = 0.344...
        score = metric.evaluate(repo_context)
        assert abs(score - 0.3444) < 0.001

    def test_busfactor_hf_major_org(self):
        """Test pure HF model from major org scores 0.8."""
        metric = BusFactorMetric()
        ctx = make_ctx(hf_id="google/bert")
        repo_context = {"_ctx_obj": ctx}
        assert metric.evaluate(repo_context) == 0.8
        assert "hf_major_org" in repo_context["_busfactor_details"]["type"]

    def test_busfactor_hf_minor_org(self):
        """Test pure HF model from minor org scores 0.5."""
        metric = BusFactorMetric()
        ctx = make_ctx(hf_id="user/model")
        repo_context = {"_ctx_obj": ctx}
        assert metric.evaluate(repo_context) == 0.5
        assert "hf_small_org" in repo_context["_busfactor_details"]["type"]

    def test_busfactor_hf_no_org(self):
        """Test pure HF model with no org (user-only) scores 0.3."""
        metric = BusFactorMetric()
        ctx = make_ctx(hf_id="modelname")
        repo_context = {"_ctx_obj": ctx}
        assert metric.evaluate(repo_context) == 0.3
        assert "hf_no_org" in repo_context["_busfactor_details"]["type"]

    def test_busfactor_no_context(self):
        """Test empty context scores 0.0."""
        metric = BusFactorMetric()
        ctx = make_ctx()
        repo_context = {"_ctx_obj": ctx}
        assert metric.evaluate(repo_context) == 0.0

    def test_busfactor_get_description(self):
        """Test description method."""
        metric = BusFactorMetric()
        desc = metric.get_description()
        assert isinstance(desc, str)
        assert "bus factor" in desc.lower()
