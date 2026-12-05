"""Run the agent from the command line: every waiting claim, or the claims named."""

import sys
import uuid

from agent.main import backend, run


def describe(error: Exception) -> str:
    """Return a one-line description of what went wrong."""
    response = getattr(error, "response", None)
    if response is not None:
        return str(response.json()["detail"])
    return f"{type(error).__name__}: {error}"


def main(claim_ids: list[str]) -> int:
    """Work the claims in order and return the number that failed."""
    if not claim_ids:
        with backend() as client:
            claims = client.get("/api/claims").json()
        claim_ids = [c["claim_id"] for c in claims if c["status"] == "waiting"]
    failed = 0
    for claim_id in claim_ids:
        try:
            print(f"{claim_id}: {run(claim_id, f'{claim_id}-{uuid.uuid4().hex[:8]}')}")
        except Exception as error:  # noqa: BLE001
            failed += 1
            print(f"{claim_id}: failed: {describe(error)}")
    return failed


if __name__ == "__main__":
    sys.exit(min(main(sys.argv[1:]), 1))
