import io

import pytest
import requests

from src.collect import web


class FakeResponse:
    def __init__(self, status, body=b"", headers=None, drop_after=None):
        self.status_code, self.headers, self.ok = status, headers or {}, status < 400
        self.body, self.drop_after = body, drop_after
        self.raw = io.BytesIO(body)

    def iter_content(self, chunk_size):
        for start in range(0, len(self.body), 4):
            if self.drop_after is not None and start >= self.drop_after:
                raise requests.ConnectionError("connection dropped")
            yield self.body[start:start + 4]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeSession:
    def __init__(self, *responses):
        self.responses, self.requests = list(responses), []

    def get(self, url, headers=None, stream=False, timeout=None):
        self.requests.append(headers or {})
        return self.responses.pop(0)


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr(web.time, "sleep", lambda seconds: None)


def test_total_size_from_either_header():
    assert web.total_size(FakeResponse(206, headers={"Content-Range": "bytes 0-3/32000000"})) == 32000000
    assert web.total_size(FakeResponse(200, headers={"Content-Length": "10"})) == 10
    assert web.total_size(FakeResponse(200)) is None


def test_download_resumes_after_a_dropped_connection(tmp_path):
    body = b"0123456789"
    session = FakeSession(
        FakeResponse(200, body, {"Content-Length": "10", "Last-Modified": "Mon"}, drop_after=4),
        FakeResponse(206, body[4:], {"Content-Range": "bytes 4-9/10"}),
    )
    size, expected, modified = web.download(session, "https://example.org/f.zip", tmp_path / "f.zip")
    assert (size, expected, modified) == (10, 10, "Mon")
    assert (tmp_path / "f.zip").read_bytes() == body
    assert session.requests[1] == {"Range": "bytes=4-"}


def test_download_starts_again_when_the_server_ignores_the_range(tmp_path):
    body = b"0123456789"
    session = FakeSession(
        FakeResponse(200, body, {"Content-Length": "10"}, drop_after=4),
        FakeResponse(200, body, {"Content-Length": "10"}),
    )
    web.download(session, "https://example.org/f.zip", tmp_path / "f.zip")
    assert (tmp_path / "f.zip").read_bytes() == body


def test_download_reports_a_missing_file(tmp_path):
    with pytest.raises(web.NotPublished):
        web.download(FakeSession(FakeResponse(404)), "https://example.org/f.zip", tmp_path / "f.zip")


def test_download_gives_up_after_three_drops(tmp_path):
    drops = [FakeResponse(200, b"0123456789", {"Content-Length": "10"}, drop_after=0) for _ in range(3)]
    with pytest.raises(web.DownloadError):
        web.download(FakeSession(*drops), "https://example.org/f.zip", tmp_path / "f.zip")


def test_probe_reads_size_date_and_zip_signature():
    headers = {"Content-Range": "bytes 0-3/32000000", "Last-Modified": "Mon, 26 Oct 2026 20:49:33 GMT"}
    probe = web.probe(FakeSession(FakeResponse(206, b"PK\x03\x04", headers)), "https://example.org/f.zip")
    assert probe == web.Probe(206, 32000000, "Mon, 26 Oct 2026 20:49:33 GMT", True)
