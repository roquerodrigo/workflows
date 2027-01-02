from pull_request_review.review_thread import ReviewThread

APPROVE = "APPROVE"
REQUEST_CHANGES = "REQUEST_CHANGES"
COMMENT = "COMMENT"


def decide_verdict(threads: list[ReviewThread], reviewed_commit: str, head_commit: str) -> str:
    if any(not thread.is_resolved for thread in threads):
        return REQUEST_CHANGES

    # Commits pushed during the review were not read, so nothing vouches for them.
    return APPROVE if reviewed_commit == head_commit else COMMENT
