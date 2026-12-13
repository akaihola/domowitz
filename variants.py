"""Read the settled job once and compose the audition tracks in memory."""

import json
import math
from bisect import bisect_left
from pathlib import Path

from score import Part, Strike
from transport import Score

LABELS = {
    "original": "Original",
    "enhanced": "Score-enhanced",
    "lift": "150 ms lift",
    "releases": "Earlier releases",
    "aria": "Aria",
    "kong_fang": "Kong + Fang",
    "aria_fang": "Aria + Fang",
    "astra": "Astra edit",
    "astra_fang": "Astra + Fang",
    "blend": "Astra + blended pedal",
}
INVALID = "Invalid transcription"


def strikes(score: Score) -> list[Strike]:
    return [
        Strike(note.at, note.key, max(1, note.velocity), min(note.end, score.duration))
        for index in sorted(score.parts)
        for note in score.parts[index].notes
        if note.at < score.duration
    ]


def snapshot(score: Score):
    return [
        score.parts[i // 100].controller(i % 100)
        for i in range(math.ceil(score.duration * 100))
    ]


def read(job: Path, name: str, digest: str, duration: float) -> dict:
    path = job / name
    if not path.is_file() or path.stat().st_size > 10_000_000:
        raise ValueError(INVALID)
    data = json.loads(path.read_bytes())
    if (
        data["job"] != job.name
        or data["sha256"] != digest
        or data["duration"] != duration
    ):
        raise ValueError(INVALID)
    return data


def checked_notes(rows, duration: float) -> list[Strike]:
    if not isinstance(rows, list) or not 1 <= len(rows) <= 100_000:
        raise ValueError(INVALID)
    notes = []
    for at, key, v, end in rows:
        if not (
            type(at) in (float, int)
            and type(end) in (float, int)
            and 0 <= at < end <= duration
            and type(key) is int
            and 21 <= key <= 108
            and type(v) is int
            and 1 <= v <= 127
        ):
            raise ValueError(INVALID)
        notes.append(Strike(at, key, v, end))
    notes.sort()
    for i, n in enumerate(notes):
        if i >= 16 and n.at - notes[i - 16].at < 0.02:
            raise ValueError(INVALID)
        if i and n[:2] == notes[i - 1][:2]:
            raise ValueError(INVALID)
    return notes


def pedal(values, duration, *, continuous=False):
    if (
        not isinstance(values, list)
        or len(values) != math.ceil(duration * 100)
        or any(
            type(v) is not int
            or not 0 <= v <= 127
            or (not continuous and v not in (0, 127))
            for v in values
        )
    ):
        raise ValueError(INVALID)
    return bytes(values)


def compose(duration, notes, depths):
    score = Score(duration=duration)
    for i in range(math.ceil(duration)):
        raw = depths[i * 100 : i * 100 + 100].ljust(100, b"\0")
        score.parts[i] = Part([], bytes(v >= 64 for v in raw), raw)
    for note in notes:
        score.parts[int(note.at)].notes.append(note)
    return score


def minimum_lift(depth):
    out = bytearray(depth)
    for i in range(1, len(depth)):
        if out[i - 1] and not depth[i]:
            end = min(i + 15, len(depth))
            out[i:end] = bytes(end - i)
    return bytes(out)


def earlier_releases(kong, aria, kp, ap):
    """Shorten only matched notes ending on Aria lifts near Kong pedal-up."""
    revised = list(kong)
    used = set()
    for i, n in enumerate(kong):
        start = bisect_left(aria, n.at - 0.050001, key=lambda a: a.at)
        candidates = []
        for j in range(start, len(aria)):
            a = aria[j]
            if a.at > n.at + 0.050001:
                break
            if a.key == n.key and j not in used:
                candidates.append((abs(a.at - n.at), j))
        if not candidates:
            continue
        _, j = min(candidates)
        used.add(j)
        end = aria[j].end
        f = round(end * 100)
        if (
            n.at < end < n.end
            and 0 < f < len(ap)
            and ap[f - 1]
            and not ap[f]
            and 0 in kp[max(0, f - 8) : f + 9]
        ):
            revised[i] = n._replace(end=end)
    return revised


def model_tracks(models, duration):
    return (
        checked_notes(models["notes"], duration),
        pedal(models["pedal"], duration),
        pedal(models["fang"], duration, continuous=True),
    )


def comparison(job, digest, duration):
    original = read(job, "original.json", digest, duration)
    if original["format"] != 2:
        raise ValueError(INVALID)
    kong = checked_notes(original["notes"], duration)
    kp = pedal(original["pedal"], duration)
    aria, ap, fp = model_tracks(read(job, "models.json", digest, duration), duration)
    versions = {
        "original": compose(duration, kong, kp),
        "lift": compose(duration, kong, minimum_lift(kp)),
        "releases": compose(duration, earlier_releases(kong, aria, kp, ap), kp),
        "aria": compose(duration, aria, ap),
        "kong_fang": compose(duration, kong, fp),
        "aria_fang": compose(duration, aria, fp),
    }
    return versions


def add_review(versions, job, digest, duration):
    review = read(job, "review.json", digest, duration)
    if (
        not isinstance(review["summary"], str)
        or not 1 <= len(review["summary"].strip()) <= 1000
    ):
        raise ValueError(INVALID)
    edited = checked_notes(review["notes"], duration)
    kp = snapshot(versions["original"])
    ap = snapshot(versions["aria"])
    fp = snapshot(versions["kong_fang"])
    mixed = bytes(f if k or a else 0 for k, a, f in zip(kp, ap, fp, strict=True))
    versions["astra"] = compose(duration, edited, bytes(kp))
    versions["astra_fang"] = compose(duration, edited, bytes(fp))
    versions["blend"] = compose(duration, edited, mixed)
    return review["summary"].strip()
