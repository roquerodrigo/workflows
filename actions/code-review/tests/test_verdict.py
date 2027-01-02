import unittest

from pull_request_review.review_thread import ReviewThread
from pull_request_review.verdict import APPROVE, COMMENT, REQUEST_CHANGES, decide_verdict


def thread(*, is_resolved):
    return ReviewThread("THREAD1", 1, "src/app.py", 3, is_resolved, None, ())


class DecideVerdictTest(unittest.TestCase):
    def test_approves_without_conversations(self):
        self.assertEqual(decide_verdict([], "aaa", "aaa"), APPROVE)

    def test_approves_when_every_conversation_is_resolved(self):
        self.assertEqual(decide_verdict([thread(is_resolved=True)], "aaa", "aaa"), APPROVE)

    def test_one_open_conversation_requests_changes(self):
        threads = [thread(is_resolved=True), thread(is_resolved=False)]

        self.assertEqual(decide_verdict(threads, "aaa", "aaa"), REQUEST_CHANGES)

    def test_never_approves_commits_it_did_not_read(self):
        self.assertEqual(decide_verdict([], "aaa", "bbb"), COMMENT)

    def test_an_open_conversation_still_counts_after_a_push(self):
        self.assertEqual(decide_verdict([thread(is_resolved=False)], "aaa", "bbb"), REQUEST_CHANGES)
