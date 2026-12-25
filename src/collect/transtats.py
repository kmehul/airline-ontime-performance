"""Downloads from TranStats' field-selection form, which is how the T-100 tables are offered."""

import calendar
import re
from pathlib import Path
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .settings import TIMEOUT

# TranStats sends visitors to its homepage unless the address also names the database.
FORM_URL = "https://www.transtats.bts.gov/DL_SelectFields.aspx?gnoyr_VQ={table}&QO_fu146_anzr=Nv4%20Pn44vr45"
# Boxes that set download options rather than pick data fields
OPTION_BOXES = {
    "chkAllVars", "chkAllGroups", "chkDownloadZip", "chkshowNull",
    "chkMergeSub", "chkDocument", "chkTermDef",
}
MONTH_NUMBERS = {name: number for number, name in enumerate(calendar.month_name) if name}
ZIP_START = b"PK\x03\x04"


class FormError(Exception):
    """The form or its answer was not what the downloader expects."""


class NotOffered(FormError):
    """The form does not offer the requested year or month."""


def form_request(html, geography, year, period):
    """Returns the form address and the fields that TranStats' Download button sends,
    with every data field selected, plus the number of data fields."""
    page = BeautifulSoup(html, "html.parser")
    button = page.find("input", attrs={"name": "btnDownload"})
    if button is None:
        raise FormError("download button not found on the page")
    form = button.find_parent("form")
    fields, data_fields = {}, 0
    for box in form.find_all("input"):
        name, kind = box.get("name"), (box.get("type") or "text").lower()
        if not name:
            continue
        if kind in ("hidden", "text"):
            fields[name] = box.get("value", "")
        elif kind == "checkbox" and name not in OPTION_BOXES and re.fullmatch(r"[A-Z0-9_]+", name):
            fields[name] = box.get("value", "on")
            data_fields += 1
    wanted = {"cboGeography": geography, "cboYear": str(year), "cboPeriod": str(period)}
    for select in form.find_all("select"):
        name = select.get("name")
        offered = [option.get("value", option.get_text(strip=True)) for option in select.find_all("option")]
        if not name or not offered:
            continue
        if name in wanted:
            if wanted[name] not in offered:
                raise NotOffered(f"{name} does not offer {wanted[name]}")
            fields[name] = wanted[name]
        else:
            chosen = select.find("option", selected=True) or select.find("option")
            fields[name] = chosen.get("value", chosen.get_text(strip=True))
    missing = sorted(set(wanted) - set(fields))
    if missing:
        raise FormError(f"form has no {', '.join(missing)}")
    fields["btnDownload"] = button.get("value", "Download")
    return form.get("action", ""), fields, data_fields


def latest_month(html):
    """The newest month the page says it has, as YYYY-MM ("Latest Available Data: September 2026")."""
    match = re.search(r"Latest Available Data:\s*([A-Z][a-z]+)\s+(\d{4})", html)
    if not match or match.group(1) not in MONTH_NUMBERS:
        return None
    return f"{match.group(2)}-{MONTH_NUMBERS[match.group(1)]:02d}"


class Form:
    """One table's download page, loaded once and then used for each month's download."""

    def __init__(self, session, table):
        self.session = session
        self.url = FORM_URL.format(table=table)
        page = session.get(self.url, timeout=TIMEOUT)
        if page.status_code != 200 or "DL_SelectFields" not in page.url:
            raise FormError(f"HTTP {page.status_code}, ended at {page.url}")
        self.page_url, self.html = page.url, page.text
        self.latest = latest_month(page.text)

    def download(self, geography, year, month, folder):
        """Saves one month as a zip in folder and returns its path, or None when TranStats
        answers that it has no data for that month."""
        action, fields, _ = form_request(self.html, geography, year, month)
        response = self.session.post(
            urljoin(self.page_url, action), data=fields, headers={"Referer": self.page_url}, timeout=TIMEOUT
        )
        if response.status_code == 200 and response.content.startswith(ZIP_START):
            match = re.search(r'filename="?([^";]+)', response.headers.get("Content-Disposition", ""))
            path = Path(folder) / (match.group(1) if match else f"t100_{year}_{month:02d}.zip")
            path.write_bytes(response.content)
            return path
        if "No data available" in response.text:
            return None
        kind = response.headers.get("Content-Type", "no content type")
        raise FormError(f"HTTP {response.status_code}, {kind}: neither a zip nor a 'No data available' note")
