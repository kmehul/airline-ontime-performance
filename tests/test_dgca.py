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
    monkeypatch.setattr(dgca, "open_site", lambda session: None)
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
    outcomes = dgca.monthly.collect(None, volume, ["2026-01", "2026-02", "2026-03", "2026-04"], tmp_path, NOW)
    assert [o.status for o in outcomes] == [STORED, MISSING, MISSING, NOT_PUBLISHED]
    assert outcomes[1].detail == "not on DGCA's list (newest listed: 2026-03)"
    assert "listed but not in DGCA's storage" in outcomes[2].detail
    assert outcomes[3].detail == "newest on DGCA's list: 2026-03"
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
    assert outcomes[1].detail == "newest on DGCA's list: 2026-Q3"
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


def test_a_quarter_missing_inside_dgcas_list_is_missing_at_source(site, tmp_path):
    outcomes = dgca.quarterly.collect(None, FakeVolume(), ["2026-05"], tmp_path, NOW)
    assert [(o.period, o.status, o.detail) for o in outcomes] == [
        ("2026-Q2", MISSING, "not on DGCA's list (newest listed: 2026-Q3)")]


@pytest.mark.parametrize("source", [dgca.monthly, dgca.quarterly])
def test_a_page_without_its_list_is_asked_for_three_times_then_fails(site, tmp_path, monkeypatch, source):
    asked = []

    def empty(session, rule_book, content):
        asked.append((rule_book, content))
        return "<html>Session expired</html>"

    monkeypatch.setattr(dgca, "page_html", empty)
    volume = FakeVolume()
    outcomes = source.collect(None, volume, ["2026-08"], tmp_path, NOW)
    assert len(asked) == dgca.ATTEMPTS == 3
    assert [o.status for o in outcomes] == [FAILED]
    assert "listed nothing" in outcomes[0].detail and "Session expired" in outcomes[0].detail
    assert not volume.stored


@pytest.mark.parametrize("failed_answers", [[dgca.PageError("DGCA's website answered with code 500")], [""], ["", ""]])
def test_a_page_that_comes_back_on_a_later_request_is_used(site, tmp_path, monkeypatch, failed_answers):
    answers = iter([*failed_answers, MONTHLY_PAGE])

    def flaky(session, rule_book, content):
        answer = next(answers)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(dgca, "page_html", flaky)
    volume = FakeVolume()
    outcomes = dgca.monthly.collect(None, volume, ["2026-01"], tmp_path, NOW)
    assert [o.status for o in outcomes] == [STORED]


class FakeResponse:
    def __init__(self, answer):
        self.answer = answer

    def raise_for_status(self):
        pass

    def json(self):
        return self.answer


class FakeSession:
    def __init__(self, answer):
        self.answer, self.sent = answer, []

    def post(self, url, data, headers, timeout):
        self.sent.append((url, data, headers))
        return FakeResponse(self.answer)


def test_page_request_matches_the_sites_own_and_checks_the_answer_code():
    pieces = [{"contentText": "<p>one</p>"}, {"contentText": "<p>two</p>"}]
    session = FakeSession({"responseCode": "200", "ruleBookContentDtlsList": pieces})
    assert dgca.page_html(session, 4264, 4206) == "<p>one</p>\n<p>two</p>"
    url, data, headers = session.sent[0]
    assert url == "https://www.dgca.gov.in/digigov-portal/scan"
    assert (data["ruleBookId"], data["contentId"]) == ("4264", "4206")
    assert headers == {"Origin": "https://www.dgca.gov.in",
                       "Referer": "https://www.dgca.gov.in/digigov-portal/?page=4264/4206/sericename"}
    with pytest.raises(dgca.PageError, match="code 500"):
        dgca.page_html(FakeSession({"responseCode": "500", "ruleBookContentDtlsList": None}), 4264, 4206)
