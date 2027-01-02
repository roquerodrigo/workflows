from typing import Any

from pull_request_review.github import GitHub
from pull_request_review.review_error import ReviewError
from pull_request_review.review_round import ReviewRound

REVIEWER = "claude[bot]"
VERDICT_STATES = ("APPROVED", "CHANGES_REQUESTED")


class ReviewHistory:
    def __init__(self, github: GitHub, repository: str, number: int) -> None:
        self._github = github
        self._resource = f"repos/{repository}/pulls/{number}"
        self._repository = repository

    def head_commit(self) -> str:
        return str(self._github.get(self._resource)["head"]["sha"])

    def next_round(self) -> ReviewRound | None:
        """Return what to review, or None for a pull request that gets no review."""
        pull_request = self._github.get(self._resource)
        # The repository of a fork that was deleted is null.
        head_repository = (pull_request["head"]["repo"] or {}).get("full_name")
        if pull_request["state"] != "open" or head_repository != self._repository:
            return None

        reviews = self._own_reviews()

        return ReviewRound(pull_request["head"]["sha"], reviews[-1]["commit_id"] if reviews else None)

    def last_review_id(self) -> int:
        return max((review["id"] for review in self._own_reviews()), default=0)

    def submit(self, commit: str, event: str, body: str) -> None:
        self._github.post(f"{self._resource}/reviews", {"commit_id": commit, "event": event, "body": body})

    def require_verdict(self, commit: str, after_review_id: int) -> str:
        for review in reversed(self._own_reviews()):
            # An inline comment is also a review, one with no body.
            is_result = review["state"] in VERDICT_STATES or bool(review["body"])
            if review["id"] > after_review_id and review["commit_id"] == commit and is_result:
                return str(review["state"])

        raise ReviewError("The review ended without a result")

    def _own_reviews(self) -> list[dict[str, Any]]:
        reviews = self._github.get_all(f"{self._resource}/reviews?per_page=100")

        return [review for review in reviews if (review["user"] or {}).get("login") == REVIEWER]
