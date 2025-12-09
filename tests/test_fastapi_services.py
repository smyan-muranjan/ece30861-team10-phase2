import os
from unittest.mock import patch

import pytest

from fastapi_app.services import license_service, lineage_service, zip_service

# === License Service Tests ===


def test_normalize_license():
    assert license_service.normalize_license("Apache 2.0") == "apache-2.0"
    assert license_service.normalize_license("MIT License") == "mit-license"
    assert license_service.normalize_license(None) == "unknown"


def test_license_compatibility_fine_tune():
    # Model: MIT (Permissive), GitHub: MIT -> Compatible
    ok, msg = license_service.check_compatibility("mit", "mit", "fine_tune_and_inference")
    assert ok is True

    # Model: GPL (Copyleft), GitHub: MIT (Permissive)
    # GPL allows inference, but service config sets can_fine_tune=False for GPL-3.0
    # So this should be incompatible for fine-tuning context
    ok, msg = license_service.check_compatibility("gpl-3.0", "mit", "fine_tune_and_inference")
    assert ok is False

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

    with patch("fastapi_app.services.lineage_service.find_artifact_by_name") as mock_find:
        mock_find.side_effect = lambda name: {"id": 10 if "bert" in name else 11,
                                              "name": name, "type": "model"}

        nodes, edges = lineage_service.parse_lineage_from_metadata(config, artifact_id=1,
                                                                   artifact_name="my-model")

        assert len(nodes) == 2
        assert len(edges) == 1


def test_parse_lineage_nested():
    config = {
        "base_model": "gpt2"
    }

    with patch("fastapi_app.services.lineage_service.find_artifact_by_name") as mock_find:
        mock_find.return_value = {"id": 20, "name": "gpt2", "type": "model"}

        nodes, edges = lineage_service.parse_lineage_from_metadata(config, artifact_id=1,
                                                                   artifact_name="my-gpt")

        assert len(nodes) == 2
        assert edges[0].from_node_artifact_id == 20

# === Zip Service Tests ===


@pytest.mark.asyncio
async def test_create_zip_local():
    with patch("os.walk") as mock_walk, \
         patch("os.path.getsize") as mock_getsize, \
         patch("os.path.exists") as mock_exists, \
         patch("zipfile.ZipFile") as MockZipFile:

        mock_exists.return_value = False
        mock_walk.return_value = [("/root", [], ["file1.txt"])]
        mock_getsize.return_value = 100

        # Setup mock zipfile context manager
        mock_zip_instance = MockZipFile.return_value.__enter__.return_value
        # Ensure write doesn't do anything (it's a mock, so safe)

        result = await zip_service.create_zip_from_storage("prefix", "test.zip")

        assert "zip_key" in result
        assert result["file_count"] == 1

        # Verify zipfile was created
        # Use os.path.join to construct the expected path regardless of OS
        expected_path = os.path.join("./local_storage", "test.zip")
        
        MockZipFile.assert_called_with(
            expected_path,
            "w",
            zip_service.COMPRESSION_METHOD
        )