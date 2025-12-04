import pytest
from fastapi_app.services.artifact_service import (
    calculate_artifact_cost,
    get_artifact_readme,
    _regex_search_worker
)

@pytest.mark.asyncio
async def test_calculate_artifact_cost_no_dependencies(test_db):
    """Test cost calculation without dependencies"""
    # Create test artifact
    artifact_id = await create_artifact(
        url="https://example.com/model",
        category="model",
        name="test-model",
        version="1.0",
        s3_prefix="test/prefix"
    )
    
    result = await calculate_artifact_cost(artifact_id, include_dependencies=False)
    assert str(artifact_id) in result
    assert "total_cost" in result[str(artifact_id)]

@pytest.mark.asyncio
async def test_calculate_artifact_cost_with_dependencies(test_db, mock_requests):
    """Test cost calculation with dependencies"""
    # Mock README and LLM analyzer
    with patch('fastapi_app.services.artifact_service.get_artifact_readme') as mock_readme:
        mock_readme.return_value = "Uses dataset: glue"
        result = await calculate_artifact_cost(artifact_id, include_dependencies=True)
        assert "standalone_cost" in result[str(artifact_id)]

@pytest.mark.asyncio
async def test_get_artifact_readme_success(mock_requests):
    """Test README fetching"""
    readme = await get_artifact_readme("https://github.com/user/repo")
    # Should return string (empty or with content)
    assert isinstance(readme, str)

@pytest.mark.asyncio
async def test_search_artifacts_by_types():
    """Test searching by multiple types"""
    results, count = await search_artifacts(types=["model", "dataset"])
    assert isinstance(results, list)
    assert isinstance(count, int)

@pytest.mark.asyncio
async def test_search_artifacts_pagination():
    """Test pagination parameters"""
    results1, _ = await search_artifacts(limit=10, offset=0)
    results2, _ = await search_artifacts(limit=10, offset=10)
    # Results should differ (assuming >10 artifacts exist)
