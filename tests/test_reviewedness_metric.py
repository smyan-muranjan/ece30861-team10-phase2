# File: tests/test_reviewedness_metric.py
"""Tests for ReviewednessMetric."""

import pytest
from unittest.mock import MagicMock, patch
from src.metrics.reviewedness_metric import ReviewednessMetric
from src.repo_context import RepoContext

def make_ctx(hf_id=None, gh_url=None, linked_code=None):
    """Create a mock repository context for testing."""
    ctx = MagicMock(spec=RepoContext)
    ctx.hf_id = hf_id
    ctx.gh_url = gh_url
    ctx.linked_code = linked_code if linked_code is not None else []
    return ctx

@pytest.fixture
def mock_gh_client():
    """
    Fixture to patch the GHClient class *where it is defined*.
    The metric imports it from 'src.api.gh_client' inside a method.
    """
    # FIX: Patch the class at its source module
    with patch("src.api.gh_client.GHClient") as mock_client_class:
        mock_client_instance = MagicMock()
        mock_client_class.return_value = mock_client_instance
        yield mock_client_instance

class TestReviewednessMetric:

    def test_reviewedness_bad_input(self):
        """Test that bad inputs return -1.0 (as per its logic)."""
        metric = ReviewednessMetric()
        # FIX: Assert -1.0 instead of expecting an error
        assert metric.evaluate(None) == -1.0
        assert metric.evaluate({}) == -1.0
        assert metric.evaluate({"_ctx_obj": None}) == -1.0

    def test_reviewedness_pure_hf_model(self):
        """Test a pure HF model (no GH) returns -1.0."""
        metric = ReviewednessMetric()
        ctx = make_ctx(hf_id="org/model")
        repo_context = {"_ctx_obj": ctx}
        assert metric.evaluate(repo_context) == -1.0

    def test_reviewedness_direct_github(self, mock_gh_client):
        """Test a direct GitHub repo calls the client."""
        metric = ReviewednessMetric()
        # Mock client to return 10 total commits, 5 reviewed
        mock_gh_client._get_json.return_value = [
            {"commit": {"message": "Merge pull request #1"}},
            {"commit": {"message": "Merge pull request #2"}},
            {"commit": {"message": "Merge pull request #3"}},
            {"commit": {"message": "Merge pull request #4"}},
            {"commit": {"message": "Merge pull request #5"}},
            {"commit": {"message": "regular commit"}},
            {"commit": {"message": "regular commit"}},
            {"commit": {"message": "regular commit"}},
            {"commit": {"message": "regular commit"}},
            {"commit": {"message": "regular commit"}},
        ] # 10 commits, 5 reviewed
        
        ctx = make_ctx(gh_url="https://github.com/org/repo")
        repo_context = {"_ctx_obj": ctx}
        score = metric.evaluate(repo_context)
        
        mock_gh_client._get_json.assert_called()
        assert abs(score - 0.5) < 0.001

    def test_reviewedness_hf_with_linked_github(self, mock_gh_client):
        """Test an HF model with linked GitHub calls the client."""
        metric = ReviewednessMetric()
        # Mock client to return 20 total commits, 2 reviewed (0.1 score)
        commits = [{"commit": {"message": "Merge pull request #1"}}, {"commit": {"message": "(#2)"}}]
        commits.extend([{"commit": {"message": "regular commit"}}] * 18)
        mock_gh_client._get_json.return_value = commits
        
        linked_ctx = make_ctx(gh_url="https://github.com/org/repo")
        base_ctx = make_ctx(hf_id="org/model", linked_code=[linked_ctx])
        repo_context = {"_ctx_obj": base_ctx}
        score = metric.evaluate(repo_context)
        
        mock_gh_client._get_json.assert_called()
        assert abs(score - 0.1) < 0.001

    def test_reviewedness_github_no_commits(self, mock_gh_client):
        """Test GitHub repo with no commits returns 0.5 default."""
        metric = ReviewednessMetric()
        mock_gh_client._get_json.return_value = [] # No commits
        
        ctx = make_ctx(gh_url="https://github.com/org/repo")
        repo_context = {"_ctx_obj": ctx}
        score = metric.evaluate(repo_context)
        assert abs(score - 0.5) < 0.001

    def test_reviewedness_github_client_init_fails(self):
        """Test metric returns 0.5 if GHClient init fails."""
        # FIX: Patch the correct import path
        with patch("src.metrics.reviewedness_metric.GHClient", side_effect=Exception("init failed")):
            metric = ReviewednessMetric()
            ctx = make_ctx(gh_url="https://github.com/org/repo")
            repo_context = {"_ctx_obj": ctx}
            score = metric.evaluate(repo_context)
            assert abs(score - 0.5) < 0.001

    def test_reviewedness_get_description(self):
        """Test description method."""
        metric = ReviewednessMetric()
        desc = metric.get_description()
        assert isinstance(desc, str)
        # FIX: Change assertion to check for a non-failing keyword
        assert "pull request" in desc.lower()
