"""Loopback player. One WebSocket owns one selection and its transport."""

import asyncio
import hashlib
import logging
import math
import secrets
import signal
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import AsyncExitStack, suppress
from pathlib import Path

from aiohttp import WSMsgType, web

import growing
import media
import pianoteq
from archive import Archive
from enhancement import Enhancement
from enspire import Enspire
from piano import ReleaseError
from recordings import Recordings
from score import RATE, load_model, transcribe
from transport import Playback, Score, VideoStall

LOG = logging.getLogger("domowitz")
HOST = "127.0.0.1"
PORT = 18764
ORIGIN = f"http://{HOST}:{PORT}"
STATIC = Path(__file__).parent / "static"


@web.middleware
async def local_only(request: web.Request, handler):
    # Keep one origin for browser storage, API requests and the playback socket.
    if (
        request.host == f"localhost:{PORT}"
        and request.method in {"GET", "HEAD"}
        and request.path == "/"
    ):
        raise web.HTTPTemporaryRedirect(ORIGIN + request.path_qs)
    if request.host != f"{HOST}:{PORT}":
        raise web.HTTPForbidden()
    origin = request.headers.get("Origin")
    if (origin is not None or request.method == "POST") and origin != ORIGIN:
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
        offset = int(request.query.get("offset", "0"))
        if not 0 <= offset <= 10000:
            raise web.HTTPBadRequest()
        return web.json_response(await media.search(query, offset))
    except (OSError, ValueError, TimeoutError):
        raise web.HTTPBadGateway() from None


async def cancel(task: asyncio.Task | None) -> None:
    if task:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


class Session:
    def __init__(
        self,
        ws: web.WebSocketResponse,
        score: Score,
        identifier: str = "-",
        enspire: Enspire | None = None,
    ):
        self.ws = ws
        self.enspire = enspire or Enspire()
        self.tag = f"session={secrets.token_hex(4)} video={identifier}"
        self.score = score
        self.enhancement: Enhancement | None = None
        self.release_warning: str | None = None
        self.player: Playback | None = None
        self.task: asyncio.Task | None = None
        self.resources = AsyncExitStack()
        self.instrument: pianoteq.Pianoteq | None = None

    async def interrupt(self, reason: str, message: str) -> None:
        player = self.player
        if not player:
            return
        LOG.warning(
            "%s run=%d fault=%s",
            self.tag,
            player.run,
            reason,
        )
        await cancel(self.task)
        self.task = None
        self.player = None
        await self.ws.send_json(
            {"type": "error", "run": player.run, "message": message}
        )

    async def perform(self, player: Playback, version: str = "original") -> None:
        started = time.monotonic()
        tag = f"{self.tag} run={player.run} output={player.destination}"
        LOG.info(
            "%s play at=%.3f delay=%.3f velocity=%.2f version=%s rebuffer=%s",
            tag,
            player.start,
            player.delay,
            player.velocity,
            version,
            player.rebuffer,
        )

        async def notify(kind: str, **fields):
            if kind in ("go", "buffer", "starting", "end"):
                LOG.info(
                    "%s %s at=%.3f elapsed=%.3f",
                    tag,
                    kind,
                    fields.get("at", player.position),
                    time.monotonic() - started,
                )
            await self.ws.send_json({"type": kind, "run": player.run, **fields})

        try:
            versions = self.enhancement.versions if self.enhancement else {}
            if not isinstance(version, str) or (
                version != "original" and version not in versions
            ):
                raise ValueError("This MIDI version is unavailable.")
            score = versions.get(version, self.score)
            if version != "original":
                player.min_lift = 0
            send = None
            if player.destination == "pianoteq":
                if self.instrument is None:
                    await notify("starting")
                    self.instrument = await self.resources.enter_async_context(
                        pianoteq.launch()
                    )
                send = self.instrument.send
            if player.destination == "usb":
                with self.enspire.usb_playback(player.delay):
                    await player.play(score, notify)
            else:
                await player.play(score, notify, send)
        except (ValueError, OSError) as exc:
            reason = "stall" if isinstance(exc, VideoStall) else type(exc).__name__
            LOG.warning(
                "%s fault=%s errno=%s detail=%r cause=%r",
                tag,
                reason,
                getattr(exc.__cause__ or exc, "errno", None),
                str(exc),
                exc.__cause__,
            )
            if player.destination == "pianoteq" and isinstance(exc, OSError):
                # If release itself failed, ending the synth silences held notes.
                self.instrument = None
                await self.resources.aclose()
            if isinstance(exc, ReleaseError):
                self.release_warning = str(exc)
                if not self.ws.closed:
                    await self.ws.send_json(
                        {"type": "releaseError", "message": str(exc)}
                    )
            else:
                await notify("error", message=str(exc))
        except Exception as exc:
            LOG.exception("%s fault=%s", tag, type(exc).__name__)
            await notify("error", message="Playback failed. Press Play to retry.")
        finally:
            self.player = None
            now = time.monotonic()
            LOG.info(
                "%s finished at=%.3f notes=%d elapsed=%.3f first_advance=%.3f "
                "offset=%+.3f sample_gap=%.3f clock_age=%.3f max_loop_gap=%.3f",
                tag,
                player.position,
                player.strikes,
                now - started,
                player.first_advance or 0,
                player.offset,
                player.sample_gap,
                now - (player.last_sample or player.go_at or now),
                player.loop_gap,
            )

    async def commands(self) -> None:
        try:
            while True:
                try:
                    msg = await self.ws.receive(timeout=1 if self.player else None)
                except TimeoutError:
                    # A run can finish while receive is already waiting.
                    if self.player:
                        await self.interrupt(
                            "clock_timeout", "Video clock lost. Press Play to resume."
                        )
                    continue
                if msg.type != WSMsgType.TEXT:
                    return
                command = msg.json()
                action = command["type"]
                if action == "media":
                    event = command.get("event")
                    if event in (
                        "waiting",
                        "playing",
                        "pause",
                        "error",
                        "hidden",
                        "seeking",
                        "seeked",
                        "canplay",
                        "switch",
                        "embed_error",
                    ):
                        LOG.info(
                            "%s run=%d browser=%s at=%.3f ready=%d media_error=%d",
                            self.tag,
                            int(command["run"]),
                            event,
                            float(command["time"]),
                            int(command["ready"]),
                            int(command["code"]),
                        )
                elif action in ("play", "stop"):
                    if self.player:
                        LOG.info(
                            "%s run=%d command=%s", self.tag, self.player.run, action
                        )
                    await cancel(self.task)
                    self.task = None
                    self.player = None
                    if action == "play":
                        self.player = Playback(command)
                        self.task = asyncio.create_task(
                            self.perform(
                                self.player,
                                command.get(
                                    "version",
                                    "enhanced"
                                    if command.get("enhanced") is True
                                    else "original",
                                ),
                            )
                        )
                elif action == "seek":
                    self.score.priority = int(float(command["time"]))
                    if not command.get("preview"):
                        LOG.info("%s seek at=%.3f", self.tag, float(command["time"]))
                elif self.player and self.player.run == command["run"]:
                    self.player.velocity = float(command["velocity"])
                    if action == "clock":
                        try:
                            self.player.sync(float(command["time"]), time.monotonic())
                        except ValueError as exc:
                            await self.interrupt("jump", str(exc))
        finally:
            try:
                await cancel(self.task)
            finally:
                await self.resources.aclose()


def next_second(score: Score) -> int:
    total = math.ceil(score.duration)
    index = score.priority % total
    while index in score.parts:
        index = (index + 1) % total
    return index


class Server:
    def __init__(self, worker: ThreadPoolExecutor, model):
        self.worker = worker
        self.model = model
        self.active: web.WebSocketResponse | None = None
        self.files: dict[str, Path] = {}
        self.sizes: dict[str, int] = {}
        self.enspire = Enspire()
        self.recordings = Recordings()
        self.release_warning: str | None = None
        self.enhancements: dict[str, Enhancement] = {}

    async def library(self, request: web.Request):
        if request.method == "POST":
            try:
                data = await request.json()
                self.recordings.update(data["item"], data["action"])
            except (TypeError, ValueError, KeyError):
                raise web.HTTPBadRequest() from None
        stored = {file.stem for file in self.recordings.directory.glob("*.mp4")}
        return web.json_response(
            [
                item | {"stored": item["id"] in stored}
                for item in self.recordings.items.values()
            ]
        )

    async def enhancement(self, request: web.Request):
        job = self.enhancements.get(request.path)
        if not job:
            raise web.HTTPNotFound()
        start = request.method == "POST"
        return web.json_response(await asyncio.to_thread(job.status, start))

    async def video(self, request: web.Request):
        path = self.files.get(request.path)
        if path is None:
            raise web.HTTPNotFound()
        if path.is_file():
            return web.FileResponse(path)

        if request.path in self.sizes:
            return await growing.serve(
                request,
                path,
                self.sizes[request.path],
                lambda: request.path in self.files,
            )

        raise web.HTTPNotFound()

    async def progress(self, session: Session):
        score = session.score
        spans = []
        for second in sorted(score.parts):
            if spans and spans[-1][1] == second:
                spans[-1][1] += 1
            else:
                spans.append([second, second + 1])
        await session.ws.send_json(
            {
                "type": "progress",
                "done": len(score.parts),
                "total": math.ceil(score.duration),
                "duration": score.duration,
                "spans": spans,
            }
        )

    async def convert_part(self, session: Session, audio, index: int, archive: Archive):
        score = session.score
        queued = time.monotonic()
        part, began = await asyncio.get_running_loop().run_in_executor(
            self.worker, self.convert, audio, index
        )
        await asyncio.to_thread(archive.append, score.duration, index, part)
        score.add_window(index, part)
        LOG.info(
            "%s converted start=%d queue=%.3f elapsed=%.3f priority=%d done=%d/%d",
            session.tag,
            index,
            began - queued,
            time.monotonic() - began,
            score.priority,
            len(score.parts),
            math.ceil(score.duration),
        )
        await self.progress(session)

    async def opening(
        self, session: Session, path: Path, url: str, download: asyncio.Task
    ):
        # Wait for the MP4 index and some audio. Never pad at a temporary EOF.
        partial = path.with_suffix(".mp4.part")
        score = session.score
        last_size = 0
        while not download.done():
            await asyncio.wait([download], timeout=0.15)
            if download.done():
                return
            try:
                length = partial.stat().st_size
                if length < last_size + 128 * 1024:
                    continue
                last_size = length
                size = media.fast_start_size(partial)
                if not size:
                    continue
                duration = await media.duration(partial)
                if not 0 < duration <= 1800:
                    return
            except (ValueError, FileNotFoundError, TimeoutError):
                continue
            if download.done():
                return
            try:
                with partial.open("rb") as source:
                    header = source.read(128 * 1024)
            except FileNotFoundError:
                return
            self.sizes[url] = size
            score.duration = duration
            await session.ws.send_json(
                {"type": "video", "url": url + "?growing", "growing": True}
            )
            LOG.info("%s progressive bytes=%d size=%d", session.tag, length, size)
            # Interrupted openings use a separate index keyed by the exact prefix.
            digest = "opening-" + hashlib.sha256(header).hexdigest()
            archive = Archive(self.recordings.library, path.stem, digest)
            saved = await asyncio.to_thread(archive.restore)
            if saved.duration == duration:
                score.parts = saved.parts
                await self.progress(session)
            audio = None
            last_size = 0
            while not download.done() and len(score.parts) < math.ceil(duration):
                index = next_second(score)
                if audio is None or len(audio) < (index + 10) * RATE:
                    try:
                        length = partial.stat().st_size
                    except FileNotFoundError:
                        return
                    if length >= last_size + 128 * 1024:
                        last_size = length
                        try:
                            audio = await media.decode(partial)
                        except (FileNotFoundError, ValueError):
                            continue
                    if audio is None:
                        await asyncio.wait([download], timeout=0.2)
                        continue
                    # A far seek can wait for network data. Fill playable gaps meanwhile.
                    if len(audio) < (index + 10) * RATE:
                        available = len(audio) // RATE - 9
                        index = next(
                            (i for i in range(available) if i not in score.parts), -1
                        )
                        if index < 0:
                            await asyncio.wait([download], timeout=0.2)
                            continue
                await self.convert_part(session, audio, index, archive)
            return

    async def prepare(self, session: Session, identifier: str, path: Path) -> None:
        started = time.monotonic()
        cached = path.is_file()
        LOG.info(
            "%s open cached=%s converted=%d",
            session.tag,
            cached,
            len(session.score.parts),
        )
        url = "/media/" + secrets.token_hex(16)
        self.files[url] = path
        if not cached:
            download = asyncio.create_task(media.download(identifier, path))
            try:
                await self.opening(session, path, url, download)
                await download
            finally:
                await cancel(download)
        LOG.info("%s video_ready elapsed=%.3f", session.tag, time.monotonic() - started)
        if url in self.sizes and path.stat().st_size == self.sizes[url]:
            await session.ws.send_json({"type": "downloaded"})
        else:
            await session.ws.send_json({"type": "video", "url": url})
        score = session.score

        def load():
            with path.open("rb") as file:
                digest = hashlib.file_digest(file, "sha256").hexdigest()
            archive = Archive(self.recordings.library, identifier, digest)
            return archive, archive.restore()

        archive, saved = await asyncio.to_thread(load)
        if score.parts:
            # Commit the opening under the final content hash without interrupting playback.
            for second, part in score.parts.items():
                if second not in saved.parts:
                    await asyncio.to_thread(
                        archive.append, score.duration, second, part
                    )
            for second, part in saved.parts.items():
                score.parts.setdefault(second, part)
        elif saved.duration:
            score.duration = saved.duration
            score.parts = saved.parts
        if score.duration:
            await self.progress(session)
            if saved.duration and len(score.parts) == math.ceil(score.duration):
                await asyncio.to_thread(archive.export, score)
                return
        try:
            audio = await media.decode(path)
        except ValueError:
            path.unlink(missing_ok=True)
            raise
        score.duration = len(audio) / RATE
        LOG.info(
            "%s decoded duration=%.3f elapsed=%.3f",
            session.tag,
            score.duration,
            time.monotonic() - started,
        )
        total = math.ceil(score.duration)
        while len(score.parts) < total:
            await self.convert_part(session, audio, next_second(score), archive)

        await asyncio.to_thread(archive.export, score)

    def convert(self, audio, index):
        began = time.monotonic()
        return transcribe(self.model, audio, index), began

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
        tag = f"video={identifier}"
        try:
            path, score = self.recordings.select(identifier)
            session = Session(ws, score, identifier, self.enspire)
            tag = session.tag
            # A tab can reselect and close before the old run can report a failed release.
            if self.release_warning:
                await ws.send_json(
                    {"type": "releaseError", "message": self.release_warning}
                )
                self.release_warning = None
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
                results = await asyncio.gather(
                    commands, prepare, return_exceptions=True
                )
                self.release_warning = session.release_warning
                for name, result in zip(
                    ("commands", "conversion"), results, strict=True
                ):
                    if isinstance(result, Exception):
                        LOG.error(
                            "%s failed=%s reason=%s", tag, name, type(result).__name__
                        )
        except (ValueError, OSError, TimeoutError, KeyError) as exc:
            if not ws.closed:
                await ws.send_json(
                    {"type": "error", "message": str(exc) or "Connection timed out."}
                )
        finally:
            LOG.info(
                "%s close code=%s error=%s",
                tag,
                ws.close_code,
                type(ws.exception()).__name__ if ws.exception() else "-",
            )
            self.enhancements.clear()
            self.files.clear()
            self.sizes.clear()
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
    app.router.add_get("/piano", server.enspire.settings)
    app.router.add_post("/piano", server.enspire.settings)
    app.router.add_get("/library", server.library)
    app.router.add_post("/library", server.library)
    app.router.add_get("/search", search)
    app.router.add_get("/media/{token}", server.video)
    app.router.add_get("/enhance/{token}", server.enhancement, allow_head=False)
    app.router.add_post("/enhance/{token}", server.enhancement)
    app.router.add_get("/session/{identifier}", server.connect)
    for path in ("/", "/player.js", "/library.js", "/style.css"):
        app.router.add_get(path, static_file)
    return app


def stop_server(_signum, _frame):
    # Route terminal closure and suspension through aiohttp's normal shutdown.
    signal.raise_signal(signal.SIGINT)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    with ThreadPoolExecutor(max_workers=1) as worker:
        server = Server(worker, load_model())
        for sig in (signal.SIGHUP, signal.SIGQUIT, signal.SIGTSTP):
            signal.signal(sig, stop_server)
        web.run_app(application(server), host=HOST, port=PORT, access_log=None)
