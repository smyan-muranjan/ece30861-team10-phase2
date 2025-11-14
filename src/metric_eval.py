# metric_eval.py
from __future__ import annotations

import logging
import math
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Dict, List, Tuple

from src.metrics.base_metric import BaseMetric

logger = logging.getLogger(__name__)


class MetricEval:
    def __init__(self, metrics: List[BaseMetric], weights: Dict[str, float]):
        self.metrics = metrics
        self.weights = weights

    def evaluate_all_timed(self, repo_cxt) -> Tuple[Dict[str, float], Dict[str, int]]:
        """
        Threaded evaluation. Returns (scores, latencies_ms).
        Exceptions or invalid values are normalized to 0.0.
        -1.0 is preserved as special "not applicable" value.
        """
        scores: Dict[str, float] = {}
        lats: Dict[str, int] = {}

        def timed(metric: BaseMetric):
            t0 = time.perf_counter_ns()
            try:
                val = metric.evaluate(repo_cxt)
            except Exception as e:
                logger.warning("Metric %s evaluation failed: %s", metric.name, e)
                val = 0.0
            dur_ms = max(1, int((time.perf_counter_ns() - t0) // 1_000_000))

            # Handle special -1.0 value (not applicable)
            try:
                v = float(val)
            except Exception:
                v = 0.0

            if v == -1.0:
                # -1.0 is special "not applicable" value - preserve it
                return metric.name, -1.0, dur_ms

            # Clamp other values to [0,1] and handle NaNs/inf/other negatives
            if not math.isfinite(v) or v < 0.0:
                v = 0.0
            elif v > 1.0:
                v = 1.0

            return metric.name, v, dur_ms

        with ThreadPoolExecutor() as ex:
            futs = [ex.submit(timed, m) for m in self.metrics]
            for fut in as_completed(futs):
                name, v, ms = fut.result()
                scores[name] = v
                lats[name] = ms

        return scores, lats

    # Backward-compatible wrapper used by some tests
    def evaluateAll(self, repo_cxt) -> Dict[str, float]:
        scores, _ = self.evaluate_all_timed(repo_cxt)
        return scores

    def aggregateScores(self, scores: Dict[str, float]) -> float:
        # Filter out -1.0 scores from aggregation
        applicable_scores = {k: v for k, v in scores.items() if v != -1.0}

        total_weight = sum(self.weights.get(name, 0.0) for name in applicable_scores)
        if total_weight <= 0.0:
            return 0.0
        weighted_sum = sum(
            applicable_scores[name] * self.weights.get(name, 0.0)
            for name in applicable_scores
        )
        return max(0.0, min(1.0, weighted_sum / total_weight))


def init_metrics() -> List[BaseMetric]:
    """Load only concrete metric classes, skipping any that fail to import."""
    specs = [
        ("BusFactor", "src.metrics.bus_factor_metric", "BusFactorMetric"),
        ("CodeQuality", "src.metrics.code_quality_metric", "CodeQualityMetric"),
        (
            "CommunityRating",
            "src.metrics.community_rating_metric",
            "CommunityRatingMetric",
        ),
        (
            "DatasetAvailability",
            "src.metrics.dataset_availability_metric",
            "DatasetAvailabilityMetric",
        ),
        (
            "DatasetQuality",
            "src.metrics.dataset_quality_metric",
            "DatasetQualityMetric",
        ),
        ("License", "src.metrics.license_metric", "LicenseMetric"),
        (
            "PerformanceClaims",
            "src.metrics.performance_claims_metric",
            "PerformanceClaimsMetric",
        ),
        ("RampUpTime", "src.metrics.ramp_up_time_metric", "RampUpTimeMetric"),
        ("Size", "src.metrics.size_metric", "SizeMetric"),
        (
            "Reproducibility",
            "src.metrics.reproducibility_metric",
            "ReproducibilityMetric",
        ),
        ("Reviewedness", "src.metrics.reviewedness_metric", "ReviewednessMetric"),
        ("Treescore", "src.metrics.treescore_metric", "TreescoreMetric"),
    ]

    out: List[BaseMetric] = []
    for expected_name, mod_path, cls_name in specs:
        try:
            mod = __import__(mod_path, fromlist=[cls_name])
            cls = getattr(mod, cls_name)
            m: BaseMetric = cls()
            if getattr(m, "name", None) != expected_name:
                raise ValueError(
                    f"Metric '{cls_name}' name='{getattr(m, 'name', None)}' "
                    f"does not match expected '{expected_name}'"
                )
            out.append(m)
        except Exception as e:
            logger.warning("Failed to import metric %s.%s: %s", mod_path, cls_name, e)
    return out


def init_weights() -> Dict[str, float]:
    # Keys MUST match metric.name exactly.
    return {
        "BusFactor": 0.12,
        "CodeQuality": 0.12,
        "CommunityRating": 0.10,
        "DatasetAvailability": 0.08,
        "DatasetQuality": 0.08,
        "License": 0.12,
        "PerformanceClaims": 0.08,
        "RampUpTime": 0.08,
        "Size": 0.04,
        "Reproducibility": 0.08,
        "Reviewedness": 0.06,
        "Treescore": 0.04,
    }
