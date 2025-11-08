"""
Integration tests for the complete metric evaluation system,
including error handling and weight checks.
"""

from unittest.mock import MagicMock

import pytest

from src.metric_eval import MetricEval
from src.metrics.base_metric import BaseMetric
from src.metrics.community_rating_metric import CommunityRatingMetric
from src.repo_context import RepoContext


class SimpleTestMetric(BaseMetric):
    """Simple metric for testing aggregation and error cases."""

    def __init__(self, name: str, weight: float = 0.5):
        super().__init__(name, weight)

    def evaluate(self, repo_context: dict) -> float:
        # Pull model_name from the RepoContext object
        ctx = repo_context.get("_ctx_obj")
        if not ctx:
            return 0.0
        model_name = getattr(ctx, 'hf_id', "")  # Use hf_id as model_name
        name_length = len(model_name)
        return min(1.0, name_length / 20.0)

    def get_description(self) -> str:
        return "Test metric based on model name length"


def make_mock_repo_context(hf_id, likes, downloads):
    """Helper to create a mock RepoContext object for tests."""
    ctx = MagicMock(spec=RepoContext)
    ctx.hf_id = hf_id
    ctx.gh_url = None
    ctx.linked_code = []
    ctx.likes = likes
    ctx.downloads_all_time = downloads
    # Add any other attributes your metrics might need
    return {"_ctx_obj": ctx}


class TestIntegrationMetricsSystem:
    """Integration tests for the complete metrics system."""

    def test_full_evaluation_pipeline(self):
        community_metric = CommunityRatingMetric(weight=0.4)
        simple_metric = SimpleTestMetric("name_length", weight=0.6)
        metrics = [community_metric, simple_metric]
        weights = {
            "CommunityRating": 0.4,
            "name_length": 0.6
        }
        evaluator = MetricEval(metrics, weights)
        
        # 'google/bert' is a major org (CR score 0.8)
        # 'google/bert' length is 11 (SimpleTest score 11/20 = 0.55)
        repo_context = make_mock_repo_context("google/bert", 250, 15000)

        scores = evaluator.evaluateAll(repo_context)
        final_score = evaluator.aggregateScores(scores)
        
        assert len(scores) == 2
        assert all(0.0 <= s <= 1.0 for s in scores.values())
        assert 0.0 <= final_score <= 1.0

        # Expected: (0.8 * 0.4) + (0.55 * 0.6) = 0.32 + 0.33 = 0.65
        expected_final = (scores["CommunityRating"] * 0.4 + scores["name_length"] * 0.6)
        assert abs(final_score - expected_final) < 0.001
        assert abs(final_score - 0.65) < 0.001

    def test_multiple_models_evaluation(self):
        metrics = [
            CommunityRatingMetric(weight=0.5),
            SimpleTestMetric("test_metric", weight=0.5)
        ]
        weights = {"CommunityRating": 0.5, "test_metric": 0.5}
        evaluator = MetricEval(metrics, weights)
        models = [
            make_mock_repo_context("google/bert", 50, 2000),    # CR: 0.8
            make_mock_repo_context("openai/gpt-2", 150, 5000),  # CR: 0.8
            make_mock_repo_context("user/t5", 25, 500)          # CR: 0.6
        ]
        results = []
        for model_data in models:
            scores = evaluator.evaluateAll(model_data)
            final_score = evaluator.aggregateScores(scores)
            results.append({
                "model": model_data["_ctx_obj"].hf_id,  # Get hf_id from context
                "scores": scores,
                "final_score": final_score
            })
        assert len(results) == 3
        for r in results:
            assert 0.0 <= r["final_score"] <= 1.0
            assert all(0.0 <= score <= 1.0 for score in r["scores"].values())
        
        gpt2_rating = next(r["scores"]["CommunityRating"]
                           for r in results if r["model"] == "openai/gpt-2")
        bert_rating = next(r["scores"]["CommunityRating"]
                           for r in results if r["model"] == "google/bert")
        t5_rating = next(r["scores"]["CommunityRating"]
                         for r in results if r["model"] == "user/t5")
        
        assert gpt2_rating == 0.8
        assert bert_rating == 0.8
        assert t5_rating == 0.6
        assert gpt2_rating > t5_rating  # Assertion is valid (0.8 > 0.6)

    def test_error_handling_in_pipeline(self):
        class FailingMetric(BaseMetric):
            def __init__(self):
                super().__init__("failing_metric", 0.3)

            def evaluate(self, repo_context: dict) -> float:
                raise RuntimeError("Simulated failure")

            def get_description(self) -> str:
                return "Metric that fails for testing"
        metrics = [
            CommunityRatingMetric(weight=0.7),
            FailingMetric()
        ]
        weights = {"CommunityRating": 0.7, "failing_metric": 0.3}
        evaluator = MetricEval(metrics, weights)
        
        # 'openai/gpt-2' is major org (CR score 0.8)
        repo_context = make_mock_repo_context("openai/gpt-2", 100, 5000)
        
        scores = evaluator.evaluateAll(repo_context)
        final_score = evaluator.aggregateScores(scores)
        
        assert len(scores) == 2
        assert abs(scores["CommunityRating"] - 0.8) < 0.01  # should run
        assert scores["failing_metric"] == 0  # error is handled as 0
        
        # Expected: (0.8 * 0.7) + (0 * 0.3) = 0.56
        assert abs(final_score - 0.56) < 0.001

    def test_empty_model_data(self):
        metrics = [CommunityRatingMetric()]
        weights = {"CommunityRating": 1.0}
        evaluator = MetricEval(metrics, weights)
        
        # Use helper to create context with no relevant info
        repo_context = make_mock_repo_context(hf_id="user/empty", likes=0, downloads=0)
        
        scores = evaluator.evaluateAll(repo_context)
        final_score = evaluator.aggregateScores(scores)
        
        assert abs(scores["CommunityRating"] - 0.6) < 0.01  # 'user/empty' is minor org
        assert abs(final_score - 0.6) < 0.01

    @pytest.mark.parametrize("w1, w2", [(0.8, 0.2), (0.2, 0.8)])
    def test_metric_weight_impact(self, w1, w2):
        metric1 = SimpleTestMetric("metric1", weight=w1)
        metric2 = SimpleTestMetric("metric2", weight=w2)
        metrics = [metric1, metric2]
        weights = {"metric1": w1, "metric2": w2}
        evaluator = MetricEval(metrics, weights)
        
        repo_context = make_mock_repo_context("test-model", 0, 0)
        
        scores = evaluator.evaluateAll(repo_context)
        final_score = evaluator.aggregateScores(scores)
        assert scores["metric1"] == scores["metric2"]
        expected = scores["metric1"]
        assert abs(final_score - expected) < 0.001


class TestSystemPerformance:
    def test_large_number_of_metrics(self):
        metrics = []
        weights = {}
        num_metrics = 20
        for i in range(num_metrics):
            name = f"metric_{i}"
            w = 1.0 / num_metrics
            metrics.append(SimpleTestMetric(name, weight=w))
            weights[name] = w
        evaluator = MetricEval(metrics, weights)
        
        repo_context = make_mock_repo_context("test_performance", 0, 0)
        
        scores = evaluator.evaluateAll(repo_context)
        final_score = evaluator.aggregateScores(scores)
        assert len(scores) == num_metrics
        assert 0.0 <= final_score <= 1.0


if __name__ == "__main__":
    pytest.main([__file__])
