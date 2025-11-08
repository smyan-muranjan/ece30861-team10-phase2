# File: tests/test_treescore_metric.py
"""Tests for TreescoreMetric."""

import pytest
from unittest.mock import MagicMock
from src.metrics.treescore_metric import TreescoreMetric
from src.repo_context import RepoContext

def make_ctx(hf_id=None, card_data=None, name=None):
    """Create a mock repository context for testing."""
    ctx = MagicMock(spec=RepoContext)
    ctx.hf_id = hf_id
    ctx.card_data = card_data if card_data is not None else {}
    ctx.name = name if name is not None else ""
    return ctx

class TestTreescoreMetric:

    def test_treescore_bad_input(self):
        """Test that bad inputs return 0.5 (placeholder default)."""
        metric = TreescoreMetric()
        # FIX: Assert 0.5 instead of expecting an error
        assert metric.evaluate(None) == 0.5
        assert metric.evaluate({}) == 0.5
        assert metric.evaluate({"_ctx_obj": None}) == 0.5

    def test_treescore_base_model(self):
        """Test a base model (no parent keywords) scores 0.7."""
        metric = TreescoreMetric()
        ctx = make_ctx(hf_id="org/model", card_data={"content": "A new model."})
        repo_context = {"_ctx_obj": ctx}
        assert metric.evaluate(repo_context) == 0.7

    def test_treescore_derived_model_card(self):
        """Test a derived model (keyword in card) scores 0.75 (placeholder)."""
        metric = TreescoreMetric()
        card_data = {"content": "This model is fine-tuned from... a base model."}
        ctx = make_ctx(hf_id="org/model", card_data=card_data)
        repo_context = {"_ctx_obj": ctx}
        assert metric.evaluate(repo_context) == 0.75

    def test_treescore_derived_model_name(self):
        """Test a derived model (keyword in name) scores 0.75 (placeholder)."""
        metric = TreescoreMetric()
        ctx = make_ctx(hf_id="org/model-finetuned", card_data={})
        repo_context = {"_ctx_obj": ctx}
        assert metric.evaluate(repo_context) == 0.75

    def test_treescore_get_description(self):
        """Test description method."""
        metric = TreescoreMetric()
        desc = metric.get_description()
        assert isinstance(desc, str)
        assert "lineage" in desc.lower()
