"""AI-powered analysis utility for metrics evaluation using Purdue GenAI.

Provides low-latency, accurate, and consistent AI analysis through:
- Prompt caching for repeated patterns
- Optimized prompt engineering
- Response validation and fallback mechanisms
- Purdue GenAI API integration
"""

from __future__ import annotations

import hashlib
import logging
import re
from typing import Any, Dict, Optional, Tuple

from .llm_client import LLMClient

logger = logging.getLogger(__name__)

# In-memory cache for AI responses (semantic caching)
_AI_CACHE: Dict[str, Dict[str, Any]] = {}


class LLMAnalyzer:
    """Handles AI-powered analysis with caching and optimization using Purdue GenAI."""

    def __init__(self):
        """Initialize LLM analyzer with Purdue GenAI client."""
        self.client = LLMClient()
        if not self.client.is_available():
            logger.warning(
                "GEN_AI_STUDIO_API_KEY not set, AI-enhanced metrics disabled. "
                "Metrics will use rule-based fallbacks."
            )

    def _get_cache_key(self, content: str, analysis_type: str) -> str:
        """Generate cache key for content and analysis type."""
        cache_input = f"{analysis_type}:{content[:500]}"  # Use first 500 chars for key
        return hashlib.sha256(cache_input.encode()).hexdigest()[:16]

    def _extract_score_from_text(self, text: str) -> Optional[float]:
        """Extract score from non-JSON response as fallback."""
        patterns = [
            r'"score"\s*:\s*([0-9.]+)',  # JSON score field
            r"score[:\s]+([0-9.]+)",  # score: 0.8
            r"([0-9.]+)\s*/\s*(?:1\.?0?|10)",  # 8/10 or 0.8/1.0
            r"([0-9.]+)\s*%",  # 80%
        ]

        for pattern in patterns:
            match = re.search(pattern, text.lower())
            if match:
                try:
                    value = float(match.group(1))
                    # Normalize to 0-1 range
                    if value > 1.0:
                        if value <= 10.0:
                            value = value / 10.0
                        elif value <= 100.0:
                            value = value / 100.0
                    return min(1.0, max(0.0, value))
                except ValueError:
                    continue

        return None

    def analyze(
        self,
        text_content: str,
        analysis_type: str,
        system_prompt: str,
        user_prompt: str,
        use_cache: bool = True,
    ) -> Optional[Dict[str, Any]]:
        """
        Analyze text content with AI.

        Args:
            text_content: Text to analyze (README, docs, etc.)
            analysis_type: Type of analysis ('code_quality', 'license', etc.)
            system_prompt: System-level instructions for the AI
            user_prompt: User prompt (already formatted, no template substitution)
            use_cache: Whether to use cached results

        Returns:
            Dictionary with analysis results or None if failed
        """
        # Truncate content to manage token limits (approx 3000 tokens = 12000 chars)
        content_truncated = text_content[:12000]

        # Check cache first
        cache_key = self._get_cache_key(content_truncated, analysis_type)
        if use_cache and cache_key in _AI_CACHE:
            logger.info(f"Cache hit for {analysis_type}")
            return _AI_CACHE[cache_key]

        # Check if client is available
        if not self.client.is_available():
            logger.warning(f"LLM client unavailable for {analysis_type}")
            return None

        # Make API call with retry logic
        max_retries = 2
        for attempt in range(max_retries):
            try:
                result = self.client.ask_json(
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    max_tokens=800,  # Keep responses concise
                )

                logger.info(
                    f"{analysis_type} analysis latency: {result.latency_ms}ms "
                    f"(attempt {attempt + 1})"
                )

                # Check if we got valid JSON data
                if result.data and isinstance(result.data, dict):
                    if "score" in result.data:
                        # Cache successful result
                        if use_cache:
                            _AI_CACHE[cache_key] = result.data
                        return result.data

                # Try to extract from raw text if JSON parsing failed
                if result.raw_text:
                    score = self._extract_score_from_text(result.raw_text)
                    if score is not None:
                        fallback_result = {
                            "score": score,
                            "source": "text_extraction",
                            "raw_response": result.raw_text[:200],
                        }
                        if use_cache:
                            _AI_CACHE[cache_key] = fallback_result
                        return fallback_result

                # Log error and retry if applicable
                if result.error:
                    logger.warning(
                        f"{analysis_type} attempt {attempt + 1} failed: {result.error}"
                    )

            except Exception as e:
                logger.error(f"{analysis_type} analysis exception: {e}")

        logger.warning(f"All retry attempts failed for {analysis_type}")
        return None

    def analyze_code_quality(
        self, readme: str, files_list: list
    ) -> Tuple[float, Dict[str, Any]]:
        """
        Analyze code quality signals from README and file structure.

        Returns:
            Tuple of (score, details_dict)
        """
        # Create file summary
        file_paths = [str(getattr(f, "path", "")) for f in files_list[:100]]
        files_summary = "\n".join(file_paths)

        # Note: Double curly braces {{ }} are used to escape them in f-strings
        system_prompt = """You are a code quality analyzer.
Analyze repository information and return ONLY a JSON object.

Evaluate based on:
- Testing infrastructure (test files, CI/CD configs)
- Code standards (linting configs, formatters)
- Documentation (README quality, API docs, examples)
- Project organization

IMPORTANT: Return ONLY valid JSON, no markdown formatting, no explanations.

Example response:
{{
  "score": 0.85,
  "signals": {{
    "has_tests": true,
    "has_ci": true,
    "has_linting": true,
    "has_docs": true,
    "has_type_hints": false
  }},
  "reasoning": "Strong testing and CI, missing type hints"
}}"""

        user_prompt = f"""Analyze this repository:

README (first 2000 chars):
{readme[:2000]}

Files (sample):
{files_summary[:1500]}"""

        result = self.analyze(
            readme + files_summary,
            "code_quality",
            system_prompt,
            user_prompt,
            use_cache=True,
        )

        if result and "score" in result:
            return result["score"], result

        # Fallback if AI unavailable or failed
        return -1.0, {"score": -1.0, "source": "ai_unavailable", "signals": {}}

    def analyze_license_compatibility(
        self, readme: str, license_content: str, detected_licenses: list
    ) -> Tuple[float, Dict[str, Any]]:
        """
        Analyze license information and compatibility with LGPL-2.1-only.

        Returns:
            Tuple of (score, details_dict)
        """
        system_prompt = """You are a software license analyzer.
Determine if licenses are compatible with LGPL-2.1-only.

Compatible (score 1.0):
- MIT, Apache-2.0, BSD (2/3 clause), MPL-2.0, Unlicense, Public Domain

Incompatible (score 0.0):
- GPL-3.0, AGPL, proprietary, commercial restrictions

IMPORTANT: Return ONLY valid JSON, no markdown.

Example:
{{
  "score": 1.0,
  "license_detected": "MIT",
  "compatible": true,
  "confidence": 0.95
}}"""

        user_prompt = f"""Analyze license compatibility:

Detected licenses: {', '.join(detected_licenses) if detected_licenses else 'None'}

README excerpt:
{readme[:1500]}

License file content:
{license_content[:1500]}"""

        result = self.analyze(
            readme + license_content,
            "license",
            system_prompt,
            user_prompt,
            use_cache=True,
        )

        if result and "score" in result:
            return result["score"], result

        return -1.0, {"score": -1.0, "source": "ai_unavailable"}

    def analyze_performance_claims(
        self, readme: str, docs: str = ""
    ) -> Tuple[float, Dict[str, Any]]:
        """
        Analyze performance claims and benchmarks in documentation.

        Returns:
            Tuple of (score, details_dict)
        """
        system_prompt = """You are a technical documentation analyzer.
Evaluate performance claims quality.

Score based on:
- Quantitative metrics (accuracy, speed, efficiency numbers)
- Benchmark comparisons with baselines
- Scientific backing (papers, citations)
- Reproducible results
- Performance tables/charts

Score scale:
- 0.9-1.0: Comprehensive benchmarks with citations
- 0.7-0.8: Multiple quantitative metrics
- 0.5-0.6: Some performance mentions
- 0.2-0.4: Vague claims
- 0.0-0.1: No performance info

IMPORTANT: Return ONLY valid JSON.

Example:
{{
  "score": 0.75,
  "claims_found": 3,
  "has_benchmarks": true,
  "has_metrics": true
}}"""

        combined = readme[:2500] + "\n" + docs[:1500]
        user_prompt = f"""Analyze performance claims:

{combined}"""

        result = self.analyze(
            combined, "performance_claims", system_prompt, user_prompt, use_cache=True
        )

        if result and "score" in result:
            return result["score"], result

        return -1.0, {"score": -1.0, "source": "ai_unavailable"}

    def analyze_ramp_up_time(
        self, readme: str, docs: str = ""
    ) -> Tuple[float, Dict[str, Any]]:
        """
        Analyze how easy it is for developers to get started.

        Returns:
            Tuple of (score, details_dict)
        """
        system_prompt = """You are a developer onboarding analyzer.
Evaluate documentation quality for new users.

Score based on:
- Clear installation instructions
- Quick start guide presence and quality
- Code examples (practical, runnable)
- API documentation completeness
- Tutorial/guide availability
- Common use cases coverage

Score scale:
- 0.9-1.0: Excellent docs with examples and tutorials
- 0.7-0.8: Good docs with installation and examples
- 0.5-0.6: Basic README with some instructions
- 0.2-0.4: Minimal documentation
- 0.0-0.1: No useful onboarding info

IMPORTANT: Return ONLY valid JSON.

Example:
{{
  "score": 0.80,
  "has_installation": true,
  "has_quickstart": true,
  "has_examples": true,
  "has_code_blocks": true
}}"""

        combined = readme[:2500] + "\n" + docs[:1500]
        user_prompt = f"""Analyze onboarding documentation:

{combined}"""

        result = self.analyze(
            combined, "ramp_up_time", system_prompt, user_prompt, use_cache=True
        )

        if result and "score" in result:
            return result["score"], result

        return -1.0, {"score": -1.0, "source": "ai_unavailable"}

    def analyze_dependencies(self, readme: str) -> Dict[str, List[str]]:
        """
        Analyze README to find dependencies (datasets and code).
        Uses rule-based regex matching for reliability.
        """
        import re
        
        datasets = []
        code = []
        
        # Regex for HuggingFace datasets
        # Matches https://huggingface.co/datasets/owner/repo
        dataset_pattern = r"https?://huggingface\.co/datasets/([a-zA-Z0-9_\-.]+/[a-zA-Z0-9_\-.]+)"
        dataset_matches = re.findall(dataset_pattern, readme)
        for match in dataset_matches:
            url = f"https://huggingface.co/datasets/{match}"
            if url not in datasets:
                datasets.append(url)
                
        # Regex for GitHub repositories
        # Matches https://github.com/owner/repo
        github_pattern = r"https?://github\.com/([a-zA-Z0-9_\-.]+/[a-zA-Z0-9_\-.]+)"
        github_matches = re.findall(github_pattern, readme)
        for match in github_matches:
            # Clean up match (remove .git suffix if present)
            if match.endswith(".git"):
                match = match[:-4]
            url = f"https://github.com/{match}"
            if url not in code:
                code.append(url)
                
        return {
            "datasets": datasets,
            "code": code,
        }


# Global instance for reuse (reduces initialization overhead)
_llm_analyzer: Optional[LLMAnalyzer] = None


def get_llm_analyzer() -> LLMAnalyzer:
    """Get or create global LLM analyzer instance."""
    global _llm_analyzer

    if _llm_analyzer is None:
        _llm_analyzer = LLMAnalyzer()

    return _llm_analyzer


def clear_llm_cache() -> None:
    """Clear the LLM response cache."""
    _AI_CACHE.clear()
    logger.info("LLM cache cleared")
