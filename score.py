"""Convert overlapping windows of mono audio into independent five-second parts."""

import hashlib
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

import numpy as np
import torch
from piano_transcription_inference import PianoTranscription

RATE = 16000
WINDOW = 5
WEIGHTS = Path(__file__).parent / ".cache/kong.pth"
URL = (
    "https://zenodo.org/records/4034264/files/"
    "CRNN_note_F1%3D0.9677_pedal_F1%3D0.9186.pth?download=1"
)
SHA256 = "c3fa9730725bf4a762f1c14bc80cd5986eacda01b026f5a4a2525cd607876141"


def load_model() -> PianoTranscription:
    WEIGHTS.parent.mkdir(exist_ok=True)
    source = WEIGHTS
    if not source.exists():
        source = WEIGHTS.with_suffix(".part")
        print("Downloading the piano model (164 MiB)…", flush=True)
        with urllib.request.urlopen(URL, timeout=60) as response:
            source.write_bytes(response.read(171966579))
    with source.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != SHA256:
            message = f"Model checksum failed. Remove {source} and try again."
            raise ValueError(message)
    if source != WEIGHTS:
        source.replace(WEIGHTS)
    torch.set_num_threads(6)
    model = PianoTranscription(device="cpu", checkpoint_path=str(WEIGHTS))
    model.model.to(memory_format=torch.channels_last)
    return model


class Strike(NamedTuple):
    at: float
    key: int
    velocity: int
    end: float


@dataclass
class Part:
    notes: list[Strike]
    # One predicted sustain state per 10 ms, including the state at a seek.
    sustain: bytes
    # Optional raw CC64. Existing archive bytes encode only up (0) or down (1).
    depth: bytes | None = None

    def controller(self, frame: int) -> int:
        if self.depth is not None:
            return self.depth[frame]
        return 127 if self.sustain[frame] else 0


def extract(result: dict, start: int, margin: float) -> Part:
    notes = []
    for note in result["est_note_events"]:
        onset = float(note["onset_time"]) - margin
        if 0 <= onset < WINDOW:
            end = start + float(note["offset_time"]) - margin
            if end > start + onset:
                notes.append(
                    Strike(
                        start + onset,
                        int(note["midi_note"]),
                        int(note["velocity"]),
                        end,
                    )
                )
    frames = result["output_dict"]["pedal_frame_output"][:, 0]
    first = round(margin * 100)
    sustain = frames[first : first + WINDOW * 100] >= 0.5
    return Part(sorted(notes), sustain.tobytes())


def transcribe(model: PianoTranscription, audio: np.ndarray, start: int) -> Part:
    margin = min(2.5, start)
    first = int((start - margin) * RATE)
    samples = audio[first : first + RATE * 10]
    # Always feed a complete window, even for the final fraction of a second.
    window = np.zeros(RATE * 10, dtype=np.float32)
    window[: len(samples)] = samples
    result = model.transcribe(window, None)
    return extract(result, start, margin)
