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


def make_pdf(path, text):
    """Writes a one-page PDF with a line of text, enough for the PDF check to read."""
    content = f"BT /F1 12 Tf 20 50 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 400 100] /Contents 4 0 R"
        b" /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    data, offsets = bytearray(b"%PDF-1.4\n"), []
    for number, body in enumerate(objects, 1):
        offsets.append(len(data))
        data += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    start = len(data)
    data += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    data += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    data += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, start)
    path.write_bytes(bytes(data))
    return path


@pytest.mark.parametrize("text", ["Domestic Traffic October 2026", "Traffic Data Oct-26", "Report for Oct'26"])
def test_pdf_that_names_its_month_passes(tmp_path, text):
    assert checks.check_pdf_month(make_pdf(tmp_path / "report.pdf", text), 2026, 10) == 1


def test_pdf_for_another_month_fails(tmp_path):
    with pytest.raises(checks.CheckFailed, match="do not name October 2026"):
        checks.check_pdf_month(make_pdf(tmp_path / "report.pdf", "Domestic Traffic September 2026"), 2026, 10)


def test_error_page_saved_as_pdf_fails(tmp_path):
    path = tmp_path / "report.pdf"
    path.write_text("<html>Not found</html>")
    with pytest.raises(checks.CheckFailed, match="not a readable PDF"):
        checks.check_pdf_month(path, 2026, 10)


def make_table(path, title, data_rows=4):
    import openpyxl

    workbook = openpyxl.Workbook()
    workbook.active.append([title])
    workbook.active.append(["SL.No.", "NAME OF THE AIRLINE", "PASSENGERS TO INDIA"])
    for number in range(data_rows):
        workbook.active.append([number + 1, f"AIRLINE {number}", 1000 + number])
    workbook.save(path)
    return path


def test_quarterly_table_passes_and_counts_rows(tmp_path):
    path = make_table(tmp_path / "26Q3_1.xlsx", "TABLE 1. TRAFFIC FOR THE QUARTER JULY-SEPTEMBER 2026 (P)")
    assert checks.check_xlsx_quarter(path, 2026, 3) == 6


@pytest.mark.parametrize(
    "title, data_rows, message",
    [
        ("TABLE 1. TRAFFIC FOR THE QUARTER APRIL-JUNE 2026 (P)", 4, "does not name July to September 2026"),
        ("TABLE 1. TRAFFIC FOR THE QUARTER JULY-SEPTEMBER 2026 (P)", 1, "fewer than 5 rows"),
    ],
)
def test_quarterly_table_problems_fail(tmp_path, title, data_rows, message):
    with pytest.raises(checks.CheckFailed, match=message):
        checks.check_xlsx_quarter(make_table(tmp_path / "t.xlsx", title, data_rows), 2026, 3)
