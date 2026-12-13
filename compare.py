"""Offline comparison worker run by the requested T3 thread, outside the player."""

import asyncio
import hashlib
import json
import math
import os
import shutil
import sys
import tarfile
import tempfile
import urllib.request
from importlib import import_module
from pathlib import Path

import librosa
import numpy as np
import torch

import media
from score import RATE
from variants import model_tracks, read

TOKEN_LIMIT = 4095
CACHE = Path(__file__).parent / ".cache/comparison"
SOURCES = {
    "EleutherAI/aria-amt": (
        "a1ab73fc901d1759ec3bc173c146b3c6a3040261",
        "0f7c92820a9f71f94988aa14dcc3b1f7ad141d7770832283828c54c3de2e3970",
    ),
    "EleutherAI/aria-utils": (
        "7c815755c6889a784b6a1b3343e9e8daa3e7d128",
        "456b130fc6b5b9c7daae90697fcac358bc4ec14c0fb7d89a4c103f50c9a1c8b1",
    ),
    "kunfang98927/PedalDetection": (
        "daf49f3b7a3aacd62a57ed6710542c5b017b2495",
        "0956169df969fcf34d2d14d431dedc57742e0a129cca892d87949937abb34c5a",
    ),
}
ARIA = "089d3129dbe93246aeda55efe668c8a48af08afaf9dd15c64cef0a07c0fb30a4"
FANG = "79df615582a98edeb25d2a7dec1e544a954f1f96d2925e047934c61c1a75d998"


def digest(path: Path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def download(url: str, expected: str) -> Path:
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / expected
    if path.exists() and digest(path) == expected:
        return path
    with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
        new = Path(tmp) / "download"
        with (
            urllib.request.urlopen(url, timeout=120) as response,
            new.open("wb") as out,
        ):
            shutil.copyfileobj(response, out)
        if digest(new) != expected:
            raise ValueError(f"Incorrect model download for {expected}")
        new.replace(path)
    return path


def prepare(directory: Path):
    for project, (revision, checksum) in SOURCES.items():
        path = download(
            f"https://codeload.github.com/{project}/tar.gz/{revision}", checksum
        )
        with tarfile.open(path) as archive:
            archive.extractall(
                directory,
                members=(
                    m
                    for m in archive
                    if m.isfile() and m.name.endswith((".py", ".json", ".pt"))
                ),
                filter="data",
            )
        root = directory / (project.split("/")[1] + "-" + revision)
        sys.path.insert(0, str(root))
    # Upstream hardcodes CUDA for two decoder caches. Patch only the temporary copy.
    code = next(directory.glob("aria-amt-*/amt/inference/model.py"))
    code.write_text(code.read_text().replace(").cuda()", ")"))
    fang = next(directory.glob("PedalDetection-*/checkpoints/*.pt"))
    if digest(fang) != FANG:
        raise ValueError("Invalid Fang checkpoint")
    weights = download(
        "https://huggingface.co/datasets/loubb/aria-midi/resolve/d971117a700627ea99e2f806a2f206ecb026eeee/piano-medium-double-1.0.safetensors?download=true",
        ARIA,
    )
    return weights, fang


def spec(y, n, m, high):
    f = torch.linspace(0, 8000, n // 2 + 1)
    edges = torch.linspace(
        2595 * np.log10(1 + 30 / 700), 2595 * np.log10(1 + high / 700), m + 2
    )
    hz = 700 * (10 ** (edges / 2595) - 1)
    d = hz.diff()
    slopes = hz[None, :] - f[:, None]
    fb = torch.minimum(-slopes[:, :-2] / d[:-1], slopes[:, 2:] / d[1:]).clamp(min=0)
    stft = torch.stft(
        y, n, hop_length=160, window=torch.hann_window(n), return_complex=True
    )
    return fb.T @ stft.abs().square()[..., :-1]


@torch.inference_mode()
def aria_window(model, tok, audio):
    y = torch.from_numpy(audio)
    logmel = (
        torch.cat([spec(y, 2048, 384, 8000), spec(y, 800, 128, 4000)])
        .clamp(min=1e-10)
        .log10()
    )
    mel = ((logmel.clamp(min=logmel.max() - 8) + 4) / 4).unsqueeze(0)
    xa = model.encoder(mel)
    model.decoder.setup_cache(1, dtype=torch.float32)
    seq = [0]
    for i in range(TOKEN_LIMIT):
        row = model.decoder(
            torch.tensor([[seq[-1]]]),
            xa,
            torch.tensor([i]),
            torch.arange(1500 if i == 0 else 0),
        )[0, -1]
        row[389] *= 1.05
        idx = int(row.argmax())
        if idx >= 392:
            low = max(idx - 2, 392)
            high = min(idx + 3, len(row))
            idx = int(
                (row[low:high].softmax(0) * torch.arange(low, high)).sum().round()
            )
        if idx >= 2918:
            seq.pop()
            break
        seq.append(idx)
        if idx == 1:
            break
    else:
        raise ValueError("Aria token limit reached before the end of the window")
    tokens = tok.decode(seq)
    midi = tok._detokenize_midi_dict(tokens, 30000)
    notes = sorted(
        [v["start"] / 1000, v["pitch"], v["velocity"], v["end"] / 1000]
        for v in [n["data"] for n in midi.note_msgs]
        if v["end"] > v["start"]
    )
    pedal = np.full(3000, -1, int)
    for p in midi.pedal_msgs:
        pedal[round(p["tick"] / 10) :] = p["data"] * 127
    return notes, pedal


def features(y):
    spec = librosa.feature.melspectrogram(
        y=y, sr=16000, n_fft=2048, hop_length=160, n_mels=229, center=False
    )
    mels = librosa.power_to_db(spec, ref=np.max)
    mfcc = librosa.feature.mfcc(S=librosa.power_to_db(spec), n_mfcc=20)
    x = np.concatenate([mels, mfcc])
    return (
        (x - x.mean(axis=1, keepdims=True)) / (x.std(axis=1, keepdims=True) + 1e-6)
    ).T.copy()


@torch.inference_mode()
def fang_window(model, y):
    f = features(y)
    x = np.zeros((3000, 249), np.float32)
    x[: len(f)] = f
    mask = (torch.arange(3000) < len(f)).reshape(6, 500)
    vals = (
        model(torch.from_numpy(x).view(6, 500, 249), loss_mask=mask)[1]
        .flatten()
        .numpy()[: len(f)]
    )
    ped = np.pad(
        np.clip(np.rint(vals * 127), 0, 127).astype(int),
        (0, 3000 - len(f)),
        mode="edge",
    )
    return np.pad(ped, (6, 0), mode="edge")[:3000]


def fang_track(model, audio, duration):
    # Normalize only real samples. A final fragment shorter than one FFT
    # window inherits the last depth instead of inventing a pedal transition.
    values = []
    for first in range(0, len(audio), 30 * RATE):
        samples = audio[first : first + 30 * RATE]
        if len(samples) < 2048:
            break
        values.extend(fang_window(model, samples).tolist())
    count = math.ceil(duration * 100)
    if len(values) < count:
        values.extend([values[-1] if values else 0] * (count - len(values)))
    return values[:count]


def window(audio, start):
    y = np.zeros(30 * RATE, dtype=np.float32)
    samples = audio[start * RATE : (start + 30) * RATE]
    y[: len(samples)] = samples
    return y


def stitch(duration, predict):
    """Own 20 s of attacks, keeping releases beyond the boundary and prior pedal."""
    notes = []
    last = {}
    pedal = []
    for start in range(0, math.ceil(duration), 20):
        base = max(0, start - 5)
        rows, depth = predict(base)
        for t, key, v, end in rows:
            at = round(base + t, 3)
            if not start <= at < min(start + 20, duration):
                continue
            if key in last:
                prior = last[key]
                if at == prior[0] or (prior[0] < start and at - prior[0] < 0.05):
                    continue
                prior[3] = min(prior[3], at)
            note = [at, key, max(1, v), min(duration, base + end)]
            notes.append(note)
            last[key] = note
        offset = (start - base) * 100
        for d in depth[offset : offset + 2000]:
            pedal.append(int(d) if d >= 0 else (pedal[-1] if pedal else 0))
        print(
            f"Aria {min(start + 20, duration):.1f} / {duration:.1f} seconds", flush=True
        )
    return notes, pedal[: math.ceil(duration * 100)]


def save_models(job, result):
    model_tracks(result, result["duration"])
    temp = job / "models.tmp"
    temp.write_text(json.dumps(result))
    temp.replace(job / "models.json")


def reuse_models(job, source, provenance):
    for path in sorted(job.parent.glob("[0-9]*/models.json"), reverse=True):
        try:
            result = read(
                path.parent, "models.json", source["sha256"], source["duration"]
            )
            if result.get("models") != provenance:
                continue
            save_models(job, result | {"job": job.name})
        except (
            ValueError,
            KeyError,
            TypeError,
            RecursionError,
            OverflowError,
            OSError,
        ):
            continue
        return True
    return False


@torch.inference_mode()
def generate(job: Path):
    source = json.loads((job / "original.json").read_bytes())
    recording = job.parent / "recording.mp4"
    if digest(recording) != source["sha256"] or job.name != source["job"]:
        raise ValueError("Recording or job mismatch")
    provenance = {"aria": ARIA, "fang": FANG, "helper": digest(Path(__file__))}
    if reuse_models(job, source, provenance):
        print("Reused validated Aria and Fang tracks.")
        return
    audio = asyncio.run(media.decode(recording))
    duration = source["duration"]
    if abs(len(audio) / RATE - duration) > 0.05:
        raise ValueError("Recording duration changed")
    with tempfile.TemporaryDirectory() as tmp:
        weights, checkpoint = prepare(Path(tmp))
        fang = (
            import_module("src.model_basic")
            .PedalDetectionModelBasic(
                256, 8, 1024, 8, predict_pedal_onset=True, predict_pedal_offset=True
            )
            .eval()
        )
        fang.load_state_dict(
            torch.load(checkpoint, weights_only=True, map_location="cpu")["model"]
        )
        depths = fang_track(fang, audio, duration)
        amt = import_module("amt.inference.model")
        tok = import_module("amt.tokenizer").AmtTokenizer()
        cfg = import_module("amt.config").load_model_config("medium-double")
        model = amt.AmtEncoderDecoder(
            amt.ModelConfig(**cfg, n_vocab=len(tok.tok_to_id))
        ).eval()
        state = import_module("safetensors.torch").load_file(weights)
        model.load_state_dict(
            {k.removeprefix("_orig_mod."): v for k, v in state.items()}
        )
        notes, pedal = stitch(
            duration, lambda start: aria_window(model, tok, window(audio, start))
        )
    result = source | {
        "notes": notes,
        "pedal": pedal,
        "fang": depths,
        "models": provenance,
    }
    save_models(job, result)


if __name__ == "__main__":
    os.nice(10)
    torch.set_num_threads(4)
    generate(Path(sys.argv[1]).resolve())
