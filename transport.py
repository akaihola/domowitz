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


class Playback:
    def __init__(self, command: dict):
        self.run = command["run"]
        self.destination = command["output"]
        self.start = float(command["time"])
        self.delay = float(command["delay"])
        self.velocity = float(command["velocity"])
        if not (0 <= self.start < 1800 and 0 <= self.delay <= 1):
            message = "Invalid position or delay"
            raise ValueError(message)
        self.position = self.start
        self.anchor = 0.0
        self.last_progress = 0.0

    def sync(self, position: float, now: float) -> None:
        if not self.anchor or position == self.position:
            # Unchanged samples belong to the stall watchdog, not the jump check.
            return
        expected = self.position + now - self.anchor
        if not abs(position - expected) < 0.15:
            message = "Video jumped. Press Play to resynchronize."
            raise ValueError(message)
        if position > self.position:
            self.position = position
            self.anchor = now
            self.last_progress = now

    def due(self, now: float) -> float:
        if now - self.last_progress > 0.25:
            message = "Video stopped advancing. Press Play to resynchronize."
            raise ValueError(message)
        return self.position + now - self.anchor + self.delay

    async def play(self, score: Score, notify, local_send=None) -> None:
        while not score.ready(self.start, self.start + self.delay + 0.5):
            await asyncio.sleep(0.03)
        if self.start >= score.duration:
            await notify("end")
            return
        with output(self.destination, self.start, local_send) as piano:
            self.anchor = time.monotonic() + self.delay
            self.last_progress = self.anchor
            started = False
            last_update = 0
            while True:
                now = time.monotonic()
                until = self.due(now)
                if not started and now >= self.anchor:
                    await notify("go")
                    started = True
                if not score.ready(until, until + 0.08):
                    break
                if not 0.1 <= self.velocity <= 1.5:
                    message = "Invalid velocity"
                    raise ValueError(message)
                target = min(until, score.duration - 0.0001)
                piano.advance(score.parts, target, self.velocity)
                if now - last_update > 0.2:
                    await notify("meter", count=piano.strikes)
                    last_update = now
                await asyncio.sleep(0.004)
        await notify("buffer")
