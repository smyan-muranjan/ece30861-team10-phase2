# File: tests/test_size_metric.py
"""Tests for refactored SizeMetric."""

from unittest.mock import MagicMock

from src.metrics.size_metric import SizeMetric
from src.repo_context import FileInfo, RepoContext


def make_ctx(hf_id=None, files=None):
    """Create a mock repository context for testing."""
    ctx = MagicMock(spec=RepoContext)
    ctx.hf_id = hf_id
    if files:
        # Helper to create FileInfo from tuples for easier test writing
        ctx.files = [f if isinstance(f, FileInfo)
                     else FileInfo(path=str(f[0]),
                                   size_bytes=f[1],
                                   ext=str(f[0]).split('.')[-1]) for f in files]
    else:
        ctx.files = []
    return ctx


class TestSizeMetric:

    def test_size_bad_input(self):
        """Test bad inputs return 0.0."""
        metric = SizeMetric()
        # FIX: Assert 0.0 instead of expecting an error
        assert metric.evaluate(None) == 0.0
        assert metric.evaluate({}) == 0.0
        assert metric.evaluate({"_ctx_obj": None}) == 0.0
        assert metric.evaluate({"_ctx_obj": "bad_string"}) == 0.0

    def test_size_hf_model_no_files(self):
        """Test HF model with no file info scores 0.7."""
        metric = SizeMetric()
        ctx = make_ctx(hf_id="org/model", files=[])
        repo_context = {"_ctx_obj": ctx}
        assert metric.evaluate(repo_context) == 0.7

    def test_size_github_repo_no_files(self):
        """Test GitHub repo with no file info scores 0.0."""
        metric = SizeMetric()
        ctx = make_ctx(hf_id=None, files=[])
        repo_context = {"_ctx_obj": ctx}
        # hf_id is None, files is empty. Returns 0.0
        assert metric.evaluate(repo_context) == 0.0

    def test_size_files_total_zero(self):
        """Test repo with files of size 0 scores 0.3."""
        metric = SizeMetric()
        ctx = make_ctx(files=[("file.txt", 0)])
        repo_context = {"_ctx_obj": ctx}
        assert metric.evaluate(repo_context) == 0.3

    def test_size_less_than_1k(self):
        """Test repo size < 1KB scores 0.4."""
        metric = SizeMetric()
        ctx = make_ctx(files=[("file.txt", 500)])
        repo_context = {"_ctx_obj": ctx}
        assert metric.evaluate(repo_context) == 0.4

    def test_size_less_than_100mb(self):
        """Test repo size < 100MB scores 1.0."""
        metric = SizeMetric()
        ctx = make_ctx(files=[("file.bin", 50 * 1024 * 1024)])  # 50MB
        repo_context = {"_ctx_obj": ctx}
        assert metric.evaluate(repo_context) == 1.0

    def test_size_less_than_1gb(self):
        """Test repo size < 1GB scores 0.8."""
        metric = SizeMetric()
        ctx = make_ctx(files=[("file.bin", 500 * 1024 * 1024)])  # 500MB
        repo_context = {"_ctx_obj": ctx}
        assert metric.evaluate(repo_context) == 0.8

    def test_size_greater_than_1gb(self):
        """Test repo size >= 1GB scores 0.6."""
        metric = SizeMetric()
        ctx = make_ctx(files=[("file.bin", 2 * 1024 * 1024 * 1024)])  # 2GB
        repo_context = {"_ctx_obj": ctx}
        assert metric.evaluate(repo_context) == 0.6
    
    def test_size_handles_bad_file_data(self):
        """Test that non-integer sizes are handled."""
        metric = SizeMetric()
        files = [
            FileInfo(path="a.txt", size_bytes=1000, ext="txt"),
            FileInfo(path="b.txt", size_bytes=None, ext="txt"),
            FileInfo(path="c.txt", size_bytes="not-a-number", ext="txt"),
        ]
        ctx = make_ctx(files=files)
        repo_context = {"_ctx_obj": ctx}
        # Total size will be 1000, score should be 1.0
        assert metric.evaluate(repo_context) == 1.0

    def test_size_get_description(self):
        """Test description method."""
        metric = SizeMetric()
        desc = metric.get_description()
        assert isinstance(desc, str)
        assert "size" in desc.lower()
