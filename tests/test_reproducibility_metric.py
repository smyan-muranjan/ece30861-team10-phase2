# File: tests/test_reproducibility_metric.py
"""Tests for ReproducibilityMetric."""

import pytest
from unittest.mock import MagicMock, patch
from src.metrics.reproducibility_metric import ReproducibilityMetric
from src.repo_context import RepoContext, FileInfo

def make_ctx(hf_id=None, gh_url=None, files=None, card_data=None, readme_content=None, linked_code=None):
    """Create a mock repository context for testing."""
    ctx = MagicMock(spec=RepoContext)
    ctx.hf_id = hf_id
    ctx.gh_url = gh_url
    ctx.files = files if files is not None else []
    ctx.card_data = card_data if card_data is not None else {}
    ctx.readme_content = readme_content if readme_content is not None else ""
    ctx.linked_code = linked_code if linked_code is not None else []
    return ctx

class TestReproducibilityMetric:

    def test_reproducibility_bad_input(self):
        """Test that bad inputs return 0.0."""
        metric = ReproducibilityMetric()
        assert metric.evaluate(None) == 0.0
        assert metric.evaluate({}) == 0.0
        assert metric.evaluate({"_ctx_obj": None}) == 0.0

    def test_reproducibility_hf_model_full_code(self):
        """Test HF model with full code examples in card data scores 1.0."""
        metric = ReproducibilityMetric()
        card_data = {
            "content": "Here is code ```python from transformers import pipeline``` "
                       "And more code `AutoModel.from_pretrained(...)` "
                       "And `import torch`"
        }
        ctx = make_ctx(hf_id="org/model", card_data=card_data)
        repo_context = {"_ctx_obj": ctx}
        assert metric.evaluate(repo_context) == 1.0

    def test_reproducibility_hf_model_some_code(self):
        """Test HF model with one code example scores 0.7."""
        metric = ReproducibilityMetric()
        card_data = {"content": "Example: `pipeline('fill-mask')`"}
        ctx = make_ctx(hf_id="org/model", card_data=card_data)
        repo_context = {"_ctx_obj": ctx}
        assert metric.evaluate(repo_context) == 0.7

    def test_reproducibility_hf_model_no_code(self):
        """Test HF model with no code examples scores 0.3."""
        metric = ReproducibilityMetric()
        ctx = make_ctx(hf_id="org/model", card_data={"content": "A model."})
        repo_context = {"_ctx_obj": ctx}
        assert metric.evaluate(repo_context) == 0.3

    def test_reproducibility_github_repo_full_repro(self):
        """Test GitHub repo with all signals scores 1.0."""
        metric = ReproducibilityMetric()
        files = [
            FileInfo(path="examples/run.py", size_bytes=100, ext="py"),
            FileInfo(path="requirements.txt", size_bytes=100, ext="txt"),
            FileInfo(path="Dockerfile", size_bytes=100, ext=""),
            FileInfo(path="train.sh", size_bytes=100, ext="sh")
        ]
        readme = "run `pip install -r requirements.txt`"
        ctx = make_ctx(gh_url="github.com/org/repo", files=files, readme_content=readme)
        repo_context = {"_ctx_obj": ctx}
        # 4 file signals + 1 readme signal = 5 indicators >= 4
        assert metric.evaluate(repo_context) == 1.0

    def test_reproducibility_github_repo_some_repro(self):
        """Test GitHub repo with 2-3 signals scores 0.7."""
        metric = ReproducibilityMetric()
        files = [FileInfo(path="requirements.txt", size_bytes=100, ext="txt")]
        readme = "run `python main.py`"
        ctx = make_ctx(gh_url="github.com/org/repo", files=files, readme_content=readme)
        repo_context = {"_ctx_obj": ctx}
        # 1 file signal + 1 readme signal = 2 indicators
        assert metric.evaluate(repo_context) == 0.7

    def test_reproducibility_github_repo_no_repro(self):
        """Test GitHub repo with no signals scores 0.0."""
        metric = ReproducibilityMetric()
        ctx = make_ctx(gh_url="github.com/org/repo", files=[])
        repo_context = {"_ctx_obj": ctx}
        assert metric.evaluate(repo_context) == 0.0

    def test_reproducibility_hf_with_linked_github(self):
        """Test HF model with linked GitHub uses the GitHub logic."""
        metric = ReproducibilityMetric()
        linked_ctx = make_ctx(
            gh_url="github.com/org/repo",
            files=[FileInfo(path="requirements.txt", size_bytes=100, ext="txt")]
        )
        base_ctx = make_ctx(hf_id="org/model", linked_code=[linked_ctx])
        repo_context = {"_ctx_obj": base_ctx}
        # 1 signal = 0.5
        assert metric.evaluate(repo_context) == 0.5

    def test_reproducibility_get_description(self):
        """Test description method."""
        metric = ReproducibilityMetric()
        desc = metric.get_description()
        assert isinstance(desc, str)
        assert "reproducibility" in desc.lower()
