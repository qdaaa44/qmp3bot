"""Global key detection: local CQT network plus waveform evidence.

Predict only Western major/minor keys. Scores are used to rank hypotheses, not
presented to the listener as probabilities.
"""
from __future__ import annotations

import hashlib
import logging
import os
from pathlib import Path
from threading import Lock

import numpy as np

from tonal_features import KEYS, _segment, describe, windows

log = logging.getLogger(__name__)
MODEL_SHA256 = "4f73d5082a4977a9fa1f0c441318b07c127b36f0e654ad984a30cbcde206cbe7"
MODEL_ONE_SHA256 = "fc92072f1b9b19552ce3b74a9c8ce0cecb97633a12ae524ac0d93c05800e354e"
MODEL_DEFAULT = Path(__file__).with_name("models") / "openkeyscan2.pt"
MODEL_ONE_DEFAULT = MODEL_DEFAULT.with_name("keynet.pt")

_CAMELOT = (
    "G# minor", "D# minor", "A# minor", "F minor",
    "C minor", "G minor", "D minor", "A minor",
    "E minor", "B minor", "F# minor", "C# minor",
    "B major", "F# major", "C# major", "G# major",
    "D# major", "A# major", "F major", "C major",
    "G major", "D major", "A major", "E major",
)
_CAMELOT_TO_KEY = np.argsort([KEYS.index(label) for label in _CAMELOT])
_SHIFTS = (0, -2, -1, 1, 2)
_DSP = np.array([.85, .65, .88, 1.25, .35, .39, 1.11, .18, .48, .13, .22, .12])
_LOCK = Lock()
_INFERENCE_SLOTS = Lock()
_RUNTIME = None
_MODEL_MISSING = False


def _load_runtime():
    global _RUNTIME, _MODEL_MISSING
    if _RUNTIME is not None or _MODEL_MISSING:
        return _RUNTIME
    with _LOCK:
        if _RUNTIME is not None or _MODEL_MISSING:
            return _RUNTIME
        try:
            path = Path(os.environ.get("QMP3_OPENKEY_MODEL", str(MODEL_DEFAULT)))
            if hashlib.sha256(path.read_bytes()).hexdigest() != MODEL_SHA256:
                raise ValueError("unexpected SHA-256 for OpenKeyScan checkpoint")
            import librosa
            import torch
            from torch import nn

            # OpenKeyScan KeyNet architecture, MIT (see THIRD_PARTY_NOTICES.md).
            class Conv(nn.Module):
                def __init__(self, a, b, kernel):
                    super().__init__()
                    self.conv = nn.Conv2d(a, b, kernel, padding="same", bias=False)
                    self.bn = nn.BatchNorm2d(b)
                    self.elu = nn.ELU(inplace=True)

                def forward(self, x):
                    return self.elu(self.bn(self.conv(x)))

            class KeyNet(nn.Module):
                def __init__(self):
                    super().__init__()
                    widths = (1, 20, 20, 40, 40, 80, 80, 160, 160, 24)
                    for i, (a, b) in enumerate(zip(widths, widths[1:]), start=1):
                        kernel = 5 if i == 1 else 1 if i == 9 else 3
                        setattr(self, f"conv{i}", Conv(a, b, kernel))

                def forward(self, x):
                    for i in range(1, 10):
                        x = getattr(self, f"conv{i}")(x)
                        if i in (2, 4, 6):
                            x = nn.functional.max_pool2d(x, 2)
                    return x.mean(dim=(2, 3))

            torch.set_num_threads(1)
            model = KeyNet()
            model.load_state_dict(torch.load(path, map_location="cpu", weights_only=True), strict=True)
            model.eval()
            models=[model]
            try:
                second_path=Path(os.environ.get("QMP3_OPENKEY_SECOND_MODEL",str(MODEL_ONE_DEFAULT)))
                if hashlib.sha256(second_path.read_bytes()).hexdigest()!=MODEL_ONE_SHA256:
                    raise ValueError("unexpected SHA-256 for KeyNet checkpoint")
                second=KeyNet()
                second.load_state_dict(torch.load(second_path,map_location="cpu",weights_only=True),strict=True)
                second.eval();models.append(second)
            except Exception:
                log.warning("TONAL_KEY_MODEL second checkpoint unavailable; using openkeyscan2",exc_info=True)
            _RUNTIME = torch, models, librosa
            log.info("TONAL_KEY_MODEL loaded %d pinned OpenKeyScan checkpoints",len(models))
        except Exception:
            _MODEL_MISSING = True
            log.exception("TONAL_KEY_MODEL unavailable; bass/chord DSP fallback active")
    return _RUNTIME


def _cnn_windows(audio, sr):
    bundle = _load_runtime()
    if bundle is None:
        return None
    torch, models, librosa = bundle
    if sr != 44100:
        from scipy.signal import resample_poly
        audio = resample_poly(audio, 44100, sr).astype(np.float32, copy=False)
        sr = 44100
    votes = []
    # Keep CPU and peak memory bounded on small Railway instances.
    with _INFERENCE_SLOTS, torch.inference_mode():
        for waveform in windows(audio, sr, maximum_seconds=17.0):
            if np.max(np.abs(waveform)) < .00015:
                continue
            cqt = librosa.cqt(waveform, sr=44100, hop_length=8820, n_bins=105,
                              bins_per_octave=24, fmin=65)
            spec = np.log1p(np.abs(cqt))[:, :-2].astype(np.float32, copy=False)
            if spec.shape[1] < 8:
                continue
            group = []
            for shift in _SHIFTS:
                shifted = np.roll(spec, shift * 2, axis=0)
                if shift > 0:
                    shifted[:shift * 2] = 0
                elif shift < 0:
                    shifted[shift * 2:] = 0
                group.append(shifted)
            batch=torch.from_numpy(np.stack(group))[:,None]
            all_votes=[]
            for model in models:
                raw=model(batch).cpu().numpy()[:,_CAMELOT_TO_KEY]
                aligned=np.stack([
                    np.roll(row.reshape(2,12),-shift,axis=1).ravel()
                    for row,shift in zip(raw,_SHIFTS)
                ])
                all_votes.append(aligned.mean(axis=0))
            votes.append(all_votes)
    return np.asarray(votes) if votes else None


def _standard(z, axis=None):
    return (z-np.mean(z, axis=axis, keepdims=True))/np.maximum(np.std(z, axis=axis, keepdims=True), .0001)


def _relative(index):
    root, minor = index % 12, index >= 12
    return (root+3)%12 if minor else 12+(root+9)%12


def rank_keys(features, cnn, seconds):
    weights = _DSP.copy()
    if seconds <= 20:
        weights[-2:] = [.76, .12]
    dsp = _standard(np.clip(_standard(features, axis=0), -3, 3) @ weights)
    if cnn is None or not np.isfinite(cnn).all():
        return dsp, dsp, None
    network = _standard(cnn.mean(axis=0),axis=-1).mean(axis=0)
    blend = .31 if seconds <= 20 else .17
    final = (1-blend)*network + blend*dsp
    return final, dsp, network


def _apply_profile_tiebreak(scores, prior, *, has_network) -> bool:
    """Use the legacy profile to break tonic ties, not to reverse the fused mode."""
    if prior not in KEYS:
        return False
    winner = int(np.argmax(scores))
    candidate = KEYS.index(prior)
    if has_network and abs(winner - candidate) == 12:
        return False
    scores[candidate] += .30 if has_network else .70
    return True


def _adjacent_major_bass_preference(audio, sr, fused, winner, runner) -> bool:
    """Use the distinguishing scale note only for a close major-key fifth."""
    if winner >= 12 or runner >= 12 or (winner-runner) % 12 not in (5, 7):
        return False
    if not 0 <= fused[winner]-fused[runner] <= .45:
        return False
    degrees = (0, 2, 4, 5, 7, 9, 11)
    winner_scale = {(winner+d) % 12 for d in degrees}
    runner_scale = {(runner+d) % 12 for d in degrees}
    prefer, = runner_scale - winner_scale
    oppose, = winner_scale - runner_scale
    sections = windows(audio, sr)
    if len(sections) != 3:
        return False
    for section in sections:
        part = _segment(section, sr)
        if part is None:
            return False
        support, contrary = part[1][[prefer, oppose]]
        if not (support-contrary > .012 and support > 1.5*contrary):
            return False
    return True


def analyze_key(audio: np.ndarray, sr: int):
    if audio.ndim != 1 or audio.size < 8*sr:
        return "не определена", "слишком короткий фрагмент для анализа тональности", [], ""
    if not np.isfinite(audio).all():
        return "не определена", "некорректный аудиосигнал", [], ""
    features, stats = describe(audio, sr)
    if features is None or (
        stats["chroma_focus"] < .43 and stats["spectral_flatness"] > .64
    ) or stats["audible_notes"] < 3:
        return "не определена", "нет устойчивой гармонии для выбора мажора или минора", [
            {"engine": "tonal-v2", "reason": "insufficient_tonal_evidence", "features": stats}
        ], ""
    # Drone v2 is the chosen primary detector. Keep the existing tonal guard
    # and the entire OpenKeyScan fallback unchanged. A runtime switch makes
    # rollback reversible without changing BPM, conversion or handlers.
    if os.environ.get("QMP3_KEY_ENGINE", "drone-v2").lower() != "legacy":
        try:
            from drone_key import predict_logits
            final, count = predict_logits(audio, sr)
            if final.shape != (len(KEYS),) or not np.isfinite(final).all():
                raise ValueError("unexpected Drone v2 score shape")
            ordered = np.argsort(-final, kind="stable")
            top, runner = map(int, ordered[:2])
            margin = float(final[top] - final[runner])
            relative = _relative(top)
            alternative = KEYS[relative] if runner == relative and margin < .48 else ""
            confidence = (
                "требуется проверка — близкие варианты" if alternative or margin < .32
                else "тональный центр оценён по доступным фрагментам"
            )
            _, dsp, _ = rank_keys(features, None, audio.size / sr)
            diagnostics = [{
                "engine": "tonal-v2", "model": "drone-v2", "model_count": 1,
                "model_windows": count, "dsp_winner": KEYS[int(np.argmax(dsp))],
                "margin": round(margin, 5),
                "top": [{"key": KEYS[i], "score": round(float(final[i]), 5)} for i in ordered[:3]],
                "features": stats,
            }]
            log.info("TONAL_KEY_V2 model=drone-v2 key=%s margin=%.4f windows=%d", KEYS[top], margin, count)
            return KEYS[top], confidence, diagnostics, alternative
        except Exception:
            log.exception("TONAL_KEY_DRONE failed; using original OpenKeyScan pipeline")
    try:
        cnn = _cnn_windows(audio, sr)
    except Exception:
        log.exception("TONAL_KEY_CNN inference failed; falling back to bass/chord evidence")
        cnn = None
    final, dsp, network = rank_keys(features, cnn, audio.size/sr)
    fused = final.copy()
    ordered = np.argsort(-final, kind="stable")
    prior = ""
    prior_applied = False
    if sr==44100 and audio.size>20*sr and (network is None or final[ordered[0]]-final[ordered[1]]<=.30):
        # The old HPCP recipe remains useful on close calls. It doesn't get a
        # veto: a .30 bonus can only move a candidate that was already close.
        from legacy_key import profile_key
        prior=profile_key(windows(audio,sr,30.0) if audio.size>150*sr else [audio])[0]
        prior_applied = _apply_profile_tiebreak(final, prior, has_network=network is not None)
        ordered=np.argsort(-final,kind="stable")
    top, runner = map(int, ordered[:2])
    bass_tiebreak = network is not None and _adjacent_major_bass_preference(audio, sr, fused, top, runner)
    if bass_tiebreak:
        final[top], final[runner] = final[runner], final[top]
        ordered[:2] = ordered[1::-1]
        top, runner = runner, top
    margin = float(final[top]-final[runner])
    agreement = int(np.sum(np.argmax(_standard(cnn,axis=-1).mean(axis=1),axis=1)==top)) if network is not None else 0
    relative = _relative(top)
    # A theoretical relative exists for every key; only offer it if the signal
    # actually supports it as the close second candidate.
    alternative = KEYS[relative] if runner==relative and margin < .48 else ""
    if bass_tiebreak or alternative or margin < .32 or (network is not None and agreement*2 < len(cnn)):
        confidence = "требуется проверка — близкие варианты или различия между фрагментами"
    elif network is not None and agreement==len(cnn) and margin>=.72:
        confidence = "устойчивый тональный центр на проверенных фрагментах"
    else:
        confidence = "тональный центр оценён по доступным фрагментам"
    diagnostics = [{
        "engine": "tonal-v2", "model": "openkeyscan-ensemble" if network is not None else "dsp-only",
        "model_count": int(cnn.shape[1]) if network is not None else 0,
        "profile_tiebreak": prior, "profile_applied": prior_applied, "bass_scale_tiebreak": bass_tiebreak,
        "model_windows": len(cnn) if network is not None else 0, "matching_windows": agreement,
        "dsp_winner": KEYS[int(np.argmax(dsp))], "margin": round(margin, 5),
        "top": [{"key": KEYS[i], "score": round(float(final[i]),5)} for i in ordered[:3]],
        "features": stats,
    }]
    log.info("TONAL_KEY_V2 model=%s key=%s margin=%.4f windows=%d",
             diagnostics[0]["model"], KEYS[top], margin, diagnostics[0]["model_windows"])
    return KEYS[top], confidence, diagnostics, alternative

