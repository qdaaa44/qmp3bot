"""Local Drone v2 musical-key model, pinned MIT checkpoint (see notices).

Architecture adapted from lvndry/drone (MIT) and JAMS K10 (MIT).
Only key logits are returned; no audio is exported or uploaded.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
from threading import Lock
import numpy as np

MODEL_SHA256 = 'f3badc870fd1f8c79fc0cabb4e1819d55e38a3b724ea0158a63d5b781765af97'
MODEL_DEFAULT = Path(__file__).with_name('models') / 'drone-v2.safetensors'
_LOCK = Lock()
_INFERENCE_LOCK = Lock()
_RUNTIME = None
_CORE = 192
_SR = 22050
_HOP = 4096
_FMIN = 32.70319566257483 * 2 ** (-4 / 12)
# Drone's tonic*2+mode -> Q.mp3 major notes then minor notes.
_ORDER = np.r_[np.arange(0, 24, 2), np.arange(1, 24, 2)]


def _build_model(torch):
    nn = torch.nn

    def block(cin, cout):
        return [nn.Conv2d(cin, cout, 3, padding=1), nn.BatchNorm2d(cout), nn.ELU(),
                nn.Conv2d(cout, cout, 3, padding=1), nn.BatchNorm2d(cout), nn.ELU(),
                nn.MaxPool2d(2)]

    class KeyCNN(nn.Module):
        def __init__(self):
            super().__init__()
            self.net = nn.Sequential(*block(1, 16), *block(16, 32), *block(32, 64),
                                     nn.Dropout2d(0.2), nn.AdaptiveAvgPool2d((24, 1)))
            self.head = nn.Linear(64 * 24, 24)

        def forward(self, x):
            return self.head(self.net(x.unsqueeze(1)).flatten(1))

    return KeyCNN()


def load_runtime():
    global _RUNTIME
    if _RUNTIME is not None:
        return _RUNTIME
    with _LOCK:
        if _RUNTIME is None:
            import torch
            import librosa
            from safetensors.torch import load_file
            path = Path(os.environ.get('QMP3_DRONE_MODEL', str(MODEL_DEFAULT)))
            if hashlib.sha256(path.read_bytes()).hexdigest() != MODEL_SHA256:
                raise ValueError('unexpected SHA-256 for Drone v2 checkpoint')
            torch.set_num_threads(1)
            model = _build_model(torch)
            model.load_state_dict(load_file(str(path), device='cpu'), strict=True)
            model.eval()
            _RUNTIME = torch, model, librosa
    return _RUNTIME


def predict_logits(audio: np.ndarray, sr: int):
    """Return 24 key logits in Q.mp3 order, plus number of analyzed sections.

    Match the released model's CQT; bound compute for unusually long input.
    Normal tracks up to 180 seconds use a single whole-track inference.
    """
    from scipy.signal import resample_poly
    from math import gcd
    torch, model, librosa = load_runtime()
    if audio.ndim != 1 or sr <= 0 or len(audio) < sr * 8 or not np.isfinite(audio).all():
        raise ValueError('invalid audio for Drone v2')
    if sr != _SR:
        g = gcd(sr, _SR)
        audio = resample_poly(audio, _SR // g, sr // g).astype(np.float32, copy=False)
    audio = np.ascontiguousarray(audio, dtype=np.float32)
    if len(audio) > 180 * _SR:
        width = 60 * _SR
        starts = np.linspace(0, len(audio) - width, 3).astype(int)
        parts = [audio[i:i + width] for i in starts]
    else:
        parts = [audio]
    votes = []
    with _INFERENCE_LOCK, torch.inference_mode():
        for part in parts:
            if np.max(np.abs(part)) < .00015:
                continue
            cqt = librosa.cqt(part, sr=_SR, hop_length=_HOP, fmin=_FMIN,
                              n_bins=208, bins_per_octave=24)
            x = np.log1p(np.abs(cqt))[8:8 + _CORE].astype(np.float32, copy=False)
            if x.shape[1] < 8:
                continue
            z = model(torch.from_numpy(np.ascontiguousarray(x))[None]).cpu().numpy()[0][_ORDER]
            if not np.isfinite(z).all():
                raise ValueError('invalid Drone v2 logits')
            votes.append((z - z.mean()) / max(float(z.std()), .0001))
    if not votes:
        raise ValueError('no usable audio section for Drone v2')
    return np.mean(votes, axis=0), len(votes)
