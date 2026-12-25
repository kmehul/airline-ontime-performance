import zipfile

import pytest

from src.collect import checks

HEADER = ["Year", "Month", "FlightDate", "Origin"]


def make_zip(path, rows, header=HEADER, csv_files=1, extra_file=None):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for number in range(csv_files):
            lines = [",".join(header)] + [",".join(str(value) for value in row) for row in rows]
            archive.writestr(f"flights_{number}.csv", "\n".join(lines) + "\n")
        if extra_file:
            archive.writestr(extra_file, "<html></html>")
    return path


def check(path):
    return checks.check_zip_csv(path, 2026, 8, "Year", "Month", HEADER)


def test_good_zip_passes_and_other_files_are_allowed(tmp_path):
    rows = [[2026, 8, "2026-08-01", "JFK"], [2026, "08", "2026-08-02", "LAX"]]
    path = make_zip(tmp_path / "good.zip", rows, extra_file="readme.html")
    assert check(path) == ("flights_0.csv", 2)


@pytest.mark.parametrize(
    "rows, header, csv_files, message",
    [
        ([[2026, 9, "2026-09-01", "JFK"]], HEADER, 1, "not 2026-08"),
        ([[2026, 8, "2026-08-01"]], HEADER[:3], 1, "missing columns: Origin"),
        ([], HEADER, 1, "no rows"),
        ([[2026, 8, "2026-08-01", "JFK"]], HEADER, 2, "expected one CSV"),
    ],
)
def test_bad_zips_fail(tmp_path, rows, header, csv_files, message):
    path = make_zip(tmp_path / "bad.zip", rows, header=header, csv_files=csv_files)
    with pytest.raises(checks.CheckFailed, match=message):
        check(path)


def test_row_rule_can_reject_a_row(tmp_path):
    path = make_zip(tmp_path / "rule.zip", [[2026, 8, "2026-08-01", "JFK"], [2026, 8, "2026-08-01", "XXX"]])
    rule = lambda row: "has an unknown airport" if row["Origin"] == "XXX" else None  # noqa: E731
    with pytest.raises(checks.CheckFailed, match="row 2 has an unknown airport"):
        checks.check_zip_csv(path, 2026, 8, "Year", "Month", HEADER, rule)


def test_csv_checksum_ignores_how_the_zip_was_made(tmp_path):
    rows = [[2026, 8, "2026-08-01", "JFK"]]
    first = make_zip(tmp_path / "one.zip", rows)
    second = make_zip(tmp_path / "two.zip", rows, extra_file="readme.html")
    assert first.read_bytes() != second.read_bytes()
    assert checks.csv_sha256(first) == checks.csv_sha256(second)


def test_error_page_saved_as_zip_fails(tmp_path):
    path = tmp_path / "page.zip"
    path.write_text("<html>Not found</html>")
    with pytest.raises(checks.CheckFailed, match="not a zip"):
        check(path)


def test_sha256_of_a_known_file(tmp_path):
    path = tmp_path / "abc.txt"
    path.write_bytes(b"abc")
    assert checks.sha256(path) == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
