"""Tests for refactored LicenseMetric."""

from unittest.mock import MagicMock

from src.metrics.license_metric import LicenseMetric
from src.repo_context import FileInfo, RepoContext


def make_ctx(
    hf_id=None,
    gh_url=None,
    files=None,
    card_data=None,
    tags=None,
    model_index=None,
    config_json=None,
    readme_content=None,
    linked_code=None,
):
    """Create a mock repository context for testing."""
    ctx = MagicMock(spec=RepoContext)
    ctx.hf_id = hf_id
    ctx.gh_url = gh_url
    if files:
        ctx.files = [
            f
            if isinstance(f, FileInfo)
            else FileInfo(path=str(f), size_bytes=0, ext=str(f).split(".")[-1])
            for f in files
        ]
    else:
        ctx.files = []
    ctx.card_data = card_data if card_data is not None else {}
    ctx.tags = tags if tags is not None else []
    ctx.model_index = model_index if model_index is not None else {}
    ctx.config_json = config_json if config_json is not None else {}
    ctx.readme_content = readme_content if readme_content is not None else ""
    # For readme_text, also set it to the same value for HF models
    ctx.readme_text = readme_content if readme_content is not None else ""
    ctx.linked_code = linked_code if linked_code is not None else []
    return ctx


class TestLicenseMetric:
    def test_license_bad_input(self):
        """Test bad inputs return 0.0."""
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
        assert metric.evaluate({"_ctx_obj": ctx}) == 1.0

    def test_license_hf_with_file(self):
        """Test HF model with a LICENSE file but no explicit license info."""
        metric = LicenseMetric()
        # Disable AI to avoid interference
        metric.use_ai = False
        ctx = make_ctx(hf_id="m", files=["LICENSE"])
        # "present-file" alone returns "unknown-present-file" which is not compatible = 0.0
        # The function doesn't return default Apache 2.0 because it found slugs (just uncertain)
        assert metric.evaluate({"_ctx_obj": ctx}) == 0.0

    def test_license_github_repo_readme(self):
        """Test GitHub repo with license in README."""
        metric = LicenseMetric()
        # Disable AI to test rule-based logic
        metric.use_ai = False
        ctx = make_ctx(gh_url="g", readme_content="Licensed under Apache 2.0")
        assert metric.evaluate({"_ctx_obj": ctx}) == 1.0

        ctx_gpl = make_ctx(gh_url="g", readme_content="This is GPLv3")
        assert metric.evaluate({"_ctx_obj": ctx_gpl}) == 0.0

    def test_license_github_repo_file(self):
        """Test GitHub repo with LICENSE file but no text match."""
        metric = LicenseMetric()
        # Disable AI to avoid interference
        metric.use_ai = False
        ctx = make_ctx(gh_url="g", files=["LICENSE.md"])
        # Just a file with no readme license info = 0.0
        assert metric.evaluate({"_ctx_obj": ctx}) == 0.0

    def test_license_github_readme_and_file(self):
        """Test GitHub repo with license in README and file."""
        metric = LicenseMetric()
        # Disable AI to test rule-based logic
        metric.use_ai = False
        ctx = make_ctx(
            gh_url="g", files=["LICENSE"], readme_content="We use the MIT license."
        )
        assert metric.evaluate({"_ctx_obj": ctx}) == 1.0

    def test_license_hf_linked_github(self):
        """Test HF model with license found in linked GitHub repo."""
        metric = LicenseMetric()
        # Disable AI to test rule-based logic
        metric.use_ai = False
        linked_ctx = make_ctx(gh_url="g", readme_content="Licensed under MIT")
        base_ctx = make_ctx(hf_id="m", linked_code=[linked_ctx])
        assert metric.evaluate({"_ctx_obj": base_ctx}) == 1.0

    def test_license_hf_priority(self):
        """Test HF card data takes priority over linked GitHub."""
        metric = LicenseMetric()
        linked_ctx = make_ctx(gh_url="g", readme_content="Licensed under MIT")
        base_ctx = make_ctx(
            hf_id="m", card_data={"license": "gpl-3.0"}, linked_code=[linked_ctx]
        )
        assert metric.evaluate({"_ctx_obj": base_ctx}) == 0.0

    def test_license_hf_no_license(self):
        """Test HF model with no license info returns 1.0 (Apache 2.0 default)."""
        metric = LicenseMetric()
        ctx = make_ctx(hf_id="m")
        # New behavior: HF models default to Apache 2.0 if no license specified
        assert metric.evaluate({"_ctx_obj": ctx}) == 1.0

    def test_license_get_description(self):
        """Test description method."""
        metric = LicenseMetric()
        desc = metric.get_description()
        assert isinstance(desc, str)
        assert "license" in desc.lower()
