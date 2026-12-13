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
    score.parts[44] = Part([], bytes(500))
    assert not score.ready(44.9, 45.9)
    assert score.priority == 44
    score.parts[45] = Part([], bytes(500))
    assert score.ready(44.9, 45.9)


def test_cancel_during_count_in_releases_keys(monkeypatch):
    released = []
    monkeypatch.setattr("piano.Piano.release", lambda self: released.extend(self.held))

    async def check():
        score = Score(duration=4)
        score.add_window(0, Part([Strike(0, 60, 55, 1)], bytes(500)))
        ready = asyncio.Event()

        async def meter(kind, count, sounding, at):
            assert kind == "meter" and count == 1 and sounding and at < 0.5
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


def test_one_window_covers_handoff_and_keeps_first_result_on_overlap():
    score = Score(duration=18.3)
    assert not score.ready(14.2, 15.2)
    assert score.priority == 14
    strike = Strike(15.1, 66, 75, 16.3)
    score.add_window(score.priority, Part([strike], bytes(100) + bytes([1]) * 400))
    assert score.ready(14.2, 15.2)
    assert score.parts[14].sustain == bytes(100)
    assert score.parts[15].sustain == bytes([1]) * 100
    score.add_window(12, Part([], bytes(500)))
    assert score.parts[15].notes == [strike]
    assert set(score.parts) == set(range(12, 19))


def test_frozen_clock_uses_stall_watchdog_without_resetting_it():
    run = player()
    run.anchor = run.go_at = run.last_progress = 11
    run.sync(0, 11.19)
    run.sync(0, 11.24)
    assert run.offset == pytest.approx(-0.24)
    assert run.first_advance is None
    with pytest.raises(ValueError, match="stopped advancing"):
        run.due(11.26)


def test_search_offset_counts_filtered_results(monkeypatch):
    import json

    import media

    async def run(*args, **_kwargs):
        assert "17:32" in args
        assert "ytsearch32:Debussy" in args
        return b"\n".join(
            json.dumps(
                {"id": str(i).zfill(11) if i else "bad", "title": "Performance"}
            ).encode()
            for i in range(16)
        )

    monkeypatch.setattr(media, "run", run)
    page = asyncio.run(media.search("Debussy", 16))
    assert page["next"] == 32
    assert len(page["items"]) == 15


def test_minimum_lift_is_usb_only():
    command = {"run": 1, "time": 0, "output": "usb", "delay": 0.5, "velocity": 1}
    assert Playback(command).min_lift == 0
    assert Playback(command | {"lift": 150}).min_lift == 0.15
    for value in (-1, 301, 1.5, True):
        with pytest.raises(ValueError):
            Playback(command | {"lift": value})
    for other in ("pianoteq", "silent"):
        assert Playback(command | {"output": other, "lift": 150}).min_lift == 0
