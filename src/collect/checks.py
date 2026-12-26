"""Checks a downloaded file must pass before it is stored."""

import calendar
import csv
import hashlib
import io
import re
import zipfile

QUARTER_MONTHS = {1: ("jan", "mar"), 2: ("apr", "jun"), 3: ("jul", "sep"), 4: ("oct", "dec")}


class CheckFailed(Exception):
    """The file is not what the project expects; it is not stored."""


def csv_sha256(path):
    """Checksum of the one CSV inside a zip, which stays the same when the same data is zipped again."""
    digest = hashlib.sha256()
    with zipfile.ZipFile(path) as archive:
        name = next(n for n in archive.namelist() if n.lower().endswith(".csv"))
        with archive.open(name) as member:
            for block in iter(lambda: member.read(1 << 20), b""):
                digest.update(block)
    return digest.hexdigest()


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def as_int(value):
    try:
        return int(float(value))
    except ValueError:
        return None


def check_zip_csv(path, year, month, year_column, month_column, required_columns, row_rule=None):
    """Checks a zip that must hold exactly one CSV: the CSV has every required column, at least
    one row, and every row belongs to the given year and month. row_rule, if given, receives each
    row as a dict and returns a problem or None. Returns (CSV name, rows)."""
    try:
        archive = zipfile.ZipFile(path)
    except zipfile.BadZipFile as error:
        raise CheckFailed("not a zip file") from error
    with archive:
        names = [name for name in archive.namelist() if name.lower().endswith(".csv")]
        if len(names) != 1:
            raise CheckFailed(f"expected one CSV in the zip, found {len(names)}")
        with archive.open(names[0]) as raw:
            reader = csv.reader(io.TextIOWrapper(raw, encoding="utf-8-sig", errors="replace", newline=""))
            header = next(reader, [])
            missing = sorted(set(required_columns) - set(header))
            if missing:
                raise CheckFailed(f"missing columns: {', '.join(missing)}")
            year_at, month_at = header.index(year_column), header.index(month_column)
            rows = 0
            for row in reader:
                if not row:
                    continue
                rows += 1
                if as_int(row[year_at]) != year or as_int(row[month_at]) != month:
                    raise CheckFailed(f"row {rows} is for {row[year_at]}-{row[month_at]}, not {year}-{month:02d}")
                problem = row_rule(dict(zip(header, row))) if row_rule else None
                if problem:
                    raise CheckFailed(f"row {rows} {problem}")
    if rows == 0:
        raise CheckFailed("the CSV has no rows")
    return names[0], rows


def check_pdf_month(path, year, month):
    """Checks that a PDF opens and that its first two pages name the month, as in "October 2026",
    "Oct-26" or "Oct'26". Returns the number of pages."""
    import pdfplumber

    try:
        with pdfplumber.open(path) as pdf:
            pages = len(pdf.pages)
            text = " ".join(page.extract_text() or "" for page in pdf.pages[:2])
    except Exception as error:  # pdfplumber raises several kinds of errors for files that are not PDFs
        raise CheckFailed(f"not a readable PDF ({type(error).__name__})") from error
    name = calendar.month_name[month]
    pattern = rf"\b({name[:3]}|{name})[a-z]*[\s.,'\u2019-]*('?{year % 100:02d}|{year})\b"
    if not re.search(pattern, " ".join(text.split()), re.IGNORECASE):
        raise CheckFailed(f"the first pages do not name {name} {year}")
    return pages


def check_xlsx_quarter(path, year, quarter):
    """Checks that an Excel table opens, that its title names the quarter (for example
    "QUARTER JULY-SEPTEMBER 2026") and that it has rows. Returns the number of non-empty rows."""
    import openpyxl

    try:
        workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
    except Exception as error:  # openpyxl raises several kinds of errors for files that are not workbooks
        raise CheckFailed(f"not a readable Excel file ({type(error).__name__})") from error
    try:
        sheet = workbook.worksheets[0]
        rows = [[value for value in row if value not in (None, "")] for row in sheet.iter_rows(values_only=True)]
    finally:
        workbook.close()
    rows = [row for row in rows if row]
    title = " ".join(str(value) for row in rows[:3] for value in row).lower()
    first, last = QUARTER_MONTHS[quarter]
    if not (first in title and last in title and str(year) in title):
        first_name, last_name = calendar.month_name[3 * quarter - 2], calendar.month_name[3 * quarter]
        raise CheckFailed(f"the table's title does not name {first_name} to {last_name} {year}")
    if len(rows) < 5:
        raise CheckFailed("the table has fewer than 5 rows")
    return len(rows)
