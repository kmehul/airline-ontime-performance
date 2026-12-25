"""Checks that the pipeline can reach every data source, the Databricks volume and the database.

Run from GitHub Actions by .github/workflows/connection_check.yml. Prints one line per
check, adds the same lines to the run's summary page, and exits with status 1 if any
check fails. Secrets are read from environment variables and never printed.
"""

import csv
import io
import logging
import os
import re
import sys
import time
import zipfile
from urllib.parse import urljoin, urlsplit

import requests
from bs4 import BeautifulSoup

USER_AGENT = "airline-ontime-performance (+https://github.com/kmehul/airline-ontime-performance)"
TIMEOUT = 120  # seconds; TranStats can take a while to build a download
PAUSE = 2  # seconds between requests to the same site

BTS_ZIP = (
    "https://transtats.bts.gov/PREZIP/"
    "On_Time_Reporting_Carrier_On_Time_Performance_1987_present_{year}_{month}.zip"
)
# TranStats sends visitors to its homepage unless the address also names the database.
TRANSTATS_FORM = (
    "https://www.transtats.bts.gov/DL_SelectFields.aspx?gnoyr_VQ={table}&QO_fu146_anzr=Nv4%20Pn44vr45"
)
DGCA_QUARTERLY = (
    "https://public-prd-dgca.s3.ap-south-1.amazonaws.com/InventoryList/dataReports/"
    "aviationDataStatistics/airTransport/international/quaterly/{name}"
)
DGCA_WEBSITE = "https://www.dgca.gov.in/digigov-portal/"
VOLUME = "/Volumes/workspace/airline/raw"
SECRETS = ("DATABRICKS_HOST", "DATABRICKS_TOKEN", "NEON_DATABASE_URL")

ZIP_START = b"PK\x03\x04"  # every zip file, including .xlsx, starts with these bytes
# TranStats boxes that set download options rather than pick data fields
TRANSTATS_OPTIONS = {
    "chkAllVars", "chkAllGroups", "chkDownloadZip", "chkshowNull",
    "chkMergeSub", "chkDocument", "chkTermDef",
}

results = []


def secret_parts():
    """Every secret value, plus the host, user name and password inside any secret address."""
    parts = set()
    for name in SECRETS:
        value = os.environ.get(name, "")
        if not value:
            continue
        parts.add(value)
        address = urlsplit(value)
        parts.update(p for p in (address.hostname, address.username, address.password) if p)
    return sorted(parts, key=len, reverse=True)


def mask_in_github_logs():
    """Asks GitHub to hide the parts of each secret it would not hide on its own."""
    if os.environ.get("GITHUB_ACTIONS") == "true":
        for part in secret_parts():
            print(f"::add-mask::{part}", flush=True)


def hide(text):
    text = str(text)
    for part in secret_parts():
        text = text.replace(part, "***")
    return " ".join(text.split())[:300]


def report(status, check, detail):
    detail = hide(detail)
    results.append((status, check, detail))
    print(f"{status:<5} {check:<24} {detail}", flush=True)


def size_text(size):
    if not size:
        return "size not sent"
    return f"{size / 1e6:.1f} MB" if size >= 1e6 else f"{size / 1e3:.0f} KB"


def first_bytes(session, url):
    """Asks for a file's first 4 bytes. Returns the response, those bytes and the file size if sent."""
    response = session.get(url, headers={"Range": "bytes=0-3"}, stream=True, timeout=TIMEOUT)
    start = response.raw.read(4) if response.ok else b""
    response.close()
    size = None
    if response.status_code == 206:
        match = re.search(r"/(\d+)$", response.headers.get("Content-Range", ""))
        size = int(match.group(1)) if match else None
    elif response.headers.get("Content-Length", "").isdigit():
        size = int(response.headers["Content-Length"])
    return response, start, size


def check_bts(session):
    response, start, size = first_bytes(session, BTS_ZIP.format(year=2026, month=8))
    if response.ok and start == ZIP_START:
        resumable = "resumable" if response.status_code == 206 else "not resumable"
        modified = response.headers.get("Last-Modified", "not sent")
        report("OK", "BTS flight records", f"August 2026 zip, {size_text(size)}, {resumable}, Last-Modified {modified}")
    else:
        kind = response.headers.get("Content-Type", "no content type")
        report("FAIL", "BTS flight records", f"August 2026: HTTP {response.status_code}, {kind}")
    time.sleep(PAUSE)
    response, start, _ = first_bytes(session, BTS_ZIP.format(year=2027, month=1))
    kind = response.headers.get("Content-Type", "no content type")
    is_zip = "yes" if start == ZIP_START else "no"
    report("INFO", "BTS unpublished month", f"January 2027: HTTP {response.status_code}, {kind}, zip: {is_zip}")


def transtats_request(html, geography, year, period):
    """Returns the form address and the fields that TranStats' Download button sends,
    with every data field selected."""
    page = BeautifulSoup(html, "html.parser")
    button = page.find("input", attrs={"name": "btnDownload"})
    if button is None:
        raise ValueError("download button not found on the page")
    form = button.find_parent("form")
    fields, data_fields = {}, 0
    for box in form.find_all("input"):
        name, kind = box.get("name"), (box.get("type") or "text").lower()
        if not name:
            continue
        if kind in ("hidden", "text"):
            fields[name] = box.get("value", "")
        elif kind == "checkbox" and name not in TRANSTATS_OPTIONS and re.fullmatch(r"[A-Z0-9_]+", name):
            fields[name] = box.get("value", "on")
            data_fields += 1
    wanted = {"cboGeography": geography, "cboYear": str(year), "cboPeriod": str(period)}
    for select in form.find_all("select"):
        name = select.get("name")
        offered = [option.get("value", option.get_text(strip=True)) for option in select.find_all("option")]
        if not name or not offered:
            continue
        if name in wanted:
            if wanted[name] not in offered:
                raise ValueError(f"{name} does not offer {wanted[name]}")
            fields[name] = wanted[name]
        else:
            chosen = select.find("option", selected=True) or select.find("option")
            fields[name] = chosen.get("value", chosen.get_text(strip=True))
    missing = sorted(set(wanted) - set(fields))
    if missing:
        raise ValueError(f"form has no {', '.join(missing)}")
    fields["btnDownload"] = button.get("value", "Download")
    return form.get("action", ""), fields, data_fields


def read_t100_zip(content, year, month):
    """Opens a T-100 International download and returns (rows, columns, problems)."""
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        names = archive.namelist()
        if len(names) != 1 or not names[0].lower().endswith(".csv"):
            return 0, 0, [f"expected one CSV, found {names}"]
        with archive.open(names[0]) as raw:
            reader = csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig", errors="replace", newline=""))
            rows = list(reader)
            columns = reader.fieldnames or []
    needed = {"YEAR", "MONTH", "ORIGIN_COUNTRY", "DEST_COUNTRY"}
    if needed - set(columns):
        return len(rows), len(columns), [f"missing columns {sorted(needed - set(columns))}"]
    problems = []
    if not rows:
        problems.append("no rows")
    if any(row["YEAR"] != str(year) or row["MONTH"] != str(month) for row in rows):
        problems.append("rows from another month")
    if any("IN" not in (row["ORIGIN_COUNTRY"], row["DEST_COUNTRY"]) for row in rows):
        problems.append("rows without India at either end")
    return len(rows), len(columns), problems


def check_transtats(session):
    page = session.get(TRANSTATS_FORM.format(table="FJE"), timeout=TIMEOUT)  # T-100 International Segment
    if page.status_code != 200 or "DL_SelectFields" not in page.url:
        report("FAIL", "TranStats form", f"HTTP {page.status_code}, ended at {page.url}")
        return
    action, fields, data_fields = transtats_request(page.text, "India", 2026, 1)
    report("OK", "TranStats form", f"T-100 International download page, {data_fields} data fields")
    time.sleep(PAUSE)
    response = session.post(urljoin(page.url, action), data=fields, headers={"Referer": page.url}, timeout=TIMEOUT)
    if response.status_code != 200 or not response.content.startswith(ZIP_START):
        kind = response.headers.get("Content-Type", "no content type")
        report("FAIL", "TranStats download", f"HTTP {response.status_code}, {kind}, {len(response.content)} bytes")
        return
    match = re.search(r'filename="?([^";]+)', response.headers.get("Content-Disposition", ""))
    file_name = match.group(1) if match else "no file name"
    rows, columns, problems = read_t100_zip(response.content, 2026, 1)
    detail = f"January 2026, India: {file_name}, {rows} rows, {columns} columns"
    if problems:
        report("FAIL", "TranStats download", f"{detail}; {'; '.join(problems)}")
    else:
        report("OK", "TranStats download", f"{detail}, every row for that month with India at one end")


def check_dgca(session):
    response, start, size = first_bytes(session, DGCA_QUARTERLY.format(name="26Q3_1.xlsx"))
    if response.ok and start == ZIP_START:
        modified = response.headers.get("Last-Modified", "not sent")
        report("OK", "DGCA file storage", f"26Q3_1.xlsx, {size_text(size)}, Last-Modified {modified}")
    else:
        report("FAIL", "DGCA file storage", f"26Q3_1.xlsx: HTTP {response.status_code}")
    response = session.get(DGCA_WEBSITE, timeout=TIMEOUT)
    report("OK" if response.status_code == 200 else "FAIL", "DGCA website", f"HTTP {response.status_code}")


def check_volume():
    from databricks.sdk import WorkspaceClient
    from databricks.sdk.core import Config
    from databricks.sdk.errors import NotFound

    logging.getLogger("databricks.sdk").setLevel(logging.ERROR)  # keeps routine SDK notices out of the log
    # Host and token come from DATABRICKS_HOST and DATABRICKS_TOKEN. Retries stop after a minute
    # (the SDK's default is five).
    client = WorkspaceClient(config=Config(retry_timeout_seconds=60, http_timeout_seconds=60))
    try:
        client.files.get_directory_metadata(VOLUME)
    except NotFound:
        report("FAIL", "Databricks volume", f"{VOLUME} not found; create the airline schema and raw volume first")
        return
    folder = f"{VOLUME}/_connection_check"
    path = f"{folder}/check.txt"
    payload = b"connection check"
    client.files.create_directory(folder)
    client.files.upload(path, io.BytesIO(payload), overwrite=True)
    returned = client.files.download(path).contents.read()
    client.files.delete(path)
    client.files.delete_directory(folder)
    if returned == payload:
        report("OK", "Databricks volume", f"wrote, read back and deleted a test file in {VOLUME}")
    else:
        report("FAIL", "Databricks volume", f"test file came back as {len(returned)} bytes, expected {len(payload)}")


def check_database():
    import psycopg

    with psycopg.connect(os.environ["NEON_DATABASE_URL"], connect_timeout=30) as connection:
        version = connection.execute("SHOW server_version").fetchone()[0]
    report("OK", "Neon database", f"connected, PostgreSQL {version.split()[0]}")


def write_summary():
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not path:
        return
    lines = ["## Connection check", "", "| Result | Check | Detail |", "|---|---|---|"]
    lines += [f"| {status} | {check} | {detail.replace('|', '/')} |" for status, check, detail in results]
    with open(path, "a", encoding="utf-8") as summary:
        summary.write("\n".join(lines) + "\n")


def main():
    mask_in_github_logs()
    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT
    checks = [
        ("BTS flight records", (), lambda: check_bts(session)),
        ("TranStats", (), lambda: check_transtats(session)),
        ("DGCA", (), lambda: check_dgca(session)),
        ("Databricks volume", ("DATABRICKS_HOST", "DATABRICKS_TOKEN"), check_volume),
        ("Neon database", ("NEON_DATABASE_URL",), check_database),
    ]
    for name, needs, run in checks:
        unset = [secret for secret in needs if not os.environ.get(secret)]
        if unset:
            report("FAIL", name, f"secret not set: {', '.join(unset)}")
            continue
        try:
            run()
        except Exception as error:  # report the failure and go on to the next check
            report("FAIL", name, f"{type(error).__name__}: {error}")
    write_summary()
    failed = sum(status == "FAIL" for status, _, _ in results)
    print(f"\nResult: {failed} failed" if failed else "\nResult: every check passed", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
