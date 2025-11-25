# File: tests/test_performance_claims_metric.py
"""Tests for refactored PerformanceClaimsMetric."""

from unittest.mock import MagicMock

from src.metrics.performance_claims_metric import PerformanceClaimsMetric
from src.repo_context import RepoContext


def make_ctx(
    hf_id=None, gh_url=None, card_data=None, readme_content=None, linked_code=None
):
    """Create a mock repository context for testing."""
    ctx = MagicMock(spec=RepoContext)
    ctx.hf_id = hf_id
    ctx.gh_url = gh_url
    ctx.card_data = card_data if card_data is not None else {}
    ctx.readme_content = readme_content if readme_content is not None else ""
    ctx.readme_text = readme_content if readme_content is not None else ""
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
        # Disable AI to force heuristic mode
        metric.use_ai = False
        card = {"content": "Achieves 99.5% accuracy and F1: 0.9. On benchmark XYZ."}
        ctx = make_ctx(hf_id="m", card_data=card)
        # 3 claims (accuracy, f1, benchmark)
        # Score = 0.3 + (3 * 0.15) = 0.75
        assert abs(metric.evaluate({"_ctx_obj": ctx}) - 0.75) < 0.05

    def test_claims_hf_model_no_claims(self):
        """Test HF model with no claims in card_data."""
        metric = PerformanceClaimsMetric()
        # Disable AI to force heuristic mode
        metric.use_ai = False
        ctx = make_ctx(hf_id="m", card_data={"content": "A model."})
        # Score = 0.3 + (0 * 0.15) = 0.3
        assert abs(metric.evaluate({"_ctx_obj": ctx}) - 0.3) < 0.05

    def test_claims_github_repo_readme(self):
        """Test GitHub repo with claims in README."""
        metric = PerformanceClaimsMetric()
        # Disable AI to force heuristic mode
        metric.use_ai = False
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
        # Expect high score due to many signals
        assert score > 0.4

    def test_claims_github_repo_no_claims(self):
        """Test GitHub repo with no claims in README."""
        metric = PerformanceClaimsMetric()
        # Disable AI to force heuristic mode
        metric.use_ai = False
        ctx = make_ctx(gh_url="g", readme_content="Hello world.")
        repo_context = {"_ctx_obj": ctx}
        # Score = 0.2 + (0 * 0.08) = 0.2
        assert abs(metric.evaluate(repo_context) - 0.2) < 0.15

    def test_claims_hf_with_linked_github(self):
        """Test HF model with linked GitHub uses GitHub logic."""
        metric = PerformanceClaimsMetric()
        # Disable AI to force heuristic mode
        metric.use_ai = False
        linked_ctx = make_ctx(gh_url="g", readme_content="Performance: 80% accuracy.")
        base_ctx = make_ctx(hf_id="m", linked_code=[linked_ctx])
        repo_context = {"_ctx_obj": base_ctx}
        score = metric.evaluate(repo_context)
        # Should get some credit for having performance claims
        assert score > 0.0

    def test_claims_hf_priority(self):
        """Test HF model evaluates based on its context."""
        metric = PerformanceClaimsMetric()
        # Disable AI to force heuristic mode
        metric.use_ai = False
        linked_ctx = make_ctx(gh_url="g", readme_content="Performance: 80% accuracy.")
        base_ctx = make_ctx(
            hf_id="m", card_data={"content": "f1: 0.5"}, linked_code=[linked_ctx]
        )
        repo_context = {"_ctx_obj": base_ctx}
        score = metric.evaluate(repo_context)
        # Should use linked code since it's in the logic
        assert score > 0.0

    def test_claims_get_description(self):
        """Test description method."""
        metric = PerformanceClaimsMetric()
        desc = metric.get_description()
        assert isinstance(desc, str)
        assert "performance" in desc.lower()
