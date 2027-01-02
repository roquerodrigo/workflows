from pathlib import Path

from pull_request_review.review_round import ReviewRound

PROMPTS = Path(__file__).parents[1] / "prompts"


def build_prompt(review_round: ReviewRound, *, pull_request: str, directory: Path, instructions: str) -> str:
    name = "first-review.md" if review_round.previous_commit is None else "follow-up.md"
    values = {
        "{pull_request}": pull_request,
        "{directory}": str(directory),
        "{conclusion}": (PROMPTS / "conclusion.md").read_text(encoding="utf-8").strip(),
        "{instructions}": instructions.strip(),
    }
    prompt = (PROMPTS / name).read_text(encoding="utf-8")
    # The instructions go last, so that a placeholder written in them stays as it is.
    prompt = prompt.replace("{conclusion}", values.pop("{conclusion}"))
    for placeholder, value in values.items():
        prompt = prompt.replace(placeholder, value)

    return prompt.strip() + "\n"
