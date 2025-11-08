"""Tests for CommunityRatingMetric public interface covering all logic branches."""

import pytest
from src.metrics.community_rating_metric import CommunityRatingMetric

def test_community_rating_likes_thresholds():
    """Threshold checks for various likes values."""
    metric = CommunityRatingMetric()
    # Edge and round values
    for val, expected in [
        (0, 0.0), (2, 0.1), (6, 0.2), (16, 0.3),
        (69, 0.4), (150, 0.5), (600, 0.6), (1500, 0.7),
        (3000, 0.8), (6000, 0.9), (10000, 1.0)
    ]:
        score = metric.evaluate({"likes": val, "downloads_all_time": 0})
        assert abs(score - expected) < 1e-8

def test_community_rating_downloads_thresholds():
    """Threshold checks for all downloads values."""
    metric = CommunityRatingMetric()
    for val, expected in [
        (0, 0.0), (1800, 0.1), (6200, 0.2), (15500, 0.3),
        (69000, 0.4), (180000, 0.5), (600000, 0.6), (1_800_000, 0.7),
        (3_000_000, 0.8), (6_000_000, 0.9), (10_000_000, 1.0)
    ]:
        score = metric.evaluate({"likes": 0, "downloads_all_time": val})
        assert abs(score - expected) < 1e-8

def test_community_rating_metric_combined_capped_at_1():
    """Likes and downloads together, result never above 1.0."""
    metric = CommunityRatingMetric()
    # Both (just below cap)
    s = metric.evaluate({"likes": 9_000, "downloads_all_time": 10_000_000})
    assert 0.0 < s <= 1.0
    # Both with huge values (should cap)
    s = metric.evaluate({"likes": 1_000_000, "downloads_all_time": 1_000_000_000})
    assert s == 1.0

def test_community_rating_metric_negative():
    """Negative likes or downloads should raise ValueError."""
    metric = CommunityRatingMetric()
    with pytest.raises(ValueError):
        metric.evaluate({"likes": -1, "downloads_all_time": 0})
    with pytest.raises(ValueError):
        metric.evaluate({"likes": 0, "downloads_all_time": -9})

def test_community_rating_metric_empty_input():
    """Empty or None input returns 0.0, not an error."""
    metric = CommunityRatingMetric()
    assert metric.evaluate({}) == 0.0
    assert metric.evaluate(None) == 0.0

def test_community_rating_metric_unexpected_types():
    """Missing/int/str/float should behave robustly or coerce."""
    metric = CommunityRatingMetric()
    # String type for likes/downloads: should not fail
    assert metric.evaluate({"likes": "3", "downloads_all_time": "1500"}) >= 0.0
    # Float
    assert metric.evaluate({"likes": 150.0, "downloads_all_time": 0.0}) > 0.0

def test_community_rating_metric_description():
    """Description should mention community engagement."""
    metric = CommunityRatingMetric()
    desc = metric.get_description()
    assert "community" in desc.lower() or "engagement" in desc.lower()
    assert isinstance(desc, str)
