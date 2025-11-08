"""Integration tests for CodeQualityMetric covering public interface to 80%+."""

import pytest
from unittest.mock import MagicMock, patch

from src.metrics.code_quality_metric import CodeQualityMetric
from src.repo_context import RepoContext

def make_ctx(files=None, readme=None, likes=0, downloads=0, linked_code=None):
    ctx = MagicMock(spec=RepoContext)
    ctx.files = files if files is not None else []
    ctx.readme_content = readme if readme is not None else ""
    ctx.likes = likes
    ctx.downloads_all_time = downloads
    ctx.linked_code = linked_code if linked_code is not None else []
    return ctx

def test_code_quality_score_minimal_repo():
    """Score for repo with empty files and readme (0.0 expected)."""
    metric = CodeQualityMetric()
    ctx = make_ctx()
    repo_context = {"_ctx_obj": ctx}
    assert metric.evaluate(repo_context) == 0.0

def test_code_quality_score_basic_python_project():
    """Project with Python code, README, test dir gets reasonable score."""
    files = [
        MagicMock(path="main.py"),
        MagicMock(path="tests/test_main.py"),
        MagicMock(path="pyproject.toml"),
        MagicMock(path=".github/workflows/ci.yml"),
    ]
    readme = "Install: pip install x\n\n``````\n"
    ctx = make_ctx(files=files, readme=readme, likes=100, downloads=10_000)
    repo_context = {"_ctx_obj": ctx}
    metric = CodeQualityMetric()
    score = metric.evaluate(repo_context)
    assert 0.0 <= score <= 1.0
    # Typically, a project with tests, CI config, and README earns > 0.5 in normal scoring
    assert score > 0.3

def test_code_quality_score_with_linked_code():
    """Linked code context takes precedence if richer."""
    # Base ctx has zero files
    base_ctx = make_ctx()
    # Linked ctx is a real Python project
    linked = make_ctx(
        files=[
            MagicMock(path="main.py"),
            MagicMock(path="tests/test_stuff.py"),
            MagicMock(path=".flake8"),
            MagicMock(path="pyproject.toml"),
        ],
        readme="# Project\nUsage example:\n``````\n",
        likes=5000,
        downloads=1_000_000
    )
    base_ctx.linked_code = [linked]
    repo_context = {"_ctx_obj": base_ctx}
    metric = CodeQualityMetric()
    score = metric.evaluate(repo_context)
    # Score reflects linked context, should not be 0.0
    assert score > 0.3

def test_code_quality_score_unusual_files():
    """Repo with unusual file extensions is scored low for code quality."""
    files = [
        MagicMock(path="README.md"),
        MagicMock(path="LICENSE"),
        MagicMock(path="main.txt"),
        MagicMock(path="randomfile.xyz"),
    ]
    ctx = make_ctx(files=files, readme="No code. Just docs.")
    metric = CodeQualityMetric()
    repo_context = {"_ctx_obj": ctx}
    assert metric.evaluate(repo_context) < 0.3

def test_code_quality_score_large_repo():
    """Big repo with many files and signals earns a higher score."""
    # Simulate a large repo
    files = [MagicMock(path=f"src/file{i}.py") for i in range(30)]
    files += [MagicMock(path=f"tests/test_file{i}.py") for i in range(15)]
    files.append(MagicMock(path=".github/workflows/ci.yml"))
    files.append(MagicMock(path="pyproject.toml"))
    readme = "## Usage\n``````\nInstall: pip install x\n"
    ctx = make_ctx(files=files, readme=readme, likes=400, downloads=100_000)
    metric = CodeQualityMetric()
    repo_context = {"_ctx_obj": ctx}
    # Large, mature projects should have high code quality
    score = metric.evaluate(repo_context)
    assert score > 0.6

def test_code_quality_score_bad_input():
    """Empty, missing, or wrong context shape returns 0.0."""
    metric = CodeQualityMetric()
    # None whole input
    assert metric.evaluate(None) == 0.0
    # Empty dict, no ctx obj
    assert metric.evaluate({}) == 0.0
    # ctx obj is wrong type
    assert metric.evaluate({"_ctx_obj": "badtype"}) == 0.0

def test_code_quality_score_with_files_but_no_readme():
    """Repo with files but no README scores low but nonzero."""
    files = [MagicMock(path="main.py"), MagicMock(path="test_main.py")]
    ctx = make_ctx(files=files)
    metric = CodeQualityMetric()
    repo_context = {"_ctx_obj": ctx}
    score = metric.evaluate(repo_context)
    assert 0.0 < score < 0.5

def test_code_quality_score_realistic_scores(monkeypatch):
    """A realistic project with various signals should produce a reasonable score."""
    files = [
        MagicMock(path="src/foo.py"),
        MagicMock(path="src/bar.py"),
        MagicMock(path="tests/test_foo.py"),
        MagicMock(path="pyproject.toml"),
        MagicMock(path=".flake8"),
        MagicMock(path=".github/workflows/ci.yml"),
        MagicMock(path="docs/usage.md"),
    ]
    readme = (
        "# Project\nInstall: pip install .\n"
        "See the documentation. Type hints are used. Run tests with pytest.\n"
        "``````\n"
    )
    ctx = make_ctx(files=files, readme=readme, likes=300, downloads=1_500_000)
    metric = CodeQualityMetric()
    repo_context = {"_ctx_obj": ctx}
    score = metric.evaluate(repo_context)
    assert 0.3 < score < 1.0

def test_code_quality_description_is_string():
    """Description method is implemented and returns string with 'code'."""
    metric = CodeQualityMetric()
    desc = metric.get_description()
    assert isinstance(desc, str)
    assert "code" in desc.lower()
