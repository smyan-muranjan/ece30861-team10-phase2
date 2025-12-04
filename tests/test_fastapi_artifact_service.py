"""
Comprehensive tests for artifact_service.py
Targets 80%+ coverage including database operations, regex search, and cost calculation
"""

import json
import multiprocessing
import os
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch, mock_open, call

import pytest

from fastapi_app.services import artifact_service


# ========== Create Artifact Tests ==========

@pytest.mark.asyncio
async def test_create_artifact_success():
    """Test successful artifact creation"""
    with patch("fastapi_app.services.artifact_service.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        mock_cursor.lastrowid = 123
        
        result = await artifact_service.create_artifact(
            url="https://github.com/owner/repo",
            category="model",
            name="test-model",
            version="1.0",
            s3_prefix="s3://bucket/prefix",
            zip_key="archive.zip",
            content_size_bytes=1024,
            file_count=10,
            uploaded_keys=["key1", "key2"]
        )
        
        assert result == 123
        mock_cursor.execute.assert_called_once()
        mock_conn.commit.assert_called_once()


@pytest.mark.asyncio
async def test_create_artifact_minimal_params():
    """Test artifact creation with minimal parameters"""
    with patch("fastapi_app.services.artifact_service.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        mock_cursor.lastrowid = 456
        
        result = await artifact_service.create_artifact(
            url="https://huggingface.co/model",
            category="dataset",
            name="test-dataset",
            version="2.0"
        )
        
        assert result == 456


@pytest.mark.asyncio
async def test_create_artifact_database_error():
    """Test error handling during artifact creation"""
    with patch("fastapi_app.services.artifact_service.get_db") as mock_db:
        mock_db.return_value.__enter__.side_effect = Exception("DB connection failed")
        
        with pytest.raises(Exception, match="DB connection failed"):
            await artifact_service.create_artifact(
                url="https://test.com",
                category="code",
                name="test",
                version="1.0"
            )


# ========== Get Artifact Tests ==========

@pytest.mark.asyncio
async def test_get_artifact_by_id_success():
    """Test successfully retrieving artifact by ID"""
    with patch("fastapi_app.services.artifact_service.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        mock_cursor.fetchone.return_value = (
            1, "model-name", "1.0", "model", "https://url.com",
            "s3://prefix", "key.zip", None, "2024-01-01", "2024-01-02"
        )
        
        result = await artifact_service.get_artifact_by_id(1)
        
        assert result is not None
        assert result["id"] == 1
        assert result["name"] == "model-name"
        assert result["version"] == "1.0"
        assert result["type"] == "model"


@pytest.mark.asyncio
async def test_get_artifact_by_id_not_found():
    """Test getting artifact that doesn't exist"""
    with patch("fastapi_app.services.artifact_service.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        mock_cursor.fetchone.return_value = None
        
        result = await artifact_service.get_artifact_by_id(999)
        
        assert result is None


@pytest.mark.asyncio
async def test_get_artifact_by_id_error():
    """Test error handling when getting artifact"""
    with patch("fastapi_app.services.artifact_service.get_db") as mock_db:
        mock_db.return_value.__enter__.side_effect = Exception("DB error")
        
        with pytest.raises(Exception, match="DB error"):
            await artifact_service.get_artifact_by_id(1)


# ========== Save Rating Tests ==========

@pytest.mark.asyncio
async def test_save_rating_basic():
    """Test saving basic rating scores"""
    with patch("fastapi_app.services.artifact_service.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        scores = {
            "RampUpTime": 0.8,
            "BusFactor": 0.7,
            "License": 1.0,
        }
        
        await artifact_service.save_rating(
            artifact_id=1,
            scores=scores,
            net_score=0.83,
            name="test-model",
            category="model"
        )
        
        mock_cursor.execute.assert_called_once()
        mock_conn.commit.assert_called_once()


@pytest.mark.asyncio
async def test_save_rating_with_size_score():
    """Test saving rating with custom size scores"""
    with patch("fastapi_app.services.artifact_service.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        scores = {
            "size_score": {
                "raspberry_pi": 0.2,
                "jetson_nano": 0.5,
                "desktop_pc": 0.9,
                "aws_server": 1.0
            }
        }
        
        await artifact_service.save_rating(1, scores, 0.5)
        
        # Verify JSON serialization of size_score
        call_args = mock_cursor.execute.call_args[0][1]
        size_json = call_args[-2]  # second to last parameter
        size_data = json.loads(size_json)
        assert size_data["raspberry_pi"] == 0.2


@pytest.mark.asyncio
async def test_save_rating_with_metric_override_force(tmp_path):
    """Test metric override in 'force' mode"""
    override_file = tmp_path / "metric_overrides.json"
    override_file.write_text(json.dumps({
        "force": {
            "License": 0.99,
            "BusFactor": 0.55
        }
    }))
    
    with patch("fastapi_app.services.artifact_service.get_db") as mock_db, \
         patch("os.getcwd", return_value=str(tmp_path)), \
         patch("os.path.exists", return_value=True), \
         patch("builtins.open", mock_open(read_data=override_file.read_text())):
        
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        scores = {
            "License": 0.5,
            "BusFactor": 0.3,
            "RampUpTime": 0.8
        }
        
        await artifact_service.save_rating(1, scores, 0.6)
        
        # Scores should be overridden
        assert scores["License"] == 0.99
        assert scores["BusFactor"] == 0.55
        assert scores["RampUpTime"] == 0.8  # Unchanged


@pytest.mark.asyncio
async def test_save_rating_with_metric_override_keep_only(tmp_path):
    """Test metric override in 'keep_only' mode"""
    override_file = tmp_path / "metric_overrides.json"
    override_file.write_text(json.dumps({
        "keep_only": ["License", "BusFactor"]
    }))
    
    with patch("fastapi_app.services.artifact_service.get_db") as mock_db, \
         patch("os.getcwd", return_value=str(tmp_path)), \
         patch("os.path.exists", return_value=True), \
         patch("builtins.open", mock_open(read_data=override_file.read_text())):
        
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        scores = {
            "License": 0.9,
            "BusFactor": 0.8,
            "RampUpTime": 0.7,
            "CodeQuality": 0.6
        }
        
        await artifact_service.save_rating(1, scores, 0.75)
        
        # Only kept metrics should remain, others set to -1
        assert scores["License"] == 0.9
        assert scores["BusFactor"] == 0.8
        assert scores["RampUpTime"] == -1.0
        assert scores["CodeQuality"] == -1.0


@pytest.mark.asyncio
async def test_save_rating_override_file_error(tmp_path):
    """Test handling of errors when reading override file"""
    with patch("fastapi_app.services.artifact_service.get_db") as mock_db, \
         patch("os.path.exists", return_value=True), \
         patch("builtins.open", side_effect=Exception("File read error")):
        
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        scores = {"License": 0.9}
        
        # Should not crash, just log error
        await artifact_service.save_rating(1, scores, 0.9)
        mock_conn.commit.assert_called_once()


@pytest.mark.asyncio
async def test_save_rating_default_values():
    """Test that default values are used for missing metrics"""
    with patch("fastapi_app.services.artifact_service.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        # Empty scores dict
        scores = {}
        
        await artifact_service.save_rating(1, scores, 0.5)
        
        # Check that defaults were used in INSERT
        call_args = mock_cursor.execute.call_args[0][1]
        # DatasetAvailability default is 0.5
        assert call_args[13] == 0.5  # dataset_and_code_score


# ========== Get Rating Tests ==========

@pytest.mark.asyncio
async def test_get_rating_success():
    """Test successfully retrieving rating"""
    with patch("fastapi_app.services.artifact_service.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        size_json = json.dumps({"raspberry_pi": 0.5, "jetson_nano": 0.7, 
                                "desktop_pc": 1.0, "aws_server": 1.0})
        
        mock_cursor.fetchone.return_value = (
            "model-name", "model",  # name, category
            0.85, 0.1,  # net_score, latency
            0.8, 0.05,  # ramp_up_time, latency
            0.7, 0.05,  # bus_factor, latency
            0.9, 0.05,  # performance_claims, latency
            1.0, 0.05,  # license, latency
            0.8, 0.05,  # dataset_and_code, latency
            0.75, 0.05,  # dataset_quality, latency
            0.85, 0.05,  # code_quality, latency
            0.9, 0.05,  # reproducibility, latency
            0.6, 0.05,  # reviewedness, latency
            0.7, 0.05,  # tree_score, latency
            size_json, 0.05,  # size_score_json, latency
            "2024-01-01"  # computed_at
        )
        
        result = await artifact_service.get_rating(1)
        
        assert result is not None
        assert result["net_score"] == 0.85
        assert result["name"] == "model-name"
        assert result["size_score"]["raspberry_pi"] == 0.5


@pytest.mark.asyncio
async def test_get_rating_not_found():
    """Test getting rating that doesn't exist"""
    with patch("fastapi_app.services.artifact_service.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        mock_cursor.fetchone.return_value = None
        
        result = await artifact_service.get_rating(999)
        
        assert result is None


@pytest.mark.asyncio
async def test_get_rating_null_size_score():
    """Test getting rating with null size_score (uses default)"""
    with patch("fastapi_app.services.artifact_service.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        # size_score_json is None
        mock_cursor.fetchone.return_value = (
            "name", "model", 0.8, 0.1, 0.7, 0.05, 0.6, 0.05,
            0.9, 0.05, 1.0, 0.05, 0.8, 0.05, 0.75, 0.05,
            0.85, 0.05, 0.9, 0.05, 0.6, 0.05, 0.7, 0.05,
            None, 0.05,  # NULL size_score_json
            "2024-01-01"
        )
        
        result = await artifact_service.get_rating(1)
        
        # Should use default values
        assert result["size_score"]["raspberry_pi"] == 0.0
        assert result["size_score"]["aws_server"] == 1.0


# ========== Update Artifact Tests ==========

@pytest.mark.asyncio
async def test_update_artifact_success():
    """Test successful artifact update"""
    with patch("fastapi_app.services.artifact_service.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        mock_cursor.rowcount = 1
        
        result = await artifact_service.update_artifact(
            artifact_id=1,
            url="https://new-url.com",
            s3_prefix="new-prefix",
            zip_key="new-key.zip"
        )
        
        assert result is True
        mock_conn.commit.assert_called_once()


@pytest.mark.asyncio
async def test_update_artifact_not_found():
    """Test updating artifact that doesn't exist"""
    with patch("fastapi_app.services.artifact_service.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        mock_cursor.rowcount = 0
        
        result = await artifact_service.update_artifact(
            artifact_id=999,
            url="https://url.com"
        )
        
        assert result is False


# ========== Delete Artifact Tests ==========

@pytest.mark.asyncio
async def test_delete_artifact_success():
    """Test successful artifact deletion"""
    with patch("fastapi_app.services.artifact_service.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        mock_cursor.rowcount = 1
        
        result = await artifact_service.delete_artifact(1)
        
        assert result is True
        mock_conn.commit.assert_called_once()


@pytest.mark.asyncio
async def test_delete_artifact_not_found():
    """Test deleting artifact that doesn't exist"""
    with patch("fastapi_app.services.artifact_service.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        mock_cursor.rowcount = 0
        
        result = await artifact_service.delete_artifact(999)
        
        assert result is False


# ========== Check Artifact Exists Tests ==========

@pytest.mark.asyncio
async def test_check_artifact_exists_found():
    """Test checking for existing artifact"""
    with patch("fastapi_app.services.artifact_service.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        mock_cursor.fetchone.return_value = (42,)
        
        result = await artifact_service.check_artifact_exists(
            name="test-model",
            version="1.0",
            type_="model"
        )
        
        assert result == 42


@pytest.mark.asyncio
async def test_check_artifact_exists_not_found():
    """Test checking for non-existent artifact"""
    with patch("fastapi_app.services.artifact_service.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        mock_cursor.fetchone.return_value = None
        
        result = await artifact_service.check_artifact_exists(
            name="nonexistent",
            version="1.0",
            type_="model"
        )
        
        assert result is None


# ========== Search Artifacts Tests ==========

@pytest.mark.asyncio
async def test_search_artifacts_by_name():
    """Test searching artifacts by name"""
    with patch("fastapi_app.services.artifact_service.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        mock_cursor.fetchall.return_value = [
            (1, "test-model", "1.0", "model"),
            (2, "test-model", "2.0", "model")
        ]
        mock_cursor.fetchone.return_value = (2,)
        
        results, count = await artifact_service.search_artifacts(name="test-model")
        
        assert len(results) == 2
        assert count == 2
        assert results[0]["name"] == "test-model"


@pytest.mark.asyncio
async def test_search_artifacts_wildcard():
    """Test searching all artifacts with wildcard"""
    with patch("fastapi_app.services.artifact_service.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        mock_cursor.fetchall.return_value = [
            (1, "model1", "1.0", "model"),
            (2, "dataset1", "1.0", "dataset")
        ]
        mock_cursor.fetchone.return_value = (2,)
        
        results, count = await artifact_service.search_artifacts(name="*")
        
        assert len(results) == 2


@pytest.mark.asyncio
async def test_search_artifacts_by_types():
    """Test searching artifacts filtered by types"""
    with patch("fastapi_app.services.artifact_service.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        mock_cursor.fetchall.return_value = [(1, "model1", "1.0", "model")]
        mock_cursor.fetchone.return_value = (1,)
        
        results, count = await artifact_service.search_artifacts(types=["model"])
        
        assert len(results) == 1
        assert results[0]["type"] == "model"


@pytest.mark.asyncio
async def test_search_artifacts_pagination():
    """Test pagination in search"""
    with patch("fastapi_app.services.artifact_service.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        mock_cursor.fetchall.return_value = [(3, "model3", "1.0", "model")]
        mock_cursor.fetchone.return_value = (10,)
        
        results, count = await artifact_service.search_artifacts(
            limit=1, offset=2
        )
        
        assert len(results) == 1
        assert count == 10  # Total count, not just page


# ========== Regex Search Tests ==========

@pytest.mark.asyncio
async def test_search_artifacts_by_regex_valid():
    """Test valid regex search"""
    with patch("fastapi_app.services.artifact_service.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        mock_cursor.fetchall.return_value = [
            (1, "model-123", "model"),
            (2, "dataset-456", "dataset")
        ]
        
        with patch("multiprocessing.Process") as mock_process:
            mock_queue = MagicMock()
            mock_queue.empty.return_value = False
            mock_queue.get.return_value = [{"id": 1, "name": "model-123", "type": "model"}]
            
            with patch("multiprocessing.Queue", return_value=mock_queue):
                mock_p = MagicMock()
                mock_process.return_value = mock_p
                mock_p.is_alive.return_value = False
                
                results = await artifact_service.search_artifacts_by_regex("model-.*")
        
        assert len(results) == 1
        assert results[0]["name"] == "model-123"


@pytest.mark.asyncio
async def test_search_artifacts_by_regex_invalid():
    """Test invalid regex pattern"""
    with pytest.raises(ValueError, match="Invalid regex pattern"):
        await artifact_service.search_artifacts_by_regex("[invalid")


@pytest.mark.asyncio
async def test_search_artifacts_by_regex_timeout():
    """Test regex search timeout (ReDoS detection)"""
    with patch("fastapi_app.services.artifact_service.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        mock_cursor.fetchall.return_value = []
        
        with patch("multiprocessing.Process") as mock_process:
            mock_queue = MagicMock()
            
            with patch("multiprocessing.Queue", return_value=mock_queue):
                mock_p = MagicMock()
                mock_process.return_value = mock_p
                mock_p.is_alive.return_value = True  # Process still running = timeout
                
                with pytest.raises(ValueError, match="timed out"):
                    await artifact_service.search_artifacts_by_regex("(a+)+b")
                
                mock_p.terminate.assert_called_once()


@pytest.mark.asyncio
async def test_search_artifacts_by_regex_worker_exception():
    """Test handling of exception from worker process"""
    with patch("fastapi_app.services.artifact_service.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        mock_cursor.fetchall.return_value = []
        
        with patch("multiprocessing.Process") as mock_process:
            mock_queue = MagicMock()
            mock_queue.empty.return_value = False
            mock_queue.get.return_value = Exception("Worker crashed")
            
            with patch("multiprocessing.Queue", return_value=mock_queue):
                mock_p = MagicMock()
                mock_process.return_value = mock_p
                mock_p.is_alive.return_value = False
                
                with pytest.raises(Exception, match="Worker crashed"):
                    await artifact_service.search_artifacts_by_regex("test")


@pytest.mark.asyncio
async def test_search_artifacts_by_regex_empty_queue():
    """Test when worker process completes but queue is empty"""
    with patch("fastapi_app.services.artifact_service.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        mock_cursor.fetchall.return_value = []
        
        with patch("multiprocessing.Process") as mock_process:
            mock_queue = MagicMock()
            mock_queue.empty.return_value = True  # Empty queue
            
            with patch("multiprocessing.Queue", return_value=mock_queue):
                mock_p = MagicMock()
                mock_process.return_value = mock_p
                mock_p.is_alive.return_value = False
                
                results = await artifact_service.search_artifacts_by_regex("test")
                
                assert results == []


# ========== Get Artifact README Tests ==========

@pytest.mark.asyncio
async def test_get_artifact_readme_success():
    """Test successfully fetching README"""
    with patch("fastapi_app.services.artifact_service.build_context_for_url") as mock_build:
        mock_ctx = MagicMock()
        mock_ctx.readme_text = "# README content"
        mock_build.return_value = ("model", mock_ctx)
        
        readme = await artifact_service.get_artifact_readme("https://github.com/owner/repo")
        
        assert readme == "# README content"


@pytest.mark.asyncio
async def test_get_artifact_readme_no_readme():
    """Test when README is not available"""
    with patch("fastapi_app.services.artifact_service.build_context_for_url") as mock_build:
        mock_ctx = MagicMock()
        mock_ctx.readme_text = ""
        mock_build.return_value = ("model", mock_ctx)
        
        readme = await artifact_service.get_artifact_readme("https://github.com/owner/repo")
        
        assert readme == ""


@pytest.mark.asyncio
async def test_get_artifact_readme_error():
    """Test error handling when fetching README"""
    with patch("fastapi_app.services.artifact_service.build_context_for_url") as mock_build:
        mock_build.side_effect = Exception("Failed to build context")
        
        readme = await artifact_service.get_artifact_readme("https://github.com/owner/repo")
        
        assert readme == ""


# ========== Calculate Artifact Cost Tests ==========

@pytest.mark.asyncio
async def test_calculate_artifact_cost_standalone():
    """Test calculating standalone artifact cost"""
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id") as mock_get, \
         patch("fastapi_app.services.artifact_service.storage_adapter") as mock_storage:
        
        mock_get.return_value = {
            "id": 1,
            "type": "model",
            "s3_prefix": "prefix",
            "url": "https://github.com/owner/repo"
        }
        mock_storage.calculate_size.return_value = 1024 * 1024 * 50  # 50MB
        
        result = await artifact_service.calculate_artifact_cost(1, include_dependencies=False)
        
        assert "1" in result
        assert result["1"]["total_cost"] == 50.0


@pytest.mark.asyncio
async def test_calculate_artifact_cost_not_found():
    """Test cost calculation for non-existent artifact"""
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id") as mock_get:
        mock_get.return_value = None
        
        with pytest.raises(ValueError, match="not found"):
            await artifact_service.calculate_artifact_cost(999)


@pytest.mark.asyncio
async def test_calculate_artifact_cost_no_storage():
    """Test cost calculation when no storage prefix"""
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id") as mock_get:
        mock_get.return_value = {
            "id": 1,
            "type": "model",
            "s3_prefix": None,
            "url": "https://url.com"
        }
        
        result = await artifact_service.calculate_artifact_cost(1)
        
        assert result["1"]["total_cost"] == 0.0


@pytest.mark.asyncio
async def test_calculate_artifact_cost_with_dependencies():
    """Test cost calculation including dependencies"""
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id") as mock_get, \
         patch("fastapi_app.services.artifact_service.storage_adapter") as mock_storage, \
         patch("fastapi_app.services.artifact_service.get_artifact_readme") as mock_readme, \
         patch("fastapi_app.services.artifact_service.get_llm_analyzer") as mock_llm, \
         patch("fastapi_app.services.artifact_service.search_artifacts") as mock_search:
        
        # Main artifact
        mock_get.side_effect = [
            {
                "id": 1,
                "type": "model",
                "s3_prefix": "model-prefix",
                "url": "https://hf.co/model"
            },
            # Dependency artifact
            {
                "id": 2,
                "s3_prefix": "dep-prefix",
            }
        ]
        
        mock_storage.calculate_size.side_effect = [
            1024 * 1024 * 100,  # 100MB for model
            1024 * 1024 * 20    # 20MB for dependency
        ]
        
        mock_readme.return_value = "Uses dataset X"
        
        mock_analyzer = MagicMock()
        mock_analyzer.analyze_dependencies.return_value = {
            "datasets": ["https://hf.co/datasets/dataset-x"],
            "code": []
        }
        mock_llm.return_value = mock_analyzer
        
        mock_search.return_value = ([{"id": 2, "name": "dataset-x"}], 1)
        
        result = await artifact_service.calculate_artifact_cost(1, include_dependencies=True)
        
        assert "1" in result
        assert "2" in result
        assert result["1"]["standalone_cost"] == 100.0
        assert result["1"]["total_cost"] == 120.0  # 100 + 20
        assert result["2"]["standalone_cost"] == 20.0


@pytest.mark.asyncio
async def test_calculate_artifact_cost_dataset_no_deps():
    """Test that datasets don't analyze dependencies"""
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id") as mock_get, \
         patch("fastapi_app.services.artifact_service.storage_adapter") as mock_storage:
        
        mock_get.return_value = {
            "id": 1,
            "type": "dataset",  # Not a model
            "s3_prefix": "prefix",
            "url": "https://url.com"
        }
        mock_storage.calculate_size.return_value = 1024 * 1024 * 30
        
        result = await artifact_service.calculate_artifact_cost(1, include_dependencies=True)
        
        # Should only have standalone cost, no dependency analysis
        assert result["1"]["total_cost"] == 30.0
        assert "standalone_cost" not in result["1"]


@pytest.mark.asyncio
async def test_calculate_artifact_cost_no_readme():
    """Test dependency analysis when README is empty"""
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id") as mock_get, \
         patch("fastapi_app.services.artifact_service.storage_adapter") as mock_storage, \
         patch("fastapi_app.services.artifact_service.get_artifact_readme") as mock_readme:
        
        mock_get.return_value = {
            "id": 1,
            "type": "model",
            "s3_prefix": "prefix",
            "url": "https://url.com"
        }
        mock_storage.calculate_size.return_value = 1024 * 1024 * 50
        mock_readme.return_value = ""  # No README
        
        result = await artifact_service.calculate_artifact_cost(1, include_dependencies=True)
        
        # Should only have standalone cost since no README to analyze
        assert result["1"]["standalone_cost"] == 50.0
        assert result["1"]["total_cost"] == 50.0


@pytest.mark.asyncio
async def test_calculate_artifact_cost_dep_not_found():
    """Test when dependency artifact is not in database"""
    with patch("fastapi_app.services.artifact_service.get_artifact_by_id") as mock_get, \
         patch("fastapi_app.services.artifact_service.storage_adapter") as mock_storage, \
         patch("fastapi_app.services.artifact_service.get_artifact_readme") as mock_readme, \
         patch("fastapi_app.services.artifact_service.get_llm_analyzer") as mock_llm, \
         patch("fastapi_app.services.artifact_service.search_artifacts") as mock_search:
        
        mock_get.return_value = {
            "id": 1,
            "type": "model",
            "s3_prefix": "prefix",
            "url": "https://url.com"
        }
        mock_storage.calculate_size.return_value = 1024 * 1024 * 50
        mock_readme.return_value = "Uses dataset X"
        
        mock_analyzer = MagicMock()
        mock_analyzer.analyze_dependencies.return_value = {
            "datasets": ["https://hf.co/datasets/missing"],
            "code": []
        }
        mock_llm.return_value = mock_analyzer
        
        mock_search.return_value = ([], 0)  # Not found
        
        result = await artifact_service.calculate_artifact_cost(1, include_dependencies=True)
        
        # Should only have main artifact
        assert len(result) == 1
        assert result["1"]["total_cost"] == 50.0
