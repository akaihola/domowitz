"""Permanent local performances. History and bookmarks are independent of playback files."""

import json
import time
from pathlib import Path

from media import ID
from transport import Score

ROOT = Path(__file__).parent
CACHE = ROOT / ".cache/recordings"


class Recordings:
    def __init__(self, directory: Path = CACHE):
        self.directory = directory
        self.library = (
            ROOT / ".library" if directory == CACHE else directory / "library"
        )
        self.catalog = self.library / "videos.json"
        if self.catalog.exists():
            self.items = json.loads(self.catalog.read_bytes())
        else:
            self.items = {
                path.stem: {
                    "id": path.stem,
                    "title": f"YouTube · {path.stem}",
                    "seen": path.stat().st_mtime,
                }
                for path in directory.glob("*.mp4")
                if ID.fullmatch(path.stem)
            }

    def select(self, identifier: str) -> tuple[Path, Score]:
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        return self.directory / f"{identifier}.mp4", Score()

    def update(self, item: dict, action: str) -> None:
        identifier = item["id"]
        if not ID.fullmatch(identifier):
            raise ValueError
        entry = self.items.get(identifier, {"id": identifier}).copy()
        if action == "visit":
            title = str(item.get("title", ""))[:500]
            if not entry.get("title") or not title.startswith("YouTube · "):
                entry.update(title=title, by=str(item.get("by") or "")[:200])
            entry["seen"] = time.time()
        elif action == "forget":
            entry.pop("seen", None)
        elif action == "bookmark":
            entry["saved"] = item["saved"] is True
        else:
            raise ValueError
        self.library.mkdir(mode=0o700, parents=True, exist_ok=True)
        updated = self.items | {identifier: entry}
        temp = self.catalog.with_suffix(".tmp")
        temp.write_text(json.dumps(updated))
        temp.replace(self.catalog)
        self.items = updated
