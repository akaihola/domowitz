"""Use a stand-in for T3. Never launch a real thread in these tests."""

import json
import subprocess
from unittest.mock import Mock

import pytest

from enhancement import MODEL, Enhancement, strikes
from score import Part, Strike
from transport import Score


@pytest.fixture
def job(tmp_path, monkeypatch):
    recording = tmp_path / "recordings" / "bVBvn7Ql9NY.mp4"
    recording.parent.mkdir()
    recording.write_bytes(b"sample")
    parts = {
        0: Part([Strike(0, 60, 75, 4)], bytes(500)),
        5: Part([], bytes([1]) * 500),
    }
    thread = {
        "threadId": "1234-5678",
        "model": MODEL,
        "providerInstanceId": "codex",
        "status": "running",
        "activeRunId": "run1",
        "pendingRequestCount": 0,
        "pendingBackgroundTasks": [],
        "settled": False,
        "link": "https://app.t3.codes/threads/example",
    }

    def run(args, **kwargs):
        assert args[:2] == ["t3", "thread"]
        assert "--json" in args
        match args[2]:
            case "start":
                assert args[args.index("--model") + 1] == "gpt-6.3-astra"
                assert "serviceTier=default" in args
                assert "reasoningEffort=high" in args
                assert args[args.index("--provider") + 1] == "codex"
                thread["title"] = args[args.index("--title") + 1]
                data = {"threadId": thread["threadId"]}
            case "list":
                data = [thread]
            case "show":
                assert thread["threadId"] in args
                data = {"thread": thread, "error": None}
            case _:
                pytest.fail("Unexpected CLI call")
        return subprocess.CompletedProcess(args, 0, stdout=json.dumps(data).encode())

    cli = Mock(side_effect=run)
    monkeypatch.setattr("enhancement.subprocess.run", cli)
    request = Enhancement(recording, Score(parts, duration=6))
    assert request.status() == {"canStart": True}
    cli.assert_not_called()
    assert request.status(start=True)["link"] == thread["link"]
    folder = next(request.root.glob("*/[0-9]*"))
    source = json.loads((folder / "original.json").read_text())
    source["notes"] = [[5, 65, 75, 5.5]]
    return request, thread, cli, folder, source


def test_recover_launch_and_wait_for_settled_result(job):
    request, thread, cli, folder, data = job
    (folder / "thread").unlink()
    result = folder / "enhanced.json"
    result.write_text(json.dumps(data))
    reopened = Enhancement(request.path, request.original)
    assert not reopened.status(start=True).get("ready")
    assert [call.args[0][2] for call in cli.call_args_list] == [
        "start",
        "show",
        "list",
        "show",
    ]
    thread.update(status="completed", activeRunId=None)
    assert "settle" in reopened.status()["message"]
    thread["settled"] = True
    thread["pendingRequestCount"] = 1
    assert "input" in reopened.status()["message"]
    thread["pendingRequestCount"] = 0
    assert reopened.status()["ready"]
    revised = reopened.enhanced
    assert revised is not None
    result.write_text("changed")
    assert revised.parts[0].notes == []
    assert revised.parts[5].notes == [Strike(5, 65, 75, 5.5)]
    assert revised.parts[5].sustain == bytes([1]) * 500
    assert reopened.original.parts[0].notes == [Strike(0, 60, 75, 4)]
    request.path.write_bytes(b"different recording")
    assert (folder.parent / "recording.mp4").read_bytes() == b"sample"
    assert Enhancement(request.path, request.original).status() == {"canStart": True}


@pytest.mark.kwparametrize(
    dict(change={"sha256": "wrong"}),
    dict(change={"job": "wrong"}),
    dict(change={"notes": [[0, 60, 75, 4]]}),
    dict(change={"notes": [[0, 60, 128, 1]]}),
    dict(change={"notes": [[0, 60, True, 1]]}),
    dict(change={"notes": [[0, 109, 80, 1]]}),
    dict(change={"notes": [[4, 60, 80, 3]]}),
    dict(change={"notes": [[0, 60, 80, float("nan")]]}),
    dict(change={"notes": [[0, 60, 80, 7]]}),
    dict(change={"notes": [[0, 60, 75, 4], [0, 60, 50, 2]]}),
    dict(change={"notes": [[0, key, 75, 4] for key in range(60, 80)]}),
)
def test_invalid_result_never_replaces_original(job, change):
    request, thread, cli, folder, data = job
    thread.update(status="completed", activeRunId=None, settled=True)
    (folder / "enhanced.json").write_text(json.dumps(data | change))
    assert request.status()["canStart"]
    assert request.enhanced is None
    assert sum(c.args[0][2] == "start" for c in cli.call_args_list) == 1


def test_retry_recovers_a_late_start(job):
    request, thread, cli, folder, _ = job
    (folder / "thread").unlink()
    title = thread.pop("title")
    thread["title"] = "unrelated"
    assert request.status()["canStart"]
    thread["title"] = title
    assert request.status(start=True)["link"] == thread["link"]
    assert sum(c.args[0][2] == "start" for c in cli.call_args_list) == 1


def test_retry_not_needed_after_correction(job):
    request, thread, cli, folder, data = job
    thread.update(status="completed", activeRunId=None, settled=True)
    assert request.status()["canStart"]
    (folder / "enhanced.json").write_text(json.dumps(data))
    assert request.status(start=True)["ready"]
    assert sum(c.args[0][2] == "start" for c in cli.call_args_list) == 1


def test_retry_after_failure_shares_recording(job):
    request, thread, cli, folder, _ = job
    thread.update(status="failed", activeRunId=None)
    assert request.status()["canStart"]
    request.status(start=True)
    assert sum(c.args[0][2] == "start" for c in cli.call_args_list) == 2
    assert len(list(folder.parent.glob("*/original.json"))) == 2
    assert len(list(request.root.rglob("recording.mp4"))) == 1


def test_export_matches_minimum_playable_velocity():
    score = Score({0: Part([Strike(0, 60, 0, 1)], bytes(500))}, duration=3)
    assert strikes(score) == [Strike(0, 60, 1, 1)]


def test_reopen_mcp_job_without_duplicate_launch(job):
    request, thread, cli, folder, _ = job
    thread["threadId"] = "mcp:00000000-0000-4000-8000-000000000001"
    record = folder / "thread"
    record.write_text(thread["threadId"])
    cli.reset_mock()
    status = Enhancement(request.path, request.original).status(start=True)
    assert status["link"] == thread["link"]
    cli.assert_called_once()
    assert cli.call_args.args[0][2] == "show"
    record.write_text("mcp:--help")
    assert request.status()["message"] == "Invalid T3 thread ID."
    cli.assert_called_once()
