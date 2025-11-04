from __future__ import annotations

import logging
import re
from typing import Any, Dict, Optional

from src.repo_context import RepoContext
from .base_metric import BaseMetric

logger = logging.getLogger(__name__)

class ReproducibilityMetric(BaseMetric):
    """
    Evaluates whether model can be run using demonstration code in model card.
    0.0 = no code/doesn't run, 0.5 = runs with debugging, 1.0 = runs perfectly
    """

    def __init__(self, weight: float = 0.1):
        super().__init__(name="Reproducibility", weight=weight)

    def evaluate(self, repo_context: dict) -> float:
        ctx_obj = repo_context.get("_ctx_obj")
        if not isinstance(ctx_obj, RepoContext):
            return 0.0

        # Check if this is a Hugging Face model
        is_hf = bool(getattr(ctx_obj, 'hf_id', None))
        
        if is_hf:
            return self._evaluate_hf_reproducibility(ctx_obj, repo_context)
        else:
            return self._evaluate_github_reproducibility(ctx_obj, repo_context)

    def _evaluate_hf_reproducibility(self, ctx: RepoContext, repo_context: dict) -> float:
        """Evaluate reproducibility for Hugging Face models based on model card."""
        card_data = getattr(ctx, 'card_data', {}) or {}
        
        # Look for code examples in various sections
        code_indicators = []
        
        # Check model card content for code blocks
        for field in ['description', 'usage', 'example', 'inference', 'training']:
            content = card_data.get(field, '')
            if isinstance(content, str):
                # Look for Python code blocks
                if '``':
                    code_indicators.append(f"code_in_{field}")
                # Look for import statements
                if re.search(r'\bimport\s+\w+|\bfrom\s+\w+\s+import', content):
                    code_indicators.append(f"imports_in_{field}")

        # Check for common ML framework usage patterns
        content_text = str(card_data)
        framework_patterns = [
            (r'transformers\.', 'huggingface_transformers'),
            (r'torch\.', 'pytorch'),
            (r'tensorflow\.', 'tensorflow'),
            (r'model\.generate$$', 'generation_code'),
            (r'tokenizer$$', 'tokenization_code'),
        ]
        
        for pattern, indicator in framework_patterns:
            if re.search(pattern, content_text, re.IGNORECASE):
                code_indicators.append(indicator)

        # Store details for debugging
        repo_context["_reproducibility_details"] = {
            "type": "huggingface",
            "code_indicators": code_indicators,
            "card_fields_checked": list(card_data.keys())[:10]  # Limit for logging
        }

        # Scoring logic
        if len(code_indicators) >= 3:
            # Multiple code examples with imports and framework usage
            return 1.0
        elif len(code_indicators) >= 1:
            # Some code present but may need debugging
            return 0.5
        else:
            # No executable code found
            return 0.0

    def _evaluate_github_reproducibility(self, ctx: RepoContext, repo_context: dict) -> float:
        """Evaluate reproducibility for GitHub repositories."""
        files = getattr(ctx, 'files', []) or []
        
        # Look for key reproducibility indicators
        indicators = []
        
        # Check for documentation files
        doc_files = ['README.md', 'README.rst', 'docs/', 'examples/', 'demo/']
        example_files = []
        
        for f in files:
            path = str(getattr(f, 'path', ''))
            lower_path = path.lower()
            
            if any(doc in lower_path for doc in doc_files):
                indicators.append('documentation')
            if 'example' in lower_path or 'demo' in lower_path:
                example_files.append(path)
            if lower_path.endswith(('.py', '.ipynb', '.sh', '.yaml', '.yml')):
                if 'train' in lower_path or 'run' in lower_path:
                    indicators.append('executable_scripts')

        # Check README for setup instructions
        readme_content = getattr(ctx, 'readme_content', '') or ''
        if isinstance(readme_content, str):
            setup_patterns = [
                r'pip install',
                r'requirements\.txt',
                r'conda install',
                r'docker',
                r'python.*\.py',
                r'jupyter notebook',
            ]
            for pattern in setup_patterns:
                if re.search(pattern, readme_content, re.IGNORECASE):
                    indicators.append('setup_instructions')
                    break

        # Store details
        repo_context["_reproducibility_details"] = {
            "type": "github",
            "indicators": indicators,
            "example_files": example_files[:5],  # Limit for logging
            "has_readme": bool(readme_content)
        }

        # Scoring logic
        if len(indicators) >= 3 and example_files:
            return 1.0  # Complete setup with examples
        elif len(indicators) >= 2:
            return 0.5   # Some setup but may need work
        else:
            return 0.0   # Minimal reproducibility info

    def get_description(self) -> str:
        return ("Evaluates code reproducibility: 1.0=runs perfectly, 0.5=runs with debugging, "
                "0.0=no runnable code. For HF models, checks model card examples. "
                "For GitHub repos, checks documentation and example files.")
