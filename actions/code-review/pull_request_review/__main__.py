import argparse
import json
import os
import sys
import uuid
from dataclasses import asdict
from pathlib import Path

from pull_request_review.changes import changes_to_review
from pull_request_review.github import GitHub
from pull_request_review.prompt import build_prompt
from pull_request_review.review_error import ReviewError
from pull_request_review.review_history import ReviewHistory
from pull_request_review.review_request import ReviewRequest
from pull_request_review.review_round import ReviewRound
from pull_request_review.review_threads import ReviewThreads
from pull_request_review.verdict import decide_verdict


def main() -> int:
    arguments = _parse_arguments()
    github = GitHub()
    repository = os.environ["GITHUB_REPOSITORY"]
    # What asks for the first review knows the branch and not the number.
    number = int(os.environ.get("REVIEW_PULL_REQUEST") or 0)
    history = ReviewHistory(github, repository, number)
    threads = ReviewThreads(github, repository, number)
    try:
        match arguments.command:
            case "plan":
                _plan(history)
            case "brief":
                _brief(github, threads, repository, number)
            case "reply":
                threads.reply(arguments.thread, _read_text(arguments.file))
                print("Replied")
            case "resolve":
                threads.resolve(arguments.thread)
                print("Resolved")
            case "reopen":
                threads.reopen(arguments.thread)
                print("Reopened")
            case "conclude":
                _conclude(history, threads, _read_text(arguments.file))
            case "request":
                _request(ReviewRequest(github, repository), number)
            case "verify":
                state = history.require_verdict(os.environ["REVIEW_COMMIT"], int(os.environ["REVIEW_LAST_ID"]))
                print(f"Result: {state}")
    except ReviewError as error:
        print(
            f"::error::{error}" if arguments.command in ("plan", "brief", "verify", "request") else error,
            file=sys.stderr,
        )

        return 1

    return 0


def _parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="pr-review")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("plan", "brief", "verify", "request"):
        commands.add_parser(name)

    for name in ("resolve", "reopen"):
        commands.add_parser(name).add_argument("thread")

    reply = commands.add_parser("reply")
    reply.add_argument("thread")
    reply.add_argument("file", type=Path)
    commands.add_parser("conclude").add_argument("file", type=Path)

    return parser.parse_args()


def _plan(history: ReviewHistory) -> None:
    review_round = history.next_round()
    if review_round is None:
        print("::notice::Not reviewed: the pull request is closed")
        _write_output("commit", "")

        return

    _write_output("commit", review_round.commit)
    _write_output("previous-commit", review_round.previous_commit or "")
    _write_output("last-review-id", str(history.last_review_id()))


def _brief(github: GitHub, threads: ReviewThreads, repository: str, number: int) -> None:
    directory = Path(os.environ["REVIEW_DIRECTORY"])
    directory.mkdir(parents=True, exist_ok=True)
    review_round = ReviewRound(os.environ["REVIEW_COMMIT"], os.environ["REVIEW_PREVIOUS_COMMIT"] or None)
    if review_round.previous_commit is not None:
        conversations = json.dumps([asdict(thread) for thread in threads.all()], indent=2, ensure_ascii=False)
        (directory / "conversations.json").write_text(conversations, encoding="utf-8")
        changes = changes_to_review(github, repository, number, review_round)
        (directory / "changes.diff").write_text(changes, encoding="utf-8")

    prompt = build_prompt(
        review_round,
        pull_request=f"{repository}/pull/{number}",
        directory=directory,
        instructions=os.environ["REVIEW_INSTRUCTIONS"],
    )
    _write_output("prompt", prompt)


def _request(request: ReviewRequest, number: int) -> None:
    if number:
        print(request.for_author(number))
    else:
        print(request.for_new_pull_request(head=os.environ["REVIEW_HEAD"], commit=os.environ["REVIEW_COMMIT"]))


def _conclude(history: ReviewHistory, threads: ReviewThreads, summary: str) -> None:
    commit = os.environ["REVIEW_COMMIT"]
    verdict = decide_verdict(threads.all(), commit, history.head_commit())
    history.submit(commit, verdict, summary)
    print(f"Submitted: {verdict}")


def _read_text(file: Path) -> str:
    try:
        text = file.read_text(encoding="utf-8").strip()
    except OSError as error:
        raise ReviewError(f"Failed to read {file}: {error.strerror}") from error

    if not text:
        raise ReviewError(f"Failed to read {file}: it is empty")

    return text


def _write_output(name: str, value: str) -> None:
    # A random delimiter, so that no value can close it and add an output of its own.
    delimiter = uuid.uuid4().hex
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
        output.write(f"{name}<<{delimiter}\n{value}\n{delimiter}\n")


if __name__ == "__main__":
    sys.exit(main())
