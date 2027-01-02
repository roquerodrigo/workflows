from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ReviewThread:
    id: str
    first_comment_id: int
    path: str
    line: int | None
    is_resolved: bool
    resolved_by: str | None
    comments: tuple[dict[str, str], ...]
