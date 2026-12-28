# Adapted for ai-video-analyzer-skill from rea-video (Copyright 2026 JuneYaooo, Apache-2.0).
# Modified model storage and integration; omitted unrelated export and detection features.
"""Sound effects on their own track: dialogue / music / effects separation, then effects found on that track.

Backend: BandIt v2, multilingual checkpoint (Watcharasupat,
Wu and Orife, "Remastering Divide and Remaster", arXiv 2407.07275; weights CC BY-SA 4.0), as an ONNX conversion
with unchanged weights, CPU via onnxruntime, downloaded once into the local cache (~149 MB).
"""
from __future__ import annotations

import logging
import subprocess
from pathlib import Path

import numpy as np

LOG = logging.getLogger(__name__)

MODEL_NAME = "bandit-v2-multi.onnx"
MODEL_URL = "https://github.com/xuankhanh/MediaDownloader/releases/download/separator-models-v1/bandit-v2-multi.onnx"
MODEL_SHA256 = "319b6293f007e27b43026953ef80d88bb000cf52bbc5ffc382683c97445171e4"
SR, N_FFT, HOP = 48000, 2048, 512          # the checkpoint's STFT (configs/models/bandit-mus64.yaml)
CHUNK_S, STEP_S = 8.0, 4.0                 # trained on 8 s chunks; half-overlapped windows, cross-faded
STEMS = ("speech", "music", "effects")     # output order of the masks
WINDOW = (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(N_FFT) / N_FFT)).astype(np.float32)

# onset detection on the effects track: 10 ms frames, a rise over the recent median, a floor, merged when close
FRAME = 480
FLOOR_DB, RISE_DB, MERGE_S = -40.0, 12.0, 0.3
# over digital silence a quiet sound was still placed there on purpose (eval case v10: a -54 dB hit on a -92 dB track,
# on a particle burst); over a live bed the floor stays, or voice leakage and room sound come through
QUIET_FLOOR_DB, SILENT_BED_DB = -58.0, -80.0


def ensure_model(force: bool = False) -> Path:
    from .stems import ensure_file

    return ensure_file(MODEL_NAME, MODEL_URL, MODEL_SHA256, "~149 MB", force=force)


def _load_mono(path: str | Path) -> np.ndarray | None:
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"], capture_output=True)
    if r.returncode != 0 or not r.stdout:
        return None
    return np.frombuffer(r.stdout, np.float32).copy()


def _stft(y: np.ndarray) -> np.ndarray:
    y = np.pad(y, (N_FFT // 2, N_FFT // 2), mode="reflect")  # center=True, reflect padding
    n = 1 + (len(y) - N_FFT) // HOP
    idx = np.arange(N_FFT)[:, None] + HOP * np.arange(n)[None, :]
    return np.fft.rfft(y[idx] * WINDOW[:, None], axis=0) / np.sqrt(N_FFT)  # normalized=True


def _istft(S: np.ndarray, length: int) -> np.ndarray:
    fr = np.fft.irfft(S * np.sqrt(N_FFT), n=N_FFT, axis=0) * WINDOW[:, None]
    n = fr.shape[1]
    out = np.zeros(N_FFT + HOP * (n - 1))
    wsum = np.zeros_like(out)
    for i in range(n):
        out[i * HOP:i * HOP + N_FFT] += fr[:, i]
        wsum[i * HOP:i * HOP + N_FFT] += WINDOW ** 2
    return (out / np.maximum(wsum, 1e-8))[N_FFT // 2:N_FFT // 2 + length]


def separate(x: np.ndarray, session) -> np.ndarray:
    """Mono 48 kHz signal -> (3, n) speech / music / effects."""
    ch, step = int(CHUNK_S * SR), int(STEP_S * SR)
    fade = np.hanning(ch).astype(np.float32)
    starts = list(range(0, max(1, len(x) - ch + step), step))
    out = np.zeros((3, len(x)))
    wts = np.zeros(len(x))
    for a in starts:
        seg = x[a:a + ch]
        n = len(seg)
        if n < ch:
            seg = np.pad(seg, (0, ch - n))
        S = _stft(seg)
        m = session.run(None, {"spec": np.stack([S.real, S.imag], -1)[None].astype(np.float32)})[0][0]  # 3, F, T, 2
        w = fade[:n] if len(starts) > 1 else np.ones(n)
        for k in range(3):
            out[k, a:a + n] += _istft((m[k, ..., 0] + 1j * m[k, ..., 1]) * S, ch)[:n] * w
        wts[a:a + n] += w
    return out / np.maximum(wts, 1e-6)


def extract_effects(src: str | Path, out_dir: str | Path) -> dict:
    """Write stems/effects.wav; {"ok": False, "reason"} when the model or the audio is not there."""
    try:
        import onnxruntime as ort

        from .stems import MODEL_THREADS

        model = ensure_model()
        so = ort.SessionOptions()
        so.intra_op_num_threads = MODEL_THREADS
        session = ort.InferenceSession(str(model), so, providers=["CPUExecutionProvider"])
    except Exception as e:  # offline / no onnxruntime: the report falls back to effects found on the mix
        LOG.warning("effects separation unavailable: %s", e)
        return {"ok": False, "reason": f"{type(e).__name__}: {e}"}
    x = _load_mono(src)
    if x is None or len(x) < SR // 2:
        return {"ok": False, "reason": "no audio"}
    fx = np.clip(separate(x, session)[2], -1, 1).astype(np.float32)
    path = Path(out_dir) / "stems" / "effects.wav"
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", "-", "-c:a", "pcm_s16le", str(path)],
                   input=fx.tobytes(), check=True)
    return {"ok": True, "model": MODEL_NAME, "effects": str(path), "level_db": round(float(20 * np.log10(np.sqrt((fx ** 2).mean()) + 1e-9)), 1)}


def detect(effects_wav: str | Path) -> list[dict]:
    """Find time ranges for removing effect hits from the accompaniment."""
    y = _load_mono(effects_wav)
    if y is None:
        return []
    n = len(y) // FRAME
    db = 20 * np.log10(np.sqrt((y[:n * FRAME].reshape(n, FRAME) ** 2).mean(1)) + 1e-9)
    out: list[dict] = []
    i = 5
    while i < n:
        base = float(np.median(db[max(0, i - 30):i]))
        quiet_ok = db[i] > QUIET_FLOOR_DB and float(np.median(db[max(0, i - 150):i])) < SILENT_BED_DB  # 1.5 s of silence before it
        if (db[i] > FLOOR_DB or quiet_ok) and db[i] - base > RISE_DB:
            j = i
            while j < n - 1 and db[j + 1] > max(db[i] - 20, base + 6) and j - i < 300:
                j += 1
            t, dur = i * FRAME / SR, (j - i + 1) * FRAME / SR
            if out and t - (out[-1]["t"] + out[-1]["dur"]) < MERGE_S:  # one sound with a second attack: one effect
                out[-1]["dur"] = round(t + dur - out[-1]["t"], 3)
                out[-1]["level_db"] = max(out[-1]["level_db"], round(float(db[i:j + 1].max()), 1))
            else:
                out.append({"t": round(t, 3), "dur": round(dur, 3), "level_db": round(float(db[i:j + 1].max()), 1)})
            i = j + 1
            continue
        i += 1
    return out
