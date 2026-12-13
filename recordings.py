"""Bound the local recording cache, including interrupted downloads."""

from pathlib import Path

from media import ID
from transport import Score

CACHE = Path(__file__).parent / ".cache/recordings"


class Recordings:
    def __init__(self, directory: Path = CACHE, limit: int = 8):
        self.directory = directory
        self.limit = limit
        self.scores: dict[str, Score] = {}

    def select(self, identifier: str) -> tuple[Path, Score]:
        """Only the current selection may download or serve a recording."""
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = self.directory / f"{identifier}.mp4"
        if path.is_file():
            path.touch()
        else:
            self.scores.pop(identifier, None)
        others = sorted(
            (
                item
                for item in self.directory.iterdir()
                if item.name.endswith((".mp4", ".mp4.part"))
                and ID.fullmatch(item.name.split(".")[0])
                and item.name.split(".")[0] != identifier
            ),
            key=lambda item: item.stat().st_mtime_ns,
            reverse=True,
        )
        for old in others[self.limit - 1 :]:
            old.unlink()
            self.scores.pop(old.name.split(".")[0], None)
        score = self.scores.setdefault(identifier, Score())
        score.priority = 0
        return path, score
