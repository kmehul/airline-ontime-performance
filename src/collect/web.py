"""HTTP helpers: a shared session, a probe that reads a file's size and date, and resumable downloads."""

import re
import time
from dataclasses import dataclass
from pathlib import Path

import requests

from .settings import PAUSE, TIMEOUT, USER_AGENT


class NotPublished(Exception):
    """The source answered 404: the file is not out yet, or is no longer offered."""


class DownloadError(Exception):
    """The download failed or ended incomplete."""


@dataclass
class Probe:
    status: int
    size: int | None
    last_modified: str | None
    starts_like_zip: bool


def new_session():
    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT
    return session


def total_size(response):
    """The full file size from a 206 answer's Content-Range or a 200 answer's Content-Length."""
    if response.status_code == 206:
        match = re.search(r"/(\d+)$", response.headers.get("Content-Range", ""))
        return int(match.group(1)) if match else None
    length = response.headers.get("Content-Length", "")
    return int(length) if length.isdigit() else None


def probe(session, url):
    """Asks for a file's first 4 bytes, which is enough to learn its size and date without downloading it."""
    with session.get(url, headers={"Range": "bytes=0-3"}, stream=True, timeout=TIMEOUT) as response:
        start = response.raw.read(4) if response.ok else b""
        return Probe(
            status=response.status_code,
            size=total_size(response) if response.ok else None,
            last_modified=response.headers.get("Last-Modified"),
            starts_like_zip=start == b"PK\x03\x04",
        )


def download(session, url, path, attempts=3):
    """Downloads url to path, continuing from where it stopped after an interruption when the
    server allows it. Returns (bytes written, size the server reported, Last-Modified)."""
    path = Path(path)
    expected = last_modified = None
    for attempt in range(1, attempts + 1):
        have = path.stat().st_size if path.exists() else 0
        headers = {"Range": f"bytes={have}-"} if have else {}
        try:
            with session.get(url, headers=headers, stream=True, timeout=TIMEOUT) as response:
                if response.status_code == 404:
                    raise NotPublished(url)
                if response.status_code not in (200, 206):
                    raise DownloadError(f"HTTP {response.status_code}")
                if response.status_code == 200:
                    have = 0  # the server sent the whole file, so start the file again
                expected = total_size(response) or expected
                last_modified = response.headers.get("Last-Modified", last_modified)
                with open(path, "ab" if have else "wb") as out:
                    for chunk in response.iter_content(chunk_size=1 << 20):
                        out.write(chunk)
        except requests.RequestException as error:
            if attempt == attempts:
                raise DownloadError(f"{type(error).__name__}: {error}") from error
            time.sleep(PAUSE * attempt)
            continue
        size = path.stat().st_size
        if expected is None or size == expected:  # without a reported size, a finished transfer is accepted
            return size, expected, last_modified
        time.sleep(PAUSE * attempt)
    raise DownloadError(f"incomplete after {attempts} attempts: {size} of {expected} bytes")
