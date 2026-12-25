"""What happened to each period in a run, printed to the log and to the run's GitHub summary page."""

import os
from collections import Counter
from dataclasses import dataclass

STORED, UNCHANGED, NOT_PUBLISHED, MISSING, FAILED = (
    "stored", "unchanged", "not published yet", "missing at source", "failed",
)


@dataclass
class Outcome:
    source: str
    period: str
    status: str
    detail: str = ""


def write(outcomes, hide=str):
    """Prints one line per period and adds a summary to GitHub's run page. Returns the number of failures."""
    for outcome in outcomes:
        print(f"{outcome.status:<18} {outcome.source:<14} {outcome.period:<8} {hide(outcome.detail)}", flush=True)
    counts = Counter((outcome.source, outcome.status) for outcome in outcomes)
    summary = ["## Collection", "", "| Source | Result | Periods |", "|---|---|---|"]
    summary += [f"| {source} | {status} | {count} |" for (source, status), count in sorted(counts.items())]
    worth_reading = [outcome for outcome in outcomes if outcome.status != UNCHANGED]
    if worth_reading:
        summary += ["", "| Source | Period | Result | Detail |", "|---|---|---|---|"]
        summary += [
            f"| {o.source} | {o.period} | {o.status} | {hide(o.detail).replace('|', '/')} |" for o in worth_reading
        ]
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as page:
            page.write("\n".join(summary) + "\n")
    failures = sum(outcome.status == FAILED for outcome in outcomes)
    print(f"\nResult: {failures} failed" if failures else "\nResult: no failures", flush=True)
    return failures
