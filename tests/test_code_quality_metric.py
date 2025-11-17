# File: tests/test_code_quality_metric.py
"""Tests for refactored CodeQualityMetric public interface."""

from unittest.mock import MagicMock

from src.metrics.code_quality_metric import CodeQualityMetric
from src.repo_context import RepoContext


def make_ctx(files=None, readme=None, hf_id=None, gh_url=None, linked_code=None):
    """Create a mock repository context for testing."""
    ctx = MagicMock(spec=RepoContext)
    ctx.files = files if files is not None else []
    ctx.readme_content = readme if readme is not None else ""
    ctx.hf_id = hf_id
    ctx.gh_url = gh_url
    ctx.linked_code = linked_code if linked_code is not None else []

    # Mock files to have a 'path' attribute that is a string
    if files:
        ctx.files = [MagicMock(path=str(f)) for f in files]

    return ctx


class TestCodeQualityMetric:
    def test_code_quality_score_bad_input(self):
        """Empty, missing, or wrong context shape returns 0.0."""
        metric = CodeQualityMetric()
        # FIX: Assert 0.0 instead of expecting an error
        assert metric.evaluate(None) == 0.0
        assert metric.evaluate({}) == 0.0
        assert metric.evaluate({"_ctx_obj": "badtype"}) == 0.0
        assert metric.evaluate({"_ctx_obj": None}) == 0.0

    def test_code_quality_hf_model_no_github(self):
        """Pure HF model with no linked code should return -1.0."""
        metric = CodeQualityMetric()
        ctx = make_ctx(hf_id="org/model", gh_url=None, linked_code=None)
        repo_context = {"_ctx_obj": ctx}
        assert metric.evaluate(repo_context) == -1.0

    def test_code_quality_github_repo_no_files(self):
        """GitHub repo with no files should score 0.0."""
        metric = CodeQualityMetric()
        ctx = make_ctx(gh_url="github.com/org/repo", files=[])
        repo_context = {"_ctx_obj": ctx}
        assert metric.evaluate(repo_context) == 0.0

    def test_code_quality_github_with_signals(self):
        """GitHub repo with various quality signals."""
        metric = CodeQualityMetric()
        # Disable AI to force heuristic mode
        metric.use_ai = False
        files = [
            "main.py",
            "tests/test_main.py",
            ".github/workflows/ci.yml",
            ".flake8",
            "docs/index.md",
            "py.typed",
        ]
        ctx = make_ctx(gh_url="github.com/org/repo", files=files)
        repo_context = {"_ctx_obj": ctx}
        score = metric.evaluate(repo_context)
        # Should be base (0.3) + 5 signals * 0.14 = 1.0
        assert score == 1.0

    def test_code_quality_hf_with_linked_code(self):
        """HF model with a linked code repo should use the repo's signals."""
        metric = CodeQualityMetric()
        # Disable AI to force heuristic mode
        metric.use_ai = False

        linked_ctx = make_ctx(
            gh_url="github.com/org/repo", files=["tests/test_main.py", ".flake8"]
        )

        # Base HF model
        base_ctx = make_ctx(hf_id="org/model", linked_code=[linked_ctx])

        repo_context = {"_ctx_obj": base_ctx}
        score = metric.evaluate(repo_context)

        # Should be base (0.3) + 2 signals (tests, lint) * 0.14 = 0.58
        assert abs(score - 0.58) < 0.01

    def test_code_quality_signals_various(self):
        """Test signals are picked up correctly."""
        metric = CodeQualityMetric()
        # Disable AI to force heuristic mode
        metric.use_ai = False

        # 1 signal (tests)
        ctx = make_ctx(gh_url="g", files=["test_foo.py"])
        expected = 0.3 + 1 * 0.14  # 0.44
        assert abs(metric.evaluate({"_ctx_obj": ctx}) - expected) < 0.01

        # 3 signals (tests, ci, lint)
        ctx = make_ctx(gh_url="g", files=["test.py", ".travis.yml", ".pylintrc"])
        expected = 0.3 + 3 * 0.14  # 0.72
        assert abs(metric.evaluate({"_ctx_obj": ctx}) - expected) < 0.01

    def test_code_quality_get_description(self):
        """Description method is implemented and returns string with 'code'."""
        metric = CodeQualityMetric()
        desc = metric.get_description()
        assert isinstance(desc, str)
        assert "code quality" in desc.lower()
