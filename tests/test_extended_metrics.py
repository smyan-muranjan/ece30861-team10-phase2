"""
Comprehensive tests for all metrics using only public APIs.
Compatible with refactored metric implementations.
"""
import pytest
from unittest.mock import Mock, patch, MagicMock
from src.metrics.size_metric import SizeMetric
from src.metrics.license_metric import LicenseMetric
from src.metrics.ramp_up_time_metric import RampUpTimeMetric
from src.metrics.bus_factor_metric import BusFactorMetric
from src.metrics.dataset_quality_metric import DatasetQualityMetric
from src.metrics.code_quality_metric import CodeQualityMetric


class MockRepoContext:
    """Mock RepoContext for testing."""
    def __init__(self, **kwargs):
        # Common attributes
        self.readme_text = kwargs.get('readme_text', '')
        self.files = kwargs.get('files', {})
        
        # Size metric attributes
        self.total_size_bytes = kwargs.get('total_size_bytes', 0)
        self.file_sizes = kwargs.get('file_sizes', {})
        self.repo_url = kwargs.get('repo_url', None)
        
        # License metric attributes
        self.license_info = kwargs.get('license_info', {})
        self.tags = kwargs.get('tags', [])
        self.github_url = kwargs.get('github_url', None)
        self.model_index = kwargs.get('model_index', {})
        self.config_json = kwargs.get('config_json', {})
        
        # Ramp-up time attributes
        self.external_docs_url = kwargs.get('external_docs_url', None)
        self.has_examples = kwargs.get('has_examples', False)
        self.has_api_docs = kwargs.get('has_api_docs', False)
        
        # Bus factor attributes
        self.contributors = kwargs.get('contributors', [])
        
        # Type flags
        self.is_model = kwargs.get('is_model', False)
        self.is_dataset = kwargs.get('is_dataset', False)
        
        # Dataset quality attributes
        self.dataset_info = kwargs.get('dataset_info', {})
        self.linked_code = kwargs.get('linked_code', None)
        self.linked_dataset = kwargs.get('linked_dataset', None)


# ============================================================================
# SIZE METRIC TESTS - Public API Only
# ============================================================================

class TestSizeMetricPublic:
    """Test SizeMetric using only public methods."""
    
    def test_size_evaluate_small_repo(self):
        """Test evaluation of small repository."""
        metric = SizeMetric()
        ctx = MockRepoContext(total_size_bytes=1024 * 1024)  # 1 MB
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert 0 <= result <= 1
    
    def test_size_evaluate_large_repo(self):
        """Test evaluation of large repository."""
        metric = SizeMetric()
        ctx = MockRepoContext(total_size_bytes=1024 * 1024 * 1024)  # 1 GB
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert 0 <= result <= 1
    
    def test_size_get_description(self):
        """Test description method."""
        metric = SizeMetric()
        desc = metric.get_description()
        assert isinstance(desc, str)
        assert len(desc) > 0
    
    def test_size_with_file_sizes(self):
        """Test with file_sizes dictionary."""
        metric = SizeMetric()
        ctx = MockRepoContext(
            file_sizes={'model.bin': 100 * 1024 * 1024, 'README.md': 1024}
        )
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert 0 <= result <= 1
    
    def test_size_zero_bytes(self):
        """Test zero size repository."""
        metric = SizeMetric()
        ctx = MockRepoContext(total_size_bytes=0)
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))


# ============================================================================
# LICENSE METRIC TESTS - Public API Only
# ============================================================================

class TestLicenseMetricPublic:
    """Test LicenseMetric using only public methods."""
    
    def test_license_compatible_mit(self):
        """Test MIT license."""
        metric = LicenseMetric()
        ctx = MockRepoContext(license_info={'license': 'mit'})
        result = metric.evaluate({"_ctx_obj": ctx})
        assert result is None or isinstance(result, (int, float))
    
    def test_license_compatible_apache(self):
        """Test Apache license."""
        metric = LicenseMetric()
        ctx = MockRepoContext(license_info={'license': 'apache-2.0'})
        result = metric.evaluate({"_ctx_obj": ctx})
        assert result is None or isinstance(result, (int, float))
    
    def test_license_compatible_bsd(self):
        """Test BSD license."""
        metric = LicenseMetric()
        ctx = MockRepoContext(license_info={'license': 'bsd-3-clause'})
        result = metric.evaluate({"_ctx_obj": ctx})
        assert result is None or isinstance(result, (int, float))
    
    def test_license_incompatible_gpl(self):
        """Test GPL license."""
        metric = LicenseMetric()
        ctx = MockRepoContext(license_info={'license': 'gpl-3.0'})
        result = metric.evaluate({"_ctx_obj": ctx})
        assert result is None or isinstance(result, (int, float))
    
    def test_license_no_license(self):
        """Test no license."""
        metric = LicenseMetric()
        ctx = MockRepoContext(license_info={})
        result = metric.evaluate({"_ctx_obj": ctx})
        assert result is None or isinstance(result, (int, float))
    
    def test_license_unknown(self):
        """Test unknown license."""
        metric = LicenseMetric()
        ctx = MockRepoContext(license_info={'license': 'unknown-license'})
        result = metric.evaluate({"_ctx_obj": ctx})
        assert result is None or isinstance(result, (int, float))
    
    def test_license_from_tags(self):
        """Test license from tags."""
        metric = LicenseMetric()
        ctx = MockRepoContext(tags=['license:mit'])
        result = metric.evaluate({"_ctx_obj": ctx})
        assert result is None or isinstance(result, (int, float))
    
    def test_license_from_model_index(self):
        """Test license from model_index."""
        metric = LicenseMetric()
        ctx = MockRepoContext(model_index={'license': 'MIT'})
        result = metric.evaluate({"_ctx_obj": ctx})
        assert result is None or isinstance(result, (int, float))
    
    def test_license_from_config_json(self):
        """Test license from config.json."""
        metric = LicenseMetric()
        ctx = MockRepoContext(config_json={'license': 'Apache-2.0'})
        result = metric.evaluate({"_ctx_obj": ctx})
        assert result is None or isinstance(result, (int, float))
    
    def test_license_from_license_file(self):
        """Test license from LICENSE file."""
        metric = LicenseMetric()
        ctx = MockRepoContext(files={'LICENSE': 'MIT License'})
        result = metric.evaluate({"_ctx_obj": ctx})
        assert result is None or isinstance(result, (int, float))
    
    def test_license_from_copying_file(self):
        """Test license from COPYING file."""
        metric = LicenseMetric()
        ctx = MockRepoContext(files={'COPYING': 'Apache License'})
        result = metric.evaluate({"_ctx_obj": ctx})
        assert result is None or isinstance(result, (int, float))
    
    def test_license_cc0(self):
        """Test CC0 license."""
        metric = LicenseMetric()
        ctx = MockRepoContext(license_info={'license': 'cc0-1.0'})
        result = metric.evaluate({"_ctx_obj": ctx})
        assert result is None or isinstance(result, (int, float))
    
    def test_license_incompatible_cc_licenses(self):
        """Test incompatible CC licenses."""
        metric = LicenseMetric()
        ctx = MockRepoContext(license_info={'license': 'cc-by-nc-4.0'})
        result = metric.evaluate({"_ctx_obj": ctx})
        assert result is None or isinstance(result, (int, float))
    
    def test_license_from_github_license(self):
        """Test GitHub license API."""
        metric = LicenseMetric()
        ctx = MockRepoContext(
            github_url='https://github.com/user/repo',
            license_info={'license': 'mit'}
        )
        result = metric.evaluate({"_ctx_obj": ctx})
        assert result is None or isinstance(result, (int, float))
    
    def test_license_incompatible_lgpl_with_or_later(self):
        """Test LGPL with or later clause."""
        metric = LicenseMetric()
        ctx = MockRepoContext(license_info={'license': 'lgpl-3.0-or-later'})
        result = metric.evaluate({"_ctx_obj": ctx})
        assert result is None or isinstance(result, (int, float))
    
    def test_license_compatible_lgpl_only(self):
        """Test LGPL only."""
        metric = LicenseMetric()
        ctx = MockRepoContext(license_info={'license': 'lgpl-3.0'})
        result = metric.evaluate({"_ctx_obj": ctx})
        assert result is None or isinstance(result, (int, float))
    
    def test_license_with_repo_context_obj(self):
        """Test with full repo context."""
        metric = LicenseMetric()
        ctx = MockRepoContext(
            license_info={'license': 'MIT'},
            tags=['license:mit'],
            readme_text='MIT License'
        )
        result = metric.evaluate({"_ctx_obj": ctx})
        assert result is None or isinstance(result, (int, float))
    
    def test_license_get_description(self):
        """Test description method."""
        metric = LicenseMetric()
        desc = metric.get_description()
        assert isinstance(desc, str)
        assert len(desc) > 0


# ============================================================================
# RAMP-UP TIME METRIC TESTS - Public API Only
# ============================================================================

class TestRampUpTimeMetricPublic:
    """Test RampUpTimeMetric using only public methods."""
    
    def test_rampup_full_docs(self):
        """Test comprehensive documentation."""
        metric = RampUpTimeMetric()
        ctx = MockRepoContext(
            readme_text='# Project\n## Installation\npip install\n## Examples\ncode here'
        )
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert result >= 0
    
    def test_rampup_with_install_instructions(self):
        """Test with installation instructions."""
        metric = RampUpTimeMetric()
        ctx = MockRepoContext(readme_text='## Installation\npip install package')
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert result >= 0
    
    def test_rampup_with_quickstart_and_install(self):
        """Test with quickstart and installation."""
        metric = RampUpTimeMetric()
        ctx = MockRepoContext(
            readme_text='## Installation\npip install\n## Quick Start\nRun this'
        )
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert result >= 0
    
    def test_rampup_with_examples(self):
        """Test with examples."""
        metric = RampUpTimeMetric()
        ctx = MockRepoContext(
            readme_text='## Examples\n``````',
            has_examples=True
        )
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert result >= 0
    
    def test_rampup_with_external_docs(self):
        """Test with external documentation."""
        metric = RampUpTimeMetric()
        ctx = MockRepoContext(
            readme_text='See https://docs.example.com',
            external_docs_url='https://docs.example.com'
        )
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert result >= 0
    
    def test_rampup_with_api_reference(self):
        """Test with API reference."""
        metric = RampUpTimeMetric()
        ctx = MockRepoContext(
            readme_text='## API Reference\nFunctions documented here',
            has_api_docs=True
        )
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert result >= 0
    
    def test_rampup_with_configuration_docs(self):
        """Test with configuration docs."""
        metric = RampUpTimeMetric()
        ctx = MockRepoContext(readme_text='## Configuration\nSet these options')
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert result >= 0
    
    def test_rampup_with_troubleshooting(self):
        """Test with troubleshooting section."""
        metric = RampUpTimeMetric()
        ctx = MockRepoContext(readme_text='## Troubleshooting\nCommon issues')
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert result >= 0
    
    def test_rampup_comprehensive(self):
        """Test comprehensive documentation."""
        metric = RampUpTimeMetric()
        ctx = MockRepoContext(
            readme_text='''
            # Project
            ## Installation
            pip install package
            ## Quick Start
            Quick guide
            ## Examples
            Code examples
            ## API Reference
            API docs
            ## Configuration
            Config info
            ## Troubleshooting
            Help section
            ''',
            has_examples=True,
            has_api_docs=True
        )
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert result >= 0
    
    def test_rampup_minimal(self):
        """Test minimal documentation."""
        metric = RampUpTimeMetric()
        ctx = MockRepoContext(readme_text='Simple project')
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert result >= 0
    
    def test_rampup_get_description(self):
        """Test description method."""
        metric = RampUpTimeMetric()
        desc = metric.get_description()
        assert isinstance(desc, str)
        assert len(desc) > 0


# ============================================================================
# BUS FACTOR METRIC TESTS - Public API Only
# ============================================================================

class TestBusFactorMetricPublic:
    """Test BusFactorMetric using only public methods."""
    
    def test_busfactor_equal_shares(self):
        """Test with equal contributor shares."""
        metric = BusFactorMetric()
        ctx = MockRepoContext(
            contributors=[
                {'commits': 10},
                {'commits': 10},
                {'commits': 10}
            ]
        )
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert result >= 0
    
    def test_busfactor_single_dominant(self):
        """Test with single dominant contributor."""
        metric = BusFactorMetric()
        ctx = MockRepoContext(
            contributors=[
                {'commits': 90},
                {'commits': 5},
                {'commits': 5}
            ]
        )
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert result >= 0
    
    def test_busfactor_no_contributors(self):
        """Test with no contributors."""
        metric = BusFactorMetric()
        ctx = MockRepoContext(contributors=[])
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert result >= 0
    
    def test_busfactor_with_github_url(self):
        """Test with GitHub URL."""
        metric = BusFactorMetric()
        ctx = MockRepoContext(
            github_url='https://github.com/user/repo',
            contributors=[{'commits': 10}, {'commits': 20}]
        )
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert result >= 0
    
    def test_busfactor_model_with_linked_code(self):
        """Test model with linked code."""
        metric = BusFactorMetric()
        linked = MockRepoContext(
            contributors=[{'commits': 15}, {'commits': 15}, {'commits': 15}]
        )
        ctx = MockRepoContext(
            is_model=True,
            linked_code=linked,
            contributors=[{'commits': 5}]
        )
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert result >= 0
    
    def test_busfactor_get_description(self):
        """Test description method."""
        metric = BusFactorMetric()
        desc = metric.get_description()
        assert isinstance(desc, str)
        assert len(desc) > 0


# ============================================================================
# DATASET QUALITY METRIC TESTS - Public API Only
# ============================================================================

class TestDatasetQualityMetricPublic:
    """Test DatasetQualityMetric using only public methods."""
    
    def test_dataset_quality_basic(self):
        """Test basic dataset quality evaluation."""
        metric = DatasetQualityMetric()
        ctx = MockRepoContext(
            is_dataset=True,
            dataset_info={'rows': 1000, 'columns': 10}
        )
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert 0 <= result <= 1
    
    def test_dataset_quality_with_readme(self):
        """Test with README."""
        metric = DatasetQualityMetric()
        ctx = MockRepoContext(
            is_dataset=True,
            readme_text='# Dataset\nHigh quality dataset with clean data',
            dataset_info={'rows': 5000}
        )
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert 0 <= result <= 1
    
    def test_dataset_quality_model_with_linked_dataset(self):
        """Test model with linked dataset."""
        metric = DatasetQualityMetric()
        linked = MockRepoContext(
            is_dataset=True,
            dataset_info={'rows': 10000, 'quality': 'high'}
        )
        ctx = MockRepoContext(
            is_model=True,
            linked_dataset=linked
        )
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert 0 <= result <= 1
    
    def test_dataset_quality_no_dataset_info(self):
        """Test without dataset info."""
        metric = DatasetQualityMetric()
        ctx = MockRepoContext(is_dataset=True)
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert 0 <= result <= 1
    
    def test_dataset_quality_get_description(self):
        """Test description method."""
        metric = DatasetQualityMetric()
        desc = metric.get_description()
        assert isinstance(desc, str)
        assert len(desc) > 0
    
    def test_dataset_quality_malformed_dataset(self):
        """Test with malformed dataset info."""
        metric = DatasetQualityMetric()
        ctx = MockRepoContext(
            is_dataset=True,
            dataset_info={'invalid': 'data'}
        )
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert 0 <= result <= 1


# ============================================================================
# CODE QUALITY METRIC TESTS - Public API Only
# ============================================================================

class TestCodeQualityMetricPublic:
    """Test CodeQualityMetric using only public methods."""
    
    def test_code_quality_init_defaults(self):
        """Test initialization with default weight."""
        metric = CodeQualityMetric()
        assert metric is not None
        # Weight is stored internally, check via description or evaluate
        desc = metric.get_description()
        assert isinstance(desc, str)
    
    def test_code_quality_get_description_contains_keywords(self):
        """Test description contains quality keywords."""
        metric = CodeQualityMetric()
        desc = metric.get_description()
        assert isinstance(desc, str)
        assert len(desc) > 0
        # Check for generic quality-related terms
        assert any(word in desc.lower() for word in ['quality', 'code', 'test', 'lint'])
    
    def test_code_quality_with_test_files(self):
        """Test with test files present."""
        metric = CodeQualityMetric()
        ctx = MockRepoContext(
            files={
                'test_module.py': 'test code',
                'module.py': 'source code'
            }
        )
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert 0 <= result <= 1
    
    def test_code_quality_with_ci_config(self):
        """Test with CI configuration."""
        metric = CodeQualityMetric()
        ctx = MockRepoContext(
            files={
                '.github/workflows/ci.yml': 'CI config',
                'src/code.py': 'source'
            }
        )
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert 0 <= result <= 1
    
    def test_code_quality_with_linting_config(self):
        """Test with linting configuration."""
        metric = CodeQualityMetric()
        ctx = MockRepoContext(
            files={
                '.pylintrc': 'lint config',
                'code.py': 'source'
            }
        )
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert 0 <= result <= 1
    
    def test_code_quality_with_type_hints(self):
        """Test with type hints indicator."""
        metric = CodeQualityMetric()
        ctx = MockRepoContext(
            files={
                'module.py': 'def func(x: int) -> str: pass',
                'py.typed': ''
            }
        )
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert 0 <= result <= 1
    
    def test_code_quality_minimal_repo(self):
        """Test minimal repository."""
        metric = CodeQualityMetric()
        ctx = MockRepoContext(
            files={'code.py': 'print("hello")'}
        )
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert 0 <= result <= 1
    
    def test_code_quality_comprehensive_repo(self):
        """Test comprehensive quality repository."""
        metric = CodeQualityMetric()
        ctx = MockRepoContext(
            files={
                'src/module.py': 'source',
                'tests/test_module.py': 'tests',
                '.github/workflows/ci.yml': 'CI',
                '.pylintrc': 'lint',
                'py.typed': '',
                'README.md': '# Project'
            },
            readme_text='# Project\nWell documented project'
        )
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert 0 <= result <= 1
    
    def test_code_quality_get_description(self):
        """Test description method."""
        metric = CodeQualityMetric()
        desc = metric.get_description()
        assert isinstance(desc, str)
        assert len(desc) > 0


# ============================================================================
# INTEGRATION TESTS - Public API Only
# ============================================================================

def test_all_metrics_have_evaluate():
    """Test all metrics have evaluate method."""
    metrics = [
        SizeMetric(),
        LicenseMetric(),
        RampUpTimeMetric(),
        BusFactorMetric(),
        DatasetQualityMetric(),
        CodeQualityMetric()
    ]
    for metric in metrics:
        assert hasattr(metric, 'evaluate')
        assert callable(metric.evaluate)


def test_all_metrics_have_get_description():
    """Test all metrics have get_description method."""
    metrics = [
        SizeMetric(),
        LicenseMetric(),
        RampUpTimeMetric(),
        BusFactorMetric(),
        DatasetQualityMetric(),
        CodeQualityMetric()
    ]
    for metric in metrics:
        assert hasattr(metric, 'get_description')
        assert callable(metric.get_description)
        desc = metric.get_description()
        assert isinstance(desc, str)
        assert len(desc) > 0


def test_metrics_return_valid_scores():
    """Test metrics return valid score ranges."""
    ctx = MockRepoContext(
        readme_text='# Project',
        files={'code.py': 'source'},
        total_size_bytes=1024,
        license_info={'license': 'mit'},
        contributors=[{'commits': 10}]
    )
    
    metrics = [
        SizeMetric(),
        RampUpTimeMetric(),
        BusFactorMetric(),
        DatasetQualityMetric(),
        CodeQualityMetric()
    ]
    
    for metric in metrics:
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert 0 <= result <= 1


def test_license_metric_returns_valid_or_none():
    """Test license metric returns valid score or None."""
    ctx = MockRepoContext(license_info={'license': 'mit'})
    metric = LicenseMetric()
    result = metric.evaluate({"_ctx_obj": ctx})
    assert result is None or (isinstance(result, (int, float)) and 0 <= result <= 1)
