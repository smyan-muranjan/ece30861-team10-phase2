import pytest
import os
import zipfile
from unittest.mock import patch, MagicMock
from fastapi_app.services import artifact_service, zip_service, lineage_service, license_service
from fastapi_app.services import local_download_service, local_storage_service

# === Artifact Service (Database Logic) ===
@pytest.mark.asyncio
async def test_artifact_service_crud(override_get_db):
    # Create
    aid = await artifact_service.create_artifact("http://url", "model", "name", "1.0", "prefix", "key.zip")
    assert aid is not None
    
    # Get
    art = await artifact_service.get_artifact_by_id(aid)
    assert art["name"] == "name"
    assert art["zip_key"] == "key.zip"
    
    # Check Exists
    exists_id = await artifact_service.check_artifact_exists("name", "1.0", "model")
    assert exists_id == aid
    
    # Update
    updated = await artifact_service.update_artifact(aid, "http://new", "new_prefix", "new.zip")
    assert updated is True
    art_v2 = await artifact_service.get_artifact_by_id(aid)
    assert art_v2["url"] == "http://new"
    
    # Search
    results, count = await artifact_service.search_artifacts(name="name")
    assert count == 1
    assert results[0]["id"] == aid
    
    # Delete
    deleted = await artifact_service.delete_artifact(aid)
    assert deleted is True
    assert await artifact_service.get_artifact_by_id(aid) is None

@pytest.mark.asyncio
async def test_save_and_get_rating(override_get_db):
    # Setup artifact
    aid = await artifact_service.create_artifact("u", "model", "n", "1")
    
    scores = {
        "RampUp": 0.8,
        "BusFactor": 0.7,
        "size_score": {"desktop": 1.0}
    }
    
    await artifact_service.save_rating(aid, scores, 0.9, "n", "model")
    
    rating = await artifact_service.get_rating(aid)
    assert rating["net_score"] == 0.9
    assert rating["bus_factor"] == 0.7
    assert rating["size_score"]["desktop"] == 1.0

# === Zip Service ===
@pytest.mark.asyncio
async def test_create_zip_from_storage_local(tmp_path):
    # Setup dummy files in tmp_path mimicking local storage
    src_dir = tmp_path / "model" / "v1"
    src_dir.mkdir(parents=True)
    (src_dir / "file.txt").write_text("content")
    
    zip_out = tmp_path / "downloads" / "test.zip"
    
    # Patch LOCAL_STORAGE_DIR to use our tmp_path
    with patch("fastapi_app.services.zip_service.LOCAL_STORAGE_DIR", str(tmp_path)):
        # Run
        result = await zip_service.create_zip_from_storage("model/v1", "downloads/test.zip")
        
        assert result["file_count"] == 1
        assert os.path.exists(str(zip_out))
        
        # Test Caching (run again)
        result_cached = await zip_service.create_zip_from_storage("model/v1", "downloads/test.zip")
        assert result_cached.get("cached") is True

# === Local Download Service ===
@pytest.mark.asyncio
async def test_local_download_github(tmp_path):
    # Mock git clone
    with patch("fastapi_app.services.local_download_service.LOCAL_STORAGE_DIR", str(tmp_path)), \
         patch("subprocess.run") as mock_run, \
         patch("fastapi_app.services.local_download_service.requests.get") as mock_get:
        
        # Mock requests.get raising exception to force git clone path
        mock_get.side_effect = Exception("No zipball")
        mock_run.return_value = MagicMock(returncode=0)
        
        # Test logic
        res = await local_download_service.download_artifact_to_local("https://github.com/user/repo", "prefix")
        
        assert res["is_github"] is True
        mock_run.assert_called()

# === Lineage Service ===
def test_parse_lineage():
    # Use metadata dict instead of config, and call correct function
    metadata = {
        "base_model": "bert",
        "dataset": "squad"
    }
    with patch("fastapi_app.services.lineage_service.find_artifact_by_name") as mock_find:
        mock_find.side_effect = lambda n: {"id": 1, "name": n, "type": "model"}
        # Ensure we call parse_lineage_from_metadata
        nodes, edges = lineage_service.parse_lineage_from_metadata(metadata, 10, "me")
        assert len(nodes) == 2 # me, bert
        assert len(edges) == 1 # me -> bert

# === License Service ===
def test_license_logic():
    # Helper properties check
    score, ft, inf = license_service.get_license_properties("mit")
    assert score == 1.0
    assert ft is True
    
    score, ft, inf = license_service.get_license_properties("proprietary")
    assert ft is False
    
    # Compatibility
    ok, msg = license_service.check_compatibility("mit", "mit")
    assert ok is True
    
    ok, msg = license_service.check_compatibility("proprietary", "mit")
    assert ok is False