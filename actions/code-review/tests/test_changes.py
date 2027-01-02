import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from pull_request_review.changes import changes_to_review
from pull_request_review.review_round import ReviewRound

WHOLE = "the whole pull request"


class FakeGitHub:
    def __init__(self, *files):
        self._files = files

    def pull_request_diff(self, _repository, _number):
        return WHOLE

    def get_all(self, _resource):
        return [{"filename": file} for file in self._files]


class ChangesToReviewTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        origin, clone = Path(directory.name) / "origin", Path(directory.name) / "clone"
        origin.mkdir()
        os.chdir(origin)
        self.git("init", "--quiet", "--initial-branch=main")
        self.git("config", "uploadpack.allowAnySHA1InWant", "true")
        self.before = self.commit({"app.py": "one\n", "other.py": "one\n"})
        self.after = self.commit({"app.py": "two\n", "other.py": "two\n"})
        self.git("clone", "--quiet", "--depth=1", f"file://{origin}", str(clone))
        os.chdir(clone)

    def git(self, *arguments):
        identity = ("-c", "user.name=Jane Doe", "-c", "user.email=jane@example.com", "-c", "commit.gpgsign=false")
        command = ["git", *identity, *arguments]

        return subprocess.run(command, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, files):
        for name, text in files.items():
            Path(name).write_text(text, encoding="utf-8")

        self.git("add", "--all")
        self.git("commit", "--quiet", "--no-verify", "--message", "test")

        return self.git("rev-parse", "HEAD")

    def changes(self, previous, *files):
        return changes_to_review(FakeGitHub(*files), "owner/name", 7, ReviewRound(self.after, previous))

    def test_shows_only_what_changed_in_the_files_of_the_pull_request(self):
        changes = self.changes(self.before, "app.py")

        self.assertIn("-one\n+two", changes)
        self.assertNotIn("other.py", changes)

    def test_falls_back_to_the_whole_pull_request(self):
        for previous in (None, "0" * 40):
            with self.subTest(previous):
                self.assertEqual(self.changes(previous, "app.py"), WHOLE)

    def test_a_pull_request_without_files_has_nothing_to_review(self):
        self.assertEqual(self.changes(self.before), "")
