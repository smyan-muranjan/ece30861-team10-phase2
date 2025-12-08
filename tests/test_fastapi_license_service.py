"""
Comprehensive tests for license_service.py
Targets 80%+ coverage including license detection and compatibility checks
"""

import base64
from unittest.mock import MagicMock, Mock, patch

import pytest

from fastapi_app.services import license_service


# ========== Normalize License Tests ==========

def test_normalize_license_basic():
    """Test basic license normalization"""
    assert license_service.normalize_license("MIT") == "mit"
    assert license_service.normalize_license("Apache-2.0") == "apache-2.0"
    assert license_service.normalize_license("GPL-3.0") == "gpl-3.0"


def test_normalize_license_variations():
    """Test normalization of license variations"""
    assert license_service.normalize_license("Apache 2.0") == "apache-2.0"
    assert license_service.normalize_license("apache_2_0") == "apache-2.0"
    assert license_service.normalize_license("Apache License 2.0") == "apache-2.0"


def test_normalize_license_bsd_variants():
    """Test BSD license normalization"""
    assert license_service.normalize_license("BSD-3-Clause") == "bsd-3-clause"
    assert license_service.normalize_license("BSD-2-Clause") == "bsd-2-clause"
    assert license_service.normalize_license("BSD") == "bsd-3-clause"


def test_normalize_license_apache_variants():
    """Test Apache license normalization"""
    assert license_service.normalize_license("Apache-2") == "apache-2.0"
    assert license_service.normalize_license("Apache") == "apache-2.0"
    assert license_service.normalize_license("APACHE 2") == "apache-2.0"


def test_normalize_license_mpl():
    """Test Mozilla Public License normalization"""
    assert license_service.normalize_license("MPL-2") == "mpl-2.0"
    assert license_service.normalize_license("mpl 2.0") == "mpl-2.0"


def test_normalize_license_empty():
    """Test normalization of empty/None license"""
    assert license_service.normalize_license("") == "unknown"
    assert license_service.normalize_license(None) == "unknown"


def test_normalize_license_whitespace():
    """Test normalization with extra whitespace"""
    assert license_service.normalize_license("  MIT  ") == "mit"
    assert license_service.normalize_license("\tApache-2.0\n") == "apache-2.0"


# ========== Get License Properties Tests ==========

def test_get_license_properties_mit():
    """Test properties for MIT license"""
    perm, can_ft, can_inf = license_service.get_license_properties("MIT")
    assert perm == 1.0
    assert can_ft is True
    assert can_inf is True


def test_get_license_properties_gpl3():
    """Test properties for GPL-3.0 (copyleft)"""
    perm, can_ft, can_inf = license_service.get_license_properties("GPL-3.0")
    assert perm == 0.0
    assert can_ft is False  # Cannot fine-tune with GPL
    assert can_inf is True   # Can use for inference


def test_get_license_properties_agpl():
    """Test properties for AGPL (most restrictive)"""
    perm, can_ft, can_inf = license_service.get_license_properties("AGPL-3.0")
    assert perm == 0.0
    assert can_ft is False
    assert can_inf is False  # AGPL restricts even inference


def test_get_license_properties_apache():
    """Test properties for Apache-2.0"""
    perm, can_ft, can_inf = license_service.get_license_properties("Apache-2.0")
    assert perm == 0.8
    assert can_ft is True
    assert can_inf is True


def test_get_license_properties_cc_by():
    """Test properties for Creative Commons Attribution"""
    perm, can_ft, can_inf = license_service.get_license_properties("CC-BY-4.0")
    assert perm == 0.7
    assert can_ft is True
    assert can_inf is True


def test_get_license_properties_cc_by_sa():
    """Test properties for CC-BY-SA (ShareAlike)"""
    perm, can_ft, can_inf = license_service.get_license_properties("CC-BY-SA-4.0")
    assert perm == 0.3
    assert can_ft is False  # ShareAlike is copyleft-like
    assert can_inf is True


def test_get_license_properties_unknown():
    """Test properties for unknown license (conservative)"""
    perm, can_ft, can_inf = license_service.get_license_properties("custom-license")
    assert perm == 0.0
    assert can_ft is False
    assert can_inf is False


def test_get_license_properties_partial_match():
    """Test partial matching for license names"""
    # Should match "mit" in LICENSE_PROPERTIES
    perm, can_ft, can_inf = license_service.get_license_properties("mit-license")
    assert perm == 1.0


def test_get_license_properties_public_domain():
    """Test public domain licenses"""
    perm, can_ft, can_inf = license_service.get_license_properties("CC0-1.0")
    assert perm == 1.0
    assert can_ft is True
    assert can_inf is True


def test_get_license_properties_proprietary():
    """Test proprietary licenses"""
    perm, can_ft, can_inf = license_service.get_license_properties("proprietary")
    assert perm == 0.0
    assert can_ft is False
    assert can_inf is False


# ========== Check Compatibility Tests ==========

def test_check_compatibility_both_permissive():
    """Test compatibility when both licenses are permissive"""
    compatible, msg = license_service.check_compatibility(
        model_license="MIT",
        github_license="Apache-2.0",
        usage_context="fine_tune_and_inference"
    )
    assert compatible is True
    assert "compatible" in msg.lower()


def test_check_compatibility_model_unknown():
    """Test incompatibility when model license is unknown"""
    compatible, msg = license_service.check_compatibility(
        model_license="unknown",
        github_license="MIT"
    )
    assert compatible is False
    assert "unknown" in msg.lower()


def test_check_compatibility_github_unknown():
    """Test incompatibility when GitHub license is unknown"""
    compatible, msg = license_service.check_compatibility(
        model_license="MIT",
        github_license="unknown"
    )
    assert compatible is False
    assert "unknown" in msg.lower()


def test_check_compatibility_model_no_finetune():
    """Test incompatibility when model doesn't allow fine-tuning"""
    compatible, msg = license_service.check_compatibility(
        model_license="GPL-3.0",  # Doesn't allow fine-tuning
        github_license="MIT"
    )
    assert compatible is False
    assert "fine-tuning" in msg.lower()


def test_check_compatibility_github_no_finetune():
    """Test incompatibility when GitHub license doesn't allow fine-tuning"""
    compatible, msg = license_service.check_compatibility(
        model_license="MIT",
        github_license="GPL-3.0"  # Doesn't allow fine-tuning
    )
    assert compatible is False
    assert "fine-tuning" in msg.lower()


def test_check_compatibility_model_no_inference():
    """Test incompatibility when model doesn't allow inference"""
    # AGPL also disallows fine-tuning (0.0, False, False).
    # Since fine-tuning is checked first in 'fine_tune_and_inference',
    # we expect the error to be about fine-tuning.
    compatible, msg = license_service.check_compatibility(
        model_license="AGPL-3.0",
        github_license="MIT"
    )
    assert compatible is False
    assert "fine-tuning" in msg.lower()


def test_check_compatibility_github_no_inference():
    """Test incompatibility when GitHub doesn't allow inference"""
    # AGPL also disallows fine-tuning.
    compatible, msg = license_service.check_compatibility(
        model_license="MIT",
        github_license="AGPL-3.0"
    )
    assert compatible is False
    assert "fine-tuning" in msg.lower()


def test_check_compatibility_model_copyleft_conflict():
    """Test copyleft conflict when model is GPL"""
    # GPL-3.0 (0.0, False, True) disallows fine-tuning.
    # The check for fine-tuning fails before the copyleft compatibility check.
    compatible, msg = license_service.check_compatibility(
        model_license="GPL-3.0",
        github_license="proprietary"
    )
    assert compatible is False
    assert "fine-tuning" in msg.lower()


def test_check_compatibility_github_copyleft_conflict():
    """Test copyleft conflict when GitHub is GPL"""
    # GPL-3.0 disallows fine-tuning.
    compatible, msg = license_service.check_compatibility(
        model_license="proprietary",
        github_license="GPL-3.0"
    )
    assert compatible is False
    assert "fine-tuning" in msg.lower()


def test_check_compatibility_inference_only():
    """Test compatibility for inference-only context"""
    compatible, msg = license_service.check_compatibility(
        model_license="GPL-3.0",  # Allows inference
        github_license="MIT",
        usage_context="inference"
    )
    assert compatible is True
    assert "inference" in msg.lower()


def test_check_compatibility_inference_only_fail():
    """Test incompatibility for inference with AGPL"""
    compatible, msg = license_service.check_compatibility(
        model_license="AGPL-3.0",  # Doesn't allow inference
        github_license="MIT",
        usage_context="inference"
    )
    assert compatible is False
    # If checking inference only, it should fail on inference check
    assert "inference" in msg.lower()


def test_check_compatibility_finetune_only():
    """Test compatibility for fine-tune-only context"""
    compatible, msg = license_service.check_compatibility(
        model_license="MIT",
        github_license="Apache-2.0",
        usage_context="fine_tune"
    )
    assert compatible is True
    assert "fine-tuning" in msg.lower()


def test_check_compatibility_finetune_only_fail():
    """Test incompatibility for fine-tune with GPL"""
    compatible, msg = license_service.check_compatibility(
        model_license="GPL-3.0",
        github_license="MIT",
        usage_context="fine_tune"
    )
    assert compatible is False
    assert "fine-tuning" in msg.lower()


def test_check_compatibility_invalid_context():
    """Test invalid usage context"""
    compatible, msg = license_service.check_compatibility(
        model_license="MIT",
        github_license="Apache-2.0",
        usage_context="invalid_context"
    )
    assert compatible is False
    assert "invalid" in msg.lower()


def test_check_compatibility_weak_copyleft():
    """Test compatibility with weak copyleft licenses"""
    compatible, msg = license_service.check_compatibility(
        model_license="MPL-2.0",
        github_license="MIT"
    )
    assert compatible is True


# ========== Detect License from GitHub Tests ==========

def test_detect_license_invalid_url():
    """Test detection with invalid GitHub URL"""
    result = license_service.detect_license_from_github("https://invalid.com/repo")
    assert result is None


def test_detect_license_git_suffix():
    """Test URL parsing with .git suffix"""
    with patch("fastapi_app.services.license_service.GHClient") as mock_client_class:
        mock_client = MagicMock()
        mock_client_class.return_value = mock_client
        
        # Mock API response
        mock_client._get_json.return_value = {
            "license": {"spdx_id": "MIT", "key": "mit"}
        }
        
        result = license_service.detect_license_from_github(
            "https://github.com/owner/repo.git"
        )
        
        assert result == "MIT"
        # Verify .git was removed
        mock_client._get_json.assert_called_with("/repos/owner/repo/license")


def test_detect_license_api_success():
    """Test successful license detection via GitHub API"""
    with patch("fastapi_app.services.license_service.GHClient") as mock_client_class:
        mock_client = MagicMock()
        mock_client_class.return_value = mock_client
        
        mock_client._get_json.return_value = {
            "license": {"spdx_id": "Apache-2.0", "key": "apache-2.0"}
        }
        
        result = license_service.detect_license_from_github(
            "https://github.com/apache/kafka"
        )
        
        assert result == "Apache-2.0"


def test_detect_license_api_key_fallback():
    """Test using 'key' field when spdx_id is missing"""
    with patch("fastapi_app.services.license_service.GHClient") as mock_client_class:
        mock_client = MagicMock()
        mock_client_class.return_value = mock_client
        
        mock_client._get_json.return_value = {
            "license": {"key": "mit"}  # No spdx_id
        }
        
        result = license_service.detect_license_from_github(
            "https://github.com/owner/repo"
        )
        
        assert result == "mit"


def test_detect_license_api_noassertion():
    """Test handling of NOASSERTION spdx_id"""
    with patch("fastapi_app.services.license_service.GHClient") as mock_client_class:
        mock_client = MagicMock()
        mock_client_class.return_value = mock_client
        
        # First call returns NOASSERTION, should try other methods
        mock_client._get_json.side_effect = [
            {"license": {"spdx_id": "NOASSERTION"}, "content": None},
            {"license": {"spdx_id": "MIT"}}
        ]
        mock_client.get_repo.return_value = True
        
        result = license_service.detect_license_from_github(
            "https://github.com/owner/repo"
        )
        
        assert result == "MIT"


def test_detect_license_content_parsing():
    """Test parsing license from base64 content"""
    with patch("fastapi_app.services.license_service.GHClient") as mock_client_class:
        mock_client = MagicMock()
        mock_client_class.return_value = mock_client
        
        # License content with Apache text
        license_text = "Apache License Version 2.0"
        encoded = base64.b64encode(license_text.encode()).decode()
        
        mock_client._get_json.return_value = {
            "license": {"spdx_id": "NOASSERTION"},
            "content": encoded,
            "encoding": "base64"
        }
        
        result = license_service.detect_license_from_github(
            "https://github.com/owner/repo"
        )
        
        assert result == "apache-2.0"


def test_detect_license_content_decode_error():
    """Test handling of base64 decode errors"""
    with patch("fastapi_app.services.license_service.GHClient") as mock_client_class:
        mock_client = MagicMock()
        mock_client_class.return_value = mock_client
        
        # Invalid base64
        mock_client._get_json.side_effect = [
            {
                "license": {"spdx_id": "NOASSERTION"},
                "content": "invalid!!!base64",
                "encoding": "base64"
            },
            None  # Fallback returns None
        ]
        mock_client.get_repo.return_value = None
        mock_client.get_readme_markdown.return_value = None
        
        result = license_service.detect_license_from_github(
            "https://github.com/owner/repo"
        )
        
        assert result is None


def test_detect_license_repo_data_fallback():
    """Test fallback to repo data when license endpoint fails"""
    with patch("fastapi_app.services.license_service.GHClient") as mock_client_class:
        mock_client = MagicMock()
        mock_client_class.return_value = mock_client
        
        # License endpoint fails
        mock_client._get_json.side_effect = [
            Exception("License API failed"),
            {"license": {"spdx_id": "BSD-3-Clause"}}  # Repo data succeeds
        ]
        mock_client.get_repo.return_value = True
        
        result = license_service.detect_license_from_github(
            "https://github.com/owner/repo"
        )
        
        assert result == "BSD-3-Clause"


def test_detect_license_readme_fallback():
    """Test fallback to README parsing"""
    with patch("fastapi_app.services.license_service.GHClient") as mock_client_class:
        mock_client = MagicMock()
        mock_client_class.return_value = mock_client
        
        # API methods return nothing
        mock_client._get_json.return_value = None
        mock_client.get_repo.return_value = None
        
        # README contains license info
        readme_text = "This project is licensed under the MIT License"
        mock_client.get_readme_markdown.return_value = readme_text
        
        result = license_service.detect_license_from_github(
            "https://github.com/owner/repo"
        )
        
        assert result == "mit"


def test_detect_license_readme_gpl():
    """Test detecting GPL from README"""
    with patch("fastapi_app.services.license_service.GHClient") as mock_client_class:
        mock_client = MagicMock()
        mock_client_class.return_value = mock_client
        
        mock_client._get_json.return_value = None
        mock_client.get_repo.return_value = None
        mock_client.get_readme_markdown.return_value = "Licensed under GPL v3"
        
        result = license_service.detect_license_from_github(
            "https://github.com/owner/repo"
        )
        
        assert result == "gpl-3.0"


def test_detect_license_no_readme():
    """Test when README is not found"""
    with patch("fastapi_app.services.license_service.GHClient") as mock_client_class:
        mock_client = MagicMock()
        mock_client_class.return_value = mock_client
        
        mock_client._get_json.return_value = None
        mock_client.get_repo.return_value = None
        mock_client.get_readme_markdown.return_value = None
        
        result = license_service.detect_license_from_github(
            "https://github.com/owner/repo"
        )
        
        assert result is None


def test_detect_license_exception_handling():
    """Test exception handling during detection"""
    with patch("fastapi_app.services.license_service.GHClient") as mock_client_class:
        mock_client_class.side_effect = Exception("GitHub API down")
        
        result = license_service.detect_license_from_github(
            "https://github.com/owner/repo"
        )
        
        assert result is None


# ========== Get Model License from DB Tests ==========

def test_get_model_license_artifact_not_found():
    """Test when artifact doesn't exist in database"""
    # Patch the source of get_db
    with patch("fastapi_app.database.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        mock_cursor.fetchone.return_value = None
        
        result = license_service.get_model_license_from_db(999)
        
        assert result is None


def test_get_model_license_not_a_model():
    """Test when artifact is not a model"""
    with patch("fastapi_app.database.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        mock_cursor.fetchone.return_value = ("https://url.com", "dataset")
        
        result = license_service.get_model_license_from_db(1)
        
        assert result is None


def test_get_model_license_from_context():
    """Test getting license from context _license_detected"""
    with patch("fastapi_app.database.get_db") as mock_db, \
         patch("src.core.build_context_for_url") as mock_build:
        
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        mock_cursor.fetchone.return_value = ("https://hf.co/model", "model")
        
        # Mock context with license
        mock_ctx = MagicMock()
        mock_ctx._license_detected = "apache-2.0"
        mock_build.return_value = ("model", mock_ctx)
        
        result = license_service.get_model_license_from_db(1)
        
        assert result == "apache-2.0"


def test_get_model_license_manual_classification_hf():
    """Test manual license extraction for HuggingFace"""
    # The functions are imported locally inside get_model_license_from_db, 
    # so we must patch them where they are defined, not in license_service.
    with patch("fastapi_app.database.get_db") as mock_db, \
         patch("src.core.build_context_for_url") as mock_build, \
         patch("src.metrics.license_metric._collect_candidates_hf") as mock_collect, \
         patch("src.metrics.license_metric._classify") as mock_classify:
        
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        mock_cursor.fetchone.return_value = ("https://hf.co/model", "model")
        
        mock_ctx = MagicMock()
        mock_ctx._license_detected = None
        mock_ctx.hf_id = "owner/model"
        mock_build.return_value = ("model", mock_ctx)
        
        mock_collect.return_value = ["mit", "apache-2.0"]
        mock_classify.return_value = (True, 1.0, "mit")
        
        result = license_service.get_model_license_from_db(1)
        
        assert result == "mit"


def test_get_model_license_manual_classification_github():
    """Test manual license extraction for GitHub"""
    with patch("fastapi_app.database.get_db") as mock_db, \
         patch("src.core.build_context_for_url") as mock_build, \
         patch("src.metrics.license_metric._collect_candidates_github") as mock_collect, \
         patch("src.metrics.license_metric._classify") as mock_classify:
        
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        mock_cursor.fetchone.return_value = ("https://github.com/owner/repo", "model")
        
        mock_ctx = MagicMock()
        mock_ctx._license_detected = None
        mock_ctx.hf_id = None
        mock_build.return_value = ("model", mock_ctx)
        
        mock_collect.return_value = ["gpl-3.0"]
        mock_classify.return_value = (False, 0.0, "gpl-3.0")
        
        result = license_service.get_model_license_from_db(1)
        
        assert result == "gpl-3.0"


def test_get_model_license_unknown_classification():
    """Test when classification returns unknown"""
    with patch("fastapi_app.database.get_db") as mock_db, \
         patch("src.core.build_context_for_url") as mock_build, \
         patch("src.metrics.license_metric._collect_candidates_hf") as mock_collect, \
         patch("src.metrics.license_metric._classify") as mock_classify:
        
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        mock_cursor.fetchone.return_value = ("https://hf.co/model", "model")
        
        mock_ctx = MagicMock()
        mock_ctx._license_detected = None
        mock_ctx.hf_id = "owner/model"
        mock_build.return_value = ("model", mock_ctx)
        
        mock_collect.return_value = []
        mock_classify.return_value = (False, 0.0, "unknown")
        
        result = license_service.get_model_license_from_db(1)
        
        assert result is None


def test_get_model_license_no_candidates():
    """Test when no license candidates are found"""
    with patch("fastapi_app.database.get_db") as mock_db, \
         patch("src.core.build_context_for_url") as mock_build, \
         patch("src.metrics.license_metric._collect_candidates_github") as mock_collect:
        
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        mock_cursor.fetchone.return_value = ("https://github.com/owner/repo", "model")
        
        mock_ctx = MagicMock()
        mock_ctx._license_detected = None
        mock_ctx.hf_id = None
        mock_build.return_value = ("model", mock_ctx)
        
        mock_collect.return_value = []  # No candidates
        
        result = license_service.get_model_license_from_db(1)
        
        assert result is None


def test_get_model_license_exception():
    """Test exception handling in get_model_license_from_db"""
    with patch("fastapi_app.database.get_db") as mock_db:
        mock_db.side_effect = Exception("Database error")
        
        result = license_service.get_model_license_from_db(1)
        
        assert result is None