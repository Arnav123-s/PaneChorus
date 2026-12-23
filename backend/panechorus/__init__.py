"""PaneChorus desktop service: several AI agents that really use a Windows, Mac or Linux desktop."""

import json as _json
from pathlib import Path as _Path

__version__ = "1.0.0"
RELEASES = "https://api.github.com/repos/Arnav123-s/PaneChorus/releases/latest"
DOWNLOADS = "https://github.com/Arnav123-s/PaneChorus/releases/download/"

# installer/build.py puts this file into the app. Its version is the one of the release, and only the tests use other addresses.
if (_stamp := _Path(__file__).with_name("release.json")).is_file():
    _told = _json.loads(_stamp.read_text(encoding="utf-8"))
    __version__, RELEASES, DOWNLOADS = _told["version"], _told.get("releases", RELEASES), _told.get("downloads", DOWNLOADS)
