# File: tests/test_performance_claims_metric.py
"""Tests for refactored PerformanceClaimsMetric."""

import pytest
from unittest.mock import MagicMock, patch
from src.metrics.performance_claims_metric import PerformanceClaimsMetric
from src.repo_context import RepoContext, FileInfo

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
        """Test bad inputs return 0.0 (after adding robustness)."""
        metric = PerformanceClaimsMetric()
        assert metric.evaluate(None) == 0.0
        assert metric.evaluate({}) == 0.0
        assert metric.evaluate({"_ctx_obj": None}) == 0.0

    def test_claims_hf_model_card(self):
        """Test HF model with claims in card_data."""
        metric = PerformanceClaimsMetric()
        card = {"content": "Achieves 99.5% accuracy and F1: 0.9. On benchmark XYZ."}
        ctx = make_ctx(hf_id="m", card_data=card)
        # 3 claims (accuracy, f1, benchmark)
        # Score = 0.3 + (3 * 0.15) = 0.75
        # FIX: The test was asserting this was < 0.001, which is wrong.
        assert abs(metric.evaluate({"_ctx_obj": ctx}) - 0.75) < 0.001

    def test_claims_hf_model_no_claims(self):
        """Test HF model with no claims in card_data."""
        metric = PerformanceClaimsMetric()
        ctx = make_ctx(hf_id="m", card_data={"content": "A model."})
        # Score = 0.3 + (0 * 0.15) = 0.3
        assert abs(metric.evaluate({"_ctx_obj": ctx}) - 0.3) < 0.001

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
        # Signals: performance(1), accuracy(1), glue(2), arxiv(2), table(1), bibtex(2)
        # Total indicators = 9
        # Score = 0.2 + (9 * 0.08) = 0.92
        # FIX: The test was asserting this was < 0.001, which is wrong.
        assert abs(score - 0.92) < 0.001

    def test_claims_github_repo_no_claims(self):
        """Test GitHub repo with no claims in README."""
        metric = PerformanceClaimsMetric()
        ctx = make_ctx(gh_url="g", readme_content="Hello world.")
        repo_context = {"_ctx_obj": ctx}
        # Score = 0.2 + (0 * 0.08) = 0.2
        assert abs(metric.evaluate(repo_context) - 0.2) < 0.001

    def test_claims_hf_with_linked_github(self):
        """Test HF model with linked GitHub uses GitHub logic."""
        metric = PerformanceClaimsMetric()
        linked_ctx = make_ctx(gh_url="g", readme_content="Performance: 80% accuracy.")
        base_ctx = make_ctx(hf_id="m", linked_code=[linked_ctx])
        repo_context = {"_ctx_obj": base_ctx}
        # Signals: performance(1), accuracy(1), percentage_metric(2)
        # Total indicators = 4
        # Score = 0.2 + (4 * 0.08) = 0.52
        assert abs(metric.evaluate(repo_context) - 0.52) < 0.001

    def test_claims_hf_priority(self):
        """Test HF card data takes priority over linked GitHub."""
        metric = PerformanceClaimsMetric()
        linked_ctx = make_ctx(gh_url="g", readme_content="Performance: 80% accuracy.")
        base_ctx = make_ctx(hf_id="m", card_data={"content": "f1: 0.5"}, linked_code=[linked_ctx])
        repo_context = {"_ctx_obj": base_ctx}
        
        # Metric evaluates HF card, finds 'f1_score' (1 indicator)
        # Score = 0.3 + (1 * 0.15) = 0.45
        # FIX: The test was asserting this was < 0.001, which is wrong.
        assert abs(metric.evaluate(repo_context) - 0.45) < 0.001

    def test_claims_get_description(self):
        """Test description method."""
        metric = PerformanceClaimsMetric()
        desc = metric.get_description()
        assert isinstance(desc, str)
        assert "performance" in desc.lower()
