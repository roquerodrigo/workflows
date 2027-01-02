import unittest

from pull_request_review.review_error import ReviewError
from pull_request_review.review_history import ReviewHistory


def review(identifier, state="COMMENTED", *, commit="aaa", body="", login="claude[bot]"):
    user = {"login": login} if login else None

    return {"id": identifier, "state": state, "commit_id": commit, "body": body, "user": user}


class FakeGitHub:
    def __init__(self, reviews=(), *, head="bbb", state="open", head_repository="owner/name"):
        repository = {"full_name": head_repository} if head_repository else None
        self._pull_request = {"state": state, "head": {"sha": head, "repo": repository}}
        self._reviews = list(reviews)
        self.posted = []

    def get(self, _resource):
        return self._pull_request

    def get_all(self, _resource):
        return self._reviews

    def post(self, resource, payload):
        self.posted.append((resource, payload))


def history(*reviews, **options):
    return ReviewHistory(FakeGitHub(reviews, **options), "owner/name", 7)


class NextRoundTest(unittest.TestCase):
    def test_the_first_round_has_no_previous_commit(self):
        review_round = history(review(1, login="jane"), review(2, login=None)).next_round()

        self.assertEqual((review_round.commit, review_round.previous_commit), ("bbb", None))

    def test_a_later_round_starts_from_the_last_review(self):
        review_round = history(review(1, commit="old"), review(2, commit="aaa"), review(3, login="jane")).next_round()

        self.assertEqual((review_round.commit, review_round.previous_commit), ("bbb", "aaa"))

    def test_a_fork_is_reviewed_even_after_it_was_deleted(self):
        for head_repository in ("jane/name", None):
            with self.subTest(head_repository):
                self.assertEqual(history(head_repository=head_repository).next_round().commit, "bbb")

    def test_a_closed_pull_request_gets_no_review(self):
        self.assertIsNone(history(state="closed").next_round())


class SubmitTest(unittest.TestCase):
    def test_ties_the_result_to_the_reviewed_commit(self):
        github = FakeGitHub()

        ReviewHistory(github, "owner/name", 7).submit("aaa", "APPROVE", "All good")

        payload = {"commit_id": "aaa", "event": "APPROVE", "body": "All good"}
        self.assertEqual(github.posted, [("repos/owner/name/pulls/7/reviews", payload)])


class RequireVerdictTest(unittest.TestCase):
    def test_accepts_a_result_of_this_run(self):
        reviews = history(review(1, "CHANGES_REQUESTED"), review(5, "APPROVED", body="All good"))

        self.assertEqual(reviews.last_review_id(), 5)
        self.assertEqual(reviews.require_verdict("aaa", after_review_id=1), "APPROVED")

    def test_inline_comments_alone_are_not_a_result(self):
        with self.assertRaises(ReviewError):
            history(review(5), review(6)).require_verdict("aaa", after_review_id=1)

    def test_a_result_of_another_run_or_commit_does_not_count(self):
        for reviews in ((), (review(1, "APPROVED"),), (review(5, "APPROVED", commit="ccc"),)):
            with self.subTest(reviews), self.assertRaises(ReviewError):
                history(*reviews).require_verdict("aaa", after_review_id=1)

    def test_there_may_be_no_review_at_all(self):
        self.assertEqual(history().last_review_id(), 0)
