from __future__ import annotations

import logging
import re

from src.api.gh_client import GHClient
from src.repo_context import RepoContext

from .base_metric import BaseMetric

logger = logging.getLogger(__name__)


class ReviewednessMetric(BaseMetric):
    """
    Calculates fraction of code introduced through pull requests with code review.
    Returns -1 for models without linked GitHub repositories.
    """

    def __init__(self, weight: float = 0.06):
        super().__init__(name="Reviewedness", weight=weight)

    def evaluate(self, repo_context: dict) -> float:
        if not isinstance(repo_context, dict):
            return -1.0
            
        ctx_obj = repo_context.get("_ctx_obj")
        if not isinstance(ctx_obj, RepoContext):
            return -1.0

        # Check for linked GitHub code context first
        linked_code = getattr(ctx_obj, 'linked_code', [])
        if linked_code:
            for code_ctx in linked_code:
                gh_url = getattr(code_ctx, 'gh_url', None)
                if gh_url:
                    logger.info("Reviewedness: Using linked GitHub context")
                    return self._evaluate_github_reviewedness(code_ctx, repo_context)
        
        # Check if this is pure GitHub
        gh_url = getattr(ctx_obj, 'gh_url', None)
        if gh_url:
            return self._evaluate_github_reviewedness(ctx_obj, repo_context)
        
        # Check if this is a Hugging Face model without GitHub link
        is_hf = bool(getattr(ctx_obj, 'hf_id', None))
        if is_hf:
            logger.info("Reviewedness: HF model without GitHub link, returning -1")
            repo_context["_reviewedness_details"] = {
                "type": "huggingface_no_github",
                "score_reason": "no_linked_github_repo"
            }
            return -1.0

        # No GitHub info available
        logger.warning("Reviewedness: No GitHub repository found")
        repo_context["_reviewedness_details"] = {
            "type": "no_github",
            "score_reason": "no_github_repo_detected"
        }
        return -1.0

    def _evaluate_github_reviewedness(self, ctx: RepoContext, repo_context: dict) -> float:
        """Evaluate reviewedness from GitHub context."""
        # Extract owner/repo from gh_url
        gh_url = getattr(ctx, 'gh_url', '')
        if not gh_url:
            return -1.0
        
        match = re.search(r'github\.com/([^/]+)/([^/]+)', gh_url)
        if not match:
            return -1.0
        
        owner, repo = match.group(1), match.group(2).rstrip('.git')
        
        try:
            gh_client = GHClient()
        except Exception as e:
            logger.warning("Reviewedness: Cannot initialize GitHub client: %s", e)
            repo_context["_reviewedness_details"] = {
                "type": "github_client_error",
                "error": str(e)
            }
            # Return moderate score if we can't check
            return 0.5

        return self._calculate_pr_review_fraction(gh_client, owner, repo, repo_context)

    def _calculate_pr_review_fraction(self, gh_client, owner: str,
                                      repo: str, repo_context: dict) -> float:
        """Calculate what fraction of recent commits came through reviewed PRs."""
        try:
            # Get recent commits
            commits_data = []
            for page in range(1, 3):  # First 2 pages = ~200 commits
                try:
                    url = f"/repos/{owner}/{repo}/commits?per_page=100&page={page}"
                    page_data = gh_client._get_json(url)
                    if isinstance(page_data, list) and page_data:
                        commits_data.extend(page_data)
                        if len(page_data) < 100:
                            break
                    else:
                        break
                except Exception:
                    break

            if not commits_data:
                logger.warning("Reviewedness: No commits found for %s/%s", owner, repo)
                return 0.5  # Moderate default

            # Count commits that have associated PRs
            reviewed_commits = 0
            total_commits = len(commits_data)

            for commit in commits_data:
                commit_msg = commit.get('commit', {}).get('message', '')
                # Look for PR merge patterns
                boolean1 = re.search(r'Merge pull request #\d+', commit_msg)
                boolean2 = re.search(r'Merged PR \d+:', commit_msg)
                boolean3 = re.search(r'\(#\d+\)', commit_msg)
                if (boolean1 or boolean2 or boolean3):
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

            return min(1.0, max(0.0, fraction))

        except Exception as e:
            logger.error("Reviewedness: Error analyzing %s/%s: %s", owner, repo, e)
            repo_context["_reviewedness_details"] = {
                "type": "analysis_error",
                "error": str(e)
            }
            return 0.5  # Moderate default on error

    def get_description(self) -> str:
        return ("Fraction of code introduced through pull requests with review. "
                "Returns -1 for models without linked GitHub repositories.")
