"""Shadow inference for Deezer S-KEY (community ONNX export).

This module never changes the public Q.mp3 key result. It produces a second,
private prediction for offline comparison against the current analyzer.
The model is CPU-only and the ONNX graph includes its own audio preprocessing.
"""
from __future__ import annotations

import os
import threading
from pathlib import Path

import numpy as np
from scipy.signal import resample_poly

SAMPLE_RATE = 22050
WINDOW_SECONDS = 30
MODEL_PATH = Path(os.getenv("SKEY_ONNX_PATH", "/opt/skey.onnx"))

# The upstream S-KEY class order: 12 major keys followed by 12 minor keys.
KEYS = (
    "A major", "A# major", "B major", "C major", "C# major", "D major",
    "D# major", "E major", "F major", "F# major", "G major", "G# major",
    "B minor", "C minor", "C# minor", "D minor", "D# minor", "E minor",
    "F minor", "F# minor", "G minor", "G# minor", "A minor", "A# minor",
)

_SESSION = None
_SESSION_LOCK = threading.Lock()


def _get_session():
    global _SESSION
    if _SESSION is None:
        with _SESSION_LOCK:
            if _SESSION is None:
                import onnxruntime as ort

                if not MODEL_PATH.is_file():
                    raise FileNotFoundError(f"S-KEY ONNX model not found: {MODEL_PATH}")
                options = ort.SessionOptions()
                options.intra_op_num_threads = 1
                options.inter_op_num_threads = 1
                options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
                _SESSION = ort.InferenceSession(
                    str(MODEL_PATH),
                    sess_options=options,
                    providers=["CPUExecutionProvider"],
                )
    return _SESSION


def _audio_windows(audio: np.ndarray, source_sr: int) -> list[np.ndarray]:
    y = np.asarray(audio, dtype=np.float32).reshape(-1)
    if source_sr != SAMPLE_RATE:
        # 44.1 kHz is the normal Q.mp3 analysis rate; this also handles other
        # integer rates without introducing a librosa import at module load.
        from math import gcd

        divisor = gcd(int(source_sr), SAMPLE_RATE)
        y = resample_poly(y, SAMPLE_RATE // divisor, int(source_sr) // divisor).astype(np.float32)

    window = WINDOW_SECONDS * SAMPLE_RATE
    if len(y) <= window:
        return [y]
    # Compare separated sections to avoid letting an intro/outro dominate the
    # global prediction, while bounding CPU and memory on long tracks.
    return [y[:window], y[-window:]]


def detect_skey(audio: np.ndarray, source_sr: int = 44100) -> tuple[str, list[dict]]:
    """Return (key, top scores) from S-KEY without changing the primary result."""
    windows = _audio_windows(audio, source_sr)
    session = _get_session()
    input_name = session.get_inputs()[0].name
    output_name = session.get_outputs()[0].name

    predictions = []
    for segment in windows:
        if len(segment) < 3 * SAMPLE_RATE:
            continue
        peak = float(np.max(np.abs(segment))) if len(segment) else 0.0
        if peak < 1e-7:
            continue
        waveform = np.ascontiguousarray(segment.reshape(1, -1), dtype=np.float32)
        scores = session.run([output_name], {input_name: waveform})[0]
        scores = np.asarray(scores, dtype=np.float32).reshape(-1)
        if scores.size != len(KEYS) or not np.all(np.isfinite(scores)):
            raise ValueError(f"Unexpected S-KEY output shape or values: {scores.shape}")
        predictions.append(scores)

    if not predictions:
        raise ValueError("S-KEY received no usable audio window.")

    # The ONNX model already returns softmax scores. Average the window-level
    # scores directly; do not apply another softmax.
    averaged = np.mean(np.stack(predictions, axis=0), axis=0)
    order = np.argsort(averaged)[::-1][:5]
    top = [
        {"key": KEYS[int(index)], "score": round(float(averaged[index]), 5)}
        for index in order
    ]
    return top[0]["key"], top
