import json
from pathlib import Path
from unittest.mock import Mock

import numpy as np
import pytest

import compare


def test_window_ownership_keeps_pedal_and_note_end():
    def predict(start):
        if start == 0:
            return [[19.98, 60, 78, 21], [20, 65, 57, 20.5]], [127] * 3000
        assert start == 15
        return [[5.01, 60, 79, 6], [5.02, 65, 57, 8]], [-1] * 560 + [0] * 2440

    notes, pedal = compare.stitch(22, predict)
    assert notes == [[19.98, 60, 78, 21], [20.02, 65, 57, 22]]
    assert pedal == [127] * 2060 + [0] * 140


def test_token_cap_fails_instead_of_returning_partial_window(monkeypatch):
    monkeypatch.setattr(compare, "TOKEN_LIMIT", 0)
    with pytest.raises(ValueError, match="token limit"):
        compare.aria_window(Mock(), Mock(), np.zeros(480000, np.float32))


def test_local_models_against_opening(tmp_path, monkeypatch):
    import os

    if not os.getenv("DOMOWITZ_MODEL_TEST"):
        pytest.skip("Set DOMOWITZ_MODEL_TEST=1 for the offline acceptance run")
    folder = Path(".library/comparison-2026-12-13")
    reference = folder / "grimaud.aria.json"
    if not reference.exists() or not (compare.CACHE / compare.ARIA).exists():
        pytest.skip("Optional local model comparison needs the saved experiment")
    pytest.importorskip("safetensors")
    audio = np.fromfile(folder / "grimaud.f32", np.float32)

    async def decode(_path):
        return audio

    monkeypatch.setattr(compare.media, "decode", decode)
    path = tmp_path / "recording.mp4"
    path.write_bytes(b"fixture")
    job = tmp_path / "123"
    job.mkdir()
    (job / "original.json").write_text(
        json.dumps(dict(job=job.name, sha256=compare.digest(path), duration=30))
    )
    compare.generate(job)
    result = json.loads((job / "models.json").read_text())
    assert [row for row in result["notes"] if row[0] < 20] == [
        row for row in json.loads(reference.read_text())["notes"] if row[0] < 20
    ]
    assert len(result["fang"]) == 3000


def test_normalization_excludes_padding_and_skips_tiny_tail(monkeypatch):
    sizes = []

    def window(_model, samples):
        sizes.append(len(samples))
        return np.full(3000, 77)

    monkeypatch.setattr(compare, "fang_window", window)
    for count in (45 * compare.RATE, 30 * compare.RATE + 160):
        values = compare.fang_track(None, np.zeros(count), count / compare.RATE)
        assert values == [77] * (count // 160)
    assert sizes == [480000, 240000, 480000]


def test_coincident_attack_does_not_create_zero_length_note():
    rows = [[0, 60, 78, 1], [0, 60, 70, 2]]
    notes, _ = compare.stitch(2, lambda _: (rows, [0] * 3000))
    assert notes == rows[:1]


def test_reuse_models_requires_valid_job_recording_and_helper(tmp_path):
    old = tmp_path / "1"
    new = tmp_path / "2"
    old.mkdir()
    new.mkdir()
    source = {"job": "1", "duration": 1, "sha256": "test"}
    result = source | {
        "notes": [[0, 60, 70, 1]],
        "pedal": [127] * 100,
        "fang": [70] * 100,
        "models": {"helper": "verified"},
    }
    compare.save_models(old, result)
    assert not compare.reuse_models(new, source, {"helper": "changed"})
    assert not compare.reuse_models(
        new, source | {"sha256": "different"}, result["models"]
    )
    assert compare.reuse_models(new, source, result["models"])
    assert json.loads((new / "models.json").read_text()) == result | {"job": "2"}
    for folder in (old, new):
        (folder / "models.json").write_text(
            json.dumps(result | {"job": folder.name, "notes": [[0, 60, 1, 0]]})
        )
    assert not compare.reuse_models(new, source, result["models"])
