"""
License Compatibility Service
Implements license compatibility checks for models and code/datasets.

Based on ModelGo concepts:
- Assess whether a GitHub project's license is compatible with a model's license
- Consider usage context: fine-tuning + inference/generation
"""

import logging
import os
import re
import sys
from typing import Optional, Tuple

from src.api.gh_client import GHClient

# Add project root to path for imports
project_root = os.path.join(os.path.dirname(__file__), "..", "..")
sys.path.insert(0, project_root)
sys.path.insert(0, os.path.join(project_root, "src"))

logger = logging.getLogger(__name__)


# License compatibility mapping for fine-tuning and inference
# Format: {license_slug: (permissiveness_score, can_fine_tune, can_inference)}
# Based on common license interpretations and ModelGo concepts

LICENSE_PROPERTIES = {
    # Public domain / Highly permissive (1.0)
    "public-domain": (1.0, True, True),
    "public domain": (1.0, True, True),
    "unlicense": (1.0, True, True),
    "cc0-1.0": (1.0, True, True),
    "cc0": (1.0, True, True),
    # Permissive licenses (0.8-1.0)
    "mit": (1.0, True, True),
    "bsd-3-clause": (0.9, True, True),
    "bsd-2-clause": (0.9, True, True),
    "bsd": (0.9, True, True),
    "apache-2.0": (0.8, True, True),
    "apache2.0": (0.8, True, True),
    "apache": (0.8, True, True),
    # Weak copyleft (0.4-0.6)
    "mpl-2.0": (0.5, True, True),
    "mpl2.0": (0.5, True, True),
    "mozilla": (0.5, True, True),
    "lgpl-2.1": (0.4, True, True),
    "lgpl-2.1-only": (0.4, True, True),
    # Strong copyleft - INCOMPATIBLE for fine-tuning (0.0)
    "gpl-3.0": (0.0, False, True),  # Can use for inference, not fine-tuning
    "gpl-3": (0.0, False, True),
    "gplv3": (0.0, False, True),
    "gpl-2.0": (0.0, False, True),
    "gpl-2": (0.0, False, True),
    "gplv2": (0.0, False, True),
    "agpl-3.0": (0.0, False, False),  # AGPL is incompatible even for inference
    "agpl-3": (0.0, False, False),
    "agplv3": (0.0, False, False),
    "agpl": (0.0, False, False),
    "lgpl-3.0": (0.0, False, True),
    "lgpl-3": (0.0, False, True),
    # Proprietary / Restrictive
    "proprietary": (0.0, False, False),
    "allrightsreserved": (0.0, False, False),
    "all-rights-reserved": (0.0, False, False),
    # Creative Commons - varies by type
    "cc-by-4.0": (0.7, True, True),  # Attribution required but permissive
    "cc-by": (0.7, True, True),
    "cc-by-sa-4.0": (0.3, False, True),  # ShareAlike - copyleft-like
    "cc-by-sa": (0.3, False, True),
    "cc-by-nc": (0.2, False, True),  # NonCommercial - restricted
    "cc-by-nc-sa": (0.1, False, False),  # NC + SA - very restricted
    "cc-by-nd": (0.1, False, True),  # NoDerivatives - can't modify
    "cc-by-nd": (0.1, False, True),  # NoDerivatives - can't modify
}

# Common license patterns for detection
LICENSE_PATTERNS = [
    (r"apache\s*(?:license)?(?:\s*version)?\s*2\.?0", "apache-2.0"),
    (r"apache-2\.0", "apache-2.0"),
    (r"\bmit\b(?:\s*license)?", "mit"),
    (r"bsd\s*3-clause", "bsd-3-clause"),
    (r"bsd\s*2-clause", "bsd-2-clause"),
    (r"gnu\s*general\s*public\s*license\s*(?:version)?\s*2", "gpl-2.0"),
    (r"\bgpl\s*v?2", "gpl-2.0"),
    (r"\bgpl\s*v?3", "gpl-3.0"),
    (r"\blgpl", "lgpl-2.1"),
    (r"cc0-1\.0", "cc0-1.0"),
    (r"mpl-2\.0", "mpl-2.0"),
]


def normalize_license(license_str: str) -> str:
    """Normalize license string to canonical form"""
    if not license_str:
        return "unknown"

    normalized = license_str.strip().lower()
    normalized = normalized.replace("_", "-")
    normalized = normalized.replace(" ", "-")

    # Handle common variations
    if normalized.startswith("apache-2"):
        return "apache-2.0"
    elif normalized.startswith("apache"):
        return "apache-2.0"
    elif normalized.startswith("mpl-2"):
        return "mpl-2.0"
    elif normalized.startswith("bsd-3"):
        return "bsd-3-clause"
    elif normalized.startswith("bsd-2"):
        return "bsd-2-clause"
    elif normalized == "bsd":
        return "bsd-3-clause"

    return normalized


def get_license_properties(license_slug: str) -> Tuple[float, bool, bool]:
    """
    Get license properties: (permissiveness, can_fine_tune, can_inference)

    Returns:
        (permissiveness_score, can_fine_tune, can_inference)
        Unknown licenses return (0.0, False, False) - conservative
    """
    normalized = normalize_license(license_slug)

    if normalized in LICENSE_PROPERTIES:
        return LICENSE_PROPERTIES[normalized]

    # Check for partial matches
    for key in LICENSE_PROPERTIES:
        if key in normalized or normalized in key:
            return LICENSE_PROPERTIES[key]

    # Unknown license - conservative approach
    logger.warning(f"Unknown license: {license_slug} (normalized: {normalized})")
    return (0.0, False, False)


def check_compatibility(
    model_license: str,
    github_license: str,
    usage_context: str = "fine_tune_and_inference",
) -> Tuple[bool, str]:
    """
    Check if GitHub project license is compatible with model license for given usage.

    Args:
        model_license: License detected from the model
        github_license: License from GitHub project
        usage_context: "fine_tune", "inference", or "fine_tune_and_inference"

    Returns:
        Tuple of (is_compatible, explanation)
    """
    # Normalize licenses
    model_lic = normalize_license(model_license)
    github_lic = normalize_license(github_license)

    logger.info(
        f"Checking compatibility: model={model_lic}, github={github_lic}, context={usage_context}"
    )

    # Get properties
    model_perm, model_can_ft, model_can_inf = get_license_properties(model_lic)
    github_perm, github_can_ft, github_can_inf = get_license_properties(github_lic)

    # If either license is unknown, be conservative
    if model_lic == "unknown" or github_lic == "unknown":
        unknown_item = "model" if model_lic == "unknown" else "GitHub project"
        return (
            False,
            f"Cannot determine compatibility: {unknown_item} license is unknown",
        )

    # For fine-tuning + inference (the default context from spec)
    if usage_context == "fine_tune_and_inference":
        # Both must allow fine-tuning and inference
        if not model_can_ft or not github_can_ft:
            blocker = "model" if not model_can_ft else "GitHub project"
            return (
                False,
                f"Incompatible: {blocker} license "
                f"({model_lic if not model_can_ft else github_lic}) "
                "does not permit fine-tuning",
            )

        if not model_can_inf or not github_can_inf:
            blocker = "model" if not model_can_inf else "GitHub project"
            return (
                False,
                f"Incompatible: {blocker} license "
                f"({model_lic if not model_can_inf else github_lic}) "
                "does not permit inference",
            )

        # Check for copyleft conflicts
        # If model is copyleft (GPL, AGPL), GitHub code must be compatible
        if model_lic.startswith("gpl") or model_lic.startswith("agpl"):
            # GitHub must be compatible with copyleft
            if github_perm < 0.4:  # Only weak copyleft or permissive are compatible
                return (
                    False,
                    f"Incompatible: Model has copyleft license ({model_lic}), "
                    f"GitHub project license ({github_lic}) is not compatible",
                )

        # If GitHub is copyleft, model must be compatible
        if github_lic.startswith("gpl") or github_lic.startswith("agpl"):
            if model_perm < 0.4:
                return (
                    False,
                    f"Incompatible: GitHub project has copyleft license "
                    f"({github_lic}), model license ({model_lic}) is not compatible",
                )

        return (
            True,
            f"Compatible: Both licenses permit fine-tuning and inference "
            f"(model: {model_lic}, github: {github_lic})",
        )

    # For inference only
    elif usage_context == "inference":
        if not model_can_inf or not github_can_inf:
            blocker = "model" if not model_can_inf else "GitHub project"
            return False, f"Incompatible: {blocker} license does not permit inference"
        return (
            True,
            f"Compatible for inference (model: {model_lic}, github: {github_lic})",
        )

    # For fine-tuning only
    elif usage_context == "fine_tune":
        if not model_can_ft or not github_can_ft:
            blocker = "model" if not model_can_ft else "GitHub project"
            return False, f"Incompatible: {blocker} license does not permit fine-tuning"
        return (
            True,
            f"Compatible for fine-tuning (model: {model_lic}, github: {github_lic})",
        )

    return False, f"Invalid usage context: {usage_context}"


def detect_license_from_github(github_url: str) -> Optional[str]:
    """
    Detect license from a GitHub repository URL

    Args:
        github_url: GitHub repository URL (e.g., https://github.com/google-research/bert)

    Returns:
        License slug or None if not found
    """
    # Parse GitHub URL
    github_pattern = r"https?://github\.com/([-.\w]+)/([-.\w]+)"
    match = re.match(github_pattern, github_url, re.IGNORECASE)

    if not match:
        logger.error(f"Invalid GitHub URL format: {github_url}")
        return None

    owner, repo = match.group(1), match.group(2)

    # Remove .git suffix if present
    if repo.endswith(".git"):
        repo = repo[:-4]

    logger.info(f"Detecting license for GitHub repo: {owner}/{repo}")

    try:
        # Use existing GitHub client
        gh_client = GHClient()

        # Method 1: Try GitHub API license endpoint
        try:
            license_data = gh_client._get_json(f"/repos/{owner}/{repo}/license")
            if license_data and isinstance(license_data, dict):
                license_info = license_data.get("license")
                if license_info and isinstance(license_info, dict):
                    spdx_id = license_info.get("spdx_id") or license_info.get("key")
                    if spdx_id and spdx_id != "NOASSERTION":
                        logger.info(f"Found license via API: {spdx_id}")
                        return spdx_id

                # Fallback: Check content if spdx_id is missing or NOASSERTION
                content = license_data.get("content")
                encoding = license_data.get("encoding")
                if content and encoding == "base64":
                    import base64

                    try:
                        decoded_content = (
                            base64.b64decode(content).decode("utf-8").lower()
                        )
                        for pattern, license_name in LICENSE_PATTERNS:
                            if re.search(pattern, decoded_content):
                                logger.info(
                                    f"Found license '{license_name}' in license file content"
                                )
                                return license_name
                    except Exception as e:
                        logger.debug(f"Failed to decode license content: {e}")

        except Exception as e:
            logger.debug(f"GitHub license API failed: {e}")

        # Method 2: Check repo info for license field
        repo_info = gh_client.get_repo(owner, repo)
        if repo_info:
            try:
                # Get full repo data
                repo_data = gh_client._get_json(f"/repos/{owner}/{repo}")
                if repo_data and isinstance(repo_data, dict):
                    license_info = repo_data.get("license")
                    if license_info and isinstance(license_info, dict):
                        spdx_id = license_info.get("spdx_id") or license_info.get("key")
                        if spdx_id and spdx_id != "NOASSERTION":
                            logger.info(f"Found license in repo data: {spdx_id}")
                            return spdx_id
            except Exception as e:
                logger.debug(f"Failed to get repo data: {e}")

        # Method 3: Parse README for license info
        logger.info(f"Checking README for {owner}/{repo}")
        readme = gh_client.get_readme_markdown(owner, repo)
        if readme:
            readme_lower = readme.lower()

            for pattern, license_name in LICENSE_PATTERNS:
                if re.search(pattern, readme_lower):
                    logger.info(f"Found license '{license_name}' in README")
                    return license_name
        else:
            logger.info(f"No README found for {owner}/{repo}")

        logger.warning(f"No license detected for {owner}/{repo}")
        return None

    except Exception as e:
        logger.error(f"Failed to detect license from GitHub: {e}", exc_info=True)
        return None


def get_model_license_from_db(artifact_id: int) -> Optional[str]:
    """
    Get license information for a model from database

    The license was detected during rating and stored in repo context.
    We need to retrieve it from the ratings or re-evaluate.

    Args:
        artifact_id: Database ID of the artifact

    Returns:
        License slug or None if not found
    """
    from ..database import get_db

    try:
        # Check if we have license info stored
        with get_db() as conn:
            cursor = conn.cursor()

            # Get artifact URL and type
            cursor.execute(
                """
                SELECT url, type FROM artifacts WHERE id = ?
            """,
                (artifact_id,),
            )
            row = cursor.fetchone()

            if not row:
                logger.error(f"Artifact {artifact_id} not found")
                return None

            url, artifact_type = row[0], row[1]

            if artifact_type != "model":
                logger.error(
                    f"Artifact {artifact_id} is not a model (type: {artifact_type})"
                )
                return None

        # Need to extract license from the artifact
        # Build context and extract license info
        logger.info(f"Extracting license for model {artifact_id} from URL: {url}")

        from src.core import build_context_for_url

        category, ctx = build_context_for_url(url)

        # Check if context has license information
        # The license metric stores this in repo_context["_license_detected"]
        license_detected = getattr(ctx, "_license_detected", None)

        if license_detected:
            logger.info(f"Found license in context: {license_detected}")
            return license_detected

        # Try to extract license manually using the same logic as license_metric
        from src.metrics.license_metric import (
            _classify,
            _collect_candidates_github,
            _collect_candidates_hf,
        )

        is_hf = bool(getattr(ctx, "hf_id", None))

        if is_hf:
            slugs = _collect_candidates_hf(ctx)
        else:
            slugs = _collect_candidates_github(ctx)

        if slugs:
            ok, perm, detected = _classify(slugs)
            logger.info(
                f"Classified license: {detected} (compatible={ok}, perm={perm})"
            )
            return detected if detected != "unknown" else None

        logger.warning(f"No license found for model {artifact_id}")
        return None

    except Exception as e:
        logger.error(f"Failed to get model license: {e}", exc_info=True)
        return None
