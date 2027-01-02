import unittest

from pull_request_review.review_error import ReviewError
from pull_request_review.review_threads import REOPEN_MUTATION, RESOLVE_MUTATION, THREADS_QUERY, ReviewThreads


def node(identifier, *, login="claude", kind="Bot", resolved=False, comment_id=10):
    author = {"login": login, "__typename": kind} if login else None

    return {
        "id": identifier,
        "path": "src/app.py",
        "line": None,
        "isResolved": resolved,
        "resolvedBy": {"login": "jane"} if resolved else None,
        "comments": {
            "nodes": [
                {"databaseId": comment_id, "body": "Bug", "authorAssociation": "NONE", "author": author},
                {"databaseId": 99, "body": "Fixed", "authorAssociation": "OWNER", "author": None},
            ]
        },
    }


class FakeGitHub:
    def __init__(self, *pages):
        self._pages = pages
        self.posted = []
        self.mutations = []

    def graphql(self, query, variables):
        if query != THREADS_QUERY:
            self.mutations.append((query, variables))

            return {}

        index = int(variables["cursor"] or 0)
        page_info = {"hasNextPage": index + 1 < len(self._pages), "endCursor": str(index + 1)}
        threads = {"pageInfo": page_info, "nodes": self._pages[index]}

        return {"repository": {"pullRequest": {"reviewThreads": threads}}}

    def post(self, resource, payload):
        self.posted.append((resource, payload))


class ReviewThreadsTest(unittest.TestCase):
    def test_reads_every_page_and_only_its_own_conversations(self):
        empty = {**node("EMPTY"), "comments": {"nodes": []}}
        github = FakeGitHub(
            [node("ONE"), node("PERSON", login="claude", kind="User"), empty],
            [node("OTHER_BOT", login="linter"), node("GONE", login=None), node("TWO", resolved=True)],
        )

        threads = ReviewThreads(github, "owner/name", 7).all()

        self.assertEqual([(thread.id, thread.is_resolved) for thread in threads], [("ONE", False), ("TWO", True)])
        self.assertEqual(threads[1].resolved_by, "jane")
        self.assertEqual(threads[0].comments[1], {"author": "ghost", "association": "OWNER", "body": "Fixed"})

    def test_replies_to_the_first_comment_of_the_conversation(self):
        github = FakeGitHub([node("ONE", comment_id=42)])

        ReviewThreads(github, "owner/name", 7).reply("ONE", "Still there")

        self.assertEqual(github.posted, [("repos/owner/name/pulls/7/comments/42/replies", {"body": "Still there"})])

    def test_resolves_and_reopens_its_own_conversation(self):
        github = FakeGitHub([node("ONE")])
        threads = ReviewThreads(github, "owner/name", 7)

        threads.resolve("ONE")
        threads.reopen("ONE")

        self.assertEqual(github.mutations, [(RESOLVE_MUTATION, {"id": "ONE"}), (REOPEN_MUTATION, {"id": "ONE"})])

    def test_refuses_the_conversation_of_somebody_else(self):
        github = FakeGitHub([node("PERSON", login="jane", kind="User")])

        with self.assertRaises(ReviewError):
            ReviewThreads(github, "owner/name", 7).resolve("PERSON")

        self.assertEqual(github.mutations, [])
