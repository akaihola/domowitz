"""Drive the real WebSocket and USB writer against a regular temporary file."""

import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest
from aiohttp.test_utils import TestClient, TestServer

import app
from score import RATE, Part, Strike

SESSION = "/session/bVBvn7Ql9NY"
HEADERS = {"Host": app.ORIGIN.split("//")[1], "Origin": app.ORIGIN}


def test_localhost_redirects_only_the_player_page():
    async def check(worker):
        server = app.Server(worker, None)
        async with TestClient(TestServer(app.application(server))) as client:
            local = {"Host": "localhost:18764"}
            response = await client.get(
                "/?test=1", headers=local, allow_redirects=False
            )
            assert response.status == 307
            assert response.headers["Location"] == app.ORIGIN + "/?test=1"
            assert (await client.get("/", headers=HEADERS)).status == 200
            assert (await client.post("/library", headers=local)).status == 403
            assert (await client.get(SESSION, headers=local)).status == 403
            for host in ("localhost", "localhost:18765", "127.0.0.1.example:18764"):
                response = await client.get(
                    "/", headers={"Host": host}, allow_redirects=False
                )
                assert response.status == 403

    with ThreadPoolExecutor(max_workers=1) as pool:
        asyncio.run(check(pool))


async def download(_identifier, path):
    path.write_bytes(b"sample")


async def decode(_path):
    return np.zeros(3 * RATE)


@pytest.mark.kwparametrize(
    dict(action="stop"),
    dict(action="disconnect"),
    dict(action="switch"),
    dict(action="invalid"),
)
def test_websocket_owns_output_and_releases(monkeypatch, tmp_path, action):
    device = tmp_path / "fake-midi"
    device.touch()
    monkeypatch.setattr("piano.piano_device", lambda: device)
    monkeypatch.setattr("app.media.download", download)
    monkeypatch.setattr("app.media.decode", decode)
    part = Part([Strike(0, 60, 72, 2)], bytes([1]) * 500)
    monkeypatch.setattr("app.transcribe", lambda *_args: part)

    async def check(client, server):
        assert (await client.get("/")).status == 403
        foreign = {**HEADERS, "Origin": "https://example.com"}
        assert (await client.get(SESSION, headers=foreign)).status == 403
        ws = await client.ws_connect(SESSION, headers=HEADERS)
        video = await ws.receive_json()
        response = await client.get(
            video["url"], headers={**HEADERS, "Range": "bytes=1-3"}
        )
        assert response.status == 206
        assert await response.read() == b"amp"
        assert (await ws.receive_json())["type"] == "progress"
        url = (await ws.receive_json())["url"]
        assert (await client.post(url, headers=foreign)).status == 403
        assert (await client.post(url, headers={"Host": HEADERS["Host"]})).status == 403
        assert await (await client.get(url, headers=HEADERS)).json() == {
            "canStart": True
        }
        other = await client.ws_connect(SESSION, headers=HEADERS)
        assert (await other.receive_json())["type"] == "error"
        await other.close()
        await ws.send_json(
            {
                "type": "play",
                "time": 0,
                "output": "usb",
                "delay": 0.1,
                "velocity": 0.5,
                "run": 1,
            }
        )
        assert (await ws.receive_json())["count"] == 1
        if action == "switch":
            job = server.enhancements[url]
            job.versions["enhanced"] = app.Score(
                {0: Part([Strike(0, 60, 75, 2), Strike(0, 63, 71, 2)], bytes(500))},
                duration=3,
            )
            await ws.send_json(
                {
                    "type": "play",
                    "time": 0,
                    "output": "silent",
                    "delay": 0.1,
                    "velocity": 0.5,
                    "run": 2,
                    "version": "enhanced",
                }
            )
            assert (await ws.receive_json())["count"] == 2
            assert device.read_bytes().endswith(b"\xb0{\0")
        if action == "invalid":
            await ws.send_json(
                dict(
                    type="play",
                    version="unknown",
                    time=0,
                    output="usb",
                    delay=0.1,
                    velocity=1,
                    run=2,
                )
            )
            error = await ws.receive_json()
            assert error["type"] == "error" and "unavailable" in error["message"]
            assert device.read_bytes().endswith(b"\xb0{\0")
        if action == "stop":
            await ws.send_json({"type": "stop"})
            while not device.read_bytes().endswith(b"\xb0{\0"):
                await asyncio.sleep(0.005)
        await ws.close()
        assert (await client.post(url, headers=HEADERS)).status == 404
        next_ws = await client.ws_connect(SESSION, headers=HEADERS)
        assert (await next_ws.receive_json())["type"] == "video"
        await next_ws.close()

    async def run():
        with ThreadPoolExecutor(max_workers=1) as pool:
            server = app.Server(pool, None)
            server.recordings = app.Recordings(tmp_path / "cache")
            async with TestClient(TestServer(app.application(server))) as client:
                await asyncio.wait_for(check(client, server), timeout=5)
        assert server.active is None
        assert not server.files

    asyncio.run(run())
    assert device.read_bytes() == (
        b"\xb0@\x7f\x90<\x24"  # Sustain and strike at half velocity
        b"\xb0@\0\xb0B\0\xb0C\0\x80<\0\xb0{\0"
    )


def test_revisit_resumes_then_reuses_finished_recording(monkeypatch, tmp_path):
    windows = []
    downloads = []
    decodes = []

    async def fetch(identifier, path):
        downloads.append(identifier)
        await download(identifier, path)

    async def audio(path):
        decodes.append(path)
        return np.zeros(9 * RATE)

    def convert(_model, _audio, index):
        windows.append(index)
        return Part([], bytes(500))

    monkeypatch.setattr("app.media.download", fetch)
    monkeypatch.setattr("app.media.decode", audio)
    monkeypatch.setattr("app.transcribe", convert)

    class Socket(app.web.WebSocketResponse):
        def __init__(self):
            super().__init__()
            self.messages = []

        async def send_json(self, data, *_args, **_kwargs):
            self.messages.append(data)
            if data.get("done") == 5 and len(decodes) == 1 and len(downloads) == 1:
                raise asyncio.CancelledError

    async def visit(server, identifier):
        path, score = server.recordings.select(identifier)
        socket = Socket()
        await server.prepare(app.Session(socket, score), identifier, path)
        return [msg["done"] for msg in socket.messages if msg["type"] == "progress"]

    async def check():
        with ThreadPoolExecutor(max_workers=1) as pool:
            server = app.Server(pool, None)
            server.recordings = app.Recordings(tmp_path)
            with pytest.raises(asyncio.CancelledError):
                await visit(server, "aaaaaaaaaaa")
            assert await visit(server, "bbbbbbbbbbb") == [5, 9]
            assert await visit(server, "aaaaaaaaaaa") == [5, 9]
            server = app.Server(pool, None)
            server.recordings = app.Recordings(tmp_path)
            assert await visit(server, "aaaaaaaaaaa") == [9]

    asyncio.run(check())
    assert downloads == ["aaaaaaaaaaa", "bbbbbbbbbbb"]
    assert len(decodes) == 3
    assert windows == [0, 0, 5, 5]


def test_library_keeps_recordings_and_bookmarks_after_forget(tmp_path):
    recordings = app.Recordings(tmp_path)
    for index in range(12):
        item = {"id": str(index).zfill(11), "title": f"Performance {index}"}
        path, _ = recordings.select(item["id"])
        path.touch()
        recordings.update(item, "visit")
    recordings.update(item | {"saved": True}, "bookmark")
    recordings.update(item, "forget")
    restored = app.Recordings(tmp_path)
    assert len(list(tmp_path.glob("*.mp4"))) == 12
    assert "seen" not in restored.items[item["id"]]
    assert restored.items[item["id"]]["saved"]


@pytest.mark.kwparametrize(
    dict(failure="jumped"),
    dict(failure="stopped advancing"),
    dict(failure="clock lost"),
)
def test_clock_error_preserves_conversion_and_replay(
    monkeypatch, tmp_path, failure, caplog
):
    caplog.set_level(logging.INFO, logger="domowitz")
    device = tmp_path / "fake-midi"
    device.touch()
    monkeypatch.setattr("piano.piano_device", lambda: device)
    monkeypatch.setattr("app.media.download", download)
    part = Part([Strike(0, 60, 72, 2)], bytes([1]) * 500)

    async def check():
        ready = asyncio.Event()
        resume = asyncio.Event()

        async def prepare(session, _identifier, _path):
            session.score.duration = 10
            session.score.parts[0] = part
            ready.set()
            await resume.wait()
            await session.ws.send_json({"type": "progress", "done": 2, "total": 2})

        async def receive(ws, kind):
            while True:
                data = await ws.receive_json()
                if data["type"] == kind:
                    return data
                assert data["type"] in ("meter", "go", "enhancement")

        with ThreadPoolExecutor(max_workers=1) as pool:
            server = app.Server(pool, None)
            server.recordings = app.Recordings(tmp_path / "cache")
            monkeypatch.setattr(server, "prepare", prepare)
            async with TestClient(TestServer(app.application(server))) as client:
                ws = await client.ws_connect(SESSION, headers=HEADERS)
                await ready.wait()
                await ws.send_json(
                    {
                        "type": "media",
                        "event": "waiting",
                        "time": 0.1,
                        "run": 1,
                        "ready": 2,
                        "code": 0,
                        "title": "not for logs",
                    }
                )
                await ws.send_json({"type": "media", "event": "not for logs"})
                play = {
                    "type": "play",
                    "run": 1,
                    "output": "usb",
                    "time": 0,
                    "delay": 0,
                    "velocity": 1,
                }
                if failure == "clock lost":
                    # While waiting for missing notes there is no MIDI to release.
                    await ws.send_json(play | {"time": 7})
                else:
                    await ws.send_json(play)
                    assert (await receive(ws, "meter"))["count"] == 1
                    if failure == "jumped":
                        await ws.send_json(
                            {"type": "clock", "run": 1, "time": 3, "velocity": 1}
                        )
                error = await receive(ws, "error")
                assert failure in error["message"]
                assert error["run"] == 1
                if failure != "clock lost":
                    assert device.read_bytes().endswith(b"\x80<\0\xb0{\0")
                else:
                    assert not device.read_bytes()
                resume.set()
                await receive(ws, "progress")
                if failure == "stopped advancing":
                    await asyncio.sleep(1.05)  # Outlive the pending receive timeout.
                await ws.send_json(play | {"run": 2, "output": "silent"})
                assert (await receive(ws, "meter"))["run"] == 2
                await ws.close()

    asyncio.run(asyncio.wait_for(check(), timeout=5))
    reason = {
        "jumped": "jump",
        "stopped advancing": "stall",
        "clock lost": "clock_timeout",
    }
    assert "session=" in caplog.text
    assert "video=bVBvn7Ql9NY run=1 browser=waiting" in caplog.text
    assert f"fault={reason[failure]}" in caplog.text
    assert "offset=" in caplog.text
    assert "not for logs" not in caplog.text


def test_command_failure_cancels_pending_conversion(monkeypatch, tmp_path):
    async def check():
        converting = asyncio.Event()
        cancelled = asyncio.Event()

        async def prepare(_session, _identifier, _path):
            converting.set()
            try:
                await asyncio.Future()
            finally:
                cancelled.set()

        with ThreadPoolExecutor(max_workers=1) as pool:
            server = app.Server(pool, None)
            server.recordings = app.Recordings(tmp_path / "cache")
            monkeypatch.setattr(server, "prepare", prepare)
            async with TestClient(TestServer(app.application(server))) as client:
                ws = await client.ws_connect(SESSION, headers=HEADERS)
                await converting.wait()
                await ws.send_json({"type": "play", "run": 1, "output": "unknown"})
                assert (await ws.receive_json())["type"] == "error"
                assert cancelled.is_set()
                await ws.close()

    asyncio.run(asyncio.wait_for(check(), timeout=3))


def test_release_error_survives_reselection(monkeypatch, tmp_path, caplog):
    device = tmp_path / "fake-midi"
    device.touch()
    monkeypatch.setattr("piano.piano_device", lambda: device)
    monkeypatch.setattr("app.media.download", download)
    monkeypatch.setattr("app.media.decode", decode)
    monkeypatch.setattr("app.transcribe", lambda *_args: Part([], bytes(500)))

    def fail(_fd, _data):
        raise OSError(19, "Device disconnected")

    monkeypatch.setattr("piano.write_message", fail)

    async def check():
        with ThreadPoolExecutor(max_workers=1) as pool:
            server = app.Server(pool, None)
            server.recordings = app.Recordings(tmp_path / "cache")
            async with TestClient(TestServer(app.application(server))) as client:
                ws = await client.ws_connect(SESSION, headers=HEADERS)
                await ws.send_json(
                    {
                        "type": "play",
                        "time": 0,
                        "output": "usb",
                        "delay": 0,
                        "velocity": 1,
                        "run": 1,
                    }
                )
                while (await ws.receive_json())["type"] != "go":
                    pass
                await ws.close()
                next_ws = await client.ws_connect(SESSION, headers=HEADERS)
                warning = await next_ws.receive_json()
                assert warning["type"] == "releaseError"
                assert "Device disconnected" in warning["message"]
                await next_ws.close()

    asyncio.run(asyncio.wait_for(check(), timeout=3))
    assert "fault=ReleaseError errno=19" in caplog.text
    assert "Device disconnected" in caplog.text


def test_unexpected_playback_failure_stops_only_the_run(monkeypatch, tmp_path):
    async def crash(*_args):
        message = "Synthetic playback failure"
        raise RuntimeError(message)

    async def check():
        with ThreadPoolExecutor(max_workers=1) as pool:
            server = app.Server(pool, None)
            server.recordings = app.Recordings(tmp_path)
            async with TestClient(TestServer(app.application(server))) as client:
                ws = await client.ws_connect(SESSION, headers=HEADERS)
                play = dict(type="play", output="silent", time=0, delay=0, velocity=1)
                with monkeypatch.context() as patch:
                    patch.setattr("app.Playback.play", crash)
                    await ws.send_json(play | {"run": 1})
                    while (reply := await ws.receive_json())["type"] != "error":
                        assert reply["type"] in (
                            "video",
                            "progress",
                            "enhancement",
                        )
                    assert reply["run"] == 1
                    assert "Press Play" in reply["message"]
                await ws.send_json(play | {"run": 2})
                while (reply := await ws.receive_json())["type"] != "go":
                    assert reply["type"] in (
                        "video",
                        "progress",
                        "enhancement",
                        "meter",
                    )
                assert reply["run"] == 2
                await ws.close()

    monkeypatch.setattr("app.media.download", download)
    monkeypatch.setattr("app.media.decode", decode)
    monkeypatch.setattr("app.transcribe", lambda *_args: Part([], bytes(500)))
    asyncio.run(asyncio.wait_for(check(), timeout=4))


def test_growing_mp4_supports_ranges_and_conversion_before_eof(monkeypatch, tmp_path):
    async def check():
        finish = asyncio.Event()
        header = (
            b"\x00\x00\x00\x08ftyp\x00\x00\x00\x08moov"
            + (200008).to_bytes(4, "big")
            + b"mdat"
        )

        async def fetch(_identifier, path):
            partial = path.with_suffix(".mp4.part")
            partial.write_bytes(header + bytes(150000))
            await finish.wait()
            with partial.open("ab") as stream:
                stream.write(bytes(49997) + b"end")
            partial.rename(path)

        async def length(_path):
            return 15

        async def decode_prefix(path):
            return np.zeros((12 if path.suffix == ".part" else 15) * RATE)

        monkeypatch.setattr("app.media.download", fetch)
        monkeypatch.setattr("app.media.duration", length)
        monkeypatch.setattr("app.media.decode", decode_prefix)
        windows = []

        def convert(_model, _audio, index):
            windows.append(index)
            return Part([Strike(index + 0.1, 60, 70, index + 0.6)], bytes(500))

        monkeypatch.setattr("app.transcribe", convert)
        with ThreadPoolExecutor(max_workers=1) as pool:
            server = app.Server(pool, None)
            server.recordings = app.Recordings(tmp_path)
            async with TestClient(TestServer(app.application(server))) as client:
                ws = await client.ws_connect(SESSION, headers=HEADERS)
                await ws.send_json({"type": "seek", "time": 14})
                assert (await ws.receive_json())["growing"]
                assert (await ws.receive_json())["spans"] == [[0, 5]]
                await ws.close()
                ws = await client.ws_connect(SESSION, headers=HEADERS)
                video = await ws.receive_json()
                assert video["growing"]
                url = video["url"]
                assert (
                    await client.head(url, headers=HEADERS)
                ).content_length == 200024
                response = await client.get(
                    url, headers=HEADERS | {"Range": "bytes=4-7"}
                )
                assert response.status == 206 and await response.read() == b"ftyp"
                assert (
                    await client.get(url, headers=HEADERS | {"Range": "bytes=300000-"})
                ).status == 416
                assert (await ws.receive_json())["spans"] == [[0, 5]]
                tail = await client.get(url, headers=HEADERS | {"Range": "bytes=-3"})
                assert tail.status == 206
                finish.set()
                assert await tail.read() == b"end"
                assert (await ws.receive_json())["type"] == "downloaded"
                while (reply := await ws.receive_json())["type"] != "enhancement":
                    assert reply["type"] == "progress"
                assert windows == [0, 5, 10]
                await ws.close()
                ws = await client.ws_connect(SESSION, headers=HEADERS)
                assert (await ws.receive_json())["type"] == "video"
                assert (await ws.receive_json())["spans"] == [[0, 15]]
                assert (await ws.receive_json())["type"] == "enhancement"
                assert windows == [0, 5, 10]
                assert len(list(tmp_path.rglob("performance.mid"))) == 1
                await ws.close()

    asyncio.run(asyncio.wait_for(check(), timeout=5))


def test_library_rejects_cross_origin_edits_and_invalid_ids(tmp_path):
    async def check():
        with ThreadPoolExecutor(max_workers=1) as pool:
            server = app.Server(pool, None)
            server.recordings = app.Recordings(tmp_path)
            async with TestClient(TestServer(app.application(server))) as client:
                item = {"id": "abcdefghijk", "title": "A performance"}
                data = {"action": "visit", "item": item}
                assert (
                    await client.post(
                        "/library", json=data, headers={"Host": HEADERS["Host"]}
                    )
                ).status == 403
                assert (
                    await client.post("/library", json=data, headers=HEADERS)
                ).status == 200
                item["id"] = "../not-safe"
                assert (
                    await client.post("/library", json=data, headers=HEADERS)
                ).status == 400
                saved = await (await client.get("/library", headers=HEADERS)).json()
                assert [video["id"] for video in saved] == ["abcdefghijk"]

    asyncio.run(check())
