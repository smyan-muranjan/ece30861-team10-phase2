"""Tests for public app functions, covering token validation, URL parsing, and log file env."""

import sys
from pathlib import Path
from typing import Any, Optional
from unittest.mock import patch

import pytest

SRC_PATH = Path(__file__).parent.parent / "src"
if str(SRC_PATH) not in sys.path:
    sys.path.insert(0, str(SRC_PATH))

from app import read_urls, require_github_token, validate_log_file_env


@pytest.mark.parametrize(
    "token, should_pass",
    [
        ("ghp_" + "a" * 36, True),
        ("github_pat_" + "b" * 84 + "_suffix", True),
        ("invalid_token", False),
        ("ghp_short", False),
        ("", False),
        (None, False),
    ],
)
def test_require_valid_github_token(monkeypatch: Any, token: Optional[str],
                                    should_pass: bool, capsys: Any) -> None:
    """Test GitHub token validation (both formats and failures)."""
    if token is not None:
        monkeypatch.setenv("GITHUB_TOKEN", token)
    else:
        monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    if should_pass:
        assert require_github_token() == token
    else:
        with pytest.raises(SystemExit) as exc_info:
            require_github_token()
        assert exc_info.value.code == 1
        captured = capsys.readouterr()
        assert "ERROR:" in captured.err


def test_read_urls_basic_and_edge_cases(tmp_path: Path) -> None:
    """Test URL reading and parsing (various input cases)"""
    f = tmp_path / "urls.txt"
    # All coverage: 3-tuple row, empty fields, comments, malformed, whitespace
    content = (
        "https://github.com/c,https://hf.co/d,https://hf.co/m\n"
        "# Comment line\n"
        "\n"
        ",,https://hf.co/m2\n"
        "https://github.com/c2,,\n"
        ",https://hf.co/d3,\n"
        "malformed_line_no_commas\n"
        ",,\n"
        "   https://github.com/c3   , https://hf.co/d4  ,  https://hf.co/m3  \n"
    )
    f.write_text(content, encoding="utf-8")
    urls = read_urls(str(f))
    assert urls == [
        ("https://github.com/c", "https://hf.co/d", "https://hf.co/m"),
        (None, None, "https://hf.co/m2"),
        ("https://github.com/c2", None, None),
        (None, "https://hf.co/d3", None),
        (None, None, "malformed_line_no_commas"),
        ("https://github.com/c3", "https://hf.co/d4", "https://hf.co/m3"),
    ]


def test_read_urls_file_not_found() -> None:
    """Test reading URLs from non-existent file raises."""
    with pytest.raises(FileNotFoundError):
        read_urls("not_a_file_that_exists.txt")


def test_validate_log_file_env_success(tmp_path: Path, monkeypatch: Any) -> None:
    """Log file exists and is writable."""
    log_file = tmp_path / "log.txt"
    log_file.touch()
    monkeypatch.setenv("LOG_FILE", str(log_file))
    monkeypatch.setenv("LOG_LEVEL", "1")
    assert validate_log_file_env() == str(log_file.resolve())


def test_validate_log_file_env_missing_var(monkeypatch: Any, capsys: Any) -> None:
    """No LOG_FILE variable set means SystemExit with error."""
    monkeypatch.delenv("LOG_FILE", raising=False)
    monkeypatch.setenv("LOG_LEVEL", "1")
    with pytest.raises(SystemExit) as exc_info:
        validate_log_file_env()
    assert exc_info.value.code == 1
    captured = capsys.readouterr()
    assert "ERROR: LOG_FILE must be set" in captured.err


def test_validate_log_file_env_not_exists_can_create(tmp_path: Path, monkeypatch: Any) -> None:
    """File does not exist but can be created, returns correct path."""
    log_file = tmp_path / "new_logs" / "app.log"
    monkeypatch.setenv("LOG_FILE", str(log_file))
    monkeypatch.setenv("LOG_LEVEL", "1")
    validated_path = validate_log_file_env()
    assert validated_path == str(log_file.resolve())
    assert log_file.exists()
    assert log_file.parent.exists()


def test_validate_log_file_env_not_writable(tmp_path: Path, monkeypatch: Any, capsys: Any) -> None:
    """Test validation fails if file is not writable, even after chmod attempt."""
    log_file = tmp_path / "log_ro.txt"
    log_file.touch()
    original_mode = log_file.stat().st_mode
    log_file.chmod(0o400)
    monkeypatch.setenv("LOG_FILE", str(log_file))
    monkeypatch.setenv("LOG_LEVEL", "1")
    with patch("os.access", return_value=False), patch("os.chmod",
                                                       side_effect=OSError("Permission denied")):
        with pytest.raises(SystemExit) as exc_info:
            validate_log_file_env()
        assert exc_info.value.code == 1
        captured = capsys.readouterr()
        assert "not writable" in captured.err or "Could not validate" in captured.err
    log_file.chmod(original_mode)


def test_validate_log_file_env_level_zero(monkeypatch: Any) -> None:
    """If log level is zero, always return empty string regardless of LOG_FILE."""
    monkeypatch.setenv("LOG_LEVEL", "0")
    monkeypatch.setenv("LOG_FILE", "irrelevant.log")
    assert validate_log_file_env() == ""
    monkeypatch.delenv("LOG_FILE", raising=False)
    assert validate_log_file_env() == ""
