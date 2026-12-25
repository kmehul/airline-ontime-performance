import datetime as dt
import zipfile

import pytest

from src.collect import checks, t100, transtats
from src.collect.report import FAILED, NOT_PUBLISHED, STORED, UNCHANGED

NOW = dt.datetime(2026, 12, 28, 6, 17, 2, tzinfo=dt.timezone.utc)


class FakeVolume:
    def __init__(self, records=None):
        self.records, self.stored = records or {}, []

    def latest_records(self, source):
        return self.records

    def store(self, source, period, download_time, paths, record):
        self.stored.append((period, record))


def write_zip(path, table, year, month, origin_country="US", dest_country="IN", passengers="100"):
    header = list(table.required_columns)
    values = {"YEAR": str(year), "MONTH": str(month), "ORIGIN_COUNTRY": origin_country,
              "DEST_COUNTRY": dest_country, "PASSENGERS": passengers}
    if not table.india_only:
        values.pop("ORIGIN_COUNTRY"), values.pop("DEST_COUNTRY")
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("t100.csv", ",".join(header) + "\n" + ",".join(values.get(c, "") for c in header) + "\n")
    return path


class FakeForm:
    """Stands in for transtats.Form: knows its newest month and writes one zip per download."""

    latest, url, rows = "2026-09", "https://www.transtats.bts.gov/DL_SelectFields.aspx", {}

    def __init__(self, session, table_id):
        self.table = t100.INTERNATIONAL if table_id == "FJE" else t100.DOMESTIC
        self.downloads = []
        FakeForm.instance = self

    def download(self, geography, year, month, folder):
        self.downloads.append(f"{year}-{month:02d}")
        options = FakeForm.rows.get(f"{year}-{month:02d}", {})
        if options == "no data":
            return None
        return write_zip(folder / f"t100_{year}_{month}.zip", self.table, year, month, **options)


@pytest.fixture(autouse=True)
def fake_form(monkeypatch):
    monkeypatch.setattr(transtats, "Form", FakeForm)
    monkeypatch.setattr(t100.time, "sleep", lambda seconds: None)
    FakeForm.rows = {}


def stored_copy(tmp_path, table, period, **options):
    year, month = map(int, period.split("-"))
    path = write_zip(tmp_path / "stored.zip", table, year, month, **options)
    return {"files": [{"csv_sha256": checks.csv_sha256(path)}]}


def test_new_months_are_stored_and_months_after_the_newest_are_not_requested(tmp_path):
    volume = FakeVolume()
    outcomes = t100.international.collect(None, volume, ["2026-08", "2026-09", "2026-10"], tmp_path, NOW)
    assert [o.status for o in outcomes] == [STORED, STORED, NOT_PUBLISHED]
    assert FakeForm.instance.downloads == ["2026-08", "2026-09"]
    assert volume.stored[0][1]["files"][0]["form"]["geography"] == "India"
    assert "India at one end" in volume.stored[0][1]["checks_passed"]


def test_old_stored_months_are_not_downloaded_again(tmp_path):
    record = stored_copy(tmp_path, t100.DOMESTIC, "2025-01")
    outcomes = t100.domestic.collect(None, FakeVolume({"2025-01": record}), ["2025-01"], tmp_path, NOW)
    assert outcomes[0].status == UNCHANGED and FakeForm.instance.downloads == []


def test_recent_month_is_stored_again_only_when_its_data_changed(tmp_path):
    record = stored_copy(tmp_path, t100.DOMESTIC, "2026-06")
    same = t100.domestic.collect(None, FakeVolume({"2026-06": record}), ["2026-06"], tmp_path, NOW)
    assert same[0].status == UNCHANGED and FakeForm.instance.downloads == ["2026-06"]
    FakeForm.rows = {"2026-06": {"passengers": "250"}}
    volume = FakeVolume({"2026-06": record})
    changed = t100.domestic.collect(None, volume, ["2026-06"], tmp_path, NOW)
    assert changed[0].status == STORED and volume.stored[0][1]["reason"] == "changed at BTS"


def test_month_without_data_is_not_published(tmp_path):
    FakeForm.rows = {"2026-09": "no data"}
    outcomes = t100.domestic.collect(None, FakeVolume(), ["2026-09"], tmp_path, NOW)
    assert outcomes[0].status == NOT_PUBLISHED


def test_international_row_without_india_fails(tmp_path):
    FakeForm.rows = {"2026-08": {"origin_country": "US", "dest_country": "GB"}}
    outcomes = t100.international.collect(None, FakeVolume(), ["2026-08"], tmp_path, NOW)
    assert outcomes[0].status == FAILED and "has no India end" in outcomes[0].detail
