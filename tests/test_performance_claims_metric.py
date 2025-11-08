"""Tests for refactored PerformanceClaimsMetric."""

import pytest
from unittest.mock import MagicMock
from src.metrics.performance_claims_metric import PerformanceClaimsMetric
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

class TestPerformanceClaimsMetric:

    def test_claims_bad_input(self):
        """Test bad inputs return 0.0."""
        metric = PerformanceClaimsMetric()
        assert metric.evaluate(None) == 0.0
        assert metric.evaluate({}) == 0.0
        assert metric.evaluate({"_ctx_obj": None}) == 0.0

    def test_claims_hf_model_card(self):
        """Test HF model with claims in card_data."""
        metric = PerformanceClaimsMetric()
        card = {"content": "Achieves 99.5% accuracy and F1: 0.9. On benchmark XYZ."}
        ctx = make_ctx(hf_id="m", card_data=card)
        assert abs(metric.evaluate({"_ctx_obj": ctx}) - 0.75) < 0.01

    def test_claims_hf_model_no_claims(self):
        """Test HF model with no claims in card_data."""
        metric = PerformanceClaimsMetric()
        ctx = make_ctx(hf_id="m", card_data={"content": "A model."})
        assert abs(metric.evaluate({"_ctx_obj": ctx}) - 0.3) < 0.01

    def test_claims_github_repo_readme(self):
        """Test GitHub repo with claims in README."""
        metric = PerformanceClaimsMetric()
        readme = """
        # Performance
        We get 90% accuracy on GLUE.
        See the paper on arxiv.org.
        | Task | Score |
        |---|---|
        | MNLI | 90.2 |
        
        Cite us: @article{...}
        """
        ctx = make_ctx(gh_url="g", readme_content=readme)
        repo_context = {"_ctx_obj": ctx}
        score = metric.evaluate(repo_context)
        # Actual
