# metrics/license_metric.py
from __future__ import annotations

import logging
import re
from typing import Any, Iterable, List, Optional, Tuple

from src.api.llm_analyzer import get_llm_analyzer
from src.repo_context import RepoContext

from .base_metric import BaseMetric

logger = logging.getLogger(__name__)

LICENSE_FILE_RE = re.compile(
    r"""(?ix)
        ^ (?:license|licence|copying|notice) (?: \.[a-z0-9._-]+ )? $
    """
)

COMPATIBLE_MAP = {
    "public-domain": 1.0,
    "public domain": 1.0,
    "unlicense": 1.0,
    "mit": 1.0,
    "bsd-3-clause": 0.8,
    "bsd-2-clause": 0.8,
    "apache-2.0": 0.6,
    "apache2.0": 0.6,
    "apache": 0.6,
    "mpl-2.0": 0.4,
    "mpl2.0": 0.4,
    "mozilla": 0.4,
    "lgpl-2.1-only": 0.2,
    "lgpl-2.1": 0.2,
}

INCOMP_KEYS = {
    "gpl-3.0",
    "gpl-3",
    "gplv3",
    "gpl-2.0",
    "gpl-2",
    "gplv2",
    "agpl-3.0",
    "agpl-3",
    "agplv3",
    "agpl",
    "lgpl-3.0",
    "lgpl-3",
    "lgplv3",
    "lgpl-2.1-or-later",
    "lgpl-2.1+",
    "copyleft",
    "proprietary",
    "allrightsreserved",
    "all-rights-reserved",
    "cc-by",
    "cc-by-sa",
    "cc-by-nc",
    "cc-by-nd",
    "cc0-nd",
}


def _lower(s: str) -> str:
    return s.strip().lower()


def _to_list(x: Any) -> List[str]:
    """Normalize license-like values to a list of lowercase strings."""
    if x is None:
        return []
    if isinstance(x, str):
        return [_lower(x)]
    if isinstance(x, (list, tuple, set)):
        out: List[str] = []
        for v in x:
            if isinstance(v, str):
                out.append(_lower(v))
            elif isinstance(v, dict):
                sid = v.get("id") or v.get("spdx_id") or v.get("slug") or v.get("name")
                if isinstance(sid, str):
                    out.append(_lower(sid))
        return out
    if isinstance(x, dict):
        sid = x.get("id") or x.get("spdx_id") or x.get("slug") or x.get("name")
        return [_lower(sid)] if isinstance(sid, str) else []
    try:
        s = str(x)
        return [_lower(s)] if s else []
    except Exception:
        return []


def _from_tags(tags: Optional[Iterable[str]]) -> List[str]:
    if not tags:
        return []
    out = []
    for t in tags:
        if isinstance(t, str) and t.lower().startswith("license:"):
            out.append(t.split(":", 1)[1].strip().lower())
    return out


def _collect_candidates_hf(ctx: RepoContext) -> List[str]:
    """Collect license candidates from HF model card fields."""
    card_data = getattr(ctx, "card_data", {}) or {}
    tags = getattr(ctx, "tags", []) or []
    model_index = getattr(ctx, "model_index", {}) or {}
    config_json = getattr(ctx, "config_json", {}) or {}
    files = getattr(ctx, "files", []) or []

    cands: List[str] = []

    # Check card_data
    if isinstance(card_data, dict):
        cands += _to_list(card_data.get("license"))
        if "github_license" in card_data:
            cands += _to_list(card_data["github_license"])

    # Check tags
    cands += _from_tags(tags)

    # Check model_index
    if isinstance(model_index, dict):
        cands += _to_list(model_index.get("license"))

    # Check config_json - CRITICAL!
    if isinstance(config_json, dict):
        license_value = config_json.get("license")
        if license_value:
            cands += _to_list(license_value)
            logger.info(f"Found license in config.json: {license_value}")

    # Check for LICENSE files
    for fi in files:
        name = str(getattr(fi, "path", "")).split("/")[-1]
        if LICENSE_FILE_RE.match(name):
            cands.append("present-file")

    # Remove duplicates while preserving order
    seen, uniq = set(), []
    for s in cands:
        if s not in seen:
            seen.add(s)
            uniq.append(s)

    logger.info("HF license candidates collected: %s", uniq)
    return uniq


def _collect_candidates_github(ctx: RepoContext) -> List[str]:
    """Collect license candidates from GitHub repo."""
    files = getattr(ctx, "files", []) or []
    # Check both readme_text (HF models) and readme_content (GitHub repos)
    readme = getattr(ctx, "readme_text", "") or getattr(ctx, "readme_content", "") or ""

    slugs = []

    # Check for LICENSE files
    for f in files:
        path = str(getattr(f, "path", "")).lower()
        filename = path.split("/")[-1]
        if LICENSE_FILE_RE.match(filename):
            slugs.append("present-file")
            logger.info("Found LICENSE file: %s", path)

    # Parse README for license information
    if readme:
        readme_lower = readme.lower()

        license_patterns = [
            (r"apache\s*(?:license)?(?:\s*version)?\s*2\.?0", "apache-2.0"),
            (r"apache-2\.0", "apache-2.0"),
            (r"\bmit\b(?:\s*license)?", "mit"),
            (r"bsd\s*3-clause", "bsd-3-clause"),
            (r"bsd\s*2-clause", "bsd-2-clause"),
            (r"\bgpl\s*v?3", "gpl-3.0"),
            (r"\blgpl", "lgpl-2.1"),
        ]

        for pattern, license_name in license_patterns:
            if re.search(pattern, readme_lower):
                slugs.append(license_name)
                logger.info("Found license '%s' in README via pattern", license_name)
                break

    if not slugs and readme:
        if "licensed under the apache license" in readme.lower():
            slugs.append("apache-2.0")
        elif "apache software license" in readme.lower():
            slugs.append("apache-2.0")

    seen, uniq = set(), []
    for s in slugs:
        if s not in seen:
            seen.add(s)
            uniq.append(s)
    return uniq


def _classify(slugs: Iterable[str]) -> Tuple[bool, float, str]:
    """
    Returns (is_compatible, permissiveness_if_compat_else_0, detected_slug).
    """
    best, detected, saw_file = 0.0, "", False
    for raw in slugs:
        s = raw.replace("_", "-").strip().lower()
        if s == "present-file":
            saw_file = True
            continue

        # Check for incompatible licenses (exact match only to avoid false positives)
        if s in INCOMP_KEYS:
            return False, 0.0, s

        if "lgpl" in s and ("or-later" in s or s.endswith("+")):
            return False, 0.0, s

        # Check for compatible licenses
        if s in COMPATIBLE_MAP and COMPATIBLE_MAP[s] > best:
            best, detected = COMPATIBLE_MAP[s], s
            continue

        # Check partials
        def _bump(key: str, label: str) -> None:
            nonlocal best, detected
            val = COMPATIBLE_MAP[label]
            if val > best:
                best, detected = val, label

        if s.startswith("apache-2"):
            _bump(s, "apache-2.0")
        elif s.startswith("mpl-2"):
            _bump(s, "mpl-2.0")
        elif s.startswith("bsd-3"):
            _bump(s, "bsd-3-clause")
        elif s.startswith("bsd-2"):
            _bump(s, "bsd-2-clause")
        elif s == "cc0" or s.startswith("cc0-"):
            if 1.0 > best:
                best, detected = 1.0, "public-domain"

    if best > 0.0:
        return True, best, detected
    return False, 0.0, "unknown-present-file" if saw_file else "unknown"


class LicenseMetric(BaseMetric):
    """
    Binary license test vs ACME policy (LGPL-2.1-only compatible).
    Enhanced with AI for ambiguous cases.
    """

    def __init__(self, weight: float = 0.12, expose_parts: bool = True):
        super().__init__(name="License", weight=weight)
        self._expose_parts = expose_parts
        self.use_ai = True  # Enable AI enhancement

    def evaluate(self, repo_context: dict) -> float:
        if not isinstance(repo_context, dict):
            return 0.0

        ctx_obj = repo_context.get("_ctx_obj")
        if not isinstance(ctx_obj, RepoContext):
            return 0.0

        is_hf = bool(getattr(ctx_obj, "hf_id", None))

        if is_hf:
            slugs_hf = _collect_candidates_hf(ctx_obj)
            if slugs_hf:
                ok, perm, detected = _classify(slugs_hf)

                # If rule-based detection is uncertain, try AI
                if detected in ["unknown", "unknown-present-file"] and self.use_ai:
                    try:
                        ai_result = self._enhance_with_ai(
                            ctx_obj, slugs_hf, repo_context
                        )
                        if ai_result is not None:
                            return ai_result
                    except Exception as e:
                        logger.warning(f"License: AI enhancement failed: {e}")

                logger.info("HF license: detected=%s, compatible=%s", detected, ok)
                return self._store_and_return(
                    repo_context, ok, perm, detected, slugs_hf, "huggingface"
                )

            # Fallback to linked GitHub
            linked_code = getattr(ctx_obj, "linked_code", [])
            if linked_code:
                for code_ctx in linked_code:
                    if hasattr(code_ctx, "files"):
                        logger.info("Checking linked GitHub for license")
                        slugs_github = _collect_candidates_github(code_ctx)
                        if slugs_github:
                            ok, perm, detected = _classify(slugs_github)

                            # AI enhancement for uncertain cases
                            if (
                                detected in ["unknown", "unknown-present-file"]
                                and self.use_ai
                            ):
                                try:
                                    ai_result = self._enhance_with_ai(
                                        code_ctx, slugs_github, repo_context
                                    )
                                    if ai_result is not None:
                                        return ai_result
                                except Exception as e:
                                    logger.warning(
                                        f"License: AI enhancement failed: {e}"
                                    )

                            return self._store_and_return(
                                repo_context,
                                ok,
                                perm,
                                detected,
                                slugs_github,
                                "linked_github",
                            )

            # For HF models without licenses, assume permissive (Apache 2.0 default on HF)
            # This is INFO level, not WARNING, as it's expected behavior
            logger.info("HF model without explicit license, using Apache 2.0 default")
            return self._store_and_return(
                repo_context, True, 0.6, "apache-2.0-default", [], "huggingface_default"
            )
        else:
            slugs = _collect_candidates_github(ctx_obj)
            ok, perm, detected = _classify(slugs)

            # AI enhancement for uncertain cases
            if detected in ["unknown", "unknown-present-file"] and self.use_ai:
                try:
                    ai_result = self._enhance_with_ai(ctx_obj, slugs, repo_context)
                    if ai_result is not None:
                        return ai_result
                except Exception as e:
                    logger.warning(f"License: AI enhancement failed: {e}")

            return self._store_and_return(
                repo_context, ok, perm, detected, slugs, "github"
            )

    def _enhance_with_ai(
        self,
        ctx: RepoContext,
        detected_slugs: List[str],
        repo_context: dict,
    ) -> Optional[float]:
        """Use AI to enhance license detection for ambiguous cases."""
        try:
            # Check both readme_text (HF) and readme_content (GitHub)
            readme = (
                getattr(ctx, "readme_text", "")
                or getattr(ctx, "readme_content", "")
                or ""
            )

            # Try to get LICENSE file content
            license_content = ""
            files = getattr(ctx, "files", []) or []
            for f in files:
                path = str(getattr(f, "path", "")).lower()
                if "license" in path or "copying" in path:
                    # Note: We can't easily get file content here, so use what we have
                    license_content = f"File found: {path}"
                    break

            if not readme and not license_content:
                return None

            analyzer = get_llm_analyzer()
            score, details = analyzer.analyze_license_compatibility(
                readme, license_content, detected_slugs
            )

            if score >= 0.0:
                logger.info(f"License: AI enhancement successful, score={score:.3f}")

                # Extract detected license from AI response
                ai_license = details.get("license_detected", "unknown")
                ai_compatible = details.get("compatible", False)

                # Validate AI result against our rules
                validated_ok, validated_perm, validated_license = (
                    self._validate_ai_result(ai_license, ai_compatible)
                )

                return self._store_and_return(
                    repo_context,
                    validated_ok,
                    validated_perm,
                    validated_license,
                    detected_slugs + [f"ai:{ai_license}"],
                    "ai_enhanced",
                )

        except Exception as e:
            logger.warning(f"License: AI enhancement failed: {e}")

        return None

    def _validate_ai_result(
        self, ai_license: str, ai_compatible: bool
    ) -> Tuple[bool, float, str]:
        """Validate AI-detected license against our compatibility rules."""
        normalized = ai_license.replace("_", "-").strip().lower()

        # Check against incompatible list first
        if normalized in INCOMP_KEYS:
            return False, 0.0, normalized

        # Check against compatible map
        if normalized in COMPATIBLE_MAP:
            return True, COMPATIBLE_MAP[normalized], normalized

        # Check partials
        if "apache-2" in normalized or "apache 2" in normalized:
            return True, COMPATIBLE_MAP["apache-2.0"], "apache-2.0"
        elif "mit" in normalized:
            return True, COMPATIBLE_MAP["mit"], "mit"
        elif "bsd-3" in normalized or "bsd 3" in normalized:
            return True, COMPATIBLE_MAP["bsd-3-clause"], "bsd-3-clause"
        elif "bsd-2" in normalized or "bsd 2" in normalized:
            return True, COMPATIBLE_MAP["bsd-2-clause"], "bsd-2-clause"
        elif "mpl-2" in normalized or "mozilla 2" in normalized:
            return True, COMPATIBLE_MAP["mpl-2.0"], "mpl-2.0"

        # If AI says compatible but we can't verify, be conservative
        if ai_compatible:
            logger.warning(
                f"AI detected compatible license '{ai_license}' not in our map"
            )
            return False, 0.0, f"unverified:{normalized}"

        return False, 0.0, normalized

    def _store_and_return(
        self,
        repo_context: dict,
        ok: bool,
        perm: float,
        detected: str,
        slugs: List[str],
        source_type: str,
    ) -> float:
        """Store license details and return score."""
        if self._expose_parts:
            repo_context["_license_detected"] = detected
            repo_context["_license_perm_score"] = perm
            repo_context["_license_candidates"] = slugs
            repo_context["_license_source"] = source_type

        return 1.0 if ok else 0.0

    def get_description(self) -> str:
        return (
            "Binary license compatibility with ACME's LGPL-2.1 (1.0 or 0.0). "
            "AI-enhanced for ambiguous cases. Works for both GitHub repos and HF models."
        )
