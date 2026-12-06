"""Work a claim with the UnderCover Agent: uv run -m agent CLM-1001"""

import sys

from agent.harness import work_claim
from agent.main import call_backend


def main(args: list[str]) -> None:
    """Work the claim named on the command line and print its decision and reason."""
    print(work_claim(args[0]))
    decision = call_backend("GET", f"/api/claims/{args[0]}")["decision"]
    if decision:
        print(decision["reason"])


if __name__ == "__main__":
    main(sys.argv[1:])
