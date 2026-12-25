import io
import json
from types import SimpleNamespace

from databricks.sdk.errors import NotFound

from src.collect.volume import Volume

ROOT = "/Volumes/workspace/airline/raw"


class FakeFiles:
    """Keeps files and folders in memory, the way the Databricks Files API would."""

    def __init__(self):
        self.data, self.folders, self.writes = {}, set(), []

    def _add_folders(self, path):
        parts = path.strip("/").split("/")
        for end in range(1, len(parts) + 1):
            self.folders.add("/" + "/".join(parts[:end]))

    def create_directory(self, path):
        self._add_folders(path)

    def upload(self, path, contents, overwrite=False):
        self._add_folders(path.rsplit("/", 1)[0])
        self.data[path] = contents.read()
        self.writes.append(path)

    def download(self, path):
        if path not in self.data:
            raise NotFound(f"{path} not found")
        return SimpleNamespace(contents=io.BytesIO(self.data[path]))

    def list_directory_contents(self, path):
        if path not in self.folders:
            raise NotFound(f"{path} not found")
        children = {p for p in self.folders | set(self.data) if p.rsplit("/", 1)[0] == path}
        return [SimpleNamespace(name=p.rsplit("/", 1)[1], path=p, is_directory=p in self.folders) for p in children]


def test_store_writes_the_record_after_the_files(tmp_path):
    files = FakeFiles()
    path = tmp_path / "flights.zip"
    path.write_bytes(b"zip bytes")
    folder = Volume(SimpleNamespace(files=files), ROOT).store("bts_ontime", "2026-08", "2026-12-28T061702Z", [path], {"rows": 3})
    assert folder == f"{ROOT}/bts_ontime/2026-08/2026-12-28T061702Z"
    assert files.writes == [f"{folder}/flights.zip", f"{folder}/_download.json"]
    assert json.loads(files.data[f"{folder}/_download.json"]) == {"rows": 3}


def test_latest_records_skip_unfinished_downloads(tmp_path):
    files = FakeFiles()
    volume = Volume(SimpleNamespace(files=files), ROOT)
    path = tmp_path / "flights.zip"
    path.write_bytes(b"zip bytes")
    volume.store("bts_ontime", "2026-08", "2026-12-01T000000Z", [path], {"run": "older"})
    volume.store("bts_ontime", "2026-08", "2026-12-15T000000Z", [path], {"run": "newer"})
    files.create_directory(f"{ROOT}/bts_ontime/2026-08/2026-12-20T000000Z")  # no record: unfinished
    assert volume.latest_records("bts_ontime") == {"2026-08": {"run": "newer"}}


def test_latest_records_of_a_new_source_are_empty():
    assert Volume(SimpleNamespace(files=FakeFiles()), ROOT).latest_records("bts_ontime") == {}
