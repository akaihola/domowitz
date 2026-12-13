"""Keep one run aligned to the browser, including the piano's input delay."""

import asyncio
import math
import time
from dataclasses import dataclass, field

from piano import output
from score import WINDOW, Part


@dataclass
class Score:
    parts: dict[int, Part] = field(default_factory=dict)
    duration: float = 0
    priority: int = 0

    def add_window(self, start: int, window: Part) -> None:
        """Index whole seconds so a pass can start at any requested second."""
        # Backfilling an earlier gap must not change notes already in playback.
        for second in range(start, min(start + WINDOW, math.ceil(self.duration))):
            if second not in self.parts:
                frame = (second - start) * 100
                notes = [n for n in window.notes if second <= n.at < second + 1]
                self.parts[second] = Part(notes, window.sustain[frame : frame + 100])

    def ready(self, start: float, end: float) -> bool:
        self.priority = int(start)
        if not self.duration:
            return False
        return all(
            i in self.parts
            for i in range(self.priority, int(end) + 1)
            if i < self.duration
        )


class VideoStall(ValueError):
    """The video stopped advancing past the last acknowledged position."""


class Playback:
    def __init__(self, command: dict):
        self.run = int(command["run"])
        self.destination = command["output"]
        if self.destination not in ("usb", "silent", "pianoteq"):
            message = "Unknown output"
            raise ValueError(message)
        lift = command.get("lift", 0)
        if type(lift) is not int or not 0 <= lift <= 300:
            message = "Invalid minimum pedal lift"
            raise ValueError(message)
        self.min_lift = lift / 1000 if self.destination == "usb" else 0
        self.start = float(command["time"])
        self.delay = float(command["delay"])
        self.velocity = float(command["velocity"])
        if not (0 <= self.start < 1800 and 0 <= self.delay <= 1):
            message = "Invalid position or delay"
            raise ValueError(message)
        self.position = self.start
        self.anchor = 0.0
        self.last_progress = 0.0
        self.last_sample = 0.0
        self.offset = 0.0
        self.sample_gap = 0.0
        self.loop_gap = 0.0
        self.go_at = 0.0
        self.first_advance = None
        self.strikes = 0
        self.rebuffer = command.get("rebuffer") is True

    def sync(self, position: float, now: float) -> None:
        if not self.anchor:
            return
        self.sample_gap = now - (self.last_sample or self.anchor)
        self.last_sample = now
        self.offset = position - (self.position + now - self.anchor)
        if position == self.position:
            # Unchanged samples belong to the stall watchdog.
            return
        if self.first_advance is None and position > self.position:
            self.first_advance = now - self.go_at
        if not abs(self.offset) < 0.15:
            message = "Video jumped. Press Play to resynchronize."
            raise ValueError(message)
        if position > self.position:
            self.position = position
            self.anchor = now
            self.last_progress = now

    def due(self, now: float) -> float:
        if now - self.last_progress > 0.25:
            message = "Video stopped advancing. Press Play to resynchronize."
            raise VideoStall(message)
        return self.position + now - self.anchor + self.delay

    async def play(self, score: Score, notify, local_send=None) -> None:
        lead = 2.5 if self.rebuffer else 0.5
        while not score.ready(self.start, self.start + self.delay + lead):
            await asyncio.sleep(0.03)
        if self.start >= score.duration:
            await notify("end")
            return
        with output(self.destination, self.start, local_send) as piano:
            piano.min_lift = self.min_lift
            self.anchor = time.monotonic() + self.delay
            self.last_progress = self.anchor
            previous = time.monotonic()
            last_update = 0
            sounding = None
            while True:
                now = time.monotonic()
                self.loop_gap = max(self.loop_gap, now - previous)
                previous = now
                until = self.due(now)
                if not score.ready(until, until + 0.08):
                    break
                if not 0.1 <= self.velocity <= 1.5:
                    message = "Invalid velocity"
                    raise ValueError(message)
                target = min(until, score.duration - 0.0001)
                piano.advance(score.parts, target, self.velocity)
                self.strikes = piano.strikes
                if sounding != piano.sounding or now - last_update > 0.2:
                    sounding = piano.sounding
                    await notify(
                        "meter", count=piano.strikes, sounding=sounding, at=target
                    )
                    last_update = now
                if not self.go_at and now >= self.anchor:
                    self.go_at = now
                    await notify("go")
                await asyncio.sleep(0.004)
        await notify("buffer", at=until)
