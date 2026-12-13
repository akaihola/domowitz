import asyncio
import json
from http.client import RemoteDisconnected
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from xml.etree import ElementTree

import pytest

import pianoteq
from app import Session
from piano import output
from pianoteq import Pianoteq, private_settings
from score import Part, Strike
from transport import Playback, Score


def test_local_output_uses_only_rpc_and_releases_on_exit(monkeypatch):
    monkeypatch.setattr("piano.piano_device", pytest.fail)
    requests = []
    instrument = Pianoteq(Mock(returncode=None), 12345)

    def request(method, path, body, _headers):
        assert (method, path) == ("POST", "/jsonrpc")
        request = json.loads(body)
        assert request["method"] == "midiSend"
        requests.append(request["params"]["bytes"])

    monkeypatch.setattr(instrument.http, "request", request)
    response = SimpleNamespace(status=200, read=lambda: b'{"result":null}')
    monkeypatch.setattr(instrument.http, "getresponse", lambda: response)
    with output("pianoteq", 0, instrument.send) as piano:
        piano.advance({0: Part([Strike(0, 60, 68, 1)], bytes(500))}, 0, 0.5)
    assert requests[0] == [144, 60, 34]
    assert requests[-2:] == [[128, 60, 0], [176, 123, 0]]
    response.status = 500
    with pytest.raises(OSError, match="rejected"):
        instrument.send(b"\x80<\0")


def test_no_implicit_output(monkeypatch):
    monkeypatch.setattr("piano.piano_device", pytest.fail)
    for name in ("pianoteq", "other"):
        with pytest.raises(ValueError), output(name, 0):
            pytest.fail("A missing instrument must never redirect output")


def test_isolated_settings_keep_audio_but_disable_midi_inputs(tmp_path):
    profile = tmp_path / "source"
    copy = tmp_path / "temporary"
    data = (
        '<PROPERTIES><VALUE name="audio-setup"><DEVICESETUP/></VALUE>'
        '<VALUE name="midi-setup"><midi-setup listen-all="1"/></VALUE>'
        '<VALUE name="midiArchiveEnabled" val="1"/></PROPERTIES>'
    )
    profile.write_text(data)
    private_settings(profile, copy)
    assert profile.read_text() == data
    settings = ElementTree.parse(copy)
    assert settings.find(".//DEVICESETUP") is not None
    assert settings.find('.//midi-setup[@listen-all="0"]') is not None
    assert settings.find('./VALUE[@name="midiArchiveEnabled"][@val="0"]') is not None


def test_release_failure_closes_local_instrument():
    async def check():
        socket = AsyncMock(closed=False)
        session = Session(socket, Score())
        stopped = Mock()
        session.resources.callback(stopped)
        synth = Mock()
        session.instrument = synth
        synth.send.side_effect = TimeoutError("release failed")
        player = Playback(
            {
                "output": "pianoteq",
                "run": 1,
                "time": 0,
                "delay": 0,
                "velocity": 1,
            }
        )
        session.score = Score({0: Part([], bytes(500))}, duration=1)
        task = asyncio.create_task(session.perform(player))
        while not socket.send_json.called:
            await asyncio.sleep(0)
        task.cancel()
        await task
        stopped.assert_called_once()
        assert session.instrument is None
        error = socket.send_json.call_args.args[0]
        assert error["type"] == "releaseError"
        assert "run" not in error

    asyncio.run(asyncio.wait_for(check(), timeout=1))


def test_cancel_during_launch_terminates_only_the_child(monkeypatch, tmp_path):
    profile = tmp_path / "profile"
    profile.write_text("<PROPERTIES/>")
    monkeypatch.setattr(pianoteq, "PROFILE", profile)

    async def check():
        started = asyncio.Event()
        child = Mock(returncode=None, wait=AsyncMock())

        async def create(*_args, **kwargs):
            assert kwargs["env"]["HOME"] != str(Path.home())
            started.set()
            return child

        monkeypatch.setattr(asyncio, "create_subprocess_exec", create)
        task = asyncio.create_task(pianoteq.launch().__aenter__())
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        child.terminate.assert_called_once()
        child.wait.assert_awaited_once()

    asyncio.run(check())


def test_video_stall_releases_but_keeps_local_instrument():
    async def check():
        socket = AsyncMock(closed=False)
        session = Session(socket, Score({0: Part([], bytes(100))}, duration=1))
        synth = Mock()
        session.instrument = synth
        player = Playback(
            {"output": "pianoteq", "run": 1, "time": 0, "delay": 0, "velocity": 1}
        )
        await session.perform(player)
        assert session.instrument is synth
        assert synth.send.call_args.args == (b"\xb0{\0",)
        error = socket.send_json.call_args.args[0]
        assert error["run"] == 1
        assert "stopped advancing" in error["message"]

    asyncio.run(asyncio.wait_for(check(), timeout=2))


def test_retry_startup_when_rpc_endpoint_is_not_registered(monkeypatch):
    instrument = Pianoteq(Mock(returncode=None), 12345)
    monkeypatch.setattr(instrument.http, "request", Mock())
    response = SimpleNamespace(status=404, read=lambda: b"Not Found")
    monkeypatch.setattr(instrument.http, "getresponse", lambda: response)
    with pytest.raises(ConnectionRefusedError):
        instrument.call("getAudioDeviceInfo")
    with pytest.raises(OSError, match="Invalid response"):
        instrument.send(b"\x80<\0")


def test_retry_disconnected_readiness_probe_but_never_repeat_notes(
    monkeypatch, tmp_path
):
    profile = tmp_path / "profile"
    profile.write_text("<PROPERTIES/>")
    monkeypatch.setattr(pianoteq, "PROFILE", profile)
    child = Mock(returncode=None, wait=AsyncMock())
    monkeypatch.setattr(
        asyncio, "create_subprocess_exec", AsyncMock(return_value=child)
    )
    ready = SimpleNamespace(status=200, read=lambda: b'{"result":{"status":"running"}}')
    http = Mock()
    http.getresponse.side_effect = [
        RemoteDisconnected("closed"),
        SimpleNamespace(status=200, read=lambda: b""),
        ready,
        RemoteDisconnected("closed"),
    ]
    monkeypatch.setattr(pianoteq, "HTTPConnection", Mock(return_value=http))

    async def check():
        async with pianoteq.launch() as instrument:
            with pytest.raises(OSError, match="Invalid response from Pianoteq"):
                instrument.send(b"\x90<@")
            assert instrument.failed
            methods = [
                json.loads(call.args[2])["method"]
                for call in http.request.call_args_list
            ]
            assert methods == ["getAudioDeviceInfo"] * 3 + ["midiSend"]

    asyncio.run(check())
