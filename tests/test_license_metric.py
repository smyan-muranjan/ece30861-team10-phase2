"""Tests for License Metric - Updated for new implementation."""

import pytest
from unittest.mock import Mock
from src.metrics.license_metric import LicenseMetric
from src.repo_context import RepoContext


class TestLicenseMetric:
    """Test suite for LicenseMetric - ensures 80%+ coverage"""

    def test_hf_model_with_apache_license_in_card(self):
        """Test HF model with Apache 2.0 in card data - PRIMARY CHECK"""
        metric = LicenseMetric()
        
        ctx = Mock(spec=RepoContext)
        ctx.hf_id = "google-bert/bert-base-uncased"
        ctx.card_data = {"license": "apache-2.0"}
        ctx.tags = []
        ctx.model_index = {}
        ctx.config_json = {}
        ctx.files = []
        ctx.linked_code = []
        
        repo_context = {"_ctx_obj": ctx}
        score = metric.evaluate(repo_context)
        
        assert score == 1.0, f"Apache 2.0 should pass, got {score}"
        assert repo_context["_license_detected"] == "apache-2.0"
        assert repo_context["_license_source"] == "huggingface"

    def test_hf_model_with_mit_license(self):
        """Test HF model with MIT license"""
        metric = LicenseMetric()
        
        ctx = Mock(spec=RepoContext)
        ctx.hf_id = "test/model"
        ctx.card_data = {"license": "mit"}
        ctx.tags = []
        ctx.model_index = {}
        ctx.config_json = {}
        ctx.files = []
        ctx.linked_code = []
        
        repo_context = {"_ctx_obj": ctx}
        score = metric.evaluate(repo_context)
        
        assert score == 1.0
        assert repo_context["_license_detected"] == "mit"

    def test_hf_model_with_bsd_license(self):
        """Test HF model with BSD-3-Clause license"""
        metric = LicenseMetric()
        
        ctx = Mock(spec=RepoContext)
        ctx.hf_id = "test/model"
        ctx.card_data = {"license": "bsd-3-clause"}
        ctx.tags = []
        ctx.model_index = {}
        ctx.config_json = {}
        ctx.files = []
        ctx.linked_code = []
        
        repo_context = {"_ctx_obj": ctx}
        score = metric.evaluate(repo_context)
        
        assert score == 1.0  # Compatible license

    def test_incompatible_gpl_license(self):
        """Test GPL license fails"""
        metric = LicenseMetric()
        
        ctx = Mock(spec=RepoContext)
        ctx.hf_id = "test/model"
        ctx.card_data = {"license": "gpl-3.0"}
        ctx.tags = []
        ctx.model_index = {}
        ctx.config_json = {}
        ctx.files = []
        ctx.linked_code = []
        
        repo_context = {"_ctx_obj": ctx}
        score = metric.evaluate(repo_context)
        
        assert score == 0.0

    def test_hf_no_license_github_fallback(self):
        """Test HF model with no card license falls back to GitHub"""
        metric = LicenseMetric()
        
        hf_ctx = Mock(spec=RepoContext)
        hf_ctx.hf_id = "test/model"
        hf_ctx.card_data = {}
        hf_ctx.tags = []
        hf_ctx.model_index = {}
        hf_ctx.config_json = {}
        hf_ctx.files = []
        
        github_ctx = Mock(spec=RepoContext)
        mock_file = Mock()
        mock_file.path = "LICENSE"
        github_ctx.files = [mock_file]
        github_ctx.readme_content = "Licensed under the Apache License, Version 2.0"
        
        hf_ctx.linked_code = [github_ctx]
        
        repo_context = {"_ctx_obj": hf_ctx}
        score = metric.evaluate(repo_context)
        
        assert score == 1.0
        assert repo_context["_license_source"] == "linked_github"

    def test_github_with_apache_in_readme(self):
        """Test GitHub repo detects Apache from README"""
        metric = LicenseMetric()
        
        ctx = Mock(spec=RepoContext)
        ctx.hf_id = None  # Pure GitHub
        mock_file = Mock()
        mock_file.path = "LICENSE"
        ctx.files = [mock_file]
        ctx.readme_content = "Licensed under the Apache License, Version 2.0"
        
        repo_context = {"_ctx_obj": ctx}
        score = metric.evaluate(repo_context)
        
        assert score == 1.0

    def test_github_with_mit_in_readme(self):
        """Test GitHub repo detects MIT from README"""
        metric = LicenseMetric()
        
        ctx = Mock(spec=RepoContext)
        ctx.hf_id = None
        ctx.files = []
        ctx.readme_content = "This project is licensed under the MIT License"
        
        repo_context = {"_ctx_obj": ctx}
        score = metric.evaluate(repo_context)
        
        assert score == 1.0

    def test_license_from_tags(self):
        """Test license detection from HF tags"""
        metric = LicenseMetric()
        
        ctx = Mock(spec=RepoContext)
        ctx.hf_id = "test/model"
        ctx.card_data = {}
        ctx.tags = ["license:apache-2.0", "language:en"]
        ctx.model_index = {}
        ctx.config_json = {}
        ctx.files = []
        ctx.linked_code = []
        
        repo_context = {"_ctx_obj": ctx}
        score = metric.evaluate(repo_context)
        
        assert score == 1.0

    def test_license_from_model_index(self):
        """Test license detection from model_index"""
        metric = LicenseMetric()
        
        ctx = Mock(spec=RepoContext)
        ctx.hf_id = "test/model"
        ctx.card_data = {}
        ctx.tags = []
        ctx.model_index = {"license": "mit"}
        ctx.config_json = {}
        ctx.files = []
        ctx.linked_code = []
        
        repo_context = {"_ctx_obj": ctx}
        score = metric.evaluate(repo_context)
        
        assert score == 1.0

    def test_license_from_config_json(self):
        """Test license detection from config.json"""
        metric = LicenseMetric()
        
        ctx = Mock(spec=RepoContext)
        ctx.hf_id = "test/model"
        ctx.card_data = {}
        ctx.tags = []
        ctx.model_index = {}
        ctx.config_json = {"license": "apache-2.0"}
        ctx.files = []
        ctx.linked_code = []
        
        repo_context = {"_ctx_obj": ctx}
        score = metric.evaluate(repo_context)
        
        assert score == 1.0

    def test_no_license_returns_zero(self):
        """Test no license found returns 0"""
        metric = LicenseMetric()
        
        ctx = Mock(spec=RepoContext)
        ctx.hf_id = "test/model"
        ctx.card_data = {}
        ctx.tags = []
        ctx.model_index = {}
        ctx.config_json = {}
        ctx.files = []
        ctx.linked_code = []
        
        repo_context = {"_ctx_obj": ctx}
        score = metric.evaluate(repo_context)
        
        assert score == 0.0
        assert repo_context["_license_detected"] == "unknown"

    def test_invalid_input_returns_zero(self):
        """Test invalid input returns 0"""
        metric = LicenseMetric()
        
        # None input
        assert metric.evaluate(None) == 0.0
        
        # Non-dict input
        assert metric.evaluate("invalid") == 0.0
        
        # Dict without _ctx_obj
        assert metric.evaluate({}) == 0.0

    def test_get_description(self):
        """Test get_description returns string"""
        metric = LicenseMetric()
        desc = metric.get_description()
        assert isinstance(desc, str)
        assert "license" in desc.lower()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
