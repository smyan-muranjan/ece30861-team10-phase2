# tests/test_core.py
import pytest
from unittest.mock import patch, MagicMock, ANY
from pathlib import Path
import time
import os
import logging
import sqlite3
import platform

try:
    from src import core, db, repo_context, metric_eval
    from src.url_router import UrlType, ParsedUrl
    # Only import helpers if they are actually in core
    helpers_in_core = True
    try: from src.core import _find_project_root, _user_cache_base
    except ImportError: helpers_in_core = False
except ImportError:
    import core; import db; import repo_context; import metric_eval # type: ignore[no-redef]
    from url_router import UrlType, ParsedUrl # type: ignore[no-redef]
    helpers_in_core = False; _find_project_root = None; _user_cache_base = None
    try: from core import _find_project_root, _user_cache_base # type: ignore[no-redef]; helpers_in_core = True
    except ImportError: print("Warning: Path helpers not found.")

# --- Test resolve_db_path ---
@patch('core.os.environ.get')
@patch('core.Path.mkdir')
@patch('core.Path.parent')
def test_resolve_db_path_env_var(mock_parent, mock_mkdir, mock_getenv, caplog):
    caplog.set_level(logging.INFO)
    # Test DB_PATH first
    mock_getenv.side_effect = lambda key, default=None: "/test/db/from/db_path.sqlite" if key == "DB_PATH" else (None if key == "ACME_DB" else default)
    path = core.resolve_db_path()
    assert path == Path("/test/db/from/db_path.sqlite").resolve()
    mock_mkdir.assert_called_with(parents=True, exist_ok=True)
    assert "Using database path from environment variable" in caplog.text
    # Check that DB_PATH was called
    mock_getenv.assert_any_call("DB_PATH")

    # Test legacy ACME_DB if DB_PATH not set
    mock_getenv.side_effect = lambda key, default=None: "/test/db/from/acme_db.sqlite" if key == "ACME_DB" else (None if key == "DB_PATH" else default)
    path = core.resolve_db_path()
    assert path == Path("/test/db/from/acme_db.sqlite").resolve()
    assert "Using database path from environment variable" in caplog.text
    # Check that ACME_DB was called (and DB_PATH was also checked and returned None)
    mock_getenv.assert_any_call("ACME_DB")
    mock_getenv.assert_any_call("DB_PATH")


@patch('core.os.environ.get', return_value=None)
@patch('core.Path.mkdir')
@patch('core.Path.parent')
@patch('core.Path.cwd', return_value = Path('/mock/project/dir'))
# Patch helpers conditionally based on whether they were imported
@patch('src.core._find_project_root' if helpers_in_core else 'builtins.print') # Use dummy patch if not found
@patch('src.core._user_cache_base' if helpers_in_core else 'builtins.print')
def test_resolve_db_path_fallback(mock_cache_base, mock_find_root, mock_cwd, mock_parent, mock_mkdir, mock_getenv, caplog):
    if not helpers_in_core: pytest.skip("Path helpers not found in core.")
    caplog.set_level(logging.INFO)
    mock_find_root.return_value = None # Simulate no project root

    # Use resolve() on the mocked return value AND the expected path
    if platform.system() == "Windows":
        # Simulate a realistic cache path on Windows (avoid os.getenv for reliability in CI)
        mock_cache_dir = Path("C:/Users/test/AppData/Local") / "acme-cli" / "Cache"
        mock_cache_base.return_value = mock_cache_dir
        expected_path = (mock_cache_dir / "state.sqlite").resolve()
    else: # Linux/macOS
        mock_cache_base.return_value = Path("/home/user/.cache/acme-cli")
        expected_path = Path("/home/user/.cache/acme-cli/state.sqlite").resolve()

    path = core.resolve_db_path()

    # Compare resolved Path objects
    assert path == expected_path
    mock_mkdir.assert_called()
    assert "Using database path in user cache" in caplog.text
    mock_find_root.assert_called_once_with(Path('/mock/project/dir'))


# --- Test build_context_for_url ---
@patch('src.core.UrlRouter')
@patch('src.core.build_model_context')
@patch('src.core.build_dataset_context')
@patch('src.core.build_code_context')
def test_build_context_routing(mock_build_code, mock_build_ds, mock_build_model, mock_url_router_cls):
    mock_router_instance = MagicMock(); mock_url_router_cls.return_value = mock_router_instance
    mock_model_ctx = repo_context.RepoContext(url="http://hf.co/model")
    mock_ds_ctx = repo_context.RepoContext(url="http://hf.co/datasets/ds")
    mock_code_ctx = repo_context.RepoContext(url="http://github.com/repo")

    # Test MODEL
    mock_build_model.return_value = mock_model_ctx
    mock_router_instance.parse.return_value = ParsedUrl(raw="u", type=UrlType.MODEL, hf_id='m')                                                             
    cat, ctx = core.build_context_for_url("http://hf.co/model"); assert cat == "MODEL"; assert ctx == mock_model_ctx                                       

    # Test DATASET
    mock_build_ds.return_value = mock_ds_ctx
    mock_router_instance.parse.return_value = ParsedUrl(raw="u", type=UrlType.DATASET, hf_id='d')
    cat, ctx = core.build_context_for_url("http://hf.co/datasets/ds"); assert cat == "DATASET"; assert ctx == mock_ds_ctx

    # Test CODE
    mock_build_code.return_value = mock_code_ctx
    mock_router_instance.parse.return_value = ParsedUrl(raw="u", type=UrlType.CODE, gh_owner_repo=('o','r'))
    cat, ctx = core.build_context_for_url("http://github.com/repo"); assert cat == "CODE"; assert ctx == mock_code_ctx

    # Test UNKNOWN
    mock_router_instance.parse.return_value = ParsedUrl(raw="u", type=UrlType.UNKNOWN)
    with pytest.raises(ValueError, match="Unsupported URL type"):
        core.build_context_for_url("http://unknown.com")

    # Check calls
    assert mock_build_model.call_count == 1; assert mock_build_ds.call_count == 1; assert mock_build_code.call_count == 1


# --- Test attach_explicit_links ---
@patch('src.core.build_context_for_url')
# No need to mock require_github_token here if it's not called directly by attach_explicit_links or build_context_for_url
def test_attach_explicit_links_success(mock_build_ctx):
    model_ctx = repo_context.RepoContext(hf_id="model/main", fetch_logs=[])
    code_ctx = repo_context.RepoContext(gh_url="https://github.com/owner/code", host="GitHub")
    ds_ctx = repo_context.RepoContext(hf_id="datasets/org/ds", host="HF", url="https://hf.co/datasets/org/ds")
    def build_side_effect(url):
        if "github.com/owner/code" in url: return "CODE", code_ctx
        if "datasets/org/ds" in url: return "DATASET", ds_ctx
        raise ValueError(f"Unexpected URL: {url}")
    mock_build_ctx.side_effect = build_side_effect

    core.attach_explicit_links(model_ctx, "https://github.com/owner/code", "https://hf.co/datasets/org/ds")

    assert len(model_ctx.linked_code) == 1; assert model_ctx.linked_code[0] == code_ctx
    assert getattr(model_ctx.linked_code[0], "_link_source", None) == "explicit"
    assert len(model_ctx.linked_datasets) == 1; assert model_ctx.linked_datasets[0] == ds_ctx
    assert getattr(model_ctx.linked_datasets[0], "_link_source", None) == "explicit"
    assert not model_ctx.fetch_logs


@patch('src.core.build_context_for_url', side_effect=ValueError("Simulated build failure"))
def test_attach_explicit_links_build_fails(mock_build_ctx, caplog):
    caplog.set_level(logging.WARNING)
    model_ctx = repo_context.RepoContext(hf_id="model/main", fetch_logs=[])
    core.attach_explicit_links(model_ctx, "http://bad.code", "http://bad.dataset")
    assert len(model_ctx.linked_code) == 0; assert len(model_ctx.linked_datasets) == 0
    # Correct assertion against fetch_logs:
    assert "explicit code attach failed: Simulated build failure" in model_ctx.fetch_logs
    assert "explicit dataset attach failed: Simulated build failure" in model_ctx.fetch_logs
    # Check caplog contains the warning message
    assert "Explicit code attach failed for http://bad.code: Simulated build failure" in caplog.text
    assert "Explicit dataset attach failed for http://bad.dataset: Simulated build failure" in caplog.text


# --- Test evaluate_metrics ---
@patch('src.core.resolve_db_path', return_value=Path("/tmp/test_eval.db"))
@patch('src.core.db')
@patch('src.core.MetricEval')
@patch('src.core.init_weights')
@patch('src.core.init_metrics')
def test_evaluate_metrics_success(mock_init_metrics, mock_init_weights, mock_metric_eval_class, mock_db_module, mock_resolve, caplog):
    caplog.set_level(logging.INFO)
    mock_metric1 = MagicMock(spec=metric_eval.BaseMetric); mock_metric1.name = "MetricA"
    mock_metric2 = MagicMock(spec=metric_eval.BaseMetric); mock_metric2.name = "MetricB"
    mock_init_metrics.return_value = [mock_metric1, mock_metric2]
    mock_init_weights.return_value = {"MetricA": 0.6, "MetricB": 0.4}
    mock_evaluator = MagicMock()
    mock_evaluator.evaluate_all_timed.return_value = ({"MetricA": 0.8, "MetricB": 0.7}, {"MetricA": 10, "MetricB": 15})
    mock_evaluator.aggregateScores.return_value = 0.76
    mock_metric_eval_class.return_value = mock_evaluator
    mock_conn = MagicMock()
    mock_db_module.open_db.return_value = mock_conn
    # Ensure upsert_metric mock doesn't raise IntegrityError
    mock_db_module.upsert_metric.return_value = None

    ctx = repo_context.RepoContext(hf_id="org/model", url="http://hf.co/org/model")
    rid = 123
    category: core.Category = "MODEL"

    scores, net_score, latencies = core.evaluate_metrics(rid, category, ctx)

    assert scores == {"MetricA": 0.8, "MetricB": 0.7}
    assert net_score == pytest.approx(0.76)
    assert latencies == {"MetricA": 10, "MetricB": 15, "NetScore": ANY}
    mock_init_metrics.assert_called_once(); mock_init_weights.assert_called_once()
    mock_metric_eval_class.assert_called_once()
    mock_evaluator.evaluate_all_timed.assert_called_once()
    mock_evaluator.aggregateScores.assert_called_once_with(scores)
    mock_db_module.open_db.assert_called_once_with(Path("/tmp/test_eval.db"))
    assert mock_db_module.upsert_metric.call_count == 3 # MetricA, MetricB, NetScore
    mock_db_module.upsert_metric.assert_any_call(mock_conn, resource_id=rid, metric_name="NetScore", value=pytest.approx(0.76), latency_ms=latencies["NetScore"], aux={}, metric_version="v1", input_fingerprint_parts=ANY)
    mock_conn.commit.assert_called_once()
    mock_conn.close.assert_called_once()
    assert f"Persisted {len(scores) + 1} metric results for id={rid}" in caplog.text


def test_evaluate_metrics_non_model_skip(caplog):
     caplog.set_level(logging.INFO)
     ctx = repo_context.RepoContext(hf_id="datasets/ds")
     scores, net_score, latencies = core.evaluate_metrics(1, "DATASET", ctx)
     assert scores == {}; assert net_score == 0.0; assert latencies == {}
     assert "Skipping evaluation for non-MODEL category: DATASET" in caplog.text


# --- Test check_ingest_threshold ---
# Define the full list expected by the function
REQUIRED_THRESHOLD_METRICS_CORE = [
    "BusFactor", "CodeQuality", "CommunityRating", "DatasetAvailability",
    "DatasetQuality", "License", "PerformanceClaims", "RampUpTime", "Size",
    "Reproducibility", "Reviewedness",
]

def test_check_ingest_threshold_passes():
    # Provide scores for ALL required metrics >= 0.5
    scores = {m: 0.6 for m in REQUIRED_THRESHOLD_METRICS_CORE}
    assert core.check_ingest_threshold(scores) is True

def test_check_ingest_threshold_fails_one_metric():
    scores = {m: 0.6 for m in REQUIRED_THRESHOLD_METRICS_CORE}
    scores["CodeQuality"] = 0.4 # Fails
    assert core.check_ingest_threshold(scores) is False

def test_check_ingest_threshold_missing_metric():
     # Missing metrics are treated as 0.0 -> fail
     scores = {"BusFactor": 0.6, "License": 1.0}
     assert core.check_ingest_threshold(scores) is False

def test_check_ingest_threshold_reviewedness_minus_one():
     # Provide scores >= 0.5 for all EXCEPT Reviewedness
     scores = {m: 0.7 for m in REQUIRED_THRESHOLD_METRICS_CORE if m != "Reviewedness"}
     scores["Reviewedness"] = -1.0 # This counts as passing
     assert core.check_ingest_threshold(scores) is True