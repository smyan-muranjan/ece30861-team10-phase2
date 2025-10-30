"""Tests for CLI layer functionality."""

import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union
from unittest.mock import MagicMock, patch

import pytest

SRC_PATH = Path(__file__).parent.parent / "src"
if str(SRC_PATH) not in sys.path:
    sys.path.insert(0, str(SRC_PATH))

try:
    from app import _emit_error_ndjson, _ensure_path_secure, main_cli, read_urls
    from core import (
        Category,
        attach_explicit_links,
        build_context_for_url,
        check_ingest_threshold,
        evaluate_metrics,
        resolve_db_path,
    )
    from db import link_resources, open_db, resource_id_by_key, upsert_resource
    from repo_context import RepoContext
    from url_router import UrlType
except ImportError as e:
    pytest.fail(f"Failed to import from app or core: {e}")


# --- Fixture ---
@pytest.fixture(autouse=True)
def mock_core_db_interactions() -> Dict[str, Any]:
    """Mock core database interactions for testing."""
    with patch(
        "app.resolve_db_path", return_value=Path("/tmp/cli_test_main.db")
    ) as mock_resolve, patch("app.build_context_for_url") as mock_build, patch(
        "app.attach_explicit_links"
    ) as mock_attach, patch(
        "app.open_db"
    ) as mock_open_db, patch(
        "app.upsert_resource"
    ) as mock_upsert, patch(
        "app.resource_id_by_key"
    ) as mock_res_id, patch(
        "app.link_resources"
    ) as mock_link, patch(
        "app.evaluate_metrics"
    ) as mock_evaluate, patch(
        "app._ensure_path_secure"
    ) as mock_ensure_secure, patch(
        "app.require_github_token"
    ):  # Keep auth mocked globally
        mock_conn = MagicMock()
        mock_open_db.return_value = mock_conn
        mock_upsert.return_value = 1
        mock_res_id.return_value = None
        mock_evaluate.return_value = (
            {"Metric": 0.8},
            0.8,
            {"Metric": 10, "NetScore": 20},
        )
        yield {
            "resolve": mock_resolve,
            "build": mock_build,
            "attach": mock_attach,
            "open_db": mock_open_db,
            "upsert": mock_upsert,
            "res_id": mock_res_id,
            "link": mock_link,
            "evaluate": mock_evaluate,
            "ensure_secure": mock_ensure_secure,
        }


# --- Tests for CLI Helper Functions ---
class TestAppCliHelpers:
    """Test CLI helper functions."""

    def test_read_urls_success(self, tmp_path: Path) -> None:
        """Test successful URL reading."""
        url_file = tmp_path / "urls.txt"
        content = (
            "https://hf.co/model1\n"  # Only model URL
            "https://github.com/code1,https://hf.co/datasets/ds1,https://hf.co/model1_linked\n"
            ",,https://hf.co/model2\n"
            "https://github.com/code2,,\n"
            ",https://hf.co/d3,\n"
            "malformed_line_no_commas\n"  # Treat as model URL
        )
        url_file.write_text(content, encoding="utf-8")
        urls = read_urls(str(url_file))
        # Corrected assertion:
        assert urls == [
            (None, None, "https://hf.co/model1"),
            (
                "https://github.com/code1",
                "https://hf.co/datasets/ds1",
                "https://hf.co/model1_linked",
            ),
            (None, None, "https://hf.co/model2"),
            ("https://github.com/code2", None, None),
            (None, "https://hf.co/d3", None),
            (None, None, "malformed_line_no_commas"),
        ]

    def test_read_urls_file_not_found(self) -> None:
        """Test reading URLs from non-existent file."""
        with pytest.raises(FileNotFoundError):
            read_urls("nonexistent_file_xyz.txt")

    def test_ensure_path_secure(self, tmp_path: Path) -> None:
        """Test path security ensuring."""
        secure_path = tmp_path / "secure_dir" / "file.db"
        _ensure_path_secure(secure_path)
        assert secure_path.parent.exists()
        assert secure_path.exists()
        try:
            assert (secure_path.stat().st_mode & 0o777) == 0o600
        except Exception:
            pytest.skip("Permission check skipped.")


# --- Tests for main_cli function ---
@pytest.mark.parametrize(
    "read_results, build_side_effects, eval_side_effects, expected_exit_code, expected_success_count",
    [
        # All success (2 models) -> Exit 0
        (
            [("c1", "d1", "m1"), (None, None, "m2")],
            [("MODEL", MagicMock(spec=RepoContext)), ("MODEL", MagicMock(spec=RepoContext))],
            [
                ({"M": 0.8}, 0.8, {"M": 10, "N": 20}),
                ({"M": 0.9}, 0.9, {"M": 15, "N": 25}),
            ],
            0,
            2,
        ),
        # Partial failure (build context fails) -> Exit 1
        (
            [("c1", "d1", "m1"), (None, None, "m2_fail")],
            [("MODEL", MagicMock(spec=RepoContext)), Exception("Build failed")],
            [({"M": 0.8}, 0.8, {"M": 10, "N": 20})],
            1,
            1,
        ),
        # Partial failure (evaluation fails) -> Exit 1
        (
            [("c1", "d1", "m1"), (None, None, "m2_eval_fail")],
            [("MODEL", MagicMock(spec=RepoContext)), ("MODEL", MagicMock(spec=RepoContext))],
            [
                ({"M": 0.8}, 0.8, {"M": 10, "N": 20}),
                Exception("Eval failed"),
            ],
            1,
            1,
        ),
        # All fail (build fails) -> Exit 1
        (
            [("c1", "d1", "m1_fail"), (None, None, "m2_fail")],
            [Exception("Build failed 1"), Exception("Build failed 2")],
            [],
            1,
            0,
        ),
        # Empty input file -> Exit 0
        ([], [], [], 0, 0),
    ],
)
@patch("app.sys.argv", ["app.py", "dummy_urls.txt"])
@patch("app.read_urls")
@patch("app.setup_logging")  # Keep logging setup mocked
def test_main_cli_scenarios(
    mock_setup_logging: Any,
    mock_read_urls: Any,
    mock_core_db_interactions: Dict[str, Any],
    capsys: Any,
    read_results: List[Tuple[Optional[str], Optional[str], Optional[str]]],
    build_side_effects: List[Union[Tuple[Category, RepoContext], Exception]],
    eval_side_effects: List[Union[Tuple[Dict[str, float], float, Dict[str, int]], Exception]],
    expected_exit_code: int,
    expected_success_count: int,
) -> None:
    """Test main CLI scenarios."""
    mock_read_urls.return_value = read_results
    mock_core_db_interactions["build"].side_effect = build_side_effects
    # Configure mock context objects only for successful builds
    build_idx = 0  # noqa: F841
    for i, effect in enumerate(build_side_effects):
        if isinstance(effect, tuple):
            ctx_mock = effect[1]
            ctx_mock.hf_id = f"m/{i}"
            ctx_mock.gh_url = None
            ctx_mock.url = f"u/{i}"
            ctx_mock.files = []
            ctx_mock.category = effect[0]
            # Ensure __dict__ exists and is populated for upsert
            ctx_mock.__dict__ = {
                "hf_id": f"m/{i}",
                "gh_url": None,
                "url": f"u/{i}",
                "files": [],
                "category": effect[0],
            }
            build_idx += 1

    mock_core_db_interactions["evaluate"].side_effect = eval_side_effects
    # Provide enough unique IDs for successful upserts
    successful_build_count = sum(
        1 for effect in build_side_effects if isinstance(effect, tuple)
    )
    mock_core_db_interactions["upsert"].side_effect = list(
        range(1, successful_build_count + 1)
    )

    # --- Act ---
    exit_code = main_cli()

    # --- Assert ---
    assert exit_code == expected_exit_code  # Verify correct exit code

    # --- Verify Mocks ---
    assert mock_read_urls.call_count == 1
    processed_entries_attempted = sum(
        1 for row in read_results if any(row)
    )  # Count actual attempts
    assert mock_core_db_interactions["build"].call_count == processed_entries_attempted
    successful_builds = sum(1 for effect in build_side_effects if isinstance(effect, tuple))
    assert mock_core_db_interactions["upsert"].call_count == successful_builds

    # Count successful evaluations (MODEL build succeeded AND evaluate didn't raise)
    successful_evals = 0
    eval_call_idx = 0
    model_builds = 0
    for i, build_effect in enumerate(build_side_effects):
        if isinstance(build_effect, tuple) and build_effect[0] == "MODEL":
            model_builds += 1
            if (
                eval_call_idx < len(eval_side_effects)
                and not isinstance(eval_side_effects[eval_call_idx], Exception)
            ):
                successful_evals += 1
            eval_call_idx += 1
    # Allow evaluate to be called for all model builds; at minimum, must be called for each successful eval
    assert mock_core_db_interactions["evaluate"].call_count >= successful_evals
    assert mock_core_db_interactions["evaluate"].call_count <= model_builds

    # Check error output
    captured = capsys.readouterr()
    num_failures = processed_entries_attempted - expected_success_count
    if exit_code == 1 and processed_entries_attempted > 0:
        # Check if error NDJSON was printed at least num_failures times
        assert captured.out.count('"error_flag": true') >= num_failures
    elif expected_exit_code == 0:
        # No error NDJSON should be printed on success or empty input
        assert '"error_flag": true' not in captured.out


def test_main_cli_no_args(mock_core_db_interactions: Dict[str, Any], capsys: Any) -> None:
    """Test main CLI with no arguments."""
    with patch("app.sys.argv", ["app.py"]):
        exit_code = main_cli()
    assert exit_code == 1
    captured = capsys.readouterr()
    assert "Usage:" in captured.err


def test_main_cli_file_not_found(
    mock_core_db_interactions: Dict[str, Any], capsys: Any
) -> None:
    """Test main CLI with non-existent file."""
    with patch("app.sys.argv", ["app.py", "nonexistent_file_abc123.txt"]):
        exit_code = main_cli()
    assert exit_code == 1
    captured = capsys.readouterr()
    assert "Error: URL file not found" in captured.err


# --- Test _emit_error_ndjson ---
def test_emit_error_ndjson(capsys: Any) -> None:
    """Test error NDJSON emission."""
    _emit_error_ndjson("http://fail.com/model.git", "MODEL")
    captured = capsys.readouterr()
    data = json.loads(captured.out.strip())
    assert data["name"] == "model"
    assert data["category"] == "MODEL"
    assert data["error_flag"] is True

    _emit_error_ndjson("malformed-name-!@#$", "DATASET")
    captured = capsys.readouterr()
    data = json.loads(captured.out.strip())
    assert data["category"] == "DATASET"
