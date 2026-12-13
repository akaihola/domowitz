"""YouTube search, one temporary video, and audio from that same file."""

import asyncio
import json
import re
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import numpy as np

from score import RATE

ID = re.compile(r"[A-Za-z0-9_-]{11}")
YTDLP = (
    "yt-dlp",
    "--ignore-config",
    "--js-runtimes",
    "node",
    "--no-warnings",
    "--no-playlist",
    "--no-progress",
)


async def run(*args: str, timeout: int = 120) -> bytes:
    process = await asyncio.create_subprocess_exec(
        *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL
    )
    try:
        async with asyncio.timeout(timeout):
            data, _ = await process.communicate()
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    if process.returncode:
        message = f"{args[0]} failed. Try another performance."
        raise ValueError(message)
    return data


def video_id(query: str) -> str | None:
    url = urlparse(query)
    if url.hostname == "youtu.be":
        value = url.path.strip("/")
    elif url.hostname in ("www.youtube.com", "youtube.com", "m.youtube.com"):
        value = parse_qs(url.query).get("v", [""])[0]
    else:
        value = query
    return value if ID.fullmatch(value) else None


async def search(query: str) -> list[dict]:
    direct = video_id(query)
    if direct:
        return [{"id": direct, "title": f"YouTube · {direct}"}]
    results = await run(
        *YTDLP, "--flat-playlist", "--dump-json", f"ytsearch8:{query}", timeout=30
    )
    videos = []
    for line in results.splitlines():
        item = json.loads(line)
        if ID.fullmatch(item["id"]):
            videos.append(
                {
                    "id": item["id"],
                    "title": item["title"],
                    "by": item.get("channel"),
                    "seconds": item.get("duration"),
                }
            )
    return videos


async def download(identifier: str, path: Path) -> None:
    await run(
        *YTDLP,
        "--match-filters",
        "!is_live & duration <= 1800",
        "--max-filesize",
        "300M",
        "-f",
        "b[ext=mp4][protocol=https]",
        "-o",
        str(path),
        f"https://www.youtube.com/watch?v={identifier}",
    )
    if not path.is_file():
        message = "Choose a recorded performance under 30 minutes and 300 MB."
        raise ValueError(message)


async def decode(path: Path) -> np.ndarray:
    data = await run(
        "ffmpeg",
        "-v",
        "error",
        "-nostdin",
        "-i",
        str(path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        str(RATE),
        "-t",
        "1800",
        "-f",
        "f32le",
        "-",
    )
    if not data:
        message = "This video has no playable audio."
        raise ValueError(message)
    return np.frombuffer(data, dtype=np.float32)
