"""Comprehensive public API tests for DatasetQualityMetric."""

from unittest.mock import MagicMock

from src.metrics.dataset_quality_metric import DatasetQualityMetric
from src.repo_context import RepoContext


def make_ctx(
    files=None,
    readme=None,
    tags=None,
    card_data=None,
    hf_id=None,
    gh_url=None,
    linked_dataset=None,
    linked_code=None,
):
    ctx = MagicMock(spec=RepoContext)
    ctx.files = files if files is not None else []
    ctx.readme_content = readme if readme is not None else ""
    ctx.tags = tags if tags is not None else []
    ctx.card_data = card_data if card_data is not None else {}
    ctx.hf_id = hf_id
    ctx.gh_url = gh_url
    ctx.linked_dataset = linked_dataset if linked_dataset is not None else []
    ctx.linked_code = linked_code if linked_code is not None else []
    return ctx


def test_quality_minimal_repo():
    """Empty context, no indicators, returns 0.0."""
    metric = DatasetQualityMetric()
    ctx = make_ctx()
    repo_context = {"_ctx_obj": ctx}
    assert metric.evaluate(repo_context) == 0.0


def test_quality_basic_indicators():
    """Typical well-formed context, some indicators present."""
    files = [
        MagicMock(path="README.md"),
        MagicMock(path="schema.json"),
        MagicMock(path="test/validate.py"),
    ]
    readme = "# Dataset\nThis dataset contains validation and information."
    ctx = make_ctx(files=files, readme=readme)
    repo_context = {"_ctx_obj": ctx}
    metric = DatasetQualityMetric()
    score = metric.evaluate(repo_context)
    assert 0.0 < score <= 1.0
    details = repo_context["_datasetquality_details"]
    assert "indicators" in details


def test_quality_with_major_org_bonus():
    """Major org in hf_id yields bonus points."""
    ctx = make_ctx(hf_id="openai/awesome-dataset")
    repo_context = {"_ctx_obj": ctx}
    metric = DatasetQualityMetric()
    score = metric.evaluate(repo_context)
    assert score > 0.2


def test_quality_with_gh_url_org_bonus():
    """Major org in GitHub URL yields bonus points."""
    ctx = make_ctx(
        gh_url="https://github.com/meta/important-dataset", hf_id="other/other-dataset"
    )
    repo_context = {"_ctx_obj": ctx}
    metric = DatasetQualityMetric()
    score = metric.evaluate(repo_context)
    assert score > 0.2


def test_quality_with_linked_dataset_priority():
    """A linked dataset with any context yields direct high score."""
    base_ctx = make_ctx()
    linked_ds = [make_ctx()]
    base_ctx.linked_dataset = linked_ds
    repo_context = {"_ctx_obj": base_ctx}
    metric = DatasetQualityMetric()
    assert metric.evaluate(repo_context) == 0.8


def test_quality_bonus_for_hf_model_id():
    """hf_id that isn't a major org gives a small bonus."""
    ctx = make_ctx(hf_id="customorg/mydata")
    repo_context = {"_ctx_obj": ctx}
    metric = DatasetQualityMetric()
    score = metric.evaluate(repo_context)
    assert 0.07 < score < 0.5


def test_quality_edge_cases_missing_ctx():
    """Missing, invalid, or wrong type input handled as 0.0."""
    metric = DatasetQualityMetric()
    assert metric.evaluate({}) == 0.0
    assert metric.evaluate(None) == 0.0
    assert metric.evaluate({"_ctx_obj": None}) == 0.0
    assert metric.evaluate({"_ctx_obj": "not-a-ctx"}) == 0.0


def test_quality_indicators_readme_content():
    """Presence of data keywords in README triggers indicators."""
    ctx = make_ctx(
        readme="This benchmark uses BookCorpus and "
        "Wikipedia as training data and corpus."
    )
    repo_context = {"_ctx_obj": ctx}
    metric = DatasetQualityMetric()
    score = metric.evaluate(repo_context)
    assert score > 0.0


def test_quality_indicators_files_and_schema():
    """Files named 'schema', 'validate' bump indicators."""
    files = [
        MagicMock(path="data/README.md"),
        MagicMock(path="data/schema.xsd"),
        MagicMock(path="test/validate.py"),
        MagicMock(path="docs/documentation.md"),
        MagicMock(path="meta/metadata.json"),
    ]
    ctx = make_ctx(files=files)
    repo_context = {"_ctx_obj": ctx}
    metric = DatasetQualityMetric()
    assert metric.evaluate(repo_context) > 0.0


def test_get_description_contains_dataset():
    """Description covers what the metric does."""
    metric = DatasetQualityMetric()
    desc = metric.get_description()
    assert isinstance(desc, str)
    assert "dataset" in desc.lower() or "documentation" in desc.lower()
