import pytest
import os
from unittest.mock import patch, MagicMock
from fastapi_app.services import artifact_service, zip_service, lineage_service, license_service
from fastapi_app.services import local_download_service

# === Artifact Service (Mocked DB) ===
@pytest.mark.asyncio
async def test_artifact_service_crud():
    # Fully mock get_db to avoid real DB interaction in unit tests
    with patch("fastapi_app.services.artifact_service.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor

        # 1. Create - Mock lastrowid
        mock_cursor.lastrowid = 1
        aid = await artifact_service.create_artifact("http://url", "model", "name", "1.0", "prefix", "key.zip")
        assert aid == 1

        # 2. Get - Mock fetchone
        mock_cursor.fetchone.return_value = (1, "name", "1.0", "model", "http://url", "prefix", "key.zip", None, "date", "date")
        art = await artifact_service.get_artifact_by_id(1)
        assert art["name"] == "name"

        # 3. Check Exists
        mock_cursor.fetchone.return_value = (1,)
        exists_id = await artifact_service.check_artifact_exists("name", "1.0", "model")
        assert exists_id == 1

        # 4. Search - Mock fetchall and fetchone (for count)
        mock_cursor.fetchall.return_value = [(1, "name", "1.0", "model")]
        mock_cursor.fetchone.return_value = [1] 
        results, count = await artifact_service.search_artifacts(name="name")
        assert count == 1
        assert results[0]["name"] == "name"

@pytest.mark.asyncio
async def test_save_and_get_rating():
    with patch("fastapi_app.services.artifact_service.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor

        # Save
        scores = {"Size": 1.0, "RampUp": 0.5}
        await artifact_service.save_rating(1, scores, 0.8)
        mock_cursor.execute.assert_called()

        # Get
        # Mocking the large tuple return from get_rating
        mock_cursor.fetchone.return_value = (
            "name", "model", 0.8, 0, 0.5, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, -1, 0, 0, 0, "{}", 0, "date"
        )
        rating = await artifact_service.get_rating(1)
        assert rating["net_score"] == 0.8

# === Zip Service ===
@pytest.mark.asyncio
async def test_create_zip_from_storage_local(tmp_path):
    src_dir = tmp_path / "model" / "v1"
    src_dir.mkdir(parents=True)
    (src_dir / "file.txt").write_text("content")
    
    zip_out = tmp_path / "downloads" / "test.zip"
    
    with patch("fastapi_app.services.zip_service.LOCAL_STORAGE_DIR", str(tmp_path)):
        # Added await
        result = await zip_service.create_zip_from_storage("model/v1", "downloads/test.zip")
        assert result["file_count"] == 1
        assert os.path.exists(str(zip_out))

# === Local Download Service ===
@pytest.mark.asyncio
async def test_local_download_github(tmp_path):
    # Patch `requests` inside `local_download_service` module specifically
    with patch("fastapi_app.services.local_download_service.LOCAL_STORAGE_DIR", str(tmp_path)), \
         patch("subprocess.run") as mock_run, \
         patch("fastapi_app.services.local_download_service.requests") as mock_requests:
        
        # Configure the mock to raise exception on .get()
        mock_requests.get.side_effect = Exception("No zipball")
        mock_run.return_value = MagicMock(returncode=0)
        
        res = await local_download_service.download_artifact_to_local("https://github.com/user/repo", "prefix")
        
        assert res["is_github"] is True
        mock_run.assert_called()

# === Lineage Service ===
def test_parse_lineage():
    metadata = {"base_model": "bert", "dataset": "squad"}
    with patch("fastapi_app.services.lineage_service.find_artifact_by_name") as mock_find:
        mock_find.side_effect = lambda n: {"id": 1, "name": n, "type": "model"}
        nodes, edges = lineage_service.parse_lineage_from_metadata(metadata, 10, "me")
        assert len(nodes) == 2 
        assert len(edges) == 1

# === License Service ===
def test_license_logic():
    score, ft, inf = license_service.get_license_properties("mit")
    assert score == 1.0
    ok, msg = license_service.check_compatibility("mit", "mit")
    assert ok is True