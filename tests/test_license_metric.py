# File: tests/test_license_metric.py
"""Tests for refactored LicenseMetric."""

import pytest
from unittest.mock import MagicMock, patch
from src.metrics.license_metric import LicenseMetric
from src.repo_context import RepoContext, FileInfo

def make_ctx(hf_id=None, gh_url=None, files=None, card_data=None, tags=None, model_index=None, config_json=None, readme_content=None, linked_code=None):
    """Create a mock repository context for testing."""
    ctx = MagicMock(spec=RepoContext)
    ctx.hf_id = hf_id
    ctx.gh_url = gh_url
    if files:
        ctx.files = [f if isinstance(f, FileInfo) else FileInfo(path=str(f), size_bytes=0, ext=str(f).split('.')[-1]) for f in files]
    else:
        ctx.files = []
    ctx.card_data = card_data if card_data is not None else {}
    ctx.tags = tags if tags is not None else []
    ctx.model_index = model_index if model_index is not None else {}
    ctx.config_json = config_json if config_json is not None else {}
    ctx.readme_content = readme_content if readme_content is not None else ""
    ctx.linked_code = linked_code if linked_code is not None else []
    return ctx

class TestLicenseMetric:

    def test_license_bad_input(self):
        """Test bad inputs return 0.0 (after adding robustness)."""
        metric = LicenseMetric()
        assert metric.evaluate(None) == 0.0
        assert metric.evaluate({}) == 0.0
        assert metric.evaluate({"_ctx_obj": None}) == 0.0

    def test_license_hf_model_card(self):
        """Test HF model with license in card_data."""
        metric = LicenseMetric()
        ctx = make_ctx(hf_id="m", card_data={"license": "mit"})
        assert metric.evaluate({"_ctx_obj": ctx}) == 1.0
        
        ctx_gpl = make_ctx(hf_id="m", card_data={"license": "gpl-3.0"})
        assert metric.evaluate({"_ctx_obj": ctx_gpl}) == 0.0

    def test_license_hf_tags(self):
        """Test HF model with license in tags."""
        metric = LicenseMetric()
        ctx = make_ctx(hf_id="m", tags=["license:apache-2.0"])
        assert metric.evaluate({"_ctx_obj": ctx}) == 1.0
        
        ctx_gpl = make_ctx(hf_id="m", tags=["license:agpl-3.0"])
        assert metric.evaluate({"_ctx_obj": ctx_gpl}) == 0.0

    def test_license_hf_model_index(self):
        """Test HF model with license in model_index."""
        metric = LicenseMetric()
        ctx = make_ctx(hf_id="m", model_index={"license": "bsd-3-clause"})
        assert metric.evaluate({"_ctx_obj": ctx}) == 1.0

    def test_license_hf_config_json(self):
        """Test HF model with license in config.json."""
        metric = LicenseMetric()
        ctx = make_ctx(hf_id="m", config_json={"license": "lgpl-2.1-only"})
        # lgpl-2.1-only IS compatible (permissiveness=0.2), returns 1.0
        assert metric.evaluate({"_ctx_obj": ctx}) == 1.0

    def test_license_hf_with_file(self):
        """Test HF model with a LICENSE file."""
        metric = LicenseMetric()
        ctx = make_ctx(hf_id="m", files=["LICENSE"])
        # "present-file" is not a known compatible license, so classifies as unknown
        assert metric.evaluate({"_ctx_obj": ctx}) == 0.0

    def test_license_github_repo_readme(self):
        """Test GitHub repo with license in README."""
        metric = LicenseMetric()
        ctx = make_ctx(gh_url="g", readme_content="Licensed under Apache 2.0")
        assert metric.evaluate({"_ctx_obj": ctx}) == 1.0
        
        ctx_gpl = make_ctx(gh_url="g", readme_content="This is GPLv3")
        assert metric.evaluate({"_ctx_obj": ctx_gpl}) == 0.0

    def test_license_github_repo_file(self):
        """Test GitHub repo with LICENSE file."""
        metric = LicenseMetric()
        ctx = make_ctx(gh_url="g", files=["LICENSE.md"])
        assert metric.evaluate({"_ctx_obj": ctx}) == 0.0 # 'present-file' is unknown

    def test_license_github_readme_and_file(self):
        """Test GitHub repo with license in README and file."""
        metric = LicenseMetric()
        ctx = make_ctx(gh_url="g", files=["LICENSE"], readme_content="We use the MIT license.")
        # README parse finds "mit"
        assert metric.evaluate({"_ctx_obj": ctx}) == 1.0

    def test_license_hf_linked_github(self):
        """Test HF model with license found in linked GitHub repo."""
        metric = LicenseMetric()
        linked_ctx = make_ctx(gh_url="g", readme_content="Licensed under MIT")
        base_ctx = make_ctx(hf_id="m", linked_code=[linked_ctx])
        
        # Metric finds "mit" in linked repo, should return 1.0
        assert metric.evaluate({"_ctx_obj": base_ctx}) == 1.0

    def test_license_hf_priority(self):
        """Test HF card data takes priority over linked GitHub."""
        metric = LicenseMetric()
        linked_ctx = make_ctx(gh_url="g", readme_content="Licensed under MIT")
        base_ctx = make_ctx(hf_id="m", card_data={"license": "gpl-3.0"}, linked_code=[linked_ctx])
        
        # Metric finds "gpl-3.0" in HF card and stops, returning 0.0
        assert metric.evaluate({"_ctx_obj": base_ctx}) == 0.0

    def test_license_hf_no_license(self):
        """Test HF model with no license info returns 0.0."""
        metric = LicenseMetric()
        ctx = make_ctx(hf_id="m")
        assert metric.evaluate({"_ctx_obj": ctx}) == 0.0

    def test_license_get_description(self):
        """Test description method."""
        metric = LicenseMetric()
        desc = metric.get_description()
        assert isinstance(desc, str)
        assert "license" in desc.lower()
