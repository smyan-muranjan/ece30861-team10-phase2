from unittest.mock import MagicMock, patch

import pytest

from fastapi_app.services.artifact_service import calculate_artifact_cost


@pytest.mark.asyncio
async def test_calculate_artifact_cost_no_dependencies():
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id") as mock_get, \
         patch("fastapi_app.services.storage_adapter.calculate_size") as mock_size:
        
        # 10 MB = 10 * 1024 * 1024 bytes
        mock_size.return_value = 10 * 1024 * 1024
        
        mock_get.return_value = {
            "id": 1,
            "type": "model",
            "url": "http://url",
            "s3_prefix": "prefix"
        }
        
        result = await calculate_artifact_cost(1, include_dependencies=False)
        
        assert "1" in result
        assert result["1"]["total_cost"] == 10.0

@pytest.mark.asyncio
async def test_calculate_artifact_cost_with_dependencies():
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id") as mock_get, \
         patch("fastapi_app.services.storage_adapter.calculate_size") as mock_size, \
         patch("fastapi_app.services.artifact_service.get_artifact_readme", return_value="content"), \
         patch("src.api.llm_analyzer.get_llm_analyzer") as mock_analyzer_cls, \
         patch("fastapi_app.services.artifact_service.search_artifacts") as mock_search:
        
        # Setup artifact 1 (Model)
        mock_get.side_effect = lambda i: {
            1: {"id": 1, "type": "model", "url": "http://main", "s3_prefix": "p1"},
            2: {"id": 2, "type": "dataset", "url": "http://dep", "s3_prefix": "p2"}
        }.get(i)
        
        # Sizes: 10MB for main, 5MB for dep
        mock_size.side_effect = lambda p: (10 * 1024 * 1024) if p == "p1" else (5 * 1024 * 1024)
        
        # LLM returns dependency URL
        mock_analyzer = mock_analyzer_cls.return_value
        mock_analyzer.analyze_dependencies.return_value = {
            "datasets": ["http://huggingface.co/datasets/dep"],
            "code": []
        }
        
        # Search finds dependency ID 2
        mock_search.return_value = ([{"id": 2, "name": "dep", "type": "dataset"}], 1)
        
        result = await calculate_artifact_cost(1, include_dependencies=True)
        
        # Main artifact cost = 10 (self) + 5 (dep) = 15
        assert result["1"]["total_cost"] == 15.0
        assert result["1"]["standalone_cost"] == 10.0
        
        # Dependency cost included
        assert "2" in result
        assert result["2"]["total_cost"] == 5.0