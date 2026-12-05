"""The last character level the game log reported, kept across game and Runbook restarts.

The log reader forgets the level at every game start, because it cannot know which character logs in. At level
60 and above the next level-up can take hours, so until then the Runbook had no level at all. This keeps the last
level-up (character name and level) in userdata and offers it as "last known" while the session has none.
"""

from __future__ import annotations

import json
from pathlib import Path
import threading

from poe2_files import replace_file

FILE_NAME = "poe2_last_level.json"
_LOCK = threading.Lock()
_path: Path | None = None
_last: dict = {}


def configure(directory):
    """Read the remembered level from the userdata directory."""
    global _path, _last
    with _LOCK:
        _path = Path(directory) / FILE_NAME
        _last = _read(_path)


def _read(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    level, character = data.get("level"), data.get("character")
    if isinstance(level, int) and 1 <= level <= 100 and isinstance(character, str):
        return {"character": character[:80], "level": level}
    return {}


def remember(character, level):
    """Called for every level-up line; writes only when something changed."""
    global _last
    if not (isinstance(level, int) and 1 <= level <= 100):
        return
    entry = {"character": str(character or "")[:80], "level": level}
    with _LOCK:
        if entry == _last:
            return
        _last = entry
        if _path is None:
            return
        try:
            temporary = _path.with_suffix(".tmp")
            temporary.write_text(json.dumps(entry) + "\n", encoding="utf-8")
            replace_file(temporary, _path)
        except OSError:
            pass  # the level is a convenience; never break the log reader over it


def last():
    with _LOCK:
        return dict(_last)
