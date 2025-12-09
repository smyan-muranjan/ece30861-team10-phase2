import importlib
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

        # Expect 3 nodes: current artifact + base_model + training_dataset
        assert len(nodes) == 3
        # Expect 2 edges: base_model -> current, training_dataset -> current
        assert len(edges) == 2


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
    """
    Test creation of ZIP from local storage.
    We must force reload the module with USE_LOCAL_STORAGE=true because
    the module selects implementation at import time.
    """
    with patch.dict(os.environ, {"USE_LOCAL_STORAGE": "true"}):
        # Reload module to pick up environment variable change
        importlib.reload(zip_service)

        try:
            with patch("os.walk") as mock_walk, \
                 patch("os.path.getsize") as mock_getsize, \
                 patch("os.path.exists") as mock_exists, \
                 patch("zipfile.ZipFile") as MockZipFile:

                mock_exists.return_value = False
                mock_getsize.return_value = 100

                # Construct path consistent with what the service will generate
                # This avoids path separator mismatches on Windows
                source_dir = os.path.join(zip_service.LOCAL_STORAGE_DIR, "prefix")

                # Mock os.walk to return the simulated source directory
                mock_walk.return_value = [(source_dir, [], ["file1.txt"])]

                # Call the service
                result = await zip_service.create_zip_from_storage("prefix", "test.zip")

                assert "zip_key" in result
                assert result["file_count"] == 1

                # Verify zipfile was created with correct path
                expected_zip_path = os.path.join(zip_service.LOCAL_STORAGE_DIR, "test.zip")

                MockZipFile.assert_called_with(
                    expected_zip_path,
                    "w",
                    zip_service.COMPRESSION_METHOD
                )
        finally:
            # Reload module again to restore original state (default env)
            # This prevents side effects on other tests that might rely on the S3 implementation
            importlib.reload(zip_service)
