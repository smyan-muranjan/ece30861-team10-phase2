"""Ramp Up Time Metric - evaluates ease of developer onboarding."""

from __future__ import annotations

import logging
import re

from src.api.llm_analyzer import get_llm_analyzer
from src.repo_context import RepoContext

from .base_metric import BaseMetric

logger = logging.getLogger(__name__)


class RampUpTimeMetric(BaseMetric):
    def __init__(self, weight: float = 0.08):
        super().__init__(name="RampUpTime", weight=weight)
        self.use_ai = True

    def evaluate(self, repo_context: dict) -> float:
        if not isinstance(repo_context, dict):
            return 0.0

        ctx_obj = repo_context.get("_ctx_obj")
        if not isinstance(ctx_obj, RepoContext):
            return 0.0

        # Check for linked GitHub
        linked_code = getattr(ctx_obj, "linked_code", [])
        if linked_code:
            for code_ctx in linked_code:
                if hasattr(code_ctx, "readme_text"):
                    logger.info("RampUpTime: Using linked GitHub context")
                    return self._evaluate_documentation(code_ctx, repo_context)

        # Direct evaluation
        return self._evaluate_documentation(ctx_obj, repo_context)

    def _evaluate_documentation(self, ctx: RepoContext, repo_context: dict) -> float:
        """Evaluate documentation quality for ramp-up using AI + heuristics."""
        readme = getattr(ctx, "readme_text", "") or ""
        card_data = getattr(ctx, "card_data", {}) or {}
        
        # Safely convert card_data to string
        try:
            card_data_str = str(card_data) if card_data else ""
        except Exception as e:
            logger.warning(f"RampUpTime: Failed to convert card_data to string: {e}")
            card_data_str = ""

        combined_docs = readme + "\n" + card_data_str

        if not combined_docs.strip() or combined_docs.strip() == "{}":
            return 0.0

        # Try AI-enhanced analysis first
        if self.use_ai:
            try:
                ai_score = self._evaluate_with_ai(readme, card_data_str, repo_context)
                if ai_score >= 0.0:
                    return ai_score
            except Exception as e:
                logger.warning(f"RampUpTime: AI analysis exception: {e}")

        # Fallback to rule-based heuristics
        logger.info("RampUpTime: Using rule-based fallback")
        return self._evaluate_heuristic(readme, card_data_str, repo_context)

    def _evaluate_with_ai(
        self, readme: str, docs: str, repo_context: dict
    ) -> float:
        """Evaluate using LLM analyzer."""
        try:
            analyzer = get_llm_analyzer()
            score, details = analyzer.analyze_ramp_up_time(readme, docs)

            if score >= 0.0:
                logger.info(f"RampUpTime: AI analysis successful, score={score:.3f}")
                repo_context["_rampuptime_details"] = {
                    "type": "ai_analysis",
                    "score": score,
                    **details,
                }
                return score

        except Exception as e:
            logger.warning(f"RampUpTime: AI analysis failed: {e}")

        return -1.0

    def _evaluate_heuristic(
        self, readme: str, card_data_str: str, repo_context: dict
    ) -> float:
        """Rule-based heuristic evaluation."""
        doc_content = readme + card_data_str
        doc_lower = doc_content.lower()

        rampup_indicators = {
            "installation": False,
            "quickstart": False,
            "examples": False,
            "api_docs": False,
            "tutorial": False,
            "usage": False,
            "requirements": False,
            "citation": False,
        }

        # Check for various indicators
        if re.search(
            r"install|setup|pip\s+install|requirements|dependencies|conda\s+install",
            doc_lower,
        ):
            rampup_indicators["installation"] = True

        if re.search(
            r"quickstart|getting\s+started|quick\s+start|first\s+steps", doc_lower
        ):
            rampup_indicators["quickstart"] = True

        if re.search(r"example|demo|sample|illustration", doc_lower):
            rampup_indicators["examples"] = True

        if re.search(r"\bapi\b|reference|documentation|docs", doc_lower):
            rampup_indicators["api_docs"] = True

        if re.search(r"tutorial|guide|walkthrough|how\s+to", doc_lower):
            rampup_indicators["tutorial"] = True

        if re.search(r"usage|using|how\s+to\s+use", doc_lower):
            rampup_indicators["usage"] = True

        if re.search(
            r"requirements\.txt|setup\.py|pyproject\.toml|package\.json", doc_lower
        ):
            rampup_indicators["requirements"] = True

        if re.search(r"citation|cite|bibtex|arxiv|paper", doc_lower):
            rampup_indicators["citation"] = True

        # Code examples boost
        has_code_blocks = "```" in doc_content
        has_imports = re.search(r"\bimport\s+\w+|\bfrom\s+\w+", doc_content)
        has_code = bool(has_code_blocks or has_imports)

        # Calculate score
        indicator_count = sum(rampup_indicators.values())
        base_score = indicator_count * 0.10  # Each indicator worth 0.10

        if has_code:
            base_score += 0.15  # Big bonus for code examples

        # README length bonus
        readme_len = len(readme)
        if readme_len > 10000:
            base_score += 0.10
        elif readme_len > 5000:
            base_score += 0.07
        elif readme_len > 2000:
            base_score += 0.05

        # Bonus for well-structured docs
        header_count = len(re.findall(r"^#+\s+", doc_content, re.MULTILINE))
        if header_count > 10:
            base_score += 0.05
        elif header_count > 5:
            base_score += 0.03

        score = min(1.0, base_score)

        repo_context["_rampuptime_details"] = {
            "type": "heuristic_analysis",
            "indicators": rampup_indicators,
            "indicator_count": indicator_count,
            "has_code_examples": has_code,
            "readme_length": readme_len,
            "header_count": header_count,
        }

        return score

    def get_description(self) -> str:
        return (
            "Evaluates ease of onboarding through AI analysis of documentation quality"
        )
