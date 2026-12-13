import json
from types import SimpleNamespace
from unittest.mock import Mock
from xml.etree import ElementTree

import pytest

from piano import output
from pianoteq import Pianoteq, private_settings
from score import Part, Strike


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
