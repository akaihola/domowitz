"""One piano channel with identical cleanup for every output."""

import os
from bisect import bisect_left
from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path

from score import Part


def piano_device(cards: Path = Path("/proc/asound")) -> Path:
    # Match the USB vendor and product IDs because card numbers change on reconnect.
    matches = [
        path.parent.name.removeprefix("card")
        for path in cards.glob("card[0-9]*/usbid")
        if path.read_text().strip().lower() == "0499:2003"
    ]
    if len(matches) != 1:
        message = f"Expected one USB ENSPIRE, found {len(matches)}. Check USB TO HOST."
        raise OSError(message)
    return Path("/dev/snd") / f"midiC{matches[0]}D0"


def write_message(fd: int, data: bytes) -> None:
    while data:
        written = os.write(fd, data)
        if not written:
            message = "MIDI output stopped accepting data"
            raise OSError(message)
        data = data[written:]


class ReleaseError(OSError):
    """The output failed during cleanup, even if a newer run has started."""


class Piano:
    def __init__(self, send: Callable[[bytes], None], start: float):
        self.send = send
        self.held: dict[int, float] = {}
        self.pedal = False
        self.depth = 0
        self.sustained = False
        self.min_lift = 0.0
        self.repedal_at = 0.0
        self.strikes = 0
        self.start = start
        self.index = int(start)
        self.cursor = None

    @property
    def sounding(self) -> bool:
        """Only attacks played in this run can ring under the pedal."""
        return bool(self.held) or self.sustained

    def advance(self, parts: dict[int, Part], until: float, velocity: float) -> None:
        """Send each attack once, even if a clock correction goes slightly back."""
        while self.index <= int(until):
            part = parts[self.index]
            if self.cursor is None:
                self.cursor = bisect_left(part.notes, self.start, key=lambda n: n.at)
            frame = min(99, int((until - self.index) * 100))
            depth = part.controller(frame) if until >= self.repedal_at else 0
            down = depth >= 64
            # Suppress small depth fluctuations, preserving crossings and endpoints.
            if depth != self.depth and (
                down != self.pedal or depth in (0, 127) or abs(depth - self.depth) >= 3
            ):
                self.send(bytes([0xB0, 64, depth]))
                self.depth = depth
            if down != self.pedal:
                self.pedal = down
                if not down:
                    self.sustained = False
                    if self.min_lift:
                        self.repedal_at = until + self.min_lift
            while self.cursor < len(part.notes):
                note = part.notes[self.cursor]
                if note.at > until:
                    break
                self.cursor += 1
                if note.key in self.held:
                    self.send(bytes([0x80, note.key, 0]))
                self.held[note.key] = note.end
                force = max(1, min(127, round(note.velocity * velocity)))
                self.send(bytes([0x90, note.key, force]))
                self.strikes += 1
            if until < self.index + 1:
                break
            self.index += 1
            self.cursor = None
        for key, end in list(self.held.items()):
            if end <= until:
                self.send(bytes([0x80, key, 0]))
                self.sustained |= self.pedal
                del self.held[key]

    def release(self) -> None:
        messages = [bytes([0xB0, cc, 0]) for cc in (64, 66, 67)]
        messages.extend(bytes([0x80, key, 0]) for key in self.held)
        messages.append(bytes([0xB0, 123, 0]))
        failure = None
        for message in messages:
            try:
                self.send(message)
            except OSError as exc:
                failure = exc
        if failure:
            message = f"Could not release all keys and pedals: {failure}"
            raise ReleaseError(message) from failure
        self.held.clear()
        self.pedal = self.sustained = False


@contextmanager
def output(
    destination: str, start: float, local_send: Callable[[bytes], None] | None = None
) -> Generator[Piano]:
    fd = None
    if destination == "usb":
        fd = os.open(piano_device(), os.O_WRONLY | os.O_NONBLOCK)
    elif destination != "silent" and not (destination == "pianoteq" and local_send):
        message = "Unknown or unavailable MIDI output"
        raise ValueError(message)

    def send(data: bytes) -> None:
        if fd is not None:
            write_message(fd, data)
        elif destination == "pianoteq" and local_send:
            local_send(data)

    piano = Piano(send, start)
    try:
        yield piano
    finally:
        try:
            piano.release()
        finally:
            if fd is not None:
                os.close(fd)
