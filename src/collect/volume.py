"""Reads and writes the original source files in the Databricks volume.

Layout: <volume>/<source>/<period>/<download time>/<file as published>, with _download.json
beside the file. The record is written last, so a folder without one is an unfinished download:
it is ignored, and the next run downloads that period again into a new folder.
"""

import io
import json
import logging
from pathlib import Path

from .settings import RECORD_NAME, VOLUME


class Volume:
    def __init__(self, client=None, root=VOLUME):
        if client is None:
            from databricks.sdk import WorkspaceClient

            logging.getLogger("databricks.sdk").setLevel(logging.ERROR)  # keeps routine SDK notices out of the log
            client = WorkspaceClient()  # host and token come from DATABRICKS_HOST and DATABRICKS_TOKEN
        self.files = client.files
        self.root = root

    def latest_records(self, source):
        """Returns {period: record} with the newest finished download of each period of a source."""
        records = {}
        for period in self._folders(f"{self.root}/{source}"):
            for download in sorted(self._folders(period.path), key=lambda entry: entry.name, reverse=True):
                record = self._read_json(f"{download.path}/{RECORD_NAME}")
                if record is not None:
                    records[period.name] = record
                    break
        return records

    def store(self, source, period, download_time, paths, record):
        """Uploads the files into a new download folder, then writes the record. Returns the folder."""
        folder = f"{self.root}/{source}/{period}/{download_time}"
        self.files.create_directory(folder)
        for path in paths:
            with open(path, "rb") as handle:
                self.files.upload(f"{folder}/{Path(path).name}", handle, overwrite=True)
        data = json.dumps(record, indent=2).encode("utf-8")
        self.files.upload(f"{folder}/{RECORD_NAME}", io.BytesIO(data), overwrite=True)
        return folder

    def _folders(self, path):
        from databricks.sdk.errors import NotFound

        try:
            return [entry for entry in self.files.list_directory_contents(path) if entry.is_directory]
        except NotFound:
            return []

    def _read_json(self, path):
        from databricks.sdk.errors import NotFound

        try:
            return json.loads(self.files.download(path).contents.read())
        except NotFound:
            return None
