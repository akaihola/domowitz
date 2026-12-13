"""Loopback player. One WebSocket owns one selection and its transport."""

import asyncio
import logging
import math
import secrets
import signal
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import AsyncExitStack, suppress
from pathlib import Path

from aiohttp import WSMsgType, web

import media
import pianoteq
from enhancement import Enhancement
from piano import ReleaseError
from recordings import Recordings
from score import PART, RATE, load_model, transcribe
from transport import Playback, Score

LOG = logging.getLogger("domowitz")
HOST = "127.0.0.1"
PORT = 18764
ORIGIN = f"http://{HOST}:{PORT}"
STATIC = Path(__file__).parent / "static"


@web.middleware
async def local_only(request: web.Request, handler):
    if request.host != f"{HOST}:{PORT}":
        raise web.HTTPForbidden()
    if request.headers.get("Origin", ORIGIN) != ORIGIN:
        raise web.HTTPForbidden()
    if request.headers.get("Sec-Fetch-Site") == "cross-site":
        raise web.HTTPForbidden()
    response = await handler(request)
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Cache-Control"] = "no-store"
    return response


async def search(request: web.Request):
    query = request.query.get("q", "").strip()
    if not 1 <= len(query) <= 180:
        raise web.HTTPBadRequest()
    try:
        return web.json_response(await media.search(query))
    except (OSError, ValueError, TimeoutError):
        raise web.HTTPBadGateway() from None


async def cancel(task: asyncio.Task | None) -> None:
    if task:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


class Session:
    def __init__(self, ws: web.WebSocketResponse, score: Score, identifier: str = "-"):
        self.ws = ws
        self.tag = f"session={secrets.token_hex(4)} video={identifier}"
        self.score = score
        self.enhancement: Enhancement | None = None
        self.player: Playback | None = None
        self.task: asyncio.Task | None = None
        self.resources = AsyncExitStack()
        self.instrument: pianoteq.Pianoteq | None = None

    async def interrupt(self, message: str) -> None:
        player = self.player
        if not player:
            return
        await cancel(self.task)
        self.task = None
        self.player = None
        await self.ws.send_json(
            {"type": "error", "run": player.run, "message": message}
        )

    async def perform(self, player: Playback, enhanced: bool = False) -> None:
        async def notify(kind: str, **fields):
            await self.ws.send_json({"type": kind, "run": player.run, **fields})

        try:
            score = self.score
            if enhanced:
                if not self.enhancement or not self.enhancement.enhanced:
                    message = "Enhanced notes are unavailable."
                    raise ValueError(message)
                score = self.enhancement.enhanced
            send = None
            if player.destination == "pianoteq":
                if self.instrument is None:
                    await notify("starting")
                    self.instrument = await self.resources.enter_async_context(
                        pianoteq.launch()
                    )
                send = self.instrument.send
            await player.play(score, notify, send)
        except (ValueError, OSError) as exc:
            if player.destination == "pianoteq" and isinstance(exc, OSError):
                # If release itself failed, ending the synth silences held notes.
                self.instrument = None
                await self.resources.aclose()
            if isinstance(exc, ReleaseError):
                await self.ws.send_json({"type": "releaseError", "message": str(exc)})
            else:
                await notify("error", message=str(exc))
        finally:
            self.player = None

    async def commands(self) -> None:
        try:
            while True:
                try:
                    msg = await self.ws.receive(timeout=1 if self.player else None)
                except TimeoutError:
                    # A run can finish while receive is already waiting.
                    if self.player:
                        await self.interrupt("Video clock lost. Press Play to resume.")
                    continue
                if msg.type != WSMsgType.TEXT:
                    return
                command = msg.json()
                action = command["type"]
                if action in ("play", "stop"):
                    await cancel(self.task)
                    self.task = None
                    self.player = None
                    if action == "play":
                        self.player = Playback(command)
                        self.task = asyncio.create_task(
                            self.perform(self.player, command.get("enhanced") is True)
                        )
                elif action == "seek":
                    self.score.priority = int(float(command["time"]) // PART)
                elif self.player and self.player.run == command["run"]:
                    self.player.velocity = float(command["velocity"])
                    if action == "clock":
                        try:
                            self.player.sync(float(command["time"]), time.monotonic())
                        except ValueError as exc:
                            await self.interrupt(str(exc))
        finally:
            try:
                await cancel(self.task)
            finally:
                await self.resources.aclose()


class Server:
    def __init__(self, worker: ThreadPoolExecutor, model):
        self.worker = worker
        self.model = model
        self.active: web.WebSocketResponse | None = None
        self.files: dict[str, Path] = {}
        self.recordings = Recordings()
        self.enhancements: dict[str, Enhancement] = {}

    async def enhancement(self, request: web.Request):
        job = self.enhancements.get(request.path)
        if not job:
            raise web.HTTPNotFound()
        start = request.method == "POST"
        if start and request.headers.get("Origin") != ORIGIN:
            raise web.HTTPForbidden()
        return web.json_response(await asyncio.to_thread(job.status, start))

    async def video(self, request: web.Request):
        path = self.files.get(request.path)
        if path is None:
            raise web.HTTPNotFound()
        return web.FileResponse(path)

    async def prepare(self, session: Session, identifier: str, path: Path) -> None:
        if not path.is_file():
            await media.download(identifier, path)
        url = "/media/" + secrets.token_hex(16)
        self.files[url] = path
        await session.ws.send_json({"type": "video", "url": url})
        score = session.score
        if score.duration:
            total = math.ceil(score.duration / PART)
            await session.ws.send_json(
                {"type": "progress", "done": len(score.parts), "total": total}
            )
            if len(score.parts) == total:
                return
        try:
            audio = await media.decode(path)
        except ValueError:
            path.unlink(missing_ok=True)
            raise
        score.duration = len(audio) / RATE
        total = math.ceil(score.duration / PART)
        loop = asyncio.get_running_loop()
        while len(score.parts) < total:
            # After a skip, finish the current window and jump to the new playhead.
            index = score.priority % total
            while index in score.parts:
                index = (index + 1) % total
            part = await loop.run_in_executor(
                self.worker, transcribe, self.model, audio, index
            )
            score.parts[index] = part
            await session.ws.send_json(
                {
                    "type": "progress",
                    "done": len(score.parts),
                    "total": total,
                }
            )

    async def connect(self, request: web.Request):
        identifier = request.match_info["identifier"]
        if request.headers.get("Origin") != ORIGIN or not media.ID.fullmatch(
            identifier
        ):
            raise web.HTTPForbidden()
        # Acknowledge browser close only after releasing the session below.
        ws = web.WebSocketResponse(max_msg_size=1024, heartbeat=10, autoclose=False)
        await ws.prepare(request)
        if self.active is not None:
            await ws.send_json(
                {"type": "error", "message": "Close the other player tab first."}
            )
            await ws.close()
            return ws
        self.active = ws
        try:
            path, score = self.recordings.select(identifier)
            session = Session(ws, score, identifier)
            commands = asyncio.create_task(session.commands())
            prepare = asyncio.create_task(self.prepare(session, identifier, path))
            try:
                done, _ = await asyncio.wait(
                    [commands, prepare], return_when=asyncio.FIRST_COMPLETED
                )
                if prepare in done:
                    await prepare
                    if not commands.done():
                        url = "/enhance/" + secrets.token_hex(16)
                        session.enhancement = Enhancement(path, score)
                        self.enhancements[url] = session.enhancement
                        await ws.send_json({"type": "enhancement", "url": url})
                await commands
            finally:
                # A failed command must never orphan an in-flight download.
                commands.cancel()
                prepare.cancel()
                await asyncio.gather(commands, prepare, return_exceptions=True)
        except (ValueError, OSError, TimeoutError, KeyError) as exc:
            if not ws.closed:
                await ws.send_json(
                    {"type": "error", "message": str(exc) or "Connection timed out."}
                )
        finally:
            self.enhancements.clear()
            self.files.clear()
            self.active = None
            await ws.close()
        return ws

    async def shutdown(self, _app):
        if self.active is not None:
            await self.active.close()


async def static_file(request):
    return web.FileResponse(STATIC / (request.path[1:] or "index.html"))


def application(server: Server) -> web.Application:
    app = web.Application(middlewares=[local_only])
    app.on_shutdown.append(server.shutdown)
    app.router.add_get("/search", search)
    app.router.add_get("/media/{token}", server.video)
    app.router.add_get("/enhance/{token}", server.enhancement, allow_head=False)
    app.router.add_post("/enhance/{token}", server.enhancement)
    app.router.add_get("/session/{identifier}", server.connect)
    for path in ("/", "/player.js", "/style.css"):
        app.router.add_get(path, static_file)
    return app


def stop_server(_signum, _frame):
    # Route terminal closure and suspension through aiohttp's normal shutdown.
    signal.raise_signal(signal.SIGINT)


if __name__ == "__main__":
    with ThreadPoolExecutor(max_workers=1) as worker:
        server = Server(worker, load_model())
        for sig in (signal.SIGHUP, signal.SIGQUIT, signal.SIGTSTP):
            signal.signal(sig, stop_server)
        web.run_app(application(server), host=HOST, port=PORT)
