"""Append completed inference windows, including sustain, and export a standard MIDI file."""

import json
import math
from pathlib import Path

import mido

from score import SHA256, Part, Strike
from transport import Score


class Archive:
    def __init__(self, directory: Path, identifier: str, digest: str):
        folder = directory / identifier / digest
        folder.mkdir(parents=True, mode=0o700, exist_ok=True)
        self.index = folder / f"v1-{SHA256}.jsonl"
        self.midi = folder / "performance.mid"

    def restore(self) -> Score:
        score = Score()
        if not self.index.exists():
            return score
        with self.index.open("rb+") as source:
            while line := source.readline():
                if not line.endswith(b"\n"):
                    source.truncate(source.tell() - len(line))
                    break
                duration, start, notes, pedal = json.loads(line)
                score.duration = duration
                part = Part([Strike(*note) for note in notes], bytes.fromhex(pedal))
                if len(part.sustain) == 100:
                    score.parts.setdefault(start, part)
                else:
                    score.add_window(start, part)
        return score

    def append(self, duration: float, start: int, part: Part) -> None:
        line = json.dumps([duration, start, part.notes, part.sustain.hex()])
        with self.index.open("a") as out:
            out.write(line + "\n")

    def export(self, score: Score) -> None:
        if self.midi.exists():
            return
        # Default tempo 500 ms per beat, so one tick is one millisecond.
        midi = mido.MidiFile(type=0, ticks_per_beat=500)
        track = midi.add_track()
        events = []
        pedal = False
        releases = {}
        for second in range(math.ceil(score.duration)):
            part = score.parts[second]
            for i, down in enumerate(part.sustain):
                if bool(down) != pedal:
                    pedal = bool(down)
                    events.append(
                        (second * 1000 + i * 10, 0xB0, 64, 127 if down else 0)
                    )
            for note in part.notes:
                tick = round(note.at * 1000)
                if note.key in releases:
                    events.append((min(tick, releases[note.key]), 0x80, note.key, 0))
                events.append((tick, 0x90, note.key, max(1, min(127, note.velocity))))
                end = min(round(score.duration * 1000), round(note.end * 1000))
                releases[note.key] = max(tick + 1, end)
        for key, end in releases.items():
            events.append((end, 0x80, key, 0))
        events.append((round(score.duration * 1000), 0xB0, 64, 0))
        previous = 0
        for tick, status, key, value in sorted(events):
            track.append(
                mido.Message.from_bytes([status, key, value], time=tick - previous)
            )
            previous = tick
        temp = self.midi.with_suffix(".tmp")
        midi.save(temp)
        temp.replace(self.midi)
