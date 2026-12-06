"""Work the claims queue with the UnderCover Agent.

uv run -m agent                works every waiting claim
uv run -m agent --limit 5      works at most five, leaving the rest waiting
uv run -m agent CLM-1001       works one claim
"""

import argparse

from agent.harness import work_claim, work_queue
from agent.main import call_backend


def main(args: list[str]) -> None:
    """Work the claim named on the command line, or run the queue."""
    parser = argparse.ArgumentParser(prog="agent", description=__doc__)
    parser.add_argument("claim_id", nargs="?", help="work only this claim")
    parser.add_argument("--limit", type=int, default=0, help="cap the run")
    options = parser.parse_args(args)
    if options.claim_id and options.limit:
        parser.error("a single claim and --limit don't go together")
    if options.claim_id:
        print(work_claim(options.claim_id))
        decision = call_backend("GET", f"/api/claims/{options.claim_id}")["decision"]
        if decision:
            print(decision["reason"])
    else:
        work_queue(options.limit)


if __name__ == "__main__":
    import sys

    main(sys.argv[1:])
