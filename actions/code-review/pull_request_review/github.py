import json
import subprocess
from typing import Any

from pull_request_review.review_error import ReviewError

TIMEOUT_SECONDS = 60


class GitHub:
    """The API through `gh`, which reads the token from the environment."""

    def get(self, resource: str) -> Any:
        return json.loads(self._run("api", resource))

    def get_all(self, resource: str) -> list[Any]:
        pages = json.loads(self._run("api", "--paginate", "--slurp", resource))

        return [item for page in pages for item in page]

    def post(self, resource: str, payload: dict[str, Any]) -> Any:
        return json.loads(self._run("api", "--method", "POST", resource, "--input", "-", stdin=json.dumps(payload)))

    def graphql(self, query: str, variables: dict[str, Any]) -> Any:
        request = json.dumps({"query": query, "variables": variables})
        response = json.loads(self._run("api", "graphql", "--input", "-", stdin=request))
        if response.get("errors"):
            raise ReviewError(f"Failed to query GitHub: {response['errors'][0].get('message')}")

        return response["data"]

    def pull_request_diff(self, repository: str, number: int) -> str:
        return self._run("api", "--header", "Accept: application/vnd.github.diff", f"repos/{repository}/pulls/{number}")

    @staticmethod
    def _run(*arguments: str, stdin: str | None = None) -> str:
        completed = subprocess.run(
            ["gh", *arguments], input=stdin, capture_output=True, text=True, timeout=TIMEOUT_SECONDS, check=False
        )
        if completed.returncode != 0:
            raise ReviewError(f"Failed to call GitHub: {completed.stderr.strip()[-300:]}")

        return completed.stdout
