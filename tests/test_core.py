"""High-coverage tests for core module public interface and threshold logic."""

import logging
from pathlib import Path
from unittest.mock import ANY, MagicMock, patch
import unittest

import pytest

# Need to import RepoContext to use it in mocks
from src import core, metric_eval, repo_context
from src.url_router import ParsedUrl, UrlType


@patch("src.core.os.environ.get")
@patch("core.Path.mkdir")
@patch("core.Path.parent")
def test_resolve_db_path_env_var(mock_parent, mock_mkdir, mock_getenv, caplog):
    caplog.set_level(logging.INFO)

    def getenv_side_effect(key, default=None):
        if key == "DB_PATH":
            return "/test/db/from/db_path.sqlite"
        if key == "ACME_DB":
            return None
        return default
    mock_getenv.side_effect = getenv_side_effect
    path = core.resolve_db_path()
    assert path == Path("/test/db/from/db_path.sqlite").resolve()
    mock_mkdir.assert_called_with(parents=True, exist_ok=True)
    assert "Using database path from environment variable" in caplog.text
    # Assert only DB_PATH was called
    assert mock_getenv.call_args_list == [unittest.mock.call("DB_PATH")]

    # Reset mock before second scenario
    mock_getenv.reset_mock()

    def getenv_side_effect_legacy(key, default=None):
        if key == "ACME_DB":
            return "/test/db/from/acme_db.sqlite"
        if key == "DB_PATH":
            return None
        return default

    mock_getenv.side_effect = getenv_side_effect_legacy
    path = core.resolve_db_path()
    assert path == Path("/test/db/from/acme_db.sqlite").resolve()
    assert "Using database path from environment variable" in caplog.text
    # Assert both DB_PATH and ACME_DB are called in order
    assert mock_getenv.call_args_list == [
        unittest.mock.call("DB_PATH"),
        unittest.mock.call("ACME_DB")
    ]


@patch("core.os.environ.get", return_value=None)
@patch("core.Path.mkdir")
@patch("core.Path.parent")
@patch("core.Path.cwd", return_value=Path("/mock/project/dir"))
@patch("src.core._find_project_root")
@patch("src.core._user_cache_base")
def test_resolve_db_path_fallback(
    mock_cache_base, mock_find_root, mock_cwd, mock_parent, mock_mkdir, mock_getenv, caplog
):
    caplog.set_level(logging.INFO)
    mock_find_root.return_value = None
    mock_cache_base.return_value = Path("/home/user/.cache/acme-cli")
    expected_path = Path("/home/user/.cache/acme-cli/state.sqlite").resolve()
    path = core.resolve_db_path()
    assert path == expected_path
    mock_mkdir.assert_called()
    assert "Using database path in user cache" in caplog.text


@patch("src.core.UrlRouter")
@patch("src.core.build_model_context")
@patch("src.core.build_dataset_context")
@patch("src.core.build_code_context")
def test_build_context_routing(
    mock_build_code, mock_build_ds, mock_build_model, mock_url_router_cls
):
    mock_router_instance = MagicMock()
    mock_url_router_cls.return_value = mock_router_instance

    # FIX: Provide card_data={} to prevent AttributeError in logging
    mock_model_ctx = repo_context.RepoContext(url="http://hf.co/model", card_data={})
    mock_ds_ctx = repo_context.RepoContext(url="http://hf.co/datasets/ds")
    mock_code_ctx = repo_context.RepoContext(url="http://github.com/repo")

    mock_build_model.return_value = mock_model_ctx
    mock_router_instance.parse.return_value = ParsedUrl(
        raw="u", type=UrlType.MODEL, hf_id="m"
    )
    cat, ctx = core.build_context_for_url("http://hf.co/model")
    assert cat == "MODEL"
    assert ctx == mock_model_ctx

    mock_build_ds.return_value = mock_ds_ctx
    mock_router_instance.parse.return_value = ParsedUrl(
        raw="u", type=UrlType.DATASET, hf_id="d"
    )
    cat, ctx = core.build_context_for_url("http://hf.co/datasets/ds")
    assert cat == "DATASET"
    assert ctx == mock_ds_ctx

    mock_build_code.return_value = mock_code_ctx
    mock_router_instance.parse.return_value = ParsedUrl(
        raw="u", type=UrlType.CODE, gh_owner_repo=("o", "r")
    )
    cat, ctx = core.build_context_for_url("http://github.com/repo")
    assert cat == "CODE"
    assert ctx == mock_code_ctx

    mock_router_instance.parse.return_value = ParsedUrl(raw="u", type=UrlType.UNKNOWN)
    with pytest.raises(ValueError, match="Unsupported URL type"):
        core.build_context_for_url("http://unknown.com")

    assert mock_build_model.call_count == 1
    assert mock_build_ds.call_count == 1
    assert mock_build_code.call_count == 1


@patch("src.core.build_context_for_url")
def test_attach_explicit_links_success(mock_build_ctx):
    model_ctx = repo_context.RepoContext(hf_id="model/main", fetch_logs=[])
    code_ctx = repo_context.RepoContext(
        gh_url="https://github.com/owner/code", host="GitHub"
    )
    ds_ctx = repo_context.RepoContext(
        hf_id="datasets/org/ds", host="HF", url="https://hf.co/datasets/org/ds"
    )

    def build_side_effect(url):
        if "github.com/owner/code" in url:
            return "CODE", code_ctx
        if "datasets/org/ds" in url:
            return "DATASET", ds_ctx
        raise ValueError(f"Unexpected URL: {url}")

    mock_build_ctx.side_effect = build_side_effect

    core.attach_explicit_links(
        model_ctx, "https://github.com/owner/code", "https://hf.co/datasets/org/ds"
    )

    assert len(model_ctx.linked_code) == 1
    assert model_ctx.linked_code[0] == code_ctx
    assert getattr(model_ctx.linked_code[0], "_link_source", None) == "explicit"

    assert len(model_ctx.linked_datasets) == 1
    assert model_ctx.linked_datasets[0] == ds_ctx
    assert getattr(model_ctx.linked_datasets[0], "_link_source", None) == "explicit"
    assert not model_ctx.fetch_logs


@patch("src.core.build_context_for_url", side_effect=ValueError("Simulated build failure"))
def test_attach_explicit_links_build_fails(mock_build_ctx, caplog):
    caplog.set_level(logging.WARNING)
    model_ctx = repo_context.RepoContext(hf_id="model/main", fetch_logs=[])
    core.attach_explicit_links(model_ctx, "http://bad.code", "http://bad.dataset")
    assert len(model_ctx.linked_code) == 0
    assert len(model_ctx.linked_datasets) == 0
    assert "explicit code attach failed: Simulated build failure" in model_ctx.fetch_logs
    assert "explicit dataset attach failed: Simulated build failure" in model_ctx.fetch_logs


@patch("src.core.resolve_db_path", return_value=Path("/tmp/test_eval.db"))
@patch("src.core.db")
@patch("src.core.MetricEval")
@patch("src.core.init_weights")
@patch("src.core.init_metrics")
def test_evaluate_metrics_success(
    mock_init_metrics, mock_init_weights, mock_metric_eval_class,
    mock_db_module, mock_resolve, caplog
):
    caplog.set_level(logging.INFO)
    mock_metric1 = MagicMock(spec=metric_eval.BaseMetric)
    mock_metric1.name = "MetricA"
    mock_metric2 = MagicMock(spec=metric_eval.BaseMetric)
    mock_metric2.name = "MetricB"
    mock_init_metrics.return_value = [mock_metric1, mock_metric2]
    mock_init_weights.return_value = {"MetricA": 0.6, "MetricB": 0.4}
    mock_evaluator = MagicMock()
    mock_evaluator.evaluate_all_timed.return_value = (
        {"MetricA": 0.8, "MetricB": 0.7},
        {"MetricA": 10, "MetricB": 15},
    )
    mock_evaluator.aggregateScores.return_value = 0.76
    mock_metric_eval_class.return_value = mock_evaluator
    mock_conn = MagicMock()
    mock_db_module.open_db.return_value = mock_conn
    mock_db_module.upsert_metric.return_value = None

    ctx = repo_context.RepoContext(hf_id="org/model", url="http://hf.co/org/model")
    rid = 123
    category = "MODEL"

    scores, net_score, latencies = core.evaluate_metrics(rid, category, ctx)
    assert scores == {"MetricA": 0.8, "MetricB": 0.7}
    assert net_score == pytest.approx(0.76)
    assert latencies == {"MetricA": 10, "MetricB": 15, "NetScore": ANY}


def test_evaluate_metrics_non_model_skip(caplog):
    caplog.set_level(logging.INFO)
    ctx = repo_context.RepoContext(hf_id="datasets/ds")
    scores, net_score, latencies = core.evaluate_metrics(1, "DATASET", ctx)
    assert scores == {}
    assert net_score == 0.0
    assert latencies == {}


def test_check_ingest_threshold_net_score_logic():
    """Logic changed: net score threshold > 0.5 passes, not individual."""
    mock_weights = {
        "BusFactor": 0.2, "CodeQuality": 0.2, "License": 0.2,
        "CommunityRating": 0.2, "DatasetQuality": 0.2
    }
    # Net score is 0.6 with one metric below 0.5 but high weights for others
    scores = {
        "BusFactor": 0.6,
        "CodeQuality": 0.6,
        "License": 1.0,
        "CommunityRating": 0.7,
        "DatasetQuality": 0.4,  # Below 0.5 individually
    }
    # Simulate patched weights as in implementation
    with patch("src.core.init_weights", return_value=mock_weights):
        assert core.check_ingest_threshold(scores) is True

    # All metrics low = below threshold
    scores = {k: 0.2 for k in mock_weights}
    with patch("src.core.init_weights", return_value=mock_weights):
        assert core.check_ingest_threshold(scores) is False


def test_check_ingest_threshold_with_minus_one():
    mock_weights = {"BusFactor": 0.5, "CodeQuality": 0.5}
    scores = {"BusFactor": 0.9, "CodeQuality": -1.0}
    with patch("src.core.init_weights", return_value=mock_weights):
        assert core.check_ingest_threshold(scores) is True


def test_check_ingest_threshold_empty_scores():
    with patch("src.core.init_weights", return_value={"Any": 1.0}):
        assert core.check_ingest_threshold({}, None) is False


def test_check_ingest_threshold_no_applicables():
    mock_weights = {"A": 0.5, "B": 0.5}
    scores = {"A": -1.0, "B": -1.0}
    with patch("src.core.init_weights", return_value=mock_weights):
        assert core.check_ingest_threshold(scores) is False
