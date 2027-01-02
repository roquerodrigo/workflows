from typing import Any
from urllib.parse import quote

from pull_request_review.github import GitHub
from pull_request_review.review_history import ReviewHistory

REQUEST = "@claude review"
MINIMIZE_MUTATION = """
mutation($id: ID!) {
  minimizeComment(input: {subjectId: $id, classifier: RESOLVED}) { minimizedComment { isMinimized } }
}
"""


class ReviewRequest:
    """Asks for the review of a contributor, whose own runs get no secrets."""

    def __init__(self, github: GitHub, repository: str) -> None:
        self._github = github
        self._repository = repository

    def for_new_pull_request(self, *, head: str, commit: str) -> str:
        """Ask for the first review. Later commits wait for somebody to ask."""
        resource = f"repos/{self._repository}/pulls?state=open&per_page=100&head={quote(head, safe='')}"
        for pull_request in self._github.get_all(resource):
            # After another push, the run of the newer commit gets here too.
            if pull_request["head"]["sha"] != commit:
                continue

            if self._was_reviewed(pull_request["number"]):
                return f"#{pull_request['number']} was reviewed before, and its author can ask again"

            return self._ask(pull_request)

        return "No open pull request has this commit as its last one"

    def for_author(self, number: int) -> str:
        """Ask for another round on behalf of the author of the pull request."""
        # The first review waits for the maintainer to approve the runs of a new contributor.
        if not self._was_reviewed(number):
            return f"#{number} had no review yet, and only a maintainer can ask for the first one"

        return self._ask(self._github.get(f"repos/{self._repository}/pulls/{number}"))

    def _was_reviewed(self, number: int) -> bool:
        return ReviewHistory(self._github, self._repository, number).last_review_id() > 0

    def _ask(self, pull_request: dict[str, Any]) -> str:
        number = pull_request["number"]
        if pull_request["state"] != "open" or pull_request["draft"] or pull_request["user"]["type"] == "Bot":
            return f"#{number} is closed, a draft or from a bot"

        comment = self._github.post(f"repos/{self._repository}/issues/{number}/comments", {"body": REQUEST})
        self._github.graphql(MINIMIZE_MUTATION, {"id": comment["node_id"]})

        return f"Asked for the review of #{number}"
