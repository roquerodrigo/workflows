import io
import json
import os
import tempfile
import unittest
import unittest.mock
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from pull_request_review.__main__ import main
from pull_request_review.github import GitHub
from pull_request_review.review_error import ReviewError
from pull_request_review.review_request import ReviewRequest

THREAD = {
    "id": "ONE",
    "path": "app.py",
    "line": 3,
    "isResolved": False,
    "resolvedBy": None,
    "comments": {
        "nodes": [
            {
                "databaseId": 10,
                "body": "Bug",
                "authorAssociation": "NONE",
                "author": {"login": "claude", "__typename": "Bot"},
            }
        ]
    },
}


class CommandTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.output = self.directory / "output"
        self.summary = self.directory / "summary.md"
        self.summary.write_text("One problem is left.\n", encoding="utf-8")
        self.reviews = [
            {"id": 4, "state": "COMMENTED", "commit_id": "aaa", "body": "", "user": {"login": "claude[bot]"}}
        ]
        self.threads = [THREAD]
        self.pull_request = {"state": "open", "head": {"sha": "bbb", "repo": {"full_name": "owner/name"}}}
        self.posted = []
        environment = {
            "GITHUB_REPOSITORY": "owner/name",
            "GITHUB_OUTPUT": str(self.output),
            "REVIEW_PULL_REQUEST": "7",
            "REVIEW_COMMIT": "bbb",
            "REVIEW_PREVIOUS_COMMIT": "aaa",
            "REVIEW_LAST_ID": "4",
            "REVIEW_DIRECTORY": str(self.directory / "review"),
            "REVIEW_INSTRUCTIONS": "Check the translations.",
        }
        page = {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": self.threads}
        threads = {"repository": {"pullRequest": {"reviewThreads": page}}}
        for patcher in (
            patch.dict(os.environ, environment),
            patch.object(GitHub, "get", lambda _self, _resource: self.pull_request),
            patch.object(GitHub, "get_all", lambda _self, _resource: self.reviews),
            patch.object(GitHub, "graphql", lambda _self, _query, _variables: threads),
            patch.object(GitHub, "post", lambda _self, _resource, payload: self.posted.append(payload)),
            patch("pull_request_review.__main__.changes_to_review", return_value="+two"),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_command(self, *arguments):
        standard_output, standard_error = io.StringIO(), io.StringIO()
        with (
            patch("sys.argv", ["pr-review", *map(str, arguments)]),
            redirect_stdout(standard_output),
            redirect_stderr(standard_error),
        ):
            code = main()

        return code, standard_output.getvalue() + standard_error.getvalue()

    def outputs(self):
        lines = self.output.read_text(encoding="utf-8").splitlines()
        values = {}
        while lines:
            name, delimiter = lines.pop(0).split("<<")
            end = lines.index(delimiter)
            values[name] = "\n".join(lines[:end])
            lines = lines[end + 1 :]

        return values

    def test_plan_names_the_commits_and_the_last_review(self):
        self.run_command("plan")

        self.assertEqual(self.outputs(), {"commit": "bbb", "previous-commit": "aaa", "last-review-id": "4"})

    def test_plan_skips_a_closed_pull_request(self):
        self.pull_request["state"] = "closed"

        code, text = self.run_command("plan")

        self.assertEqual((code, self.outputs()), (0, {"commit": ""}))
        self.assertIn("::notice::", text)

    def test_brief_leaves_the_conversations_and_the_changes_for_claude(self):
        self.run_command("brief")

        conversations = json.loads((self.directory / "review/conversations.json").read_text(encoding="utf-8"))
        self.assertEqual([conversation["id"] for conversation in conversations], ["ONE"])
        self.assertEqual((self.directory / "review/changes.diff").read_text(encoding="utf-8"), "+two")
        self.assertIn("Check the translations.", self.outputs()["prompt"])

    def test_brief_of_a_first_review_has_only_the_prompt(self):
        with patch.dict(os.environ, {"REVIEW_PREVIOUS_COMMIT": ""}):
            self.run_command("brief")

        self.assertEqual(list((self.directory / "review").iterdir()), [])
        self.assertIn("/code-review:code-review", self.outputs()["prompt"])

    def test_conclude_requests_changes_while_a_conversation_is_open(self):
        code, text = self.run_command("conclude", self.summary)

        self.assertEqual(code, 0)
        self.assertIn("REQUEST_CHANGES", text)
        expected = {"commit_id": "bbb", "event": "REQUEST_CHANGES", "body": "One problem is left."}
        self.assertEqual(self.posted, [expected])

    def test_conclude_approves_when_nothing_is_open(self):
        self.threads.clear()

        self.run_command("conclude", self.summary)

        self.assertEqual(self.posted[0]["event"], "APPROVE")

    def test_conclude_refuses_a_missing_or_empty_summary(self):
        empty = self.directory / "empty.md"
        empty.touch()
        for file in (empty, self.directory / "missing.md"):
            with self.subTest(file):
                self.assertEqual(self.run_command("conclude", file)[0], 1)

        self.assertEqual(self.posted, [])

    def test_answers_a_conversation(self):
        for arguments in (("reply", "ONE", self.summary), ("resolve", "ONE"), ("reopen", "ONE")):
            with self.subTest(arguments):
                self.assertEqual(self.run_command(*arguments)[0], 0)

        self.assertEqual(self.posted, [{"body": "One problem is left."}])

    def test_request_tells_a_new_pull_request_from_a_comment_of_the_author(self):
        new = {"REVIEW_PULL_REQUEST": "", "REVIEW_HEAD": "jane:fix", "REVIEW_COMMIT": "bbb"}
        for environment, method, call in (
            (new, "for_new_pull_request", unittest.mock.call(head="jane:fix", commit="bbb")),
            ({}, "for_author", unittest.mock.call(7)),
        ):
            with (
                self.subTest(method),
                patch.dict(os.environ, environment),
                patch.object(ReviewRequest, method, return_value="Asked") as request,
            ):
                self.assertEqual(self.run_command("request"), (0, "Asked\n"))
                self.assertEqual(request.call_args, call)

    def test_verify_fails_the_job_without_a_result(self):
        code, text = self.run_command("verify")

        self.assertEqual(code, 1)
        self.assertIn("::error::The review ended without a result", text)

    def test_verify_passes_with_a_result(self):
        self.reviews.append({**self.reviews[0], "id": 9, "state": "APPROVED", "commit_id": "bbb"})

        self.assertEqual(self.run_command("verify"), (0, "Result: APPROVED\n"))


class GitHubTest(unittest.TestCase):
    def call(self, method, *arguments, code=0, output="", error=""):
        with patch("pull_request_review.github.subprocess.run") as run:
            run.return_value.returncode, run.return_value.stdout, run.return_value.stderr = code, output, error

            return getattr(GitHub(), method)(*arguments), run.call_args

    def test_joins_the_pages_of_a_list(self):
        self.assertEqual(self.call("get_all", "items", output="[[1, 2], [3]]")[0], [1, 2, 3])

    def test_sends_the_payload_through_the_standard_input(self):
        _, call = self.call("post", "items", {"body": "`x`"}, output="{}")

        self.assertEqual(json.loads(call.kwargs["input"]), {"body": "`x`"})

    def test_returns_the_data_of_a_query(self):
        self.assertEqual(self.call("graphql", "query", {}, output='{"data": {"a": 1}}')[0], {"a": 1})

    def test_reads_an_object_and_a_diff(self):
        self.assertEqual(self.call("get", "item", output='{"a": 1}')[0], {"a": 1})
        self.assertEqual(self.call("pull_request_diff", "owner/name", 7, output="+two")[0], "+two")

    def test_a_refused_call_is_an_error(self):
        with self.assertRaisesRegex(ReviewError, "HTTP 403"):
            self.call("get", "item", code=1, error="gh: Forbidden (HTTP 403)")

    def test_a_query_that_fails_inside_a_200_is_an_error(self):
        with self.assertRaisesRegex(ReviewError, "no access"):
            self.call("graphql", "query", {}, output='{"data": null, "errors": [{"message": "no access"}]}')
