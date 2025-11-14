from __future__ import annotations

import logging
import re

from src.repo_context import RepoContext

from .base_metric import BaseMetric

logger = logging.getLogger(__name__)


class ReproducibilityMetric(BaseMetric):
    """
    Evaluates whether model can be run using demonstration code in model card.
    0.0 = no code/doesn't run, 0.5 = runs with debugging, 1.0 = runs perfectly
    """

    def __init__(self, weight: float = 0.08):
        super().__init__(name="Reproducibility", weight=weight)

    def evaluate(self, repo_context: dict) -> float:
        if not isinstance(repo_context, dict):
            return 0.0

        ctx_obj = repo_context.get("_ctx_obj")
        if not isinstance(ctx_obj, RepoContext):
            return 0.0

        # Check for linked GitHub first
        linked_code = getattr(ctx_obj, "linked_code", [])
        if linked_code:
            for code_ctx in linked_code:
                if hasattr(code_ctx, "files"):
                    logger.info("Reproducibility: Using linked GitHub context")
                    return self._evaluate_github_reproducibility(code_ctx, repo_context)

        # Check if this is a Hugging Face model
        is_hf = bool(getattr(ctx_obj, "hf_id", None))

        if is_hf:
            return self._evaluate_hf_reproducibility(ctx_obj, repo_context)
        else:
            return self._evaluate_github_reproducibility(ctx_obj, repo_context)

    def _evaluate_hf_reproducibility(
        self, ctx: RepoContext, repo_context: dict
    ) -> float:
        """Evaluate reproducibility for Hugging Face models based on model card."""
        card_data = getattr(ctx, "card_data", {}) or {}

        # Look for code examples in various sections
        code_indicators = []

        # Check model card content for code blocks
        card_text = str(card_data)

        # Look for Python code blocks
        if "```python" in card_text.lower():
            code_indicators.append("python_code_block")

        # Look for common ML framework imports
        framework_patterns = [
            (r"from transformers import", "transformers_import"),
            (r"import torch", "pytorch_import"),
            (r"import tensorflow", "tensorflow_import"),
            (r"pipeline\(", "pipeline_usage"),
            (r"AutoModel\.from_pretrained", "automodel_usage"),
        ]

        for pattern, indicator in framework_patterns:
            if re.search(pattern, card_text, re.IGNORECASE):
                code_indicators.append(indicator)

        # Store details for debugging
        repo_context["_reproducibility_details"] = {
            "type": "huggingface",
            "code_indicators": code_indicators,
        }

        # Scoring logic
        if len(code_indicators) >= 3:
            # Multiple code examples with imports and framework usage
            return 1.0
        elif len(code_indicators) >= 1:
            # Some code present but may need debugging
            return 0.7
        else:
            # No executable code found
            return 0.3

    def _evaluate_github_reproducibility(
        self, ctx: RepoContext, repo_context: dict
    ) -> float:
        """Evaluate reproducibility for GitHub repositories."""
        files = getattr(ctx, "files", []) or []

        # Look for key reproducibility indicators
        indicators = []

        # Check for documentation files
        example_files = []
        setup_files = []

        for f in files:
            path = str(getattr(f, "path", "")).lower()

            if "example" in path or "demo" in path or "sample" in path:
                example_files.append(path)
                indicators.append("examples")
            if (
                "requirements.txt" in path
                or "setup.py" in path
                or "environment.yml" in path
            ):
                setup_files.append(path)
                indicators.append("dependencies")
            if "dockerfile" in path or "docker-compose" in path:
                indicators.append("docker")
            if path.endswith(".sh") and (
                "run" in path or "train" in path or "install" in path
            ):
                indicators.append("scripts")

        # Check README for setup instructions
        readme_content = getattr(ctx, "readme_content", "") or ""
        if isinstance(readme_content, str):
            readme_lower = readme_content.lower()
            if "pip install" in readme_lower or "conda install" in readme_lower:
                indicators.append("install_instructions")
            if "python" in readme_lower and (
                ".py" in readme_lower or "run" in readme_lower
            ):
                indicators.append("run_instructions")

        # Remove duplicates
        indicators = list(set(indicators))

        # Store details
        repo_context["_reproducibility_details"] = {
            "type": "github",
            "indicators": indicators,
            "example_files_count": len(example_files),
            "setup_files_count": len(setup_files),
        }

        # Scoring logic
        if len(indicators) >= 4:
            return 1.0  # Excellent reproducibility
        elif len(indicators) >= 2:
            return 0.7  # Good reproducibility
        elif len(indicators) >= 1:
            return 0.5  # Some reproducibility info
        else:
            return 0.0  # No reproducibility info

    def get_description(self) -> str:
        return (
            "Evaluates code reproducibility: 1.0=runs perfectly, 0.5=runs with debugging, "
            "0.0=no runnable code. For HF models, checks model card examples. "
            "For GitHub repos, checks documentation and example files."
        )
