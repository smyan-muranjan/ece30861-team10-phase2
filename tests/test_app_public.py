"""Tests for public app functions."""

import os
import sys
from pathlib import Path
from typing import Any, Optional
from unittest.mock import patch

import pytest

SRC_PATH = Path(__file__).parent.parent / "src"
if str(SRC_PATH) not in sys.path:
    sys.path.insert(0, str(SRC_PATH))

# Import directly from app.py
from app import read_urls, require_github_token, validate_log_file_env


# --- Test require_github_token ---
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
def test_require_valid_github_token(
    monkeypatch: Any, token: Optional[str], should_pass: bool, capsys: Any
) -> None:
    """Test GitHub token validation."""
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


# --- Test read_urls ---
def test_read_urls(tmp_path: Path) -> None:
    """Test reading URLs from file."""
    f = tmp_path / "urls.txt"
    content = (
        "https://github.com/c,https://hf.co/d,https://hf.co/m\n"  # All 3
        "# Comment line\n"
        "\n"  # Empty line
        ",,https://hf.co/m2\n"  # Only model
        "https://github.com/c2,,\n"  # Only code
        ",https://hf.co/d3,\n"  # Only dataset
        "malformed_line_no_commas\n"  # Treat as model URL (corrected logic)
        ",,\n"  # Empty fields -> skip
        "   https://github.com/c3   , https://hf.co/d4  ,  https://hf.co/m3  \n"  # With spaces
    )
    f.write_text(content, encoding="utf-8")
    urls = read_urls(str(f))
    # Corrected assertion based on refined read_urls logic:
    assert urls == [
        ("https://github.com/c", "https://hf.co/d", "https://hf.co/m"),
        (None, None, "https://hf.co/m2"),
        ("https://github.com/c2", None, None),
        (None, "https://hf.co/d3", None),
        (None, None, "malformed_line_no_commas"),  # Correctly parsed as model
        (
            "https://github.com/c3",
            "https://hf.co/d4",
            "https://hf.co/m3",
        ),  # Spaces stripped
    ]


def test_read_urls_file_not_found() -> None:
    """Test reading URLs from non-existent file."""
    with pytest.raises(FileNotFoundError):
        read_urls("not_a_file_that_exists.txt")


# --- Test validate_log_file_env ---
def test_validate_log_file_env_success(tmp_path: Path, monkeypatch: Any) -> None:
    """Test successful log file validation."""
    log_file = tmp_path / "log.txt"
    log_file.touch()
    monkeypatch.setenv("LOG_FILE", str(log_file))
    monkeypatch.setenv("LOG_LEVEL", "1")
    assert validate_log_file_env() == str(log_file.resolve())


def test_validate_log_file_env_missing_var(monkeypatch: Any, capsys: Any) -> None:
    """Test log file validation with missing environment variable."""
    monkeypatch.delenv("LOG_FILE", raising=False)
    monkeypatch.setenv("LOG_LEVEL", "1")
    with pytest.raises(SystemExit) as exc_info:
        validate_log_file_env()
    assert exc_info.value.code == 1
    captured = capsys.readouterr()
    assert "ERROR: LOG_FILE must be set" in captured.err


def test_validate_log_file_env_not_exists_can_create(
    tmp_path: Path, monkeypatch: Any
) -> None:
    """Test log file validation when file doesn't exist but can be created."""
    log_file = tmp_path / "new_logs" / "app.log"
    monkeypatch.setenv("LOG_FILE", str(log_file))
    monkeypatch.setenv("LOG_LEVEL", "1")
    validated_path = validate_log_file_env()
    assert validated_path == str(log_file.resolve())
    assert log_file.exists()
    assert log_file.parent.exists()


def test_validate_log_file_env_not_writable(
    tmp_path: Path, monkeypatch: Any, capsys: Any
) -> None:
    """Test log file validation when file is not writable."""
    log_file = tmp_path / "log_ro.txt"
    log_file.touch()
    original_mode = log_file.stat().st_mode
    try:
        log_file.chmod(0o400)
        monkeypatch.setenv("LOG_FILE", str(log_file))
        monkeypatch.setenv("LOG_LEVEL", "1")
        original_os_access = os.access

        def mock_access_fail_write(path: str, mode: int) -> bool:
            if Path(path).resolve() == log_file.resolve() and mode == os.W_OK:
                return False
            return original_os_access(path, mode)

        # Patch access and chmod to simulate persistent failure
        with patch("os.access", mock_access_fail_write), patch(
            "os.chmod", side_effect=OSError("Permission denied")
        ):
            with pytest.raises(SystemExit) as exc_info:
                validate_log_file_env()
        assert exc_info.value.code == 1
        captured = capsys.readouterr()
        # Check for the PermissionError raised internally or the final print message
        assert "not writable" in captured.err or "Could not validate" in captured.err
    finally:
        try:
            log_file.chmod(original_mode)
        except Exception:
            pass


def test_validate_log_file_env_level_zero(monkeypatch: Any) -> None:
    """Test log file validation when log level is zero."""
    monkeypatch.setenv("LOG_LEVEL", "0")
    monkeypatch.setenv("LOG_FILE", "irrelevant.log")
    assert validate_log_file_env() == ""
    monkeypatch.delenv("LOG_FILE", raising=False)
    assert validate_log_file_env() == ""
