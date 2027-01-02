import unittest

from pull_request_review.review_request import MINIMIZE_MUTATION, ReviewRequest

ASKED = [("repos/owner/name/issues/7/comments", {"body": "@claude review"})]
REVIEW = {"id": 1, "state": "COMMENTED", "commit_id": "aaa", "body": "", "user": {"login": "claude[bot]"}}


def pull_request(*, sha="bbb", state="open", draft=False, kind="User"):
    user = {"login": "jane", "type": kind}

    return {"number": 7, "head": {"sha": sha}, "state": state, "draft": draft, "user": user}


class FakeGitHub:
    def __init__(self, *pull_requests, reviews=()):
        self._pull_requests = list(pull_requests)
        self._reviews = list(reviews)
        self.requested = []
        self.posted = []
        self.mutations = []

    def get(self, _resource):
        return self._pull_requests[0]

    def get_all(self, resource):
        self.requested.append(resource)

        return self._reviews if "/reviews" in resource else self._pull_requests

    def post(self, resource, payload):
        self.posted.append((resource, payload))

        return {"node_id": "COMMENT1"}

    def graphql(self, query, variables):
        self.mutations.append((query, variables))


class NewPullRequestTest(unittest.TestCase):
    def request(self, github):
        return ReviewRequest(github, "owner/name").for_new_pull_request(head="jane:fix/a b", commit="bbb")

    def test_asks_with_a_comment_and_folds_it(self):
        github = FakeGitHub(pull_request())

        outcome = self.request(github)

        self.assertEqual(github.posted, ASKED)
        self.assertEqual(github.mutations, [(MINIMIZE_MUTATION, {"id": "COMMENT1"})])
        self.assertIn("#7", outcome)
        self.assertIn("head=jane%3Afix%2Fa%20b", github.requested[0])

    def test_leaves_alone_what_should_not_be_reviewed(self):
        cases = {
            "no open pull request": FakeGitHub(),
            "a newer commit arrived": FakeGitHub(pull_request(sha="ccc")),
            "draft": FakeGitHub(pull_request(draft=True)),
            "bot": FakeGitHub(pull_request(kind="Bot")),
            "a push after the first review": FakeGitHub(pull_request(), reviews=[REVIEW]),
        }
        for reason, github in cases.items():
            with self.subTest(reason):
                self.request(github)

                self.assertEqual(github.posted, [])


class AuthorTest(unittest.TestCase):
    def request(self, github):
        return ReviewRequest(github, "owner/name").for_author(7)

    def test_asks_for_another_round(self):
        github = FakeGitHub(pull_request(), reviews=[REVIEW])

        self.request(github)

        self.assertEqual(github.posted, ASKED)

    def test_the_first_review_is_not_for_the_author_to_ask(self):
        github = FakeGitHub(pull_request())

        self.request(github)

        self.assertEqual(github.posted, [])

    def test_ignores_a_closed_pull_request(self):
        github = FakeGitHub(pull_request(state="closed"), reviews=[REVIEW])

        self.request(github)

        self.assertEqual(github.posted, [])
