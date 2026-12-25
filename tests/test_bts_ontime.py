import datetime as dt
import zipfile

import pytest

from src.collect import bts_ontime, web
from src.collect.report import FAILED, MISSING, NOT_PUBLISHED, STORED, UNCHANGED

NOW = dt.datetime(2026, 12, 28, 6, 17, 2, tzinfo=dt.timezone.utc)
FILE_NAME = "On_Time_Reporting_Carrier_On_Time_Performance_1987_present_2026_8.zip"
KNOWN = {"files": [{"bytes": 100, "last_modified": "Mon, 26 Oct 2026 20:49:33 GMT"}]}


class FakeVolume:
    def __init__(self, records=None):
        self.records, self.stored = records or {}, []

    def latest_records(self, source):
        return self.records

    def store(self, source, period, download_time, paths, record):
        self.stored.append((period, download_time, [path.name for path in paths], record))


def fake_download(year, month, rows=2):
    """Stands in for web.download: writes a month's zip with every required column."""
    def download(session, url, path):
        header = list(bts_ontime.REQUIRED_COLUMNS)
        line = ",".join(str(year) if c == "Year" else str(month) if c == "Month" else "" for c in header)
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("flights.csv", "\n".join([",".join(header)] + [line] * rows) + "\n")
        return path.stat().st_size, path.stat().st_size, "Mon, 26 Oct 2026 20:49:33 GMT"
    return download


def not_published(session, url, path):
    raise web.NotPublished(url)


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr(bts_ontime.time, "sleep", lambda seconds: None)


def test_url_for_a_month():
    assert bts_ontime.url_for("2026-08").endswith("/" + FILE_NAME)


def test_new_month_is_downloaded_checked_and_stored(monkeypatch, tmp_path):
    monkeypatch.setattr(web, "download", fake_download(2026, 8))
    volume = FakeVolume()
    [outcome] = bts_ontime.collect(None, volume, ["2026-08"], tmp_path, NOW)
    assert outcome.status == STORED and outcome.detail.startswith("new: 2 rows")
    period, download_time, names, record = volume.stored[0]
    assert (period, download_time, names) == ("2026-08", "2026-12-28T061702Z", [FILE_NAME])
    assert record["files"][0]["rows"] == 2 and record["downloaded_at"] == "2026-12-28T06:17:02Z"
    assert not list(tmp_path.iterdir())  # the local copy is removed once stored


@pytest.mark.parametrize(
    "probe, status, stores",
    [
        (web.Probe(206, 100, "Mon, 26 Oct 2026 20:49:33 GMT", True), UNCHANGED, 0),
        (web.Probe(206, 250, "Fri, 27 Nov 2026 10:00:00 GMT", True), STORED, 1),
        (web.Probe(404, None, None, False), MISSING, 0),
    ],
)
def test_stored_month_is_fetched_again_only_when_bts_changed_it(monkeypatch, tmp_path, probe, status, stores):
    monkeypatch.setattr(web, "probe", lambda session, url: probe)
    monkeypatch.setattr(web, "download", fake_download(2026, 8))
    volume = FakeVolume({"2026-08": KNOWN})
    [outcome] = bts_ontime.collect(None, volume, ["2026-08"], tmp_path, NOW)
    assert outcome.status == status and len(volume.stored) == stores
    if stores:
        assert volume.stored[0][3]["reason"] == "changed at BTS"


def test_month_not_out_yet(monkeypatch, tmp_path):
    monkeypatch.setattr(web, "download", not_published)
    [outcome] = bts_ontime.collect(None, FakeVolume(), ["2026-12"], tmp_path, NOW)
    assert outcome.status == NOT_PUBLISHED


def test_file_for_the_wrong_month_is_not_stored(monkeypatch, tmp_path):
    monkeypatch.setattr(web, "download", fake_download(2026, 9))
    volume = FakeVolume()
    [outcome] = bts_ontime.collect(None, volume, ["2026-08"], tmp_path, NOW)
    assert outcome.status == FAILED and "not 2026-08" in outcome.detail
    assert not volume.stored and not list(tmp_path.iterdir())
