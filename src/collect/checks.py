"""Checks a downloaded file must pass before it is stored."""

import csv
import hashlib
import io
import zipfile


class CheckFailed(Exception):
    """The file is not what the project expects; it is not stored."""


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


def check_zip_csv(path, year, month, year_column, month_column, required_columns):
    """Checks a zip that must hold exactly one CSV: the CSV has every required column, at least
    one row, and every row belongs to the given year and month. Returns (CSV name, rows)."""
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
    if rows == 0:
        raise CheckFailed("the CSV has no rows")
    return names[0], rows
