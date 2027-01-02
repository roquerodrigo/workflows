from typing import Any

from pull_request_review.github import GitHub
from pull_request_review.review_error import ReviewError
from pull_request_review.review_thread import ReviewThread

# GraphQL leaves out the `[bot]` that the REST API adds to the login.
REVIEWER = "claude"

THREADS_QUERY = """
query($owner: String!, $name: String!, $number: Int!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    pullRequest(number: $number) {
      reviewThreads(first: 100, after: $cursor) {
        pageInfo { hasNextPage endCursor }
        nodes {
          id path line isResolved resolvedBy { login }
          comments(first: 100) {
            nodes { databaseId body authorAssociation author { login __typename } }
          }
        }
      }
    }
  }
}
"""
RESOLVE_MUTATION = "mutation($id: ID!) { resolveReviewThread(input: {threadId: $id}) { thread { id } } }"
REOPEN_MUTATION = "mutation($id: ID!) { unresolveReviewThread(input: {threadId: $id}) { thread { id } } }"


class ReviewThreads:
    """The conversations the reviewer started on a pull request. It touches no other."""

    def __init__(self, github: GitHub, repository: str, number: int) -> None:
        self._github = github
        self._repository = repository
        self._number = number

    def all(self) -> list[ReviewThread]:
        owner, name = self._repository.split("/")
        threads: list[ReviewThread] = []
        cursor = None
        while True:
            variables = {"owner": owner, "name": name, "number": self._number, "cursor": cursor}
            data = self._github.graphql(THREADS_QUERY, variables)
            page = data["repository"]["pullRequest"]["reviewThreads"]
            threads.extend(_parse(node) for node in page["nodes"] if _is_from_the_reviewer(node))
            if not page["pageInfo"]["hasNextPage"]:
                return threads

            cursor = page["pageInfo"]["endCursor"]

    def reply(self, thread_id: str, body: str) -> None:
        thread = self._own(thread_id)
        resource = f"repos/{self._repository}/pulls/{self._number}/comments/{thread.first_comment_id}/replies"
        self._github.post(resource, {"body": body})

    def resolve(self, thread_id: str) -> None:
        self._github.graphql(RESOLVE_MUTATION, {"id": self._own(thread_id).id})

    def reopen(self, thread_id: str) -> None:
        self._github.graphql(REOPEN_MUTATION, {"id": self._own(thread_id).id})

    def _own(self, thread_id: str) -> ReviewThread:
        for thread in self.all():
            if thread.id == thread_id:
                return thread

        raise ReviewError(f"Failed to find the conversation {thread_id} among the ones of the reviewer")


def _is_from_the_reviewer(node: dict[str, Any]) -> bool:
    comments = node["comments"]["nodes"]
    author = comments[0]["author"] if comments else None

    return author is not None and author["__typename"] == "Bot" and author["login"] == REVIEWER


def _parse(node: dict[str, Any]) -> ReviewThread:
    comments = node["comments"]["nodes"]

    return ReviewThread(
        id=node["id"],
        first_comment_id=comments[0]["databaseId"],
        path=node["path"],
        line=node["line"],
        is_resolved=node["isResolved"],
        resolved_by=(node["resolvedBy"] or {}).get("login"),
        comments=tuple(
            {
                # The account of a deleted user is null.
                "author": (comment["author"] or {}).get("login", "ghost"),
                "association": comment["authorAssociation"],
                "body": comment["body"],
            }
            for comment in comments
        ),
    )
