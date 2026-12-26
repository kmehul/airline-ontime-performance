import datetime as dt

import pytest

from src.collect import months


def test_between_crosses_the_year_end():
    assert months.between("2025-11", "2026-02") == ["2025-11", "2025-12", "2026-01", "2026-02"]


def test_between_one_month():
    assert months.between("2026-08", "2026-08") == ["2026-08"]


def test_shift_moves_across_years():
    assert months.shift("2026-09", -11) == "2025-10"
    assert months.shift("2026-12", 1) == "2027-01"


def test_quarters_of_months():
    assert months.quarters(["2023-10", "2023-12", "2024-01", "2024-02"]) == ["2023-Q4", "2024-Q1"]
    assert months.split_quarter("2026-Q3") == (2026, 3)
    with pytest.raises(ValueError):
        months.split_quarter("2026-Q5")


def test_previous_month():
    assert months.previous(dt.date(2026, 12, 25)) == "2026-11"
    assert months.previous(dt.date(2027, 1, 3)) == "2026-12"


@pytest.mark.parametrize("bad", ["2026-13", "2026-8", "26-08", "", None])
def test_split_rejects_bad_months(bad):
    with pytest.raises(ValueError):
        months.split(bad)


def test_between_rejects_a_reversed_range():
    with pytest.raises(ValueError):
        months.between("2026-09", "2026-08")
