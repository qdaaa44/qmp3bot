"""Hybrid fast/precision BPM and musical-key analysis for Q.mp3.

Keeps the public analyze_audio(path) -> (bpm, key, confidence) API used by bot.py.
DSP estimates the measurements; the language model only interprets them.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import librosa
import numpy as np

KEY_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
MAJOR_PROFILE = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MINOR_PROFILE = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
TEMPERLEY_MAJOR = np.array([5.0, 2.0, 3.5, 2.0, 4.5, 4.0, 2.0, 4.5, 2.0, 3.5, 1.5, 2.5])
TEMPERLEY_MINOR = np.array([5.0, 2.5, 3.5, 4.5, 2.5, 3.5, 2.0, 4.0, 3.0, 3.5, 2.0, 3.5])
SR = 22050
TEMPO_SR = 11025


def _normalise_chroma(chroma: np.ndarray) -> np.ndarray:
    v = np.asarray(chroma, dtype=np.float64).reshape(12)
    v = np.nan_to_num(v, nan=0.0, posinf=0.0, neginf=0.0)
    v -= np.mean(v)
    scale = np.std(v)
    return v / scale if scale > 1e-8 else np.zeros(12, dtype=np.float64)


def _profile_scores(chroma_vector: np.ndarray) -> dict[tuple[str, str], float]:
    scores: dict[tuple[str, str], float] = {}
    for i, name in enumerate(KEY_NAMES):
        for mode, p1, p2 in (("major", MAJOR_PROFILE, TEMPERLEY_MAJOR),
                             ("minor", MINOR_PROFILE, TEMPERLEY_MINOR)):
            a = _normalise_chroma(np.roll(p1, i))
            b = _normalise_chroma(np.roll(p2, i))
            scores[(name, mode)] = float((np.dot(chroma_vector, a) + np.dot(chroma_vector, b)) / 24.0)
    return scores


def _key_excerpt(y: np.ndarray, sr: int, max_seconds: float = 75.0) -> np.ndarray:
    """Take three evenly spaced sections; avoid letting a long track slow key analysis."""
    max_samples = int(max_seconds * sr)
    if len(y) <= max_samples:
        return y
    chunk = max_samples // 3
    starts = np.linspace(0, max(0, len(y) - chunk), 3, dtype=int)
    return np.concatenate([y[s:s + chunk] for s in starts])


def _estimate_key(y: np.ndarray, sr: int) -> tuple[str, str]:
    excerpt = _key_excerpt(y, sr)
    # Separate harmonic content from drums/transients before chroma analysis.
    harmonic, _ = librosa.effects.hpss(excerpt)
    if np.max(np.abs(harmonic)) < 1e-5:
        raise ValueError("В записи недостаточно выраженной гармонической составляющей.")
    tuning = librosa.estimate_tuning(y=harmonic, sr=sr)
    reps = [
        librosa.feature.chroma_cqt(y=harmonic, sr=sr, tuning=tuning,
            fmin=librosa.note_to_hz("C2"), n_octaves=6, hop_length=1024),
        librosa.feature.chroma_cqt(y=harmonic, sr=sr, tuning=tuning,
            fmin=librosa.note_to_hz("C3"), n_octaves=5, hop_length=1024),
        librosa.feature.chroma_stft(y=harmonic, sr=sr, tuning=tuning, hop_length=1024),
    ]
    duration = len(harmonic) / sr
    frame_rate = reps[0].shape[1] / max(duration, 1e-9)
    # Score overlapping 20-second windows, not just one average over the whole song.
    window_frames = max(1, int(20.0 * frame_rate))
    hop_frames = max(1, window_frames // 2)
    starts = list(range(0, max(1, reps[0].shape[1] - window_frames + 1), hop_frames))
    last = max(0, reps[0].shape[1] - window_frames)
    if not starts or starts[-1] != last:
        starts.append(last)

    keys = [(n, m) for n in KEY_NAMES for m in ("major", "minor")]
    method_winners: list[tuple[str, str]] = []
    section_winners: list[tuple[str, str]] = []
    all_scores: dict[tuple[str, str], list[float]] = {k: [] for k in keys}
    for chroma in reps:
        local_scores = {k: [] for k in keys}
        for start in starts:
            section = chroma[:, start:min(chroma.shape[1], start + window_frames)]
            vector = _normalise_chroma(np.mean(section, axis=1))
            scores = _profile_scores(vector)
            winner = max(scores, key=scores.get)
            section_winners.append(winner)
            for key, value in scores.items():
                local_scores[key].append(value)
                all_scores[key].append(value)
        method_scores = {k: float(np.median(v)) for k, v in local_scores.items()}
        method_winners.append(max(method_scores, key=method_scores.get))

    aggregate = {k: float(np.median(v)) for k, v in all_scores.items()}
    ranked = sorted(aggregate.items(), key=lambda item: item[1], reverse=True)
    best, top = ranked[0]
    margin = top - ranked[1][1]
    method_agreement = sum(k == best for k in method_winners) / len(method_winners)
    section_agreement = sum(k == best for k in section_winners) / len(section_winners)
    if margin >= 0.075 and method_agreement >= 2 / 3 and section_agreement >= 0.60:
        confidence = "высокая — методы и фрагменты совпали"
    elif margin >= 0.035 and method_agreement >= 1 / 3 and section_agreement >= 0.35:
        confidence = "средняя — возможна соседняя тональность или смена гармонии"
    else:
        confidence = "низкая — гармония неоднозначна, результат требует проверки"
    return f"{best[0]} {best[1]}", confidence


def _tempo_candidates(onset_env: np.ndarray, sr: int, hop: int) -> list[tuple[float, float, str]]:
    candidates: list[tuple[float, float, str]] = []
    try:
        tempo, beats = librosa.beat.beat_track(onset_envelope=onset_env, sr=sr,
            hop_length=hop, units="frames", trim=False)
        value = float(np.asarray(tempo).reshape(-1)[0])
        if 35 <= value <= 250:
            strength = min(1.0, len(beats) / max(8.0, len(onset_env) / 20.0))
            candidates.append((value, strength, "beat_track"))
    except Exception:
        pass
    try:
        ac = librosa.autocorrelate(onset_env.astype(np.float32), max_size=min(len(onset_env) - 1, 1600))
        frame_rate = sr / hop
        lo = max(1, int(round(frame_rate * 60 / 250)))
        hi = min(len(ac) - 1, int(round(frame_rate * 60 / 35)))
        if hi > lo:
            region = ac[lo:hi + 1]
            peaks = librosa.util.localmax(region)
            indices = np.flatnonzero(peaks) + lo
            if not len(indices):
                indices = np.array([int(np.argmax(region)) + lo])
            for idx in sorted(indices, key=lambda i: ac[i], reverse=True)[:5]:
                bpm = 60.0 * frame_rate / idx
                strength = float(ac[idx] / max(ac[0], 1e-9))
                if 35 <= bpm <= 250:
                    candidates.append((bpm, strength, "autocorrelation"))
    except Exception:
        pass
    # Tempogram adds a third independent vote for tracks with syncopated drums.
    try:
        tempogram = librosa.feature.tempogram(onset_envelope=onset_env, sr=sr, hop_length=hop)
        median_ac = np.median(tempogram, axis=1)
        frame_rate = sr / hop
        lo = max(1, int(round(frame_rate * 60 / 250)))
        hi = min(len(median_ac) - 1, int(round(frame_rate * 60 / 35)))
        if hi > lo:
            lag = int(np.argmax(median_ac[lo:hi + 1]) + lo)
            bpm = 60.0 * frame_rate / lag
            strength = float(median_ac[lag] / max(np.max(median_ac), 1e-9))
            if 35 <= bpm <= 250:
                candidates.append((bpm, strength, "tempogram"))
    except Exception:
        pass
    return candidates


def _choose_tempo(candidates: list[tuple[float, float, str]]) -> tuple[float, str]:
    if not candidates:
        raise ValueError("Не удалось надёжно определить темп.")
    raw = [(b, max(0.05, min(1.0, s)), m) for b, s, m in candidates]
    hypotheses = [b * f for b, _, _ in raw for f in (0.5, 1.0, 2.0) if 55 <= b * f <= 200]
    if not hypotheses:
        hypotheses = [b for b, _, _ in raw]
    best_bpm, best_score = hypotheses[0], -1.0
    for h in hypotheses:
        votes = 0.0
        for bpm, strength, method in raw:
            distance = min(abs(60 * np.log2((bpm * f) / h)) for f in (0.5, 1.0, 2.0))
            votes += strength * np.exp(-0.5 * (distance / 2.5) ** 2)
            if method == "beat_track":
                direct = abs(60 * np.log2(bpm / h))
                votes += 0.35 * strength * np.exp(-0.5 * (direct / 2.0) ** 2)
        if votes > best_score:
            best_bpm, best_score = h, votes
    close = [h for h in hypotheses if abs(h - best_bpm) < 1.0]
    chosen = float(np.clip(np.median(close) if close else best_bpm, 55, 200))
    spread = np.median([min(abs(60 * np.log2((b * f) / chosen)) for f in (0.5, 1, 2))
                        for b, _, _ in raw])
    methods = len({m for _, _, m in raw})
    if methods >= 2 and spread < 1.5:
        confidence = "высокая — независимые методы согласны"
    elif spread < 3.5:
        confidence = "средняя — возможен темп в 2 раза выше/ниже"
    else:
        confidence = "низкая — ритм неоднозначен"
    return chosen, confidence


def analyze_audio(audio_path: str) -> tuple[float, str, str]:
    """Analyze audio and return (BPM, key, confidence text)."""
    wav_path = str(Path(audio_path).with_suffix(".analysis.wav"))
    try:
        subprocess.run(["ffmpeg", "-y", "-i", audio_path, "-vn", "-ac", "1", "-ar", str(SR), wav_path],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
        y, sr = librosa.load(wav_path, sr=SR, mono=True)
        if len(y) < sr * 8:
            raise ValueError("Аудио слишком короткое для анализа (нужно хотя бы 8 секунд).")
        y, _ = librosa.effects.trim(y, top_db=45)
        if len(y) < sr * 8:
            raise ValueError("После удаления тишины осталось слишком мало аудио для анализа.")
        # Tempo runs on a half-rate copy for speed; key analysis uses harmonic sections.
        y_tempo = librosa.resample(y, orig_sr=sr, target_sr=TEMPO_SR)
        hop = 256
        onset = librosa.onset.onset_strength(y=y_tempo, sr=TEMPO_SR, hop_length=hop, aggregate=np.mean)
        bpm, bpm_conf = _choose_tempo(_tempo_candidates(onset, TEMPO_SR, hop))
        key, key_conf = _estimate_key(y, sr)
        return bpm, key, f"BPM: {bpm_conf}; тональность: {key_conf}"
    finally:
        Path(wav_path).unlink(missing_ok=True)
