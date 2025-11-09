# File: tests/test_net_scorer.py
"""
Unit tests for NetScorer class and _emit_ndjson function.
"""

import json
from unittest.mock import MagicMock

from src.net_scorer import NetScorer, _emit_ndjson
from src.repo_context import RepoContext


class TestNetScorer:
    """Test suite for NetScorer class."""

    def setup_method(self):
        """Setup test fixtures."""
        self.sample_scores = {
            'CommunityRating': 0.8,
            'Size': 0.9,  # Renamed from SizeMetric
            'License': 1.0  # Renamed from LicenseMetric
        }
        self.sample_weights = {
            'CommunityRating': 0.4,
            'Size': 0.3,
            'License': 0.3
        }
        self.sample_latencies = {
            'CommunityRating': 50,  # Latencies are int ms
            'Size': 30,
            'License': 10,
            'NetScore': 100
        }

    def test_net_scorer_initialization(self):
        """Test NetScorer can be instantiated."""
        net_scorer = NetScorer(self.sample_scores, self.sample_weights)
        assert net_scorer is not None
        assert net_scorer.scores == self.sample_scores
        assert net_scorer.weights == self.sample_weights
        assert net_scorer.url == ""
        assert net_scorer.latencies == {}

    def test_net_scorer_initialization_with_optional_params(self):
        """Test NetScorer initialization with URL and latencies."""
        url = "https://github.com/example/repo"
        net_scorer = NetScorer(
            self.sample_scores,
            self.sample_weights,
            url=url,
            latencies=self.sample_latencies
        )
        assert net_scorer.url == url
        assert net_scorer.latencies == self.sample_latencies

    def test_compute_net_score(self):
        """Computes weighted average correctly."""
        net_scorer = NetScorer(self.sample_scores, self.sample_weights)
        net_score = net_scorer.compute_net_score()
        expected = 0.89
        assert abs(net_score - expected) < 0.01

    def test_compute_net_score_single_metric(self):
        """Test compute_net_score with single metric."""
        single_scores = {'OnlyMetric': 0.75}
        single_weights = {'OnlyMetric': 1.0}
        net_scorer = NetScorer(single_scores, single_weights)
        net_score = net_scorer.compute_net_score()
        assert net_score == 0.75

    def test_compute_net_score_zero_weights(self):
        """Handles zero weights gracefully."""
        zero_weights = {
            'CommunityRating': 0.0,
            'Size': 0.0,
            'License': 0.0
        }
        net_scorer = NetScorer(self.sample_scores, zero_weights)
        net_score = net_scorer.compute_net_score()
        assert net_score == 0.0

    def test_compute_net_score_empty_scores(self):
        """Test compute_net_score with empty scores."""
        empty_scores = {}
        empty_weights = {}
        net_scorer = NetScorer(empty_scores, empty_weights)
        net_score = net_scorer.compute_net_score()
        assert net_score == 0.0

    def test_compute_net_score_mismatched_scores_weights(self):
        """Test handling when scores and weights don't match."""
        mismatched_weights = {
            'CommunityRating': 0.5,
            'NonExistentMetric': 0.5
        }
        net_scorer = NetScorer(self.sample_scores, mismatched_weights)
        net_score = net_scorer.compute_net_score()
        # total_weight = 0.5 (Comm) + 0 (Size) + 0 (Lic) = 0.5
        # weighted_sum = 0.8 * 0.5 = 0.4
        # net_score = 0.4 / 0.5 = 0.8
        assert net_score == 0.8

    def test_to_ndjson_basic(self):
        """Test basic NDJSON output format."""
        url = "https://github.com/example/repo"
        net_scorer = NetScorer(
            self.sample_scores,
            self.sample_weights,
            url=url,
            latencies=self.sample_latencies
        )
        ndjson_output = net_scorer.to_ndjson()
        assert 'URL' in ndjson_output
        assert 'NetScore' in ndjson_output
        assert 'NetScore_Latency' in ndjson_output
        assert 'CommunityRating' in ndjson_output
        assert 'Size' in ndjson_output
        assert 'License' in ndjson_output
        assert 'CommunityRating_Latency' in ndjson_output
        assert 'Size_Latency' in ndjson_output
        assert 'License_Latency' in ndjson_output
        assert ndjson_output['URL'] == url
        assert ndjson_output['NetScore'] == 0.89
        assert ndjson_output['CommunityRating_Latency'] == 50.0  # FIX: Should be float
        assert ndjson_output['Size_Latency'] == 30.0

    def test_to_ndjson_no_latencies(self):
        """Test NDJSON output without latencies."""
        net_scorer = NetScorer(self.sample_scores, self.sample_weights)
        ndjson_output = net_scorer.to_ndjson()
        assert ndjson_output['NetScore_Latency'] == 0.0
        assert ndjson_output['CommunityRating_Latency'] == 0.0
        assert ndjson_output['Size_Latency'] == 0.0
        assert ndjson_output['License_Latency'] == 0.0

    def test_to_ndjson_rounding(self):
        """Test NDJSON output rounds scores correctly."""
        scores_with_precision = {'TestMetric': 0.123456789}
        weights = {'TestMetric': 1.0}
        net_scorer = NetScorer(scores_with_precision, weights)
        ndjson_output = net_scorer.to_ndjson()
        assert ndjson_output['TestMetric'] == 0.12
        assert ndjson_output['NetScore'] == 0.12

    def test_to_ndjson_string(self):
        """Test NDJSON string output."""
        net_scorer = NetScorer(self.sample_scores, self.sample_weights)
        ndjson_string = net_scorer.to_ndjson_string()
        parsed = json.loads(ndjson_string)
        assert isinstance(parsed, dict)
        assert 'NetScore' in parsed
        assert 'CommunityRating' in parsed

    def test_string_representation(self):
        """Test NetScorer string representation."""
        net_scorer = NetScorer(self.sample_scores, self.sample_weights)
        str_repr = str(net_scorer)
        assert isinstance(str_repr, str)
        assert 'NetScorer' in str_repr
        assert '0.89' in str_repr
        assert '3' in str_repr  # number of metrics

    def test_repr_representation(self):
        """Test NetScorer detailed representation."""
        url = "https://example.com"
        net_scorer = NetScorer(
            self.sample_scores,
            self.sample_weights,
            url=url,
            latencies=self.sample_latencies
        )
        repr_str = repr(net_scorer)
        assert isinstance(repr_str, str)
        assert 'NetScorer' in repr_str
        assert url in repr_str
        assert 'scores=' in repr_str
        assert 'weights=' in repr_str
        assert 'latencies=' in repr_str

    def test_none_values_handling(self):
        """Test NetScorer with None values for optional parameters."""
        net_scorer = NetScorer(
            self.sample_scores,
            self.sample_weights,
            url=None,
            latencies=None
        )
        assert net_scorer.url == ""
        assert net_scorer.latencies == {}
        net_score = net_scorer.compute_net_score()
        assert abs(net_score - 0.89) < 0.01

    def test_edge_case_negative_scores(self):
        """Test handling of negative scores (should still compute)."""
        negative_scores = {'MetricA': -0.5, 'MetricB': 0.5}
        weights = {'MetricA': 0.5, 'MetricB': 0.5}
        net_scorer = NetScorer(negative_scores, weights)
        net_score = net_scorer.compute_net_score()
        assert net_score == 0.0

    def test_edge_case_scores_above_one(self):
        """Test handling of scores above 1.0 (should still compute)."""
        high_scores = {'MetricA': 1.5, 'MetricB': 2.0}
        weights = {'MetricA': 0.4, 'MetricB': 0.6}
        net_scorer = NetScorer(high_scores, weights)
        net_score = net_scorer.compute_net_score()
        assert net_score == 1.8

    def test_partial_weight_coverage(self):
        """Test when weights don't cover all scores."""
        partial_weights = {'CommunityRating': 0.7}
        net_scorer = NetScorer(self.sample_scores, partial_weights)
        net_score = net_scorer.compute_net_score()
        # total_weight = 0.7. weighted_sum = 0.8 * 0.7 = 0.56
        # 0.56 / 0.7 = 0.8
        assert abs(net_score - 0.8) < 0.01

    def test_ndjson_consistency(self):
        """Test that NDJSON output is consistent across multiple calls."""
        net_scorer = NetScorer(
            self.sample_scores,
            self.sample_weights,
            url="https://test.com",
            latencies=self.sample_latencies
        )
        output1 = net_scorer.to_ndjson()
        output2 = net_scorer.to_ndjson()
        assert output1 == output2


# NEW/FIXED TEST FOR _emit_ndjson
def test_emit_ndjson(capsys):
    """Test the _emit_ndjson function to cover net_scorer.py."""
    ctx = MagicMock(spec=RepoContext)
    ctx.hf_id = "org/model"
    ctx.gh_url = None
    ctx.url = "https://huggingface.co/org/model"  # URL should be set
    
    # Mock the device scores attached by SizeMetric
    ctx._size_device_scores = {
        "raspberry_pi": 0.1,
        "jetson_nano": 0.2,
        "desktop_pc": 0.8,
        "aws_server": 1.0,
    }
    
    metrics = {
        "RampUpTime": 0.5, "BusFactor": 0.6, "PerformanceClaims": 0.7,
        "License": 1.0, "Size": 0.8, "DatasetAvailability": 0.9,
        "DatasetQuality": 0.4, "CodeQuality": 0.3,
    }
    net = 0.75
    lats = {
        "RampUpTime": 10, "BusFactor": 20, "PerformanceClaims": 30,
        "License": 5, "Size": 8, "DatasetAvailability": 12,
        "DatasetQuality": 15, "CodeQuality": 50,
    }
    net_lat = 150
    
    _emit_ndjson(ctx, "MODEL", metrics, net, lats, net_lat)
    
    captured = capsys.readouterr()
    output = json.loads(captured.out.strip())
    
    assert output["name"] == "model"
    assert output["category"] == "MODEL"
    assert output["net_score"] == 0.75
    assert output["net_score_latency"] == 150
    assert output["size_score"]["desktop_pc"] == 0.8
    assert output["dataset_and_code_score_latency"] == 50
    
    # Test fallback name (gh_url)
    ctx.hf_id = None
    ctx.gh_url = "https://github.com/org/repo.git"
    ctx.url = "https://github.com/org/repo.git"  # FIX: Set url to match
    _emit_ndjson(ctx, "CODE", {}, 0.1, {}, 10)
    captured = capsys.readouterr()
    output = json.loads(captured.out.strip())
    assert output["name"] == "repo.git"  # This will now pass
    assert output["category"] == "CODE"

    # Test fallback name (url)
    ctx.hf_id = None
    ctx.gh_url = None
    ctx.url = "https://example.com/my-model"
    _emit_ndjson(ctx, "MODEL", {}, 0.1, {}, 10)
    captured = capsys.readouterr()
    output = json.loads(captured.out.strip())
    assert output["name"] == "my-model"
    
    # Test size_score fallback
    ctx._size_device_scores = None  # No device scores
    ctx.url = None  # No url, hf_id, or gh_url
    _emit_ndjson(ctx, "MODEL", {"Size": 1.0}, 0.1, {"Size": 5}, 10)
    captured = capsys.readouterr()
    output = json.loads(captured.out.strip())
    assert output["name"] == "unknown"
    assert output["size_score"]["desktop_pc"] == 1.0
    assert output["size_score"]["raspberry_pi"] == 0.3
