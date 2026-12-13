"""YouTube search, one local video, and audio from that same file."""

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
        return None
    return value if ID.fullmatch(value) else None


PAGE_SIZE = 16


async def search(query: str, offset: int = 0) -> dict:
    direct = video_id(query)
    if direct:
        return {"items": [{"id": direct, "title": f"YouTube · {direct}"}], "next": None}
    results = await run(
        *YTDLP,
        "--flat-playlist",
        "--dump-json",
        "--playlist-items",
        f"{offset + 1}:{offset + PAGE_SIZE}",
        f"ytsearch{offset + PAGE_SIZE}:{query}",
        timeout=30,
    )
    videos = []
    lines = results.splitlines()
    for line in lines:
        item = json.loads(line)
        if ID.fullmatch(item.get("id") or "") and item.get("title"):
            videos.append(
                {
                    "id": item["id"],
                    "title": item["title"],
                    "by": item.get("channel"),
                    "seconds": item.get("duration"),
                }
            )
    following = offset + len(lines)
    return {
        "items": videos,
        "next": following if len(lines) == PAGE_SIZE and following <= 10000 else None,
    }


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


def fast_start_size(path: Path) -> int | None:
    """Recognize the single media box layout of YouTube's progressive MP4."""
    with path.open("rb") as source:
        for expected in (b"ftyp", b"moov", b"mdat"):
            offset = source.tell()
            size = int.from_bytes(source.read(4), "big")
            if source.read(4) != expected:
                return None
            if size == 1:
                size = int.from_bytes(source.read(8), "big")
            if size < source.tell() - offset or offset + size > 300 * 1024**2:
                return None
            source.seek(offset + size)
        return source.tell()


async def duration(path: Path) -> float:
    return float(
        await run(
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=nw=1:nk=1",
            str(path),
            timeout=5,
        )
    )
