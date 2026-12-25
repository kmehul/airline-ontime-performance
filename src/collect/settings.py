"""Settings shared by every part of the collection step."""

VOLUME = "/Volumes/workspace/airline/raw"  # Databricks volume that keeps the original files
FIRST_MONTH = "2023-10"  # first month the project collects: the start of its 36-month window
USER_AGENT = "airline-ontime-performance (+https://github.com/kmehul/airline-ontime-performance)"
TIMEOUT = 120  # seconds allowed for one request
PAUSE = 2  # seconds between requests to the same site
RECORD_NAME = "_download.json"  # written last in each download folder; its presence marks a finished download
