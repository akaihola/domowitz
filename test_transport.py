import asyncio

import pytest

from media import video_id
from score import Part, Strike
from transport import Playback, Score


def player():
    return Playback(
        {"run": 1, "time": 0, "output": "silent", "delay": 0.5, "velocity": 1}
    )


def test_compensation_counts_in_and_stops_on_stall():
    run = player()
    run.anchor = run.last_progress = 11
    assert run.due(10.5) == 0
    assert run.due(11) == 0.5
    run.sync(0.08, 11.1)
    assert run.due(11.12) == pytest.approx(0.6)
    with pytest.raises(ValueError, match="stopped"):
        run.due(11.4)
    with pytest.raises(ValueError, match="jumped"):
        run.sync(2, 11.12)


def test_seek_changes_priority_and_waits_for_both_sides_of_boundary():
    score = Score(duration=55)
    score.parts[8] = Part([], bytes(500))
    assert not score.ready(44.9, 45.9)
    assert score.priority == 8
    score.parts[9] = Part([], bytes(500))
    assert score.ready(44.9, 45.9)


def test_cancel_during_count_in_releases_keys(monkeypatch):
    released = []
    monkeypatch.setattr("piano.Piano.release", lambda self: released.extend(self.held))

    async def check():
        score = Score({0: Part([Strike(0, 60, 55, 1)], bytes(500))}, duration=4)
        ready = asyncio.Event()

        async def meter(kind, count):
            assert kind == "meter" and count == 1
            ready.set()

        task = asyncio.create_task(player().play(score, meter))
        await asyncio.wait_for(ready.wait(), timeout=1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(check())
    assert released == [60]


def test_extract_ids_without_following_arbitrary_urls():
    assert video_id("Rachmaninov") is None
    assert video_id("https://youtu.be/bVBvn7Ql9NY?t=12") == "bVBvn7Ql9NY"
    assert video_id("https://www.youtube.com/watch?v=bVBvn7Ql9NY") == "bVBvn7Ql9NY"
    assert video_id("https://example.com/watch?v=bVBvn7Ql9NY") is None
