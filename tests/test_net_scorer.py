# File: tests/test_net_scorer.py
"""
Unit tests for NetScorer class and _emit_ndjson function.
"""

import json
from unittest.mock import MagicMock, patch

from src.net_scorer import NetScorer, _emit_ndjson
from src.repo_context import RepoContext


class TestNetScorer:
    """Test suite for NetScorer class."""

    def setup_method(self):
        """Setup test fixtures."""
        self.sample_scores = {
            'CommunityRating': 0.8,
            'Size': 0.9, # Renamed from SizeMetric
            'License': 1.0 # Renamed from LicenseMetric
        }
        self.sample_weights = {
            'CommunityRating': 0.4,
            'Size': 0.3,
            'License': 0.3
        }
        self.sample_latencies = {
            'CommunityRating': 50, # Latencies are int ms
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

        # Expected: (0.8*0.4 + 0.9*0.3 + 1.0*0.3) = 0.32 + 0.27 + 0.3 = 0.89
        expected = 0.89
        assert abs(net_score - expected) < 0.01

    # ... (keep all other tests from your original test_net_scorer.py) ...
    
    def test_partial_weight_coverage(self):
        """Test when weights don't cover all scores."""
        partial_weights = {
            'CommunityRating': 0.7
            # Missing weights for Size and License
        }

        net_scorer = NetScorer(self.sample_scores, partial_weights)
        net_score = net_scorer.compute_net_score()

        # Only CommunityRating should be counted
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

# NEW TEST FOR _emit_ndjson
def test_emit_ndjson(capsys):
    """Test the _emit_ndjson function to cover net_scorer.py."""
    ctx = MagicMock(spec=RepoContext)
    ctx.hf_id = "org/model"
    ctx.gh_url = None
    ctx.url = None
    
    # Mock the device scores attached by SizeMetric
    ctx._size_device_scores = {
        "raspberry_pi": 0.1,
        "jetson_nano": 0.2,
        "desktop_pc": 0.8,
        "aws_server": 1.0,
    }
    
    metrics = {
        "RampUpTime": 0.5,
        "BusFactor": 0.6,
        "PerformanceClaims": 0.7,
        "License": 1.0,
        "Size": 0.8, # This score is ignored if _size_device_scores is present
        "DatasetAvailability": 0.9,
        "DatasetQuality": 0.4,
        "CodeQuality": 0.3,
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
    assert output["ramp_up_time"] == 0.5
    assert output["ramp_up_time_latency"] == 10
    assert output["size_score"]["desktop_pc"] == 0.8 # From _size_device_scores
    assert output["size_score_latency"] == 8
    assert output["dataset_and_code_score"] == 0.9
    assert output["dataset_and_code_score_latency"] == 50 # Max of DS_Avail and CodeQuality
    assert output["code_quality"] == 0.3
    
    # Test fallback name (gh_url)
    ctx.hf_id = None
    ctx.gh_url = "https://github.com/org/repo.git"
    _emit_ndjson(ctx, "CODE", {}, 0.1, {}, 10)
    captured = capsys.readouterr()
    output = json.loads(captured.out.strip())
    assert output["name"] == "repo.git"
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
    ctx._size_device_scores = None
    ctx.url = None
    _emit_ndjson(ctx, "MODEL", {"Size": 1.0}, 0.1, {"Size": 5}, 10)
    captured = capsys.readouterr()
    output = json.loads(captured.out.strip())
    assert output["name"] == "unknown"
    assert output["size_score"]["desktop_pc"] == 1.0 # 1.0 * 1.0
    assert output["size_score"]["raspberry_pi"] == 0.3 # 1.0 * 0.3
