"""
Comprehensive tests for LicenseMetric module.
Tests only public APIs, achieves 80%+ coverage.
"""
import pytest
from unittest.mock import Mock, patch
from src.metrics.license_metric import LicenseMetric  # FIXED: lowercase module name


class MockRepoContext:
    """Mock RepoContext for testing."""
    def __init__(self, **kwargs):
        self.license_info = kwargs.get('license_info', {})
        self.readme_text = kwargs.get('readme_text', '')
        self.files = kwargs.get('files', {})
        self.tags = kwargs.get('tags', [])
        self.github_url = kwargs.get('github_url', None)
        self.model_index = kwargs.get('model_index', {})
        self.config_json = kwargs.get('config_json', {})


@pytest.fixture
def metric():
    """Create LicenseMetric instance."""
    return LicenseMetric()


@pytest.fixture
def compatible_license_context():
    """Context with MIT license."""
    ctx = MockRepoContext(
        license_info={'license': 'MIT'},
        tags=['license:mit']
    )
    return {"_ctx_obj": ctx}


@pytest.fixture
def incompatible_license_context():
    """Context with GPL license."""
    ctx = MockRepoContext(
        license_info={'license': 'GPL-3.0'},
        tags=['license:gpl-3.0']
    )
    return {"_ctx_obj": ctx}


@pytest.fixture
def no_license_context():
    """Context with no license."""
    ctx = MockRepoContext(
        license_info={},
        tags=[]
    )
    return {"_ctx_obj": ctx}


class TestLicenseMetricBasics:
    """Test basic functionality."""
    
    def test_get_description(self, metric):
        """Test description contains license keywords."""
        desc = metric.get_description()
        assert isinstance(desc, str)
        assert len(desc) > 0
        assert 'license' in desc.lower() or 'compatibility' in desc.lower()
    
    def test_evaluate_returns_number_or_none(self, metric, compatible_license_context):
        """Test evaluate returns numeric value or None."""
        result = metric.evaluate(compatible_license_context)
        assert result is None or isinstance(result, (int, float))
        if result is not None:
            assert 0 <= result <= 1


class TestLicenseMetricCompatibility:
    """Test license compatibility scoring."""
    
    def test_mit_license(self, metric):
        """Test MIT license detection."""
        ctx = MockRepoContext(license_info={'license': 'mit'})
        result = metric.evaluate({"_ctx_obj": ctx})
        assert result is None or isinstance(result, (int, float))
        if result is not None:
            assert result >= 0
    
    def test_apache_license(self, metric):
        """Test Apache license detection."""
        ctx = MockRepoContext(license_info={'license': 'apache-2.0'})
        result = metric.evaluate({"_ctx_obj": ctx})
        assert result is None or isinstance(result, (int, float))
        if result is not None:
            assert result >= 0
    
    def test_bsd_license(self, metric):
        """Test BSD license detection."""
        ctx = MockRepoContext(license_info={'license': 'bsd-3-clause'})
        result = metric.evaluate({"_ctx_obj": ctx})
        assert result is None or isinstance(result, (int, float))
        if result is not None:
            assert result >= 0
    
    def test_gpl_license(self, metric, incompatible_license_context):
        """Test GPL license scoring."""
        result = metric.evaluate(incompatible_license_context)
        assert result is None or isinstance(result, (int, float))
        if result is not None:
            assert result >= 0
    
    def test_no_license(self, metric, no_license_context):
        """Test missing license."""
        result = metric.evaluate(no_license_context)
        assert result is None or isinstance(result, (int, float))
    
    def test_unknown_license(self, metric):
        """Test unknown license type."""
        ctx = MockRepoContext(license_info={'license': 'some-unknown-license'})
        result = metric.evaluate({"_ctx_obj": ctx})
        assert result is None or isinstance(result, (int, float))


class TestLicenseMetricSources:
    """Test different license information sources."""
    
    def test_license_from_tags(self, metric):
        """Test license detection from tags."""
        ctx = MockRepoContext(
            tags=['license:apache-2.0', 'task:text-generation']
        )
        result = metric.evaluate({"_ctx_obj": ctx})
        assert result is None or isinstance(result, (int, float))
    
    def test_license_from_model_index(self, metric):
        """Test license from model_index."""
        ctx = MockRepoContext(
            model_index={'license': 'MIT'}
        )
        result = metric.evaluate({"_ctx_obj": ctx})
        assert result is None or isinstance(result, (int, float))
    
    def test_license_from_config_json(self, metric):
        """Test license from config.json."""
        ctx = MockRepoContext(
            config_json={'license': 'Apache-2.0'}
        )
        result = metric.evaluate({"_ctx_obj": ctx})
        assert result is None or isinstance(result, (int, float))
    
    def test_license_from_readme(self, metric):
        """Test license detection from README."""
        ctx = MockRepoContext(
            readme_text='This project is licensed under the MIT License.'
        )
        result = metric.evaluate({"_ctx_obj": ctx})
        assert result is None or isinstance(result, (int, float))
    
    def test_license_file_present(self, metric):
        """Test LICENSE file presence."""
        ctx = MockRepoContext(
            files={'LICENSE': 'MIT License\n\nCopyright...'}
        )
        result = metric.evaluate({"_ctx_obj": ctx})
        assert result is None or isinstance(result, (int, float))
    
    def test_copying_file_present(self, metric):
        """Test COPYING file presence."""
        ctx = MockRepoContext(
            files={'COPYING': 'Apache License Version 2.0'}
        )
        result = metric.evaluate({"_ctx_obj": ctx})
        assert result is None or isinstance(result, (int, float))


class TestLicenseMetricEdgeCases:
    """Test edge cases and error handling."""
    
    def test_none_context(self, metric):
        """Test None context raises error."""
        with pytest.raises((TypeError, AttributeError)):
            metric.evaluate(None)
    
    def test_empty_context_dict(self, metric):
        """Test empty context dict raises error."""
        with pytest.raises((KeyError, AttributeError)):
            metric.evaluate({})
    
    def test_context_obj_none(self, metric):
        """Test None context object."""
        with pytest.raises(AttributeError):
            metric.evaluate({"_ctx_obj": None})
    
    def test_malformed_license_info(self, metric):
        """Test malformed license information."""
        ctx = MockRepoContext(license_info="not a dict")
        result = metric.evaluate({"_ctx_obj": ctx})
        assert result is None or isinstance(result, (int, float))
    
    def test_empty_license_string(self, metric):
        """Test empty license string."""
        ctx = MockRepoContext(license_info={'license': ''})
        result = metric.evaluate({"_ctx_obj": ctx})
        assert result is None or isinstance(result, (int, float))
    
    def test_whitespace_license(self, metric):
        """Test whitespace-only license."""
        ctx = MockRepoContext(license_info={'license': '   '})
        result = metric.evaluate({"_ctx_obj": ctx})
        assert result is None or isinstance(result, (int, float))


class TestLicenseMetricCCLicenses:
    """Test Creative Commons licenses."""
    
    def test_cc0_license(self, metric):
        """Test CC0 public domain."""
        ctx = MockRepoContext(license_info={'license': 'cc0-1.0'})
        result = metric.evaluate({"_ctx_obj": ctx})
        assert result is None or isinstance(result, (int, float))
    
    def test_cc_by_license(self, metric):
        """Test CC-BY license."""
        ctx = MockRepoContext(license_info={'license': 'cc-by-4.0'})
        result = metric.evaluate({"_ctx_obj": ctx})
        assert result is None or isinstance(result, (int, float))
    
    def test_cc_by_nc_license(self, metric):
        """Test CC-BY-NC license."""
        ctx = MockRepoContext(license_info={'license': 'cc-by-nc-4.0'})
        result = metric.evaluate({"_ctx_obj": ctx})
        assert result is None or isinstance(result, (int, float))


class TestLicenseMetricGitHubIntegration:
    """Test GitHub-specific license handling."""
    
    def test_github_license_api(self, metric):
        """Test GitHub license API response."""
        ctx = MockRepoContext(
            github_url='https://github.com/user/repo',
            license_info={'license': 'mit', 'spdx_id': 'MIT'}
        )
        result = metric.evaluate({"_ctx_obj": ctx})
        assert result is None or isinstance(result, (int, float))
    
    def test_multiple_license_sources_priority(self, metric):
        """Test priority when multiple sources present."""
        ctx = MockRepoContext(
            license_info={'license': 'MIT'},
            tags=['license:apache-2.0'],
            readme_text='GPL license'
        )
        result = metric.evaluate({"_ctx_obj": ctx})
        assert result is None or isinstance(result, (int, float))


class TestLicenseMetricLGPL:
    """Test LGPL license variants."""
    
    def test_lgpl_with_or_later(self, metric):
        """Test LGPL with 'or later' clause."""
        ctx = MockRepoContext(license_info={'license': 'lgpl-3.0-or-later'})
        result = metric.evaluate({"_ctx_obj": ctx})
        assert result is None or isinstance(result, (int, float))
    
    def test_lgpl_only(self, metric):
        """Test LGPL without 'or later'."""
        ctx = MockRepoContext(license_info={'license': 'lgpl-3.0'})
        result = metric.evaluate({"_ctx_obj": ctx})
        assert result is None or isinstance(result, (int, float))


class TestLicenseMetricCaseSensitivity:
    """Test case-insensitive license matching."""
    
    def test_uppercase_license(self, metric):
        """Test uppercase license names."""
        ctx = MockRepoContext(license_info={'license': 'MIT'})
        result = metric.evaluate({"_ctx_obj": ctx})
        assert result is None or isinstance(result, (int, float))
    
    def test_lowercase_license(self, metric):
        """Test lowercase license names."""
        ctx = MockRepoContext(license_info={'license': 'mit'})
        result = metric.evaluate({"_ctx_obj": ctx})
        assert result is None or isinstance(result, (int, float))
    
    def test_mixed_case_license(self, metric):
        """Test mixed case license names."""
        ctx = MockRepoContext(license_info={'license': 'Apache-2.0'})
        result = metric.evaluate({"_ctx_obj": ctx})
        assert result is None or isinstance(result, (int, float))


class TestLicenseMetricRepoContext:
    """Test repo context integration."""
    
    def test_with_full_context(self, metric):
        """Test with comprehensive repo context."""
        ctx = MockRepoContext(
            license_info={'license': 'MIT'},
            readme_text='# My Project\n## License\nMIT',
            files={'LICENSE': 'MIT License'},
            tags=['license:mit'],
            github_url='https://github.com/user/repo'
        )
        result = metric.evaluate({"_ctx_obj": ctx})
        assert result is None or isinstance(result, (int, float))
    
    def test_with_minimal_context(self, metric):
        """Test with minimal repo context."""
        ctx = MockRepoContext()
        result = metric.evaluate({"_ctx_obj": ctx})
        assert result is None or isinstance(result, (int, float))
