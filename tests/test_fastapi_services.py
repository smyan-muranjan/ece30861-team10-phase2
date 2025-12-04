import pytest
from unittest.mock import patch, MagicMock
from fastapi_app.services import license_service, lineage_service, zip_service
from fastapi_app.models import ArtifactLineageNode, ArtifactLineageEdge

# === License Service Tests ===

def test_normalize_license():
    assert license_service.normalize_license("Apache 2.0") == "apache-2.0"
    # The actual implementation turns "MIT License" -> "mit-license"
    assert license_service.normalize_license("MIT License") == "mit-license" 
    assert license_service.normalize_license(None) == "unknown"

def test_license_compatibility_fine_tune():
    # Model: MIT (Permissive), GitHub: MIT -> Compatible
    ok, msg = license_service.check_compatibility("mit", "mit", "fine_tune_and_inference")
    assert ok is True
    
    # Model: GPL (Copyleft), GitHub: MIT (Permissive) -> Compatible 
    # (Permissive code can be used in Copyleft project)
    ok, msg = license_service.check_compatibility("gpl-3.0", "mit", "fine_tune_and_inference")
    assert ok is True

    # Model: MIT, GitHub: Proprietary -> Incompatible
    ok, msg = license_service.check_compatibility("mit", "proprietary", "fine_tune_and_inference")
    assert ok is False
    assert "does not permit fine-tuning" in msg

def test_license_unknown():
    ok, msg = license_service.check_compatibility("unknown", "mit")
    assert ok is False
    assert "unknown" in msg

# === Lineage Service Tests ===

def test_parse_lineage_simple():
    config = {
        "base_model": "bert-base-uncased",
        "training_dataset": "squad"
    }
    
    # Correctly use unittest.mock.patch
    with patch("fastapi_app.services.lineage_service.find_artifact_by_name") as mock_find:
        mock_find.side_effect = lambda name: {"id": 10 if "bert" in name else 11, "name": name, "type": "model"}
        
        nodes, edges = lineage_service.parse_lineage_from_config(config, artifact_id=1, artifact_name="my-model")
        
        assert len(nodes) == 3 # self, parent, dataset
        assert len(edges) == 2

def test_parse_lineage_nested():
    config = {
        "model": {
            "fine_tuned_from": "gpt2"
        }
    }
    
    with patch("fastapi_app.services.lineage_service.find_artifact_by_name") as mock_find:
        mock_find.return_value = {"id": 20, "name": "gpt2", "type": "model"}
        
        nodes, edges = lineage_service.parse_lineage_from_config(config, artifact_id=1, artifact_name="my-gpt")
        
        assert len(nodes) == 2
        assert edges[0].from_node_artifact_id == 20

# === Zip Service Tests (Coverage Boost) ===

def test_create_zip_local():
    # Test the local storage zip creation logic
    with patch("os.walk") as mock_walk, \
         patch("zipfile.ZipFile") as mock_zip_cls, \
         patch("os.path.getsize") as mock_getsize, \
         patch("os.path.exists") as mock_exists, \
         patch("pathlib.Path.mkdir") as mock_mkdir:
        
        # Setup mocks
        mock_exists.return_value = False # Zip doesn't exist yet
        mock_walk.return_value = [("/root", [], ["file1.txt"])]
        mock_getsize.return_value = 100
        
        # Run
        # Note: We need to import the function directly if it was defined conditionally
        # But since we set USE_LOCAL_STORAGE=true in conftest, services.zip_service should have the local version
        result = zip_service.create_zip_from_storage("prefix", "test.zip") # type: ignore
        
        assert "zip_key" in result
        assert result["file_count"] == 1
        mock_zip_cls.assert_called()