import subprocess

from pull_request_review.github import GitHub
from pull_request_review.review_round import ReviewRound

TIMEOUT_SECONDS = 120


def changes_to_review(github: GitHub, repository: str, number: int, review_round: ReviewRound) -> str:
    """Return what changed since the last review, or the whole pull request when that is unknown."""
    previous = review_round.previous_commit
    # A force push may leave the reviewed commit out of every branch, and GitHub drops it some day.
    if previous is None or _git("fetch", "--quiet", "--depth=1", "origin", previous) is None:
        return github.pull_request_diff(repository, number)

    files = github.get_all(f"repos/{repository}/pulls/{number}/files?per_page=100")
    if not files:
        return ""

    # Only the files of the pull request: after a rebase the rest came from the base branch.
    difference = _git("diff", previous, review_round.commit, "--", *(file["filename"] for file in files))

    return github.pull_request_diff(repository, number) if difference is None else difference


def _git(*arguments: str) -> str | None:
    completed = subprocess.run(
        ["git", *arguments], capture_output=True, text=True, errors="replace", timeout=TIMEOUT_SECONDS, check=False
    )

    return completed.stdout if completed.returncode == 0 else None
