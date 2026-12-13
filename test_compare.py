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
