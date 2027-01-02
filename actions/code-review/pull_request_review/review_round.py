from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ReviewRound:
    commit: str
    previous_commit: str | None
    """Commit of the last review, or None when this is the first."""
