import unittest
from pathlib import Path

from pull_request_review.prompt import build_prompt
from pull_request_review.review_round import ReviewRound


def prompt(previous_commit, instructions=""):
    return build_prompt(
        ReviewRound("bbb", previous_commit),
        pull_request="owner/name/pull/7",
        directory=Path("/work/review"),
        instructions=instructions,
    )


class BuildPromptTest(unittest.TestCase):
    def test_the_first_review_starts_with_the_command(self):
        text = prompt(None, "Check the translations.")

        self.assertTrue(text.startswith("/code-review:code-review --comment owner/name/pull/7\n"))
        self.assertTrue(text.endswith("Check the translations.\n"))

    def test_a_later_review_reads_the_conversations_and_the_changes(self):
        text = prompt("aaa")

        self.assertIn("/work/review/conversations.json", text)
        self.assertIn("/work/review/changes.diff", text)
        self.assertNotIn("/code-review:code-review", text)

    def test_both_end_with_the_result_and_leave_no_placeholder(self):
        for previous_commit in (None, "aaa"):
            with self.subTest(previous_commit):
                text = prompt(previous_commit)

                self.assertIn("pr-review conclude /work/review/summary.md", text)
                self.assertNotIn("{", text)

    def test_the_instructions_are_kept_as_written(self):
        self.assertIn("Use {directory} literally", prompt(None, "Use {directory} literally"))
