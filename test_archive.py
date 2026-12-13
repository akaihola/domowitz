import mido

from archive import Archive
from score import Part, Strike


def test_window_resume_and_midi_export(tmp_path):
    archive = Archive(tmp_path, "id", "original")
    notes = [Strike(0.1, 60, 42, 0.6), Strike(0.5, 60, 64, 0.8)]
    archive.append(1, 0, Part(notes, bytes([1]) * 90 + bytes(10)))
    with archive.index.open("ab") as file:
        file.write(b"[1,0,")
    score = archive.restore()
    assert score.parts[0].notes == notes
    assert archive.index.read_bytes().endswith(b"\n")
    assert not Archive(tmp_path, "id", "different").restore().parts
    archive.export(score)
    track = mido.MidiFile(archive.midi).tracks[0]
    assert [message.time for message in track] == [0, 100, 400, 0, 300, 100, 100, 0]
    assert [message.type for message in track[:5]] == [
        "control_change",
        "note_on",
        "note_off",
        "note_on",
        "note_off",
    ]
    assert track[0].control == 64 and track[0].value == 127
    assert track[-2].value == 0


def test_promoted_seconds_remain_distinct(tmp_path):
    archive = Archive(tmp_path, "id", "original")
    archive.append(10, 4, Part([], bytes(100)))
    archive.append(10, 5, Part([Strike(5.5, 65, 50, 5.7)], bytes([1]) * 100))
    score = archive.restore()
    assert set(score.parts) == {4, 5}
    assert score.parts[5].notes[0].key == 65


def test_midi_keeps_a_release_after_a_submillisecond_strike(tmp_path):
    archive = Archive(tmp_path, "id", "short")
    archive.append(1, 0, Part([Strike(0.1, 60, 55, 0.1004)], bytes(100)))
    archive.export(archive.restore())
    track = mido.MidiFile(archive.midi).tracks[0]
    assert track[0].type == "note_on"
    assert track[1].type == "note_off" and track[1].time == 1
