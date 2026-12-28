# Adapted for video-analyzer-skill from rea-video (Copyright 2026 JuneYaooo, Apache-2.0).
# Modified model storage and integration; omitted unrelated export and detection features.
"""Strip the soundtrack into stems: vocals (dry voice / singing) and music.

Backend: UVR MDX-Net "Inst HQ 3" (ONNX, ~67 MB, CPU via onnxruntime). The model predicts the instrumental;
vocals = mix - instrumental. Weights come from the public UVR model repo on GitHub and are cached in
$VIDEO_ANALYZE_AUDIO_MODELS (default ~/.video-analyzer-skill/models/audio).
"""
from __future__ import annotations

import logging
import os
import subprocess
import hashlib
import shutil
from tempfile import NamedTemporaryFile
from urllib.request import urlopen
from pathlib import Path

import numpy as np

from media_cli import MODELS


LOG = logging.getLogger(__name__)
SR = 44100
MODEL_NAME = "UVR-MDX-NET-Inst_HQ_3.onnx"
MODEL_URL = f"https://github.com/TRvlvr/model_repo/releases/download/all_public_uvr_models/{MODEL_NAME}"
N_FFT, HOP, DIM_F, DIM_T = 6144, 1024, 3072, 256
COMPENSATE = 1.022
CHUNK = HOP * (DIM_T - 1)
TRIM = N_FFT // 2
GEN = CHUNK - 2 * TRIM
WINDOW = (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(N_FFT) / N_FFT)).astype(np.float32)  # periodic hann


MODEL_THREADS = min(8, max(1, (os.cpu_count() or 2) // 2))


def models_dir() -> Path:
    return Path(os.getenv("VIDEO_ANALYZE_AUDIO_MODELS") or MODELS / "audio").expanduser()


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


MODEL_SHA256 = "317554b07fe1ea5279a77f2b1520a41ea4b93432560c4ffd08792c30fddf9adc"  # 校验下载，防替换


def ensure_file(name: str, url: str, sha256: str, size: str, force: bool = False) -> Path:
    """A model file in models_dir(), downloaded once and checked against its SHA-256."""
    p = models_dir() / name
    if not force and p.is_file() and sha256_file(p) == sha256:
        return p
    p.parent.mkdir(parents=True, exist_ok=True)
    LOG.info("downloading %s (%s) -> %s", name, size, p)
    with NamedTemporaryFile(dir=p.parent, suffix=".part", delete=False) as f:
        tmp = Path(f.name)
    try:
        with urlopen(url, timeout=60) as source, tmp.open("wb") as output:
            shutil.copyfileobj(source, output)
        if sha256_file(tmp) != sha256:
            raise OSError(f"checksum mismatch for {name} ({tmp.stat().st_size} bytes); delete it and retry")
        tmp.replace(p)  # atomic: readers see the old file or the complete new one
    finally:
        tmp.unlink(missing_ok=True)
    return p


def ensure_model(force: bool = False) -> Path:
    return ensure_file(MODEL_NAME, MODEL_URL, MODEL_SHA256, "~67 MB", force=force)


def _session():
    import onnxruntime as ort

    so = ort.SessionOptions()
    so.intra_op_num_threads = MODEL_THREADS
    so.inter_op_num_threads = 1
    try:
        return ort.InferenceSession(str(ensure_model()), sess_options=so, providers=["CPUExecutionProvider"])
    except Exception as e:  # corrupted cache (e.g. an older interrupted download): fetch again once
        if "protobuf" not in str(e).lower() and "load model" not in str(e).lower():
            raise
        LOG.warning("cached stem model is unreadable (%s); downloading again", str(e)[:120])
        return ort.InferenceSession(str(ensure_model(force=True)), sess_options=so, providers=["CPUExecutionProvider"])


def load_stereo(path: str | Path) -> np.ndarray | None:
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"],
                       capture_output=True)
    if r.returncode != 0 or not r.stdout:
        return None
    return np.frombuffer(r.stdout, np.float32).reshape(-1, 2).T.copy()


def save_wav(x: np.ndarray, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "-",
                    "-c:a", "pcm_s16le", str(path)], input=np.clip(x, -1, 1).T.astype(np.float32).tobytes(), check=True)


def _stft(x: np.ndarray) -> np.ndarray:
    """x [2, CHUNK] -> model input [4, DIM_F, DIM_T] (L re, L im, R re, R im); same as torch.stft(center=True)."""
    xp = np.pad(x, ((0, 0), (N_FFT // 2, N_FFT // 2)), mode="reflect")
    idx = np.arange(DIM_T)[:, None] * HOP + np.arange(N_FFT)[None, :]
    spec = np.fft.rfft(xp[:, idx] * WINDOW, axis=-1)  # [2, T, F]
    spec = spec.transpose(0, 2, 1)[:, :DIM_F]           # [2, F, T]
    return np.stack([spec.real, spec.imag], axis=1).reshape(4, DIM_F, DIM_T).astype(np.float32)


def _istft(s: np.ndarray) -> np.ndarray:
    s = s.reshape(2, 2, DIM_F, DIM_T)
    c = s[:, 0] + 1j * s[:, 1]
    c = np.concatenate([c, np.zeros((2, N_FFT // 2 + 1 - DIM_F, DIM_T), c.dtype)], axis=1)  # [2, F, T]
    frames = np.fft.irfft(c.transpose(0, 2, 1), n=N_FFT, axis=-1) * WINDOW  # [2, T, N_FFT]
    n = N_FFT + HOP * (DIM_T - 1)
    out = np.zeros((2, n), np.float32)
    norm = np.zeros(n, np.float32)
    for t in range(DIM_T):
        out[:, t * HOP:t * HOP + N_FFT] += frames[:, t]
        norm[t * HOP:t * HOP + N_FFT] += WINDOW ** 2
    out = out / np.maximum(norm, 1e-8)
    return out[:, N_FFT // 2:N_FFT // 2 + CHUNK]


def separate(mix: np.ndarray, batch: int = 1) -> tuple[np.ndarray, np.ndarray]:
    """mix [2, n] -> (vocals, instrumental)."""
    sess = _session()
    n = mix.shape[1]
    pad = GEN - n % GEN
    mp = np.concatenate([np.zeros((2, TRIM), np.float32), mix, np.zeros((2, pad + TRIM), np.float32)], axis=1)
    starts = list(range(0, n + pad, GEN))
    pieces = []
    for i in range(0, len(starts), batch):
        specs = np.stack([_stft(mp[:, s:s + CHUNK]) for s in starts[i:i + batch]])
        outs = sess.run(None, {"input": specs})[0]
        pieces += [_istft(o)[:, TRIM:-TRIM] for o in outs]
    inst = np.concatenate(pieces, axis=1)[:, :n] * COMPENSATE
    return mix - inst, inst


def _db(x: np.ndarray) -> float:
    return float(20 * np.log10(np.sqrt(np.mean(x ** 2)) + 1e-9))


def extract_stems(path: str | Path, out_dir: str | Path) -> dict:
    """Write vocals.wav / music.wav into out_dir/stems and return a short summary."""
    out = Path(out_dir) / "stems"
    mix = load_stereo(path)
    if mix is None or mix.shape[1] < SR // 2:
        return {"ok": False, "reason": "no audio"}
    try:
        voc, inst = separate(mix)
    except Exception as e:
        LOG.warning("stem separation failed: %s", e)
        return {"ok": False, "reason": f"{type(e).__name__}: {e}"}
    save_wav(voc, out / "vocals.wav")
    save_wav(inst, out / "music.wav")
    got = {"ok": True, "model": MODEL_NAME, "vocals": str(out / "vocals.wav"),
           "music": str(out / "music.wav"), "level_db": {"mix": round(_db(mix), 1), "vocals": round(_db(voc), 1),
                                                        "music": round(_db(inst), 1)}}
    # effects get a track of their own (dialogue / music / effects model): the two stems above both carry some
    from .effects import extract_effects

    fx = extract_effects(path, out_dir)
    if not fx.get("ok"):
        LOG.warning("[分轨] 音效分离不可用 %s", fx.get("reason"))
    else:
        got["effects"] = fx["effects"]
        got["level_db"]["effects"] = fx["level_db"]
        got["effects_model"] = fx["model"]
        save_wav(_without_effect_hits(inst, fx["effects"]), out / "music.wav")
    return got


def _without_effect_hits(inst: np.ndarray, effects_wav: str | Path) -> np.ndarray:
    """The accompaniment with the effects track taken out only where an effect sounds; the music elsewhere stays as it is."""
    from .effects import detect

    hits = detect(effects_wav)
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(effects_wav), "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"], capture_output=True)
    if not hits or r.returncode != 0 or not r.stdout:
        return inst
    fx = np.frombuffer(r.stdout, np.float32)
    n = inst.shape[1]
    fx = np.pad(fx, (0, max(0, n - len(fx))))[:n]
    spans: list[list[int]] = []
    for e in sorted(hits, key=lambda e: e["t"]):
        a, z = max(0, int((e["t"] - 0.03) * SR)), min(n, int((e["t"] + e["dur"] + 0.08) * SR))
        if z <= a:
            continue
        if spans and a <= spans[-1][1]:  # effects that overlap are one stretch, with one gain
            spans[-1][1] = max(spans[-1][1], z)
        else:
            spans.append([a, z])
    sub = np.zeros_like(inst)
    w = np.hanning(441).astype(np.float32)
    w /= w.sum()
    for a, z in spans:
        seg = fx[a:z]
        denom = float(np.dot(seg, seg)) + 1e-8
        gate = np.convolve(np.ones(z - a, np.float32), w, "same").astype(np.float32) if z - a > len(w) else 1.0  # 10 ms edges
        for c in range(inst.shape[0]):
            sub[c, a:z] = float(np.clip(np.dot(inst[c, a:z], seg) / denom, 0.0, 1.5)) * gate * seg
    return inst - sub
