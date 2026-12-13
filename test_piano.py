from pathlib import Path

import pytest

from piano import Piano, output, piano_device
from score import Part, Strike


def test_repeat_across_window_and_clock_correction():
    sent = []
    piano = Piano(sent.append, 4)
    parts = {
        4: Part([Strike(4.99, 60, 90, 5.2)], bytes(500)),
        5: Part([Strike(5.01, 60, 100, 5.4)], bytes(500)),
    }
    for time in (4.99, 5.01, 5.0, 5.01, 5.25):
        piano.advance(parts, time, 1.5)
    assert sent == [b"\x90<\x7f", b"\x80<\0", b"\x90<\x7f"]
    piano.advance(parts, 5.4, 1)
    assert sent[-1] == b"\x80<\0"
    assert not piano.held


def test_seek_restores_sustain_without_restriking_and_stop_releases():
    sent = []
    piano = Piano(sent.append, 2)
    notes = [Strike(1, 62, 55, 3), Strike(2, 60, 100, 3)]
    piano.advance({2: Part(notes, bytes([1]) * 500)}, 2, 0.6)
    piano.release()
    assert sent == [
        b"\xb0@\x7f",
        b"\x90<<",
        b"\xb0@\0",
        b"\xb0B\0",
        b"\xb0C\0",
        b"\x80<\0",
        b"\xb0{\0",
    ]


def test_write_failure_still_attempts_every_release():
    sent = []

    def fail(data):
        sent.append(data)
        raise OSError

    piano = Piano(fail, 0)
    piano.held[61] = 8
    with pytest.raises(OSError, match="release"):
        piano.release()
    assert sent[-2:] == [b"\x80=\0", b"\xb0{\0"]


def test_only_one_matching_card(tmp_path):
    with pytest.raises(OSError):
        piano_device(tmp_path)
    for card in ("card3", "card7"):
        (tmp_path / card).mkdir()
        (tmp_path / card / "usbid").write_text("0499:2003\n")
        if card == "card3":
            assert piano_device(tmp_path) == Path("/dev/snd/midiC3D0")
    with pytest.raises(OSError):
        piano_device(tmp_path)


def test_silent_mode_never_opens_usb(monkeypatch):
    monkeypatch.setattr("piano.piano_device", pytest.fail)
    with output("silent", 0) as piano:
        piano.advance({0: Part([Strike(0, 60, 50, 1)], bytes(500))}, 0, 1)
    assert not piano.held


def test_original_sound_follows_attacks_and_pedal_since_seek():
    piano = Piano(lambda _msg: None, 0.2)
    part = Part(
        [Strike(0, 60, 72, 0.8), Strike(0.3, 64, 75, 0.4)],
        bytes([1]) * 60 + bytes(40),
    )
    for time, expected in [(0.21, False), (0.32, True), (0.45, True), (0.63, False)]:
        piano.advance({0: part}, time, 1)
        assert piano.sounding == expected
    piano.release()
    assert not piano.sounding


def test_optional_pedal_lift_spans_parts_without_extending_held_keys():
    parts = {
        0: Part([Strike(0.9, 60, 80, 1.06)], bytes([1]) * 95 + bytes(5)),
        1: Part([], bytes(3) + bytes([1]) * 97),
    }
    for lift in (0, 0.15):
        sent = []
        piano = Piano(sent.append, 0.9)
        piano.min_lift = lift
        for at in (0.9, 0.95, 1.04, 1.07):
            piano.advance(parts, at, 1)
        assert sent[:3] == [b"\xb0@\x7f", b"\x90<P", b"\xb0@\0"]
        if lift:
            assert sent[3:] == [b"\x80<\0"]
            assert not piano.sounding
            piano.advance(parts, 1.11, 1)
            assert sent[-1] == b"\xb0@\x7f"
        else:
            assert sent[3:] == [b"\xb0@\x7f", b"\x80<\0"]
            assert piano.sounding
        piano.release()
        assert sent[-4] == b"\xb0@\0"


def test_half_pedal_seek_crossing_and_release():
    sent = []
    piano = Piano(sent.append, 0.1)
    depths = bytes([0] * 10 + [77, 78, 64, 63, 62, 0] + [0] * 84)
    part = Part([Strike(0.1, 60, 55, 0.105)], bytes(100), depths)
    for t in (0.101, 0.111, 0.121):
        piano.advance({0: part}, t, 1)
    assert piano.sounding
    for t in (0.131, 0.141, 0.151):
        piano.advance({0: part}, t, 1)
    assert not piano.sounding
    assert [v[2] for v in sent if v[0] == 0xB0] == [77, 64, 63, 0]
    piano.release()
    assert sent[-4] == b"\xb0@\0"
