"""Serve seekable ranges from a fast-start MP4 while yt-dlp fills it."""

import asyncio
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path

from aiohttp import web


async def serve(
    request: web.Request, path: Path, size: int, active: Callable[[], bool]
):
    try:
        requested = request.http_range
    except ValueError:
        raise web.HTTPRequestRangeNotSatisfiable() from None
    start, end, _ = requested.indices(size)
    if start >= end:
        raise web.HTTPRequestRangeNotSatisfiable(
            headers={"Content-Range": f"bytes */{size}"}
        )
    ranged = "Range" in request.headers
    response = web.StreamResponse(
        status=206 if ranged else 200,
        headers={
            "Content-Type": "video/mp4",
            "Accept-Ranges": "bytes",
            "Cache-Control": "no-store",
            "X-Frame-Options": "DENY",
        },
    )
    response.content_length = end - start
    if ranged:
        response.headers["Content-Range"] = f"bytes {start}-{end - 1}/{size}"
    try:
        source = path.with_suffix(".mp4.part").open("rb")
    except FileNotFoundError:
        return web.FileResponse(path)
    with source, suppress(ConnectionResetError):
        await response.prepare(request)
        if request.method == "HEAD":
            return response
        source.seek(start)
        while source.tell() < end:
            connection = request.transport
            if not connection or connection.is_closing():
                break
            if not active():
                connection.close()
                break
            finished = path.exists()
            data = source.read(min(128 * 1024, end - source.tell()))
            if data:
                await response.write(data)
            elif finished:
                connection.close()
                break
            else:
                await asyncio.sleep(0.06)
    return response
