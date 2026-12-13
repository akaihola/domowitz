"""Drive the real WebSocket and USB writer against a regular temporary file."""

import asyncio
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest
from aiohttp.test_utils import TestClient, TestServer

import app
from score import RATE, Part, Strike

SESSION = "/session/bVBvn7Ql9NY"
HEADERS = {"Host": app.ORIGIN.split("//")[1], "Origin": app.ORIGIN}


async def download(_identifier, path):
    path.write_bytes(b"sample")


async def decode(_path):
    return np.zeros(3 * RATE)


@pytest.mark.kwparametrize(dict(stop=True), dict(stop=False))
def test_websocket_owns_output_and_releases(monkeypatch, tmp_path, stop):
    device = tmp_path / "fake-midi"
    device.touch()
    monkeypatch.setattr("piano.piano_device", lambda: device)
    monkeypatch.setattr("app.media.download", download)
    monkeypatch.setattr("app.media.decode", decode)
    part = Part([Strike(0, 60, 72, 2)], bytes([1]) * 500)
    monkeypatch.setattr("app.transcribe", lambda *_args: part)

    async def check(client):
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
        other = await client.ws_connect(SESSION, headers=HEADERS)
        assert (await other.receive_json())["type"] == "error"
        await other.close()
        await ws.send_json(
            {
                "type": "play",
                "time": 0,
                "usb": True,
                "delay": 0.1,
                "velocity": 0.5,
                "run": 1,
            }
        )
        assert (await ws.receive_json())["count"] == 1
        if stop:
            await ws.send_json({"type": "stop"})
            while not device.read_bytes().endswith(b"\xb0{\0"):
                await asyncio.sleep(0.005)
        await ws.close()
        next_ws = await client.ws_connect(SESSION, headers=HEADERS)
        assert (await next_ws.receive_json())["type"] == "video"
        await next_ws.close()

    async def run():
        with ThreadPoolExecutor(max_workers=1) as pool:
            server = app.Server(pool, None)
            async with TestClient(TestServer(app.application(server))) as client:
                await asyncio.wait_for(check(client), timeout=5)
        assert server.active is None
        assert not server.files

    asyncio.run(run())
    assert device.read_bytes() == (
        b"\xb0@\x7f\x90<\x24"  # Sustain and strike at half velocity
        b"\xb0@\0\xb0B\0\xb0C\0\x80<\0\xb0{\0"
    )
