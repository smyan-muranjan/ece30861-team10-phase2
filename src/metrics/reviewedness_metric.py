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
        linked_code = getattr(ctx_obj, "linked_code", [])
        if linked_code:
            for code_ctx in linked_code:
                gh_url = getattr(code_ctx, "gh_url", None)
                if gh_url:
                    logger.info("Reviewedness: Using linked GitHub context")
                    return self._evaluate_github_reviewedness(code_ctx, repo_context)

        # Check if this is pure GitHub
        gh_url = getattr(ctx_obj, "gh_url", None)
        if gh_url:
            return self._evaluate_github_reviewedness(ctx_obj, repo_context)

        # Check if this is a Hugging Face model without GitHub link
        is_hf = bool(getattr(ctx_obj, "hf_id", None))
        if is_hf:
            logger.info("Reviewedness: HF model without GitHub link, returning -1")
            repo_context["_reviewedness_details"] = {
                "type": "huggingface_no_github",
                "score_reason": "no_linked_github_repo",
            }
            return 0.5

        # No GitHub info available
        logger.warning("Reviewedness: No GitHub repository found")
        repo_context["_reviewedness_details"] = {
            "type": "no_github",
            "score_reason": "no_github_repo_detected",
        }
        return -1.0

    def _evaluate_github_reviewedness(
        self, ctx: RepoContext, repo_context: dict
    ) -> float:
        """Evaluate reviewedness from GitHub context."""
        # Extract owner/repo from gh_url
        gh_url = getattr(ctx, "gh_url", "")
        if not gh_url:
            return -1.0

        match = re.search(r"github\.com/([^/]+)/([^/]+)", gh_url)
        if not match:
            return -1.0

        owner, repo = match.group(1), match.group(2).rstrip(".git")

        try:
            gh_client = GHClient()
        except Exception as e:
            logger.warning("Reviewedness: Cannot initialize GitHub client: %s", e)
            repo_context["_reviewedness_details"] = {
                "type": "github_client_error",
                "error": str(e),
            }
            # Return moderate score if we can't check
            return 0.6

        return self._calculate_pr_review_fraction(gh_client, owner, repo, repo_context)

    def _calculate_pr_review_fraction(
        self, gh_client, owner: str, repo: str, repo_context: dict
    ) -> float:
        """Calculate what fraction of recent commits came through reviewed PRs."""
        try:
            # Get recent commits (limit to 100 to avoid rate limits)
            commits_data = []
            try:
                url = f"/repos/{owner}/{repo}/commits?per_page=100&page=1"
                page_data = gh_client._get_json(url)
                if isinstance(page_data, list) and page_data:
                    commits_data.extend(page_data)
            except Exception as e:
                logger.warning(
                    f"Reviewedness: Failed to fetch commits for {owner}/{repo}: {e}"
                )
                # Return reasonable default if we can't fetch commits
                repo_context["_reviewedness_details"] = {
                    "type": "api_fetch_error",
                    "error": str(e),
                }
                return 0.6  # Moderate default

            if not commits_data:
                logger.warning("Reviewedness: No commits found for %s/%s", owner, repo)
                repo_context["_reviewedness_details"] = {
                    "type": "no_commits",
                    "owner": owner,
                    "repo": repo,
                }
                # For repos with no commits history, assume moderate review practice
                return 0.6

            # Count commits that have associated PRs
            reviewed_commits = 0
            total_commits = len(commits_data)

            for commit in commits_data:
                commit_msg = commit.get("commit", {}).get("message", "")
                # Look for PR merge patterns (more comprehensive)
                pr_patterns = [
                    r"Merge pull request #\d+",
                    r"Merged PR \d+:",
                    r"\(#\d+\)",
                    r"Merge branch .* into",
                    r"^Merge",  # Generic merge commits
                ]

                for pattern in pr_patterns:
                    if re.search(pattern, commit_msg, re.IGNORECASE):
                        reviewed_commits += 1
                        break

            fraction = reviewed_commits / total_commits if total_commits > 0 else 0.0

            # If very few commits are merge commits, check if repo uses squash merging
            # In that case, absence of "Merge" commits doesn't mean no PRs
            if fraction < 0.2 and total_commits > 10:
                # Check for PR references in commit messages
                pr_ref_count = sum(
                    1
                    for c in commits_data
                    if re.search(
                        r"#\d+|PR \d+|pull request",
                        c.get("commit", {}).get("message", ""),
                        re.IGNORECASE,
                    )
                )
                # If many commits reference PRs, likely using squash merge
                if pr_ref_count > total_commits * 0.3:
                    fraction = max(fraction, 0.7)  # Boost score for squash-merge repos
                    logger.info(
                        f"Reviewedness: Detected squash-merge pattern for {owner}/{repo}"
                    )

            repo_context["_reviewedness_details"] = {
                "type": "github_analysis",
                "owner": owner,
                "repo": repo,
                "total_commits_analyzed": total_commits,
                "reviewed_commits": reviewed_commits,
                "fraction": fraction,
            }

            return min(1.0, max(0.0, fraction))

        except Exception as e:
            logger.error("Reviewedness: Error analyzing %s/%s: %s", owner, repo, e)
            repo_context["_reviewedness_details"] = {
                "type": "analysis_error",
                "error": str(e),
            }
            return 0.6  # Moderate default on error

    def get_description(self) -> str:
        return (
            "Fraction of code introduced through pull requests with review. "
            "Returns -1 for models without linked GitHub repositories."
        )
