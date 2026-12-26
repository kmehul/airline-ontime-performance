"""India's DGCA files: monthly traffic reports (PDF) and quarterly international tables (Excel).

DGCA's file storage does not allow folder listings, so the files are found the way DGCA's website
finds them: each page's content, with every file link on it, comes from one request to the site.
"""

import re
import time
from functools import partial
from pathlib import Path
from urllib.parse import quote, unquote

import requests
from bs4 import BeautifulSoup

from . import checks, months, web
from .report import FAILED, MISSING, NOT_PUBLISHED, STORED, UNCHANGED, Outcome
from .settings import PAUSE, TIMEOUT

ORIGIN = "https://www.dgca.gov.in"
SITE_URL = ORIGIN + "/digigov-portal/"
SCAN_URL = SITE_URL + "scan"
STORAGE = "https://public-prd-dgca.s3.ap-south-1.amazonaws.com/"
MONTHLY_PAGE = (4264, 4206)  # rule book and content IDs of the monthly traffic reports page
QUARTERLY_PAGE = (4268, 4207)  # the quarterly international statistics page
MONTH_BY_PREFIX = {name.lower(): number for number, name in enumerate(
    ["", "jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]) if name}
TABLE_FILE = re.compile(r"(\d{2})Q([1-4])_([1-4])\.xlsx$", re.IGNORECASE)
YEAR = re.compile(r"(19|20)\d{2}")
ATTEMPTS = 3  # requests for one page before it counts as failed
RETRY_WAIT = 10  # seconds between requests for the same page


class PageError(Exception):
    """DGCA's website answered a page request with an error code."""


def open_site(session):
    """Loads DGCA's portal page before any page content is asked for, as a browser does."""
    session.get(SITE_URL, timeout=TIMEOUT).raise_for_status()


def page_html(session, rule_book, content):
    """One page of DGCA's website as HTML, fetched with the same request the site's own pages send."""
    fields = {
        "screenId": "10000001", "actionVal": "viewStaticData", "requestType": "ApplicationRH",
        "serviceName": "getParentData", "langType": "1", "ruleBookId": str(rule_book),
        "contentId": str(content), "baseLocale": "", "classification": "", "attachId": "", "attr": "",
    }
    headers = {"Origin": ORIGIN, "Referer": f"{SITE_URL}?page={rule_book}/{content}/sericename"}
    response = session.post(SCAN_URL, data=fields, headers=headers, timeout=TIMEOUT)
    response.raise_for_status()
    answer = response.json()
    code = str(answer.get("responseCode", "200"))
    if code != "200":
        raise PageError(f"DGCA's website answered with code {code}")
    items = answer.get("ruleBookContentDtlsList") or []
    return "\n".join(item.get("contentText") or "" for item in items)


def link_target(anchor):
    return anchor.get("data-url") or anchor.get("href") or ""


def storage_url(path):
    """A file's address in DGCA's storage, from the path the website links to."""
    return STORAGE + quote(path.removeprefix("/").removeprefix("jsp/dgca/"))


def file_name(url):
    return unquote(url.rsplit("/", 1)[1])


def first_cell(row):
    cells = row.find_all(["td", "th"])
    return cells[0].get_text(strip=True) if cells else ""


def monthly_reports(html):
    """{YYYY-MM: file address} from the monthly reports page, whose rows for a year start with the year."""
    reports, year = {}, None
    for row in BeautifulSoup(html, "html.parser").find_all("tr"):
        if YEAR.fullmatch(first_cell(row)):
            year = int(first_cell(row))
        for anchor in row.find_all("a"):
            target = link_target(anchor)
            month = MONTH_BY_PREFIX.get(anchor.get_text(strip=True)[:3].lower())
            if year and month and target.lower().endswith(".pdf"):
                reports[f"{year:04d}-{month:02d}"] = storage_url(target)
    return reports


def quarter_pages(html):
    """{YYYY-Qn: (rule book, content)} from the quarterly page, whose year rows precede their quarters."""
    pages, year = {}, None
    for row in BeautifulSoup(html, "html.parser").find_all("tr"):
        label = first_cell(row)
        if YEAR.fullmatch(label):
            year = int(label)
            continue
        quarter = re.fullmatch(r"Q([1-4])", label)
        anchor = row.find("a")
        page = re.search(r"(\d+)/(\d+)/html$", link_target(anchor)) if anchor else None
        if year and quarter and page:
            pages[f"{year:04d}-Q{quarter.group(1)}"] = (int(page.group(1)), int(page.group(2)))
    return pages


def quarter_tables(html, quarter):
    """The quarter's Excel tables (YYQn_1.xlsx to YYQn_4.xlsx) linked on its page, in table order."""
    year, number = months.split_quarter(quarter)
    tables = {}
    for anchor in BeautifulSoup(html, "html.parser").find_all("a"):
        target = link_target(anchor)
        match = TABLE_FILE.search(target)
        if match and int(match.group(1)) == year % 100 and int(match.group(2)) == number:
            tables[int(match.group(3))] = storage_url(target)
    return [tables[table] for table in sorted(tables)]


def empty_page(what, html):
    """Why a page that came back without its list failed, with how the answer started."""
    start = " ".join(html.split())[:120]
    return f"DGCA's {what} page listed nothing ({len(html)} characters received, starting {start!r})"


def read_list(session, page, parse, what):
    """(entries, failure) for one of DGCA's list pages. DGCA's website sometimes answers with an empty page,
    so a page that comes back with an error or without its list is asked for again, up to ATTEMPTS requests
    in all, before the run reports it as failed."""
    failure = None
    for attempt in range(ATTEMPTS):
        if attempt:
            time.sleep(RETRY_WAIT)
        try:
            html = page_html(session, *page)
        except (PageError, requests.RequestException) as error:
            failure = f"{type(error).__name__}: {error}"
            continue
        entries = parse(html)
        if entries:
            return entries, None
        failure = empty_page(what, html)
    return None, failure


def unlisted(source, period, newest):
    """A period missing from DGCA's list: not published yet when it is newer than everything listed,
    otherwise missing at the source."""
    if period > newest:
        return Outcome(source, period, NOT_PUBLISHED, f"newest on DGCA's list: {newest}")
    return Outcome(source, period, MISSING, f"not on DGCA's list (newest listed: {newest})")


def listing_entry(session, url):
    """[file name, size, Last-Modified] from DGCA's storage, with no size when the file is not there."""
    probe = web.probe(session, url)
    if probe.status in (403, 404):
        return [file_name(url), None, None]
    if probe.status not in (200, 206):
        raise web.DownloadError(f"{file_name(url)}: HTTP {probe.status}")
    return [file_name(url), probe.size, probe.last_modified]


def file_info(url, path, last_modified):
    return {"name": path.name, "url": url, "bytes": path.stat().st_size, "sha256": checks.sha256(path),
            "last_modified": last_modified}


class MonthlyReports:
    SOURCE = "dgca_monthly"
    CHECKS = ["complete", "readable PDF", "names its month"]

    def collect(self, session, volume, periods, workdir, now):
        open_site(session)
        listed, failure = read_list(session, MONTHLY_PAGE, monthly_reports, "monthly reports")
        if failure:
            return [Outcome(self.SOURCE, "", FAILED, failure)]
        newest = max(listed)
        stored = volume.latest_records(self.SOURCE)
        outcomes = []
        for period in periods:
            if period not in listed:
                outcomes.append(unlisted(self.SOURCE, period, newest))
                continue
            outcomes.append(self.fetch(session, volume, period, listed[period], stored.get(period), workdir, now))
            time.sleep(PAUSE)
        return outcomes

    def fetch(self, session, volume, period, url, record, workdir, now):
        path = Path(workdir) / file_name(url)
        try:
            entry = listing_entry(session, url)
            if entry[1] is None:
                return Outcome(self.SOURCE, period, MISSING, f"{entry[0]} is listed but not in DGCA's storage")
            if record and record.get("listing") == [entry]:
                return Outcome(self.SOURCE, period, UNCHANGED)
            _, _, last_modified = web.download(session, url, path)
            year, month = months.split(period)
            pages = checks.check_pdf_month(path, year, month)
        except (web.NotPublished, web.DownloadError, checks.CheckFailed, requests.RequestException) as error:
            path.unlink(missing_ok=True)
            return Outcome(self.SOURCE, period, FAILED, f"{type(error).__name__}: {error}")
        reason = "changed at DGCA" if record else "new"
        new_record = {
            "source": self.SOURCE, "period": period, "downloaded_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "reason": reason, "listing": [entry], "files": [file_info(url, path, last_modified) | {"pages": pages}],
            "checks_passed": self.CHECKS,
        }
        volume.store(self.SOURCE, period, now.strftime("%Y-%m-%dT%H%M%SZ"), [path], new_record)
        path.unlink()
        return Outcome(self.SOURCE, period, STORED, f"{reason}: {path.name}, {pages} pages")


class QuarterlyTables:
    SOURCE = "dgca_quarterly"
    CHECKS = ["complete", "readable Excel", "title names its quarter", "has rows"]

    def collect(self, session, volume, periods, workdir, now):
        open_site(session)
        pages, failure = read_list(session, QUARTERLY_PAGE, quarter_pages, "quarterly statistics")
        if failure:
            return [Outcome(self.SOURCE, "", FAILED, failure)]
        newest = max(pages)
        stored = volume.latest_records(self.SOURCE)
        outcomes = []
        for quarter in months.quarters(periods):
            if quarter not in pages:
                outcomes.append(unlisted(self.SOURCE, quarter, newest))
                continue
            time.sleep(PAUSE)
            tables = partial(quarter_tables, quarter=quarter)
            urls, failure = read_list(session, pages[quarter], tables, f"{quarter} quarter's")
            if failure:
                outcomes.append(Outcome(self.SOURCE, quarter, FAILED, failure))
                continue
            outcomes.append(self.fetch(session, volume, quarter, urls, stored.get(quarter), workdir, now))
        return outcomes

    def fetch(self, session, volume, quarter, urls, record, workdir, now):
        paths = []
        try:
            listing = [listing_entry(session, url) for url in urls]
            missing = [name for name, size, _ in listing if size is None]
            if record and record.get("listing") == listing:
                if missing:
                    return Outcome(self.SOURCE, quarter, MISSING, f"still not in DGCA's storage: {', '.join(missing)}")
                return Outcome(self.SOURCE, quarter, UNCHANGED)
            if len(missing) == len(listing):
                return Outcome(self.SOURCE, quarter, MISSING, "none of the listed tables is in DGCA's storage")
            year, number = months.split_quarter(quarter)
            files = []
            for url, (name, size, _) in zip(urls, listing):
                if size is None:
                    continue
                path = Path(workdir) / name
                paths.append(path)
                _, _, last_modified = web.download(session, url, path)
                rows = checks.check_xlsx_quarter(path, year, number)
                files.append(file_info(url, path, last_modified) | {"rows": rows})
                time.sleep(PAUSE)
        except (web.NotPublished, web.DownloadError, checks.CheckFailed, requests.RequestException) as error:
            for path in paths:
                path.unlink(missing_ok=True)
            return Outcome(self.SOURCE, quarter, FAILED, f"{type(error).__name__}: {error}")
        reason = "changed at DGCA" if record else "new"
        new_record = {
            "source": self.SOURCE, "period": quarter, "downloaded_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "reason": reason, "listing": listing, "missing": missing, "files": files, "checks_passed": self.CHECKS,
        }
        volume.store(self.SOURCE, quarter, now.strftime("%Y-%m-%dT%H%M%SZ"), paths, new_record)
        for path in paths:
            path.unlink()
        note = f"; not in DGCA's storage: {', '.join(missing)}" if missing else ""
        return Outcome(self.SOURCE, quarter, STORED, f"{reason}: {len(files)} tables{note}")


monthly = MonthlyReports()
quarterly = QuarterlyTables()
