import pytest
from unittest.mock import patch, MagicMock
from fastapi_app.services.artifact_service import (
    calculate_artifact_cost,
    get_artifact_readme,
    _regex_search_worker,
    create_artifact,
    search_artifacts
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
    
    # Mock storage_adapter since it's used inside the function
    with patch('fastapi_app.services.storage_adapter.calculate_size', return_value=1024*1024*10):
        result = await calculate_artifact_cost(artifact_id, include_dependencies=False)
        assert str(artifact_id) in result
        assert "total_cost" in result[str(artifact_id)]

@pytest.mark.asyncio
async def test_calculate_artifact_cost_with_dependencies(test_db, mock_requests):
    """Test cost calculation with dependencies"""
    # Create test artifact first
    artifact_id = await create_artifact(
        url="https://example.com/model",
        category="model",
        name="test-model-deps",
        version="1.0",
        s3_prefix="test/prefix"
    )

    # Mock README and LLM analyzer
    # We patch src.core.build_context_for_url because it's imported inside get_artifact_readme
    with patch('src.core.build_context_for_url') as mock_build_ctx, \
         patch('fastapi_app.services.artifact_service.get_llm_analyzer') as mock_llm, \
         patch('fastapi_app.services.storage_adapter.calculate_size', return_value=1000):
        
        mock_ctx = MagicMock()
        mock_ctx.readme_text = "Uses dataset: glue"
        mock_build_ctx.return_value = ("model", mock_ctx)
        
        mock_analyzer = MagicMock()
        mock_analyzer.analyze_dependencies.return_value = {"datasets": [], "code": []}
        mock_llm.return_value = mock_analyzer

        result = await calculate_artifact_cost(artifact_id, include_dependencies=True)
        assert "standalone_cost" in result[str(artifact_id)]

@pytest.mark.asyncio
async def test_get_artifact_readme_success(mock_requests):
    """Test README fetching"""
    with patch('src.core.build_context_for_url') as mock_build_ctx:
        mock_ctx = MagicMock()
        mock_ctx.readme_text = "Content"
        mock_build_ctx.return_value = ("model", mock_ctx)
        
        readme = await get_artifact_readme("https://github.com/user/repo")
        assert readme == "Content"

@pytest.mark.asyncio
async def test_search_artifacts_by_types():
    """Test searching by multiple types"""
    # Mock DB interaction or assume DB is setup by fixture
    with patch('fastapi_app.services.artifact_service.get_db') as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        mock_cursor.fetchall.return_value = []
        mock_cursor.fetchone.return_value = (0,)

        results, count = await search_artifacts(types=["model", "dataset"])
        assert isinstance(results, list)
        assert isinstance(count, int)

@pytest.mark.asyncio
async def test_search_artifacts_pagination():
    """Test pagination parameters"""
    with patch('fastapi_app.services.artifact_service.get_db') as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        mock_cursor.fetchall.return_value = []
        mock_cursor.fetchone.return_value = (0,)

        results1, _ = await search_artifacts(limit=10, offset=0)
        results2, _ = await search_artifacts(limit=10, offset=10)