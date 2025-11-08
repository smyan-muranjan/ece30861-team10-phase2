"""
Tests for metric evaluation - Updated for -1.0 handling
"""

import pytest
from unittest.mock import Mock
from src.metric_eval import MetricEval
from src.metrics.base_metric import BaseMetric


class MockMetric(BaseMetric):
    """Mock metric for testing"""
    def __init__(self, name, value):
        super().__init__(name=name, weight=0.1)
        self.value = value
    
    def evaluate(self, repo_context):
        return self.value


class TestMetricEval:
    """Test suite for MetricEval"""

    def test_negative_one_preserved(self):
        """Test that -1.0 values are preserved (not clamped to 0.0)"""
        metrics = [
            MockMetric("TestMetric1", -1.0),
            MockMetric("TestMetric2", 0.8),
        ]
        weights = {"TestMetric1": 0.5, "TestMetric2": 0.5}
        
        evaluator = MetricEval(metrics, weights)
        scores, latencies = evaluator.evaluate_all_timed({})
        
        assert scores["TestMetric1"] == -1.0  # Should be preserved
        assert scores["TestMetric2"] == 0.8

    def test_invalid_values_clamped(self):
        """Test that invalid values are clamped to [0, 1]"""
        metrics = [
            MockMetric("Negative", -0.5),
            MockMetric("TooHigh", 1.5),
            MockMetric("Valid", 0.7),
        ]
        weights = {k: 0.33 for k in ["Negative", "TooHigh", "Valid"]}
        
        evaluator = MetricEval(metrics, weights)
        scores, latencies = evaluator.evaluate_all_timed({})
        
        assert scores["Negative"] == 0.0  # Clamped
        assert scores["TooHigh"] == 1.0  # Clamped
        assert scores["Valid"] == 0.7  # Unchanged

    def test_aggregate_excludes_negative_one(self):
        """Test that aggregateScores handles -1.0 correctly"""
        metrics = [
            MockMetric("Applicable", 0.8),
            MockMetric("NotApplicable", -1.0),
            MockMetric("AlsoApplicable", 0.6),
        ]
        weights = {"Applicable": 0.5, "NotApplicable": 0.25, "AlsoApplicable": 0.25}
        
        evaluator = MetricEval(metrics, weights)
        scores = {
            "Applicable": 0.8,
            "NotApplicable": -1.0,
            "AlsoApplicable": 0.6,
        }
        
        net_score = evaluator.aggregateScores(scores)
        
        # Should be weighted average of 0.8 and 0.6 only
        # (0.8 * 0.5 + 0.6 * 0.25) / (0.5 + 0.25) = 0.733...
        assert 0.70 <= net_score <= 0.75


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
