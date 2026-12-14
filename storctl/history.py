"""Keep a size snapshot after every scan, to show what grows over time."""
import json
import time

from .util import STATE_DIR, disk_free

FILE = STATE_DIR / "history.jsonl"


def record(items):
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    snap = {"ts": int(time.time()), "free": disk_free()[2],
            "sizes": {i.id: i.size for i in items if i.tier != "personal"}}
    with open(FILE, "a") as f:
        f.write(json.dumps(snap) + "\n")


def previous():
    """The snapshot before the latest one, or None."""
    try:
        lines = FILE.read_text().splitlines()
    except OSError:
        return None
    return json.loads(lines[-2]) if len(lines) >= 2 else None
