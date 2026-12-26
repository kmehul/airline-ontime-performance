import datetime as dt
from types import SimpleNamespace

from src.collect import __main__ as collect, status
from src.collect.report import FAILED, MISSING, NOT_PUBLISHED, STORED, UNCHANGED, Outcome

NOW = dt.datetime(2026, 12, 28, 3, 17, 4, tzinfo=dt.timezone.utc)
HELD = {"bts_ontime": ["2026-10", "2023-10", "2026-11"], "dgca_quarterly": ["2023-Q4", "2026-Q3"]}
OUTCOMES = [
    Outcome("bts_ontime", "2026-11", STORED, "new: 581,234 rows, 29.0 MB"),
    Outcome("bts_ontime", "2026-10", UNCHANGED),
    Outcome("t100_domestic", "2026-10", NOT_PUBLISHED, "TranStats has data to 2026-09"),
    Outcome("t100_domestic", "2026-11", NOT_PUBLISHED, "TranStats has data to 2026-09"),
    Outcome("dgca_quarterly", "2025-Q1", MISSING, "still not in DGCA's storage: 25Q1_1.xlsx"),
    Outcome("dgca_monthly", "", FAILED, "DGCA's monthly reports page listed nothing (0 characters received)"),
]


def test_status_page_shows_what_the_volume_holds_and_what_the_run_found():
    text = status.page(HELD, OUTCOMES, NOW)
    assert "Last full run: 28 December 2026, 03:17 UTC" in text
    assert "| US flight records (BTS On-Time Performance) | 3, from 2023-10 | 2026-11 | none |" in text
    assert "| US flight counts (BTS T-100 Domestic Segment) | none | none | 2026-10, 2026-11 |" in text
    assert "| India's quarterly international tables (DGCA) | 2, from 2023-Q4 | 2026-Q3 | none |" in text
    assert "- US flight records (BTS On-Time Performance), 2026-11: new: 581,234 rows, 29.0 MB" in text
    assert "- India's quarterly international tables (DGCA), 2025-Q1: still not in DGCA's storage: 25Q1_1.xlsx" in text
    assert "- India's monthly airline reports (DGCA): DGCA's monthly reports page listed nothing" in text


def test_status_page_says_so_when_a_section_is_empty():
    text = status.page({}, [Outcome("bts_ontime", "2026-10", UNCHANGED)], NOW)
    assert "## Stored in this run\n\nNothing new or changed." in text
    assert "## Gaps at the source\n\nNone." in text and "## Failed in this run\n\nNone." in text


class FakeVolume:
    def __init__(self, held):
        self.held = held

    def latest_records(self, source):
        return {period: {} for period in self.held.get(source, [])}


def run(**changes):
    return SimpleNamespace(**{"source": "all", "first": "", "last": "", **changes})


def test_only_a_full_run_writes_the_status_page(tmp_path):
    path = tmp_path / "data_status.md"
    for partial in (run(source="bts_ontime"), run(first="2026-08"), run(last="2026-08")):
        collect.write_status(SimpleNamespace(**vars(partial), status_file=str(path)), FakeVolume(HELD), OUTCOMES, NOW)
        assert not path.exists()
    collect.write_status(run(status_file=str(path)), FakeVolume(HELD), OUTCOMES, NOW)
    assert path.read_text(encoding="utf-8") == status.page(HELD, OUTCOMES, NOW)


def test_a_volume_that_cannot_be_read_leaves_no_status_page(tmp_path, capsys):
    class Unreachable:
        def latest_records(self, source):
            raise ConnectionError("the volume did not answer")

    path = tmp_path / "data_status.md"
    collect.write_status(run(status_file=str(path)), Unreachable(), OUTCOMES, NOW)
    assert not path.exists()
    assert "Status page not written: ConnectionError" in capsys.readouterr().out
