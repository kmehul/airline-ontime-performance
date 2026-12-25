"""US flight counts from the T-100 Segment tables: one download per month through TranStats' form.

T-100 months fill in over time (Air India's rows arrive about five months after the US airlines'),
so every run downloads the latest 12 months again and keeps a new copy only when the data changed.
"""

import time
from dataclasses import dataclass

import requests

from . import checks, months, transtats
from .report import FAILED, MISSING, NOT_PUBLISHED, STORED, UNCHANGED, Outcome
from .settings import PAUSE

REFRESH_MONTHS = 12
CHECKS = ["one CSV", "expected columns", "has rows", "right month"]


@dataclass(frozen=True)
class Table:
    source: str
    table_id: str  # TranStats' code for the table
    geography: str  # the form's Geography setting
    required_columns: tuple  # every column the project uses from this table
    india_only: bool = False  # every row must have India at one end


DOMESTIC = Table(
    "t100_domestic", "FIM", "All",
    ("YEAR", "QUARTER", "MONTH", "UNIQUE_CARRIER", "AIRLINE_ID", "ORIGIN_AIRPORT_ID", "ORIGIN",
     "DEST_AIRPORT_ID", "DEST", "CLASS", "DEPARTURES_PERFORMED", "SEATS", "PASSENGERS"),
)
INTERNATIONAL = Table(
    "t100_international", "FJE", "India",
    ("YEAR", "QUARTER", "MONTH", "UNIQUE_CARRIER", "AIRLINE_ID", "ORIGIN_AIRPORT_ID", "ORIGIN",
     "ORIGIN_COUNTRY", "DEST_AIRPORT_ID", "DEST", "DEST_COUNTRY", "CLASS", "DEPARTURES_PERFORMED",
     "SEATS", "PASSENGERS"),
    india_only=True,
)


def india_at_one_end(row):
    if "IN" not in (row["ORIGIN_COUNTRY"], row["DEST_COUNTRY"]):
        return "has no India end"
    return None


class T100Source:
    def __init__(self, table):
        self.table = table
        self.SOURCE = table.source

    def collect(self, session, volume, periods, workdir, now):
        """Stores months not stored yet, and months in the refresh window whose data changed."""
        table, outcomes = self.table, []
        form = transtats.Form(session, table.table_id)
        latest = form.latest or periods[-1]
        refresh = set(months.between(months.shift(latest, 1 - REFRESH_MONTHS), latest))
        stored = volume.latest_records(table.source)
        for period in periods:
            if period > latest:
                outcomes.append(Outcome(table.source, period, NOT_PUBLISHED, f"TranStats has data to {latest}"))
                continue
            record = stored.get(period)
            if record and period not in refresh:
                outcomes.append(Outcome(table.source, period, UNCHANGED))
                continue
            outcomes.append(self.fetch(form, volume, period, record, workdir, now))
            time.sleep(PAUSE)
        return outcomes

    def fetch(self, form, volume, period, record, workdir, now):
        """Downloads one month, checks it and stores it unless it matches the stored copy."""
        table = self.table
        year, month = months.split(period)
        path = None
        try:
            path = form.download(table.geography, year, month, workdir)
            if path is None:
                return Outcome(table.source, period, MISSING if record else NOT_PUBLISHED, "no data at TranStats")
            rule = india_at_one_end if table.india_only else None
            csv_name, rows = checks.check_zip_csv(path, year, month, "YEAR", "MONTH", table.required_columns, rule)
            content = checks.csv_sha256(path)
        except (transtats.FormError, checks.CheckFailed, requests.RequestException) as error:
            if path:
                path.unlink(missing_ok=True)
            return Outcome(table.source, period, FAILED, f"{type(error).__name__}: {error}")
        if record and record["files"][0].get("csv_sha256") == content:
            path.unlink()
            return Outcome(table.source, period, UNCHANGED, "same data as the stored copy")
        reason = "changed at BTS" if record else "new"
        new_record = {
            "source": table.source,
            "period": period,
            "downloaded_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "reason": reason,
            "files": [{
                "name": path.name, "url": form.url,
                "form": {"geography": table.geography, "year": year, "month": month, "fields": "all"},
                "bytes": path.stat().st_size, "sha256": checks.sha256(path),
                "csv": csv_name, "csv_sha256": content, "rows": rows,
            }],
            "checks_passed": CHECKS + (["India at one end"] if table.india_only else []),
        }
        volume.store(table.source, period, now.strftime("%Y-%m-%dT%H%M%SZ"), [path], new_record)
        path.unlink()
        return Outcome(table.source, period, STORED, f"{reason}: {rows:,} rows")


domestic = T100Source(DOMESTIC)
international = T100Source(INTERNATIONAL)
