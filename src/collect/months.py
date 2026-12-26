"""Month arithmetic for periods written as YYYY-MM."""

import datetime as dt
import re

PATTERN = re.compile(r"(\d{4})-(\d{2})")


def split(period):
    """Returns (year, month) as integers for a period such as "2026-08"."""
    match = PATTERN.fullmatch(period or "")
    if not match or not 1 <= int(match.group(2)) <= 12:
        raise ValueError(f"not a month in YYYY-MM form: {period!r}")
    return int(match.group(1)), int(match.group(2))


def between(first, last):
    """Every month from first to last, both included."""
    year, month = split(first)
    end = split(last)
    if (year, month) > end:
        raise ValueError(f"{first} comes after {last}")
    periods = []
    while (year, month) <= end:
        periods.append(f"{year:04d}-{month:02d}")
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return periods


def shift(period, count):
    """The month count months after period (before it when count is negative)."""
    year, month = split(period)
    index = year * 12 + month - 1 + count
    return f"{index // 12:04d}-{index % 12 + 1:02d}"


def quarters(periods):
    """The quarters (YYYY-Qn) that the given months fall in, in order."""
    found = []
    for period in periods:
        year, month = split(period)
        quarter = f"{year:04d}-Q{(month - 1) // 3 + 1}"
        if quarter not in found:
            found.append(quarter)
    return found


def split_quarter(quarter):
    """Returns (year, quarter number) for a quarter such as "2026-Q3"."""
    match = re.fullmatch(r"(\d{4})-Q([1-4])", quarter or "")
    if not match:
        raise ValueError(f"not a quarter in YYYY-Qn form: {quarter!r}")
    return int(match.group(1)), int(match.group(2))


def previous(day):
    """The month before the one that contains the given date."""
    first_of_month = day.replace(day=1)
    return (first_of_month - dt.timedelta(days=1)).strftime("%Y-%m")
