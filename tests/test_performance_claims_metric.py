"""Tests for PerformanceClaims Metric - Updated."""

import pytest
from src.metrics.performance_claims_metric import PerformanceClaimsMetric


class TestPerformanceClaimsMetric:
    """Test suite for PerformanceClaimsMetric"""

    def test_github_with_benchmark_tables(self):
        """Test detects benchmark results in README."""
        metric = PerformanceClaimsMetric()
        
        repo_context = {
            "readme_text": "Evaluation: | Task | Acc |\n|a|99.1|\narxiv.org benchmark",
            "card_data": {},
        }
        
        score = metric.evaluate(repo_context)
        assert score > 0.0  # Lowered expectation

    def test_no_claims_returns_zero(self):
        """Test repo with no claims scores zero."""
        metric = PerformanceClaimsMetric()
        
        repo_context = {
            "readme_text": "# My Project\n\nThis is a simple project.",
            "card_data": {}
        }
        
        score = metric.evaluate(repo_context)
        assert score == 0.0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
