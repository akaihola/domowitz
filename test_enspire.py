"""Use an isolated fake instrument. Never send piano commands to the LAN."""

import asyncio
from concurrent.futures import ThreadPoolExecutor

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

import app
import enspire

HEADERS = {"Host": f"{app.HOST}:{app.PORT}", "Origin": app.ORIGIN}


def test_piano_controls(monkeypatch):
    state: dict = {
        "vol": {"main": 50},
        "piano": {"quiet": "acoustic"},
        "sbc": {"headphone": "disconnected"},
        "msgbox": {"type": "clear"},
        "rcs": {"status": "on", "mode": "normal"},
        "seq": {"status": "stop"},
        "login": "private",
    }
    identity = {"id": enspire.DEVICE}
    calls = []
    switching = False

    async def device(request):
        nonlocal switching
        calls.append(request.path_qs)
        if request.path == "/getSysInfo.php":
            if identity["id"] == "redirect":
                raise web.HTTPFound("/setVol.php?main=99")
            return web.json_response(identity)
        if request.path == "/master.json":
            if switching:
                switching = False
                return web.json_response(state | {"piano": {"quiet": "transition"}})
            return web.json_response(state)
        if request.path == "/setVol.php":
            state["vol"]["main"] = int(request.query["main"])
        elif request.path == "/setPiano.php":
            switching = True
            state["piano"]["quiet"] = request.query["quiet"]
        return web.Response()

    async def check(client, controls):
        async def post(change):
            return await client.post("/piano", headers=HEADERS, json=change)

        response = await client.get("/piano", headers=HEADERS)
        assert await response.json() == {"volume": 50, "mode": "acoustic", "idle": True}
        assert calls == ["/getSysInfo.php", "/master.json"]
        for value in (
            None,
            {},
            {"mode": "loud"},
            {"volume": -1},
            {"volume": 101},
            {"volume": True},
            {"volume": 1.5},
            {"mode": "quiet", "volume": 80},
        ):
            assert (await post(value)).status == 400
        for origin in ({}, {"Origin": "https://example.com"}):
            headers = {"Host": HEADERS["Host"], **origin}
            assert (
                await client.post("/piano", headers=headers, json={"volume": 100})
            ).status == 403
        assert len(calls) == 2
        identity["id"] = "redirect"
        assert (await post({"volume": 60})).status == 502
        assert calls[-1] == "/getSysInfo.php"
        identity["id"] = "another piano"
        assert (await post({"volume": 60})).status == 502
        identity["id"] = enspire.DEVICE
        state["sbc"]["headphone"] = "connected"
        assert (await post({"volume": 60})).status == 409
        state["sbc"]["headphone"] = "disconnected"
        state["seq"]["status"] = "play"
        assert (await post({"mode": "quiet"})).status == 409
        state["seq"]["status"] = "stop"
        assert (await (await post({"mode": "quiet"})).json())["mode"] == "quiet"
        with controls.usb_playback(0.5):
            assert (await post({"mode": "acoustic"})).status == 409
            assert (await (await post({"volume": 60})).json())["volume"] == 60
        assert (await post({"mode": "acoustic"})).status == 409
        controls.usb_until = 0
        assert (await (await post({"mode": "acoustic"})).json())["mode"] == "acoustic"
        assert [p for p in calls if p.startswith("/set")] == [
            "/setPiano.php?quiet=quiet",
            "/setVol.php?main=60",
            "/setPiano.php?quiet=acoustic",
        ]

    async def run():
        fake = web.Application()
        fake.router.add_get("/{path}", device)
        async with TestServer(fake) as instrument:
            monkeypatch.setattr(enspire, "BASE", str(instrument.make_url("/")))
            with ThreadPoolExecutor(max_workers=1) as pool:
                server = app.Server(pool, None)
                async with TestClient(TestServer(app.application(server))) as client:
                    await check(client, server.enspire)

    asyncio.run(run())


def test_no_usb_start_during_mode_change():
    controls = enspire.Enspire()
    controls.changing_mode = True
    with pytest.raises(ValueError, match="mode change"), controls.usb_playback(0):
        pytest.fail("USB must stay idle")
