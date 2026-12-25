"""US flight records (BTS On-Time Reporting): one zip per month from a fixed address."""

import time
from pathlib import Path

from . import checks, months, web
from .report import FAILED, MISSING, NOT_PUBLISHED, STORED, UNCHANGED, Outcome
from .settings import PAUSE

SOURCE = "bts_ontime"
URL = (
    "https://transtats.bts.gov/PREZIP/"
    "On_Time_Reporting_Carrier_On_Time_Performance_1987_present_{year}_{month}.zip"
)
# Every column the project uses from this source
REQUIRED_COLUMNS = (
    "Year", "Month", "FlightDate", "Reporting_Airline", "DOT_ID_Reporting_Airline",
    "Flight_Number_Reporting_Airline", "Tail_Number", "OriginAirportID", "Origin", "DestAirportID", "Dest",
    "CRSDepTime", "DepTimeBlk", "DepDelayMinutes", "DepDel15", "TaxiOut", "CRSArrTime", "ArrDelayMinutes",
    "ArrDel15", "Cancelled", "CancellationCode", "Diverted", "CRSElapsedTime", "ActualElapsedTime",
    "CarrierDelay", "WeatherDelay", "NASDelay", "SecurityDelay", "LateAircraftDelay",
)
CHECKS = ["complete", "one CSV", "expected columns", "has rows", "right month"]


def url_for(period):
    year, month = months.split(period)
    return URL.format(year=year, month=month)


def collect(session, volume, periods, workdir, now):
    """Stores every period not stored yet, and stored periods whose file has changed at BTS.
    Returns one Outcome per period."""
    stored = volume.latest_records(SOURCE)
    outcomes = []
    for period in periods:
        url = url_for(period)
        record = stored.get(period)
        reason = "new"
        if record:
            probe = web.probe(session, url)
            time.sleep(PAUSE)
            if probe.status == 404:
                outcomes.append(Outcome(SOURCE, period, MISSING, "stored earlier, no longer offered"))
                continue
            known = record["files"][0]
            if (probe.size, probe.last_modified) == (known["bytes"], known["last_modified"]):
                outcomes.append(Outcome(SOURCE, period, UNCHANGED))
                continue
            reason = "changed at BTS"
        outcomes.append(fetch(session, volume, period, url, workdir, now, reason))
        time.sleep(PAUSE)
    return outcomes


def fetch(session, volume, period, url, workdir, now, reason):
    """Downloads one month, checks it and stores it with its download record."""
    path = Path(workdir) / url.rsplit("/", 1)[1]
    try:
        size, _, last_modified = web.download(session, url, path)
        year, month = months.split(period)
        csv_name, rows = checks.check_zip_csv(path, year, month, "Year", "Month", REQUIRED_COLUMNS)
    except web.NotPublished:
        path.unlink(missing_ok=True)
        return Outcome(SOURCE, period, NOT_PUBLISHED)
    except (web.DownloadError, checks.CheckFailed) as error:
        path.unlink(missing_ok=True)
        return Outcome(SOURCE, period, FAILED, str(error))
    record = {
        "source": SOURCE,
        "period": period,
        "downloaded_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "reason": reason,
        "files": [{
            "name": path.name, "url": url, "bytes": size, "sha256": checks.sha256(path),
            "last_modified": last_modified, "csv": csv_name, "rows": rows,
        }],
        "checks_passed": CHECKS,
    }
    volume.store(SOURCE, period, now.strftime("%Y-%m-%dT%H%M%SZ"), [path], record)
    path.unlink()
    return Outcome(SOURCE, period, STORED, f"{reason}: {rows:,} rows, {size / 1e6:.1f} MB")
