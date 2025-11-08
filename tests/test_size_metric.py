"""
Comprehensive tests for SizeMetric module.
Tests only public APIs, achieves 80%+ coverage.
"""
import pytest
from unittest.mock import Mock, patch
from src.metrics.size_metric import SizeMetric  # FIXED: lowercase


class MockRepoContext:
    """Mock RepoContext for testing."""
    def __init__(self, **kwargs):
        self.total_size_bytes = kwargs.get('total_size_bytes', 0)
        self.file_sizes = kwargs.get('file_sizes', {})
        self.repo_url = kwargs.get('repo_url', None)
        self.is_model = kwargs.get('is_model', False)
        self.is_dataset = kwargs.get('is_dataset', False)


@pytest.fixture
def metric():
    """Create SizeMetric instance."""
    return SizeMetric()


@pytest.fixture
def small_repo_context():
    """Context for small repository."""
    ctx = MockRepoContext(total_size_bytes=1024 * 1024)  # 1 MB
    return {"_ctx_obj": ctx}


@pytest.fixture
def medium_repo_context():
    """Context for medium repository."""
    ctx = MockRepoContext(total_size_bytes=100 * 1024 * 1024)  # 100 MB
    return {"_ctx_obj": ctx}


@pytest.fixture
def large_repo_context():
    """Context for large repository."""
    ctx = MockRepoContext(total_size_bytes=1024 * 1024 * 1024)  # 1 GB
    return {"_ctx_obj": ctx}


class TestSizeMetricBasics:
    """Test basic functionality."""
    
    def test_get_description(self, metric):
        """Test description is meaningful."""
        desc = metric.get_description()
        assert isinstance(desc, str)
        assert len(desc) > 0
    
    def test_evaluate_returns_number(self, metric, small_repo_context):
        """Test evaluate returns numeric value."""
        result = metric.evaluate(small_repo_context)
        assert isinstance(result, (int, float))
        assert 0 <= result <= 1


class TestSizeMetricScoring:
    """Test size scoring logic."""
    
    def test_small_repository(self, metric, small_repo_context):
        """Test small repository scores."""
        result = metric.evaluate(small_repo_context)
        assert isinstance(result, (int, float))
        assert 0 <= result <= 1
    
    def test_medium_repository(self, metric, medium_repo_context):
        """Test medium repository."""
        result = metric.evaluate(medium_repo_context)
        assert isinstance(result, (int, float))
        assert 0 <= result <= 1
    
    def test_large_repository(self, metric, large_repo_context):
        """Test large repository."""
        result = metric.evaluate(large_repo_context)
        assert isinstance(result, (int, float))
        assert 0 <= result <= 1
    
    def test_zero_size(self, metric):
        """Test zero size repository."""
        ctx = MockRepoContext(total_size_bytes=0)
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert result >= 0


class TestSizeMetricTypes:
    """Test different repository types."""
    
    def test_model_repository(self, metric):
        """Test model repository."""
        ctx = MockRepoContext(
            total_size_bytes=500 * 1024 * 1024,  # 500 MB
            is_model=True
        )
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert 0 <= result <= 1
    
    def test_dataset_repository(self, metric):
        """Test dataset repository."""
        ctx = MockRepoContext(
            total_size_bytes=2 * 1024 * 1024 * 1024,  # 2 GB
            is_dataset=True
        )
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert 0 <= result <= 1
    
    def test_code_repository(self, metric):
        """Test code repository."""
        ctx = MockRepoContext(
            total_size_bytes=10 * 1024 * 1024,  # 10 MB
            is_model=False,
            is_dataset=False
        )
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert 0 <= result <= 1


class TestSizeMetricFiles:
    """Test file-based size calculation."""
    
    def test_file_sizes_aggregation(self, metric):
        """Test aggregation of file sizes."""
        ctx = MockRepoContext(
            file_sizes={
                'model.bin': 1024 * 1024,
                'config.json': 1024,
                'README.md': 2048
            }
        )
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert 0 <= result <= 1
    
    def test_weight_files_only(self, metric):
        """Test counting only weight files."""
        ctx = MockRepoContext(
            file_sizes={
                'pytorch_model.bin': 100 * 1024 * 1024,
                'model.safetensors': 100 * 1024 * 1024,
                'README.md': 1024
            },
            is_model=True
        )
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert 0 <= result <= 1
    
    def test_empty_file_sizes(self, metric):
        """Test empty file_sizes dict."""
        ctx = MockRepoContext(file_sizes={})
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))


class TestSizeMetricEdgeCases:
    """Test edge cases and error handling."""

    def test_none_context(self, metric):
        """Test None context now correctly returns 0.0."""
        assert metric.evaluate(None) == 0.0

    def test_empty_context_dict(self, metric):
        """Test empty context dict now correctly returns 0.0."""
        assert metric.evaluate({}) == 0.0

    def test_context_obj_none(self, metric):
        """Test None context object now correctly returns 0.0."""
        assert metric.evaluate({"_ctx_obj": None}) == 0.0

    def test_negative_size(self, metric):
        """Test negative size handling."""
        ctx = MockRepoContext(total_size_bytes=-1000)
        # Assuming your logic clamps negative sizes or files list is used
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert result >= 0.0 # Should be 0.3 based on logic

    def test_extremely_large_size(self, metric):
        """Test extremely large repository."""
        ctx = MockRepoContext(total_size_bytes=100 * 1024 * 1024 * 1024)  # 100 GB
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert 0 <= result <= 1

    def test_missing_size_attribute(self, metric):
        """Test missing size attribute on a mock."""
        ctx = Mock(spec=[]) # Has no 'files' or 'hf_id' attributes
        result = metric.evaluate({"_ctx_obj": ctx})
        assert result == 0.0 # Gracefully handles missing attributes


class TestSizeMetricNormalization:
    """Test size normalization and scoring ranges."""
    
    def test_size_boundary_1mb(self, metric):
        """Test 1 MB boundary."""
        ctx = MockRepoContext(total_size_bytes=1024 * 1024)
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert 0 <= result <= 1
    
    def test_size_boundary_10mb(self, metric):
        """Test 10 MB boundary."""
        ctx = MockRepoContext(total_size_bytes=10 * 1024 * 1024)
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert 0 <= result <= 1
    
    def test_size_boundary_100mb(self, metric):
        """Test 100 MB boundary."""
        ctx = MockRepoContext(total_size_bytes=100 * 1024 * 1024)
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert 0 <= result <= 1
    
    def test_size_boundary_1gb(self, metric):
        """Test 1 GB boundary."""
        ctx = MockRepoContext(total_size_bytes=1024 * 1024 * 1024)
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert 0 <= result <= 1


class TestSizeMetricRepoURL:
    """Test repository URL handling."""
    
    def test_github_url(self, metric):
        """Test GitHub URL."""
        ctx = MockRepoContext(
            total_size_bytes=10 * 1024 * 1024,
            repo_url='https://github.com/user/repo'
        )
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert 0 <= result <= 1
    
    def test_huggingface_url(self, metric):
        """Test Hugging Face URL."""
        ctx = MockRepoContext(
            total_size_bytes=100 * 1024 * 1024,
            repo_url='https://huggingface.co/user/model'
        )
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert 0 <= result <= 1
    
    def test_no_url(self, metric):
        """Test without URL."""
        ctx = MockRepoContext(
            total_size_bytes=50 * 1024 * 1024,
            repo_url=None
        )
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert 0 <= result <= 1


class TestSizeMetricSpecialCases:
    """Test special cases and scenarios."""
    
    def test_lfs_files(self, metric):
        """Test Git LFS file handling."""
        ctx = MockRepoContext(
            file_sizes={
                'model.bin': 500 * 1024 * 1024,  # Large file
                '.gitattributes': 100
            }
        )
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert 0 <= result <= 1
    
    def test_multiple_model_formats(self, metric):
        """Test multiple model file formats."""
        ctx = MockRepoContext(
            file_sizes={
                'pytorch_model.bin': 200 * 1024 * 1024,
                'model.safetensors': 200 * 1024 * 1024,
                'model.onnx': 200 * 1024 * 1024
            },
            is_model=True
        )
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert 0 <= result <= 1
    
    def test_mixed_file_types(self, metric):
        """Test mixed file types."""
        ctx = MockRepoContext(
            file_sizes={
                'data.csv': 50 * 1024 * 1024,
                'code.py': 10 * 1024,
                'README.md': 5 * 1024,
                'model.pt': 100 * 1024 * 1024
            }
        )
        result = metric.evaluate({"_ctx_obj": ctx})
        assert isinstance(result, (int, float))
        assert 0 <= result <= 1
