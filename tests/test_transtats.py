import io
import zipfile

import pytest

from src.collect import transtats

PAGE = """<html><body>
<form id="searchForm" action="/search"><input type="text" name="q"><input type="submit" value="Go"></form>
<form method="post" action="./DL_SelectFields.aspx?gnoyr_VQ=FJE&amp;QO_fu146_anzr=Nv4+Pn44vr45" id="form1">
<span id="lblLatest">Latest Available Data: September 2026</span>
<input type="hidden" name="__VIEWSTATE" value="abc123"><input type="hidden" name="__EVENTVALIDATION" value="ev456">
<input type="text" name="txtSearch" value=""><button type="submit"></button>
<input type="checkbox" name="chkAllVars"><input type="checkbox" name="chkDownloadZip">
<input type="checkbox" name="DEPARTURES_SCHEDULED"><input type="checkbox" name="PASSENGERS" checked>
<input type="checkbox" name="MONTH" checked>
<select name="cboGeography"><option value="All" selected>All</option><option value="India">India</option></select>
<select name="cboYear"><option value="2025">2025</option><option value="2026" selected>2026</option></select>
<select name="cboPeriod"><option value="All" selected>All Months</option><option value="1">January</option></select>
<input type="submit" name="btnDownload" value="Download" id="btnDownload">
</form></body></html>"""


def test_form_request_selects_every_data_field_and_no_options():
    action, fields, data_fields = transtats.form_request(PAGE, "India", 2026, 1)
    assert action == "./DL_SelectFields.aspx?gnoyr_VQ=FJE&QO_fu146_anzr=Nv4+Pn44vr45"
    assert data_fields == 3 and {fields[n] for n in ("DEPARTURES_SCHEDULED", "PASSENGERS", "MONTH")} == {"on"}
    assert not {"chkAllVars", "chkDownloadZip", "q"} & set(fields)
    assert (fields["cboGeography"], fields["cboYear"], fields["cboPeriod"]) == ("India", "2026", "1")
    assert fields["__VIEWSTATE"] == "abc123" and fields["btnDownload"] == "Download"


@pytest.mark.parametrize(
    "page, error, message",
    [
        (PAGE.replace('<option value="India">India</option>', ""), transtats.NotOffered, "does not offer India"),
        (PAGE.replace('name="btnDownload"', 'name="other"'), transtats.FormError, "button not found"),
        (PAGE.replace('name="cboPeriod"', 'name="cboOther"'), transtats.FormError, "form has no cboPeriod"),
    ],
)
def test_form_request_rejects_a_changed_form(page, error, message):
    with pytest.raises(error, match=message):
        transtats.form_request(page, "India", 2026, 1)


def test_latest_month_from_the_page():
    assert transtats.latest_month(PAGE) == "2026-09"
    assert transtats.latest_month("<html>no label</html>") is None


class FakeResponse:
    def __init__(self, status, content=b"", headers=None, url=""):
        self.status_code, self.content, self.headers, self.url = status, content, headers or {}, url
        self.text = content.decode("latin-1")


class FakeSession:
    def __init__(self, answer):
        self.answer, self.posts = answer, []

    def get(self, url, timeout=None):
        return FakeResponse(200, PAGE.encode(), url=url)

    def post(self, url, data=None, headers=None, timeout=None):
        self.posts.append(data)
        return self.answer


def zipped():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("T_T100I_SEGMENT_ALL_CARRIER.csv", "YEAR,MONTH\n2026,1\n")
    return buffer.getvalue()


def test_download_saves_the_zip_under_its_published_name(tmp_path):
    answer = FakeResponse(200, zipped(), {"Content-Disposition": "attachment; filename=T_T100I_20261225_031932.zip"})
    form = transtats.Form(FakeSession(answer), "FJE")
    path = form.download("India", 2026, 1, tmp_path)
    assert path.name == "T_T100I_20261225_031932.zip" and path.read_bytes() == answer.content
    assert form.latest == "2026-09"


def test_download_returns_none_when_transtats_has_no_data(tmp_path):
    answer = FakeResponse(200, b"<html><span id='lblNote'>No data available for January 2026</span></html>")
    assert transtats.Form(FakeSession(answer), "FJE").download("India", 2026, 1, tmp_path) is None


def test_download_fails_on_any_other_page(tmp_path):
    answer = FakeResponse(200, b"<html>Server error</html>", {"Content-Type": "text/html"})
    with pytest.raises(transtats.FormError, match="neither a zip"):
        transtats.Form(FakeSession(answer), "FJE").download("India", 2026, 1, tmp_path)
