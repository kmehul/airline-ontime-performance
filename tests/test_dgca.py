import datetime as dt

import openpyxl
import pytest

from src.collect import dgca, web
from src.collect.report import FAILED, MISSING, NOT_PUBLISHED, STORED, UNCHANGED

NOW = dt.datetime(2026, 12, 28, 6, 17, 2, tzinfo=dt.timezone.utc)
FOLDER = "jsp/dgca/InventoryList/dataReports/aviationDataStatistics/airTransport"

MONTHLY_PAGE = f"""<table><tr><td>Year</td><td>Month</td></tr>
<tr><td rowspan="2">2026</td><td><a data-url="{FOLDER}/domestic/airTraffic/traffic Data Jan 26_260227.pdf">January</a></td></tr>
<tr><td><a data-url="{FOLDER}/domestic/airTraffic/TrafficDataMar26.pdf">March</a></td></tr>
<tr><td>2025</td><td><a data-url="{FOLDER}/domestic/airTraffic/Dec2025.pdf">December</a></td></tr></table>"""

QUARTERLY_PAGE = """<table><tr><td colspan="2"><b>2026</b></td></tr>
<tr><td>Q1</td><td><a data-url="quat/4268/9661/html">January-March</a></td></tr>
<tr><td>Q3</td><td><a data-url="quat/4268/9711/html">July-September</a></td></tr>
<tr><td colspan="2"><b>2025</b></td></tr>
<tr><td>Q4</td><td><a data-url="quat/4268/9642/html">October to December</a></td></tr></table>"""

QUARTER_PAGE = "".join(
    f'<a data-url="{FOLDER}/international/quaterly/{name}">Click Here</a>'
    for name in ["ANALYTICAL REPORT Q3 2026.pdf", "26Q3_2.xlsx", "26Q3_1.xlsx", "26Q3_1.pdf", "26Q2_1.xlsx", "26Q3_4.xlsx"]
)


def test_monthly_reports_are_read_by_year_and_month():
    reports = dgca.monthly_reports(MONTHLY_PAGE)
    assert sorted(reports) == ["2025-12", "2026-01", "2026-03"]
    assert reports["2026-01"] == (
        "https://public-prd-dgca.s3.ap-south-1.amazonaws.com/InventoryList/dataReports/"
        "aviationDataStatistics/airTransport/domestic/airTraffic/traffic%20Data%20Jan%2026_260227.pdf"
    )
    assert dgca.file_name(reports["2026-01"]) == "traffic Data Jan 26_260227.pdf"


def test_quarter_pages_and_their_excel_tables():
    assert dgca.quarter_pages(QUARTERLY_PAGE) == {
        "2026-Q1": (4268, 9661), "2026-Q3": (4268, 9711), "2025-Q4": (4268, 9642),
    }
    tables = dgca.quarter_tables(QUARTER_PAGE, "2026-Q3")
    assert [dgca.file_name(url) for url in tables] == ["26Q3_1.xlsx", "26Q3_2.xlsx", "26Q3_4.xlsx"]


class FakeVolume:
    def __init__(self, records=None):
        self.records, self.stored = records or {}, []

    def latest_records(self, source):
        return self.records

    def store(self, source, period, download_time, paths, record):
        self.stored.append((period, [path.name for path in paths], record))


def write_quarter_table(path, title="TABLE 1. AIRLINEWISE TRAFFIC FOR THE QUARTER JULY-SEPTEMBER 2026 (P)"):
    workbook = openpyxl.Workbook()
    for row in [[title], ["(PASSENGERS IN NUMBER)"], ["SL.No.", "AIRLINE", "PASSENGERS"], [1, "AIR INDIA", 100],
                [2, "UNITED AIRLINES", 90], [3, "TOTAL", 190]]:
        workbook.active.append(row)
    workbook.save(path)


@pytest.fixture
def site(monkeypatch):
    """DGCA's pages, storage answers and downloads, all faked; returns the storage answers to adjust."""
    pages = {dgca.MONTHLY_PAGE: MONTHLY_PAGE, dgca.QUARTERLY_PAGE: QUARTERLY_PAGE, (4268, 9711): QUARTER_PAGE}
    answers = {}
    monkeypatch.setattr(dgca, "page_html", lambda session, rule_book, content: pages.get((rule_book, content), ""))
    monkeypatch.setattr(web, "probe", lambda session, url: answers.get(dgca.file_name(url), web.Probe(206, 1000, "Fri", False)))
    monkeypatch.setattr(dgca.time, "sleep", lambda seconds: None)

    def download(session, url, path):
        if path.suffix == ".xlsx":
            write_quarter_table(path)
        else:
            path.write_bytes(b"%PDF-1.4 test file")
        return path.stat().st_size, path.stat().st_size, "Fri"

    monkeypatch.setattr(web, "download", download)
    monkeypatch.setattr(dgca.checks, "check_pdf_month", lambda path, year, month: 3)
    return answers


def test_monthly_reports_collect(site, tmp_path):
    site["TrafficDataMar26.pdf"] = web.Probe(404, None, None, False)
    volume = FakeVolume()
    outcomes = dgca.monthly.collect(None, volume, ["2026-01", "2026-02", "2026-03"], tmp_path, NOW)
    assert [o.status for o in outcomes] == [STORED, NOT_PUBLISHED, MISSING]
    period, names, record = volume.stored[0]
    assert (period, names) == ("2026-01", ["traffic Data Jan 26_260227.pdf"])
    assert record["listing"] == [["traffic Data Jan 26_260227.pdf", 1000, "Fri"]]


def test_stored_monthly_report_is_unchanged_until_dgca_changes_it(site, tmp_path):
    record = {"listing": [["traffic Data Jan 26_260227.pdf", 1000, "Fri"]]}
    same = dgca.monthly.collect(None, FakeVolume({"2026-01": record}), ["2026-01"], tmp_path, NOW)
    assert same[0].status == UNCHANGED
    site["traffic Data Jan 26_260227.pdf"] = web.Probe(206, 2000, "Sat", False)
    volume = FakeVolume({"2026-01": record})
    changed = dgca.monthly.collect(None, volume, ["2026-01"], tmp_path, NOW)
    assert changed[0].status == STORED and volume.stored[0][2]["reason"] == "changed at DGCA"


def test_quarterly_tables_collect_stores_what_dgca_has(site, tmp_path):
    site["26Q3_4.xlsx"] = web.Probe(404, None, None, False)
    volume = FakeVolume()
    outcomes = dgca.quarterly.collect(None, volume, ["2026-07", "2026-08", "2026-10"], tmp_path, NOW)
    assert [(o.period, o.status) for o in outcomes] == [("2026-Q3", STORED), ("2026-Q4", NOT_PUBLISHED)]
    assert "26Q3_4.xlsx" in outcomes[0].detail
    quarter, names, record = volume.stored[0]
    assert (quarter, names, record["missing"]) == ("2026-Q3", ["26Q3_1.xlsx", "26Q3_2.xlsx"], ["26Q3_4.xlsx"])
    again = dgca.quarterly.collect(None, FakeVolume({"2026-Q3": record}), ["2026-07"], tmp_path, NOW)
    assert again[0].status == MISSING and "still not" in again[0].detail


def test_quarterly_table_for_the_wrong_quarter_fails(site, tmp_path, monkeypatch):
    def wrong_quarter(session, url, path):
        write_quarter_table(path, title="TABLE 1. FOR THE QUARTER APRIL-JUNE 2026 (P)")
        return path.stat().st_size, path.stat().st_size, "Fri"

    monkeypatch.setattr(web, "download", wrong_quarter)
    volume = FakeVolume()
    outcomes = dgca.quarterly.collect(None, volume, ["2026-08"], tmp_path, NOW)
    assert outcomes[0].status == FAILED and "July to September 2026" in outcomes[0].detail
    assert not volume.stored and not list(tmp_path.iterdir())
