"""The data status page: what the volume holds for each source and what the latest full run found.

The monthly workflow commits the page to the repository as docs/data_status.md.
"""

from .report import FAILED, MISSING, NOT_PUBLISHED, STORED

NAMES = {
    "bts_ontime": "US flight records (BTS On-Time Performance)",
    "t100_domestic": "US flight counts (BTS T-100 Domestic Segment)",
    "t100_international": "India-US flight counts (BTS T-100 International Segment)",
    "dgca_monthly": "India's monthly airline reports (DGCA)",
    "dgca_quarterly": "India's quarterly international tables (DGCA)",
}
SECTIONS = [
    ("Stored in this run", STORED, "Nothing new or changed."),
    ("Gaps at the source", MISSING, "None."),
    ("Failed in this run", FAILED, "None."),
]


def page(held, outcomes, now, hide=str):
    """The page as Markdown. held: {source: periods in the volume}; outcomes: the full run's results."""
    lines = [
        "# Data status",
        "",
        "Refreshed after each full run of the monthly collection, which checks every source for newly published or "
        "corrected files. Periods are months (YYYY-MM) or quarters (YYYY-Qn).",
        "",
        f"Last full run: {now.day} {now:%B %Y, %H:%M} UTC",
        "",
        "| Source | Periods stored | Latest stored | Not published yet |",
        "|---|---|---|---|",
    ]
    for source, name in NAMES.items():
        periods = sorted(held.get(source, []))
        stored = f"{len(periods)}, from {periods[0]}" if periods else "none"
        latest = periods[-1] if periods else "none"
        waiting = ", ".join(o.period for o in outcomes if o.source == source and o.status == NOT_PUBLISHED)
        lines.append(f"| {name} | {stored} | {latest} | {waiting or 'none'} |")
    for title, status, nothing in SECTIONS:
        found = [outcome for outcome in outcomes if outcome.status == status]
        lines += ["", f"## {title}", ""]
        lines += [f"- {line(outcome, hide)}" for outcome in found] or [nothing]
    return "\n".join(lines) + "\n"


def line(outcome, hide):
    """One result as '<source>, <period>: <detail>', leaving out a period or detail the result does not have."""
    where = NAMES.get(outcome.source, outcome.source) + (f", {outcome.period}" if outcome.period else "")
    return f"{where}: {hide(outcome.detail)}" if outcome.detail else where
