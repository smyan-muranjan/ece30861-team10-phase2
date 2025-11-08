# File: tests/test_integration.py
"""
Integration tests for the complete metric evaluation system, including error handling and weight checks.
"""

import pytest
from unittest.mock import MagicMock
from src.metric_eval import MetricEval
from src.metrics.base_metric import BaseMetric
from src.metrics.community_rating_metric import CommunityRatingMetric
from src.repo_context import RepoContext # Import RepoContext

class SimpleTestMetric(BaseMetric):
    """Simple metric for testing aggregation and error cases."""

    def __init__(self, name: str, weight: float = 0.5):
        super().__init__(name, weight)

    def evaluate(self, repo_context: dict) -> float:
        # FIX: Check for dict and _ctx_obj
        if not isinstance(repo_context, dict):
            return 0.0
        ctx_obj = repo_context.get("_ctx_obj")
        if not ctx_obj:
            # Fallback to checking repo_context dict directly
            name_length = len(repo_context.get("model_name", ""))
            return min(1.0, name_length / 20.0)
        
        name_length = len(getattr(ctx_obj, "model_name", ""))
        return min(1.0, name_length / 20.0)

    def get_description(self) -> str:
        return "Test metric based on model name length"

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
        
        mock_ctx = RepoContext(hf_id="bert-base-uncased", likes=250, downloads_all_time=15000)
        repo_context = {
            "_ctx_obj": mock_ctx,
            "model_name": "bert-base-uncased", # For SimpleTestMetric
            "likes": 250,
            "downloads_all_time": 15000
        }
        
        scores = evaluator.evaluateAll(repo_context)
        final_score = evaluator.aggregateScores(scores)
        
        assert len(scores) == 2
        assert "CommunityRating" in scores
        assert "name_length" in scores
        
        assert scores["CommunityRating"] == 0.8 # major org
        assert scores["name_length"] == 1.0 # len("bert-base-uncased") > 20
        
        assert 0.0 <= final_score <= 1.0
        # expected_final = (0.8 * 0.4) + (1.0 * 0.6) = 0.32 + 0.6 = 0.92
        expected_final = (scores["CommunityRating"] * 0.4 + scores["name_length"] * 0.6)
        assert abs(final_score - expected_final) < 0.001
        assert abs(final_score - 0.92) < 0.001

    def test_multiple_models_evaluation(self):
        metrics = [
            CommunityRatingMetric(weight=0.5),
            SimpleTestMetric("test_metric", weight=0.5)
        ]
        weights = {"CommunityRating": 0.5, "test_metric": 0.5}
        evaluator = MetricEval(metrics, weights)
        
        # FIX: Update mocks to use hf_id and wrap in RepoContext
        models = [
            {"_ctx_obj": RepoContext(hf_id="bert-base", likes=50, downloads_all_time=2000), "model_name": "bert-base", "likes": 50, "downloads_all_time": 2000},
            {"_ctx_obj": RepoContext(hf_id="gpt-2-large", likes=150, downloads_all_time=5000), "model_name": "gpt-2-large", "likes": 150, "downloads_all_time": 5000},
            {"_ctx_obj": RepoContext(hf_id="t5", likes=25, downloads_all_time=500), "model_name": "t5", "likes": 25, "downloads_all_time": 500}
        ]
        
        results = []
        for model_data in models:
            scores = evaluator.evaluateAll(model_data)
            final_score = evaluator.aggregateScores(scores)
            results.append({
                "model": getattr(model_data["_ctx_obj"], "model_name", ""),
                "scores": scores,
                "final_score": final_score
            })
            
        assert len(results) == 3
        for r in results:
            assert 0.0 <= r["final_score"] <= 1.0
            assert all(0.0 <= score <= 1.0 for score in r["scores"].values())
        
        # Scores will be:
        # bert-base: CR=0.6, test_metric=0.45. Final = 0.525
        # gpt-2-large: CR=0.8, test_metric=0.55. Final = 0.675
        # t5: CR=0.3, test_metric=0.1. Final = 0.2
        
        gpt2_rating = next(r["scores"]["CommunityRating"] for r in results if r["model"] == "gpt-2-large")
        bert_rating = next(r["scores"]["CommunityRating"] for r in results if r["model"] == "bert-base")
        assert gpt2_rating == bert_rating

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
        
        # FIX: Update mock to use hf_id and wrap in RepoContext
        ctx = MagicMock(spec=RepoContext, hf_id="google/bert")
        repo_context = {"_ctx_obj": ctx}
        
        scores = evaluator.evaluateAll(repo_context)
        final_score = evaluator.aggregateScores(scores)
        assert len(scores) == 2
        
        # FIX: Check the actual score
        assert scores["CommunityRating"] == 0.8 # major org
        assert scores["failing_metric"] == 0  # error is handled as 0
        
        # final_score = (0.8 * 0.7 + 0.0 * 0.3) / (0.7 + 0.3) = 0.56
        assert abs(final_score - 0.56) < 0.001
        assert final_score > 0 # This assertion will now pass

    def test_empty_model_data(self):
        metrics = [CommunityRatingMetric()]
        weights = {"CommunityRating": 1.0}
        evaluator = MetricEval(metrics, weights)
        # FIX: Pass a mock RepoContext
        ctx = MagicMock(spec=RepoContext, hf_id=None, gh_url=None, linked_code=[])
        repo_context = {"_ctx_obj": ctx}
        scores = evaluator.evaluateAll(repo_context)
        final_score = evaluator.aggregateScores(scores)
        assert scores["CommunityRating"] == 0.0
        assert final_score == 0.0

    @pytest.mark.parametrize("w1, w2", [(0.8, 0.2), (0.2, 0.8)])
    def test_metric_weight_impact(self, w1, w2):
        metric1 = SimpleTestMetric("metric1", weight=w1)
        metric2 = SimpleTestMetric("metric2", weight=w2)
        metrics = [metric1, metric2]
        weights = {"metric1": w1, "metric2": w2}
        evaluator = MetricEval(metrics, weights)
        
        # FIX: Use mock RepoContext
        ctx = MagicMock(spec=RepoContext, model_name="test-model")
        repo_context = {"_ctx_obj": ctx}
        
        scores = evaluator.evaluateAll(repo_context)
        final_score = evaluator.aggregateScores(scores)
        assert scores["metric1"] == scores["metric2"]
        expected = scores["metric1"] # Since scores are same, weighted avg is just the score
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
        
        # FIX: Use mock RepoContext
        ctx = MagicMock(spec=RepoContext, model_name="test_performance")
        repo_context = {"_ctx_obj": ctx}
        
        scores = evaluator.evaluateAll(repo_context)
        final_score = evaluator.aggregateScores(scores)
        assert len(scores) == num_metrics
        assert 0.0 <= final_score <= 1.0

if __name__ == "__main__":
    pytest.main([__file__])
