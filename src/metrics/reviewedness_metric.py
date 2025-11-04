from __future__ import annotations

import logging
import re
from typing import Any, Dict, Optional

from src.api.gh_client import GHClient
from src.repo_context import RepoContext
from .base_metric import BaseMetric

logger = logging.getLogger(__name__)

class ReviewednessMetric(BaseMetric):
    """
    Calculates fraction of code introduced through pull requests with code review.
    Returns -1 for models without linked GitHub repositories.
    """

    def __init__(self, weight: float = 0.1):
        super().__init__(name="Reviewedness", weight=weight)

    def evaluate(self, repo_context: dict) -> float:
        ctx_obj = repo_context.get("_ctx_obj")
        if not isinstance(ctx_obj, RepoContext):
            return 0.0

        # Check if this is a Hugging Face model without GitHub link
        is_hf = bool(getattr(ctx_obj, 'hf_id', None))
        gh_url = getattr(ctx_obj, 'gh_url', None)
        
        if is_hf and not gh_url:
            logger.info("Reviewedness: HF model without GitHub link, returning -1")
            repo_context["_reviewedness_details"] = {
                "type": "huggingface_no_github",
                "score_reason": "no_linked_github_repo"
            }
            return -1.0

        # Try to extract GitHub repo info
        github_repo = self._extract_github_info(ctx_obj)
        if not github_repo:
            logger.warning("Reviewedness: No GitHub repository found")
            repo_context["_reviewedness_details"] = {
                "type": "no_github",
                "score_reason": "no_github_repo_detected"
            }
            return -1.0

        try:
            gh_client = GHClient()
        except Exception as e:
            logger.warning("Reviewedness: Cannot initialize GitHub client: %s", e)
            repo_context["_reviewedness_details"] = {
                "type": "github_client_error",
                "error": str(e)
            }
            return 0.0

        return self._calculate_pr_review_fraction(gh_client, github_repo, repo_context)

    def _extract_github_info(self, ctx: RepoContext) -> Optional[tuple]:
        """Extract (owner, repo) from various GitHub URL formats."""
        import re
        
        gh_url = getattr(ctx, 'gh_url', None) or getattr(ctx, 'url', None)
        if not gh_url:
            return None
            
        # Match GitHub URLs
        pattern = r'github\.com/([^/]+)/([^/]+)'
        match = re.search(pattern, gh_url)
        if match:
            return (match.group(1), match.group(2).rstrip('.git'))
        return None

    def _calculate_pr_review_fraction(self, gh_client: GHClient, github_repo: tuple, repo_context: dict) -> float:
        """Calculate what fraction of commits came through reviewed PRs."""
        owner, repo = github_repo
        
        try:
            # Get recent commits (last 100)
            commits_data = []
            for page in range(1, 4):  # First 3 pages = ~300 commits max
                try:
                    url = f"/repos/{owner}/{repo}/commits?per_page=100&page={page}"
                    page_data = gh_client._get_json(url)
                    if isinstance(page_data, list) and page_data:
                        commits_data.extend(page_data)
                        if len(page_data) < 100:  # Last page
                            break
                    else:
                        break
                except Exception:
                    break

            if not commits_data:
                logger.warning("Reviewedness: No commits found for %s/%s", owner, repo)
                return 0.0

            # Count commits that have associated PRs
            reviewed_commits = 0
            total_commits = len(commits_data)

            for commit in commits_data:
                commit_msg = commit.get('commit', {}).get('message', '')
                # Look for PR merge patterns
                if (re.search(r'Merge pull request #\d+', commit_msg) or 
                    re.search(r'Merged PR \d+:', commit_msg) or
                    re.search(r'Pull request #\d+', commit_msg)):
                    reviewed_commits += 1

            fraction = reviewed_commits / total_commits if total_commits > 0 else 0.0
            
            repo_context["_reviewedness_details"] = {
                "type": "github_analysis",
                "owner": owner,
                "repo": repo,
                "total_commits_analyzed": total_commits,
                "reviewed_commits": reviewed_commits,
                "fraction": fraction
            }

            return min(1.0, fraction)

        except Exception as e:
            logger.error("Reviewedness: Error analyzing %s/%s: %s", owner, repo, e)
            repo_context["_reviewedness_details"] = {
                "type": "analysis_error",
                "error": str(e)
            }
            return 0.0

    def get_description(self) -> str:
        return ("Fraction of code introduced through pull requests with review. "
                "Returns -1 for models without linked GitHub repositories.")
