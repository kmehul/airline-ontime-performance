"""Collects newly published source files into the Databricks volume.

Usage: python -m src.collect [--source all|SOURCE] [--from YYYY-MM] [--to YYYY-MM] [--status-file PATH]
Sources: bts_ontime, t100_domestic, t100_international, dgca_monthly, dgca_quarterly.
Without --from and --to, it covers every month from the start of the project's window to last month.
Such a run of all sources also writes the data status page to --status-file, when it is given.
"""

import argparse
import datetime as dt
import os
import sys
import tempfile
from pathlib import Path

from . import bts_ontime, dgca, months, report, status, t100, web
from .check_connections import hide, mask_in_github_logs
from .report import FAILED, Outcome
from .settings import FIRST_MONTH
from .volume import Volume

SOURCES = {
    source.SOURCE: source
    for source in (bts_ontime, t100.domestic, t100.international, dgca.monthly, dgca.quarterly)
}


def parse_args(argv):
    parser = argparse.ArgumentParser(prog="python -m src.collect", description=__doc__.splitlines()[0])
    parser.add_argument("--source", default="all", choices=["all", *SOURCES])
    parser.add_argument("--from", dest="first", default="", help="first month, YYYY-MM")
    parser.add_argument("--to", dest="last", default="", help="last month, YYYY-MM")
    parser.add_argument("--status-file", default="", help="where a full run writes the data status page")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    mask_in_github_logs()
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    try:
        periods = months.between(args.first or FIRST_MONTH, args.last or months.previous(now.date()))
    except ValueError as error:
        raise SystemExit(f"error: {error}") from error
    unset = [name for name in ("DATABRICKS_HOST", "DATABRICKS_TOKEN") if not os.environ.get(name)]
    if unset:
        raise SystemExit(f"error: secret not set: {', '.join(unset)}")
    names = list(SOURCES) if args.source == "all" else [args.source]
    session, volume, outcomes = web.new_session(), Volume(), []
    with tempfile.TemporaryDirectory() as workdir:
        for name in names:
            try:
                outcomes += SOURCES[name].collect(session, volume, periods, workdir, now)
            except Exception as error:  # one source failing does not stop the others
                outcomes.append(Outcome(name, "", FAILED, f"{type(error).__name__}: {error}"))
    failures = report.write(outcomes, hide)
    if args.status_file:
        write_status(args, volume, outcomes, now)
    return 1 if failures else 0


def write_status(args, volume, outcomes, now):
    """Writes the data status page, but only after a full run: all sources over the whole window."""
    if args.source != "all" or args.first or args.last:
        print("Status page not written: only a run of all sources over the whole window writes it.", flush=True)
        return
    try:
        held = {name: sorted(volume.latest_records(name)) for name in SOURCES}
    except Exception as error:  # the collection's result stands even when the volume cannot be read again
        print(f"Status page not written: {type(error).__name__}: {hide(error)}", flush=True)
        return
    Path(args.status_file).write_text(status.page(held, outcomes, now, hide), encoding="utf-8")
    print(f"Status page written to {args.status_file}", flush=True)


if __name__ == "__main__":
    sys.exit(main())
