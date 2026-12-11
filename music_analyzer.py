"""Ensemble BPM and musical-key analysis for Q.mp3.

The module combines independent tempo estimators and harmonic key profiles.
It reports uncertainty instead of pretending that every recording has one
unambiguous tempo or key.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import librosa
import numpy as np

KEY_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
MAJOR_PROFILE = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MINOR_PROFILE = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
SR = 22050


def _normalise_chroma(chroma: np.ndarray) -> np.ndarray:
    v = np.asarray(chroma, dtype=np.float64).reshape(12)
    v = np.nan_to_num(v, nan=0.0, posinf=0.0, neginf=0.0)
    v -= np.mean(v)
    scale = np.std(v)
    return v / scale if scale > 1e-8 else np.zeros(12, dtype=np.float64)


def _profile_scores(chroma_vector: np.ndarray) -> dict[tuple[str, str, str], float]:
    profiles = (
        ("Krumhansl", MAJOR_PROFILE, MINOR_PROFILE),
        ("Temperley",
         np.array([5.0, 2.0, 3.5, 2.0, 4.5, 4.0, 2.0, 4.5, 2.0, 3.5, 1.5, 2.5]),
         np.array([5.0, 2.5, 3.5, 4.5, 2.5, 3.5, 2.0, 4.0, 3.0, 3.5, 2.0, 3.5])),
    )
    scores = {}
    for family, major, minor in profiles:
        for i, name in enumerate(KEY_NAMES):
            for mode, base in (("major", major), ("minor", minor)):
                template = _normalise_chroma(np.roll(base, i))
                scores[(name, mode, family)] = float(np.dot(chroma_vector, template) / 12.0)
    return scores


def _estimate_key(harmonic: np.ndarray, sr: int) -> tuple[str, str]:
    tuning = librosa.estimate_tuning(y=harmonic, sr=sr)
    reps = [
        ("cqt_full", librosa.feature.chroma_cqt(y=harmonic, sr=sr, tuning=tuning,
             fmin=librosa.note_to_hz("C2"), n_octaves=6)),
        ("cqt_mid", librosa.feature.chroma_cqt(y=harmonic, sr=sr, tuning=tuning,
             fmin=librosa.note_to_hz("C3"), n_octaves=5)),
        ("stft", librosa.feature.chroma_stft(y=harmonic, sr=sr, tuning=tuning)),
        ("cens", librosa.feature.chroma_cens(y=harmonic, sr=sr, tuning=tuning)),
    ]
    duration = len(harmonic) / sr
    window = max(1, int(min(24.0, duration) * sr))
    hop = max(1, window // 2)
    starts = list(range(0, max(1, len(harmonic) - window + 1), hop))
    last = max(0, len(harmonic) - window)
    if not starts or starts[-1] != last:
        starts.append(last)

    all_scores: dict[tuple[str, tuple[str, str]], list[float]] = {}
    section_winners = []
    for rep_name, chroma in reps:
        frame_rate = chroma.shape[1] / max(duration, 1e-9)
        for start in starts:
            end = min(len(harmonic), start + window)
            a = max(0, min(chroma.shape[1] - 1, int(start / sr * frame_rate)))
            b = max(a + 1, min(chroma.shape[1], int(end / sr * frame_rate)))
            section = chroma[:, a:b]
            vector = _normalise_chroma(np.mean(section, axis=1))
            scores = _profile_scores(vector)
            combined = {(n, m): float(np.mean([scores[(n, m, "Krumhansl")], scores[(n, m, "Temperley")]]))
                        for n in KEY_NAMES for m in ("major", "minor")}
            section_winners.append(max(combined, key=combined.get))
            for key, value in combined.items():
                all_scores.setdefault((rep_name, key), []).append(value)

    keys = [(n, m) for n in KEY_NAMES for m in ("major", "minor")]
    aggregate = {key: float(np.median([v for (rep, k), vals in all_scores.items() if k == key for v in vals]))
                 for key in keys}
    ranked = sorted(aggregate.items(), key=lambda item: item[1], reverse=True)
    best, score = ranked[0]
    margin = score - ranked[1][1]
    rep_winners = []
    for rep_name, _ in reps:
        options = [(key, float(np.median(vals))) for (name, key), vals in all_scores.items() if name == rep_name]
        if options:
            rep_winners.append(max(options, key=lambda x: x[1])[0])
    method_agreement = sum(k == best for k in rep_winners) / max(1, len(rep_winners))
    section_agreement = sum(k == best for k in section_winners) / max(1, len(section_winners))
    if margin >= 0.075 and method_agreement >= 0.75 and section_agreement >= 0.70:
        confidence = "высокая — методы и фрагменты совпали"
    elif margin >= 0.035 and method_agreement >= 0.50 and section_agreement >= 0.45:
        confidence = "средняя — возможна соседняя тональность"
    else:
        confidence = "низкая — гармония неоднозначна, результат требует проверки"
    return f"{best[0]} {best[1]}", confidence


def _tempo_candidates(onset_env: np.ndarray, sr: int, hop: int) -> list[tuple[float, float, str]]:
    """Return (BPM, strength, method) candidates from independent estimators."""
    candidates: list[tuple[float, float, str]] = []
    # Beat tracker: robust on conventional drum patterns.
    try:
        tempo, beats = librosa.beat.beat_track(onset_envelope=onset_env, sr=sr, hop_length=hop,
                                               units="frames", trim=False)
        value = float(np.asarray(tempo).reshape(-1)[0])
        if 35 <= value <= 250:
            strength = min(1.0, len(beats) / max(8.0, len(onset_env) / 20.0))
            candidates.append((value, strength, "beat_track"))
    except Exception:
        pass

    # Autocorrelation of onset strength: useful when the beat tracker locks to subdivisions.
    try:
        ac = librosa.autocorrelate(onset_env.astype(float), max_size=min(len(onset_env) - 1, 2000))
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
                    candidates.append((bpm, strength, "onset_autocorrelation"))
    except Exception:
        pass

    # Tempogram: local periodicity estimate, median reduces section-specific outliers.
    try:
        tg = librosa.feature.tempogram(onset_envelope=onset_env, sr=sr, hop_length=hop)
        ac_med = np.median(tg, axis=1)
        frame_rate = sr / hop
        lag_min = max(1, int(round(frame_rate * 60 / 250)))
        lag_max = min(len(ac_med) - 1, int(round(frame_rate * 60 / 35)))
        if lag_max > lag_min:
            lag = int(np.argmax(ac_med[lag_min:lag_max + 1]) + lag_min)
            bpm = 60.0 * frame_rate / lag
            strength = float(ac_med[lag] / max(np.max(ac_med), 1e-9))
            if 35 <= bpm <= 250:
                candidates.append((bpm, strength, "tempogram"))
    except Exception:
        pass
    return candidates


def _choose_tempo(candidates: list[tuple[float, float, str]]) -> tuple[float, str]:
    if not candidates:
        raise ValueError("Не удалось надёжно определить темп.")
    # BPM and its half/double are musically equivalent interpretations. Group votes
    # around each possible pulse instead of averaging 70 and 140 into 105.
    raw = [(b, max(0.05, min(1.0, s)), m) for b, s, m in candidates]
    hypotheses = []
    for bpm, _, _ in raw:
        for factor in (0.5, 1.0, 2.0):
            candidate = bpm * factor
            if 55 <= candidate <= 200:
                hypotheses.append(candidate)
    if not hypotheses:
        hypotheses = [b for b, _, _ in raw]
    best_bpm, best_score = None, -1.0
    for hypothesis in hypotheses:
        votes = 0.0
        for bpm, strength, method in raw:
            distances = [abs(60 * np.log2((bpm * f) / hypothesis)) for f in (0.5, 1.0, 2.0)]
            distance = min(distances)
            votes += strength * np.exp(-0.5 * (distance / 2.5) ** 2)
            # When half/double-time interpretations tie, prefer the pulse selected
            # directly by the beat tracker rather than systematically halving BPM.
            if method == "beat_track":
                direct_distance = abs(60 * np.log2(bpm / hypothesis))
                votes += 0.35 * strength * np.exp(-0.5 * (direct_distance / 2.0) ** 2)
        if votes > best_score:
            best_bpm, best_score = hypothesis, votes
    assert best_bpm is not None
    # Avoid gratuitously selecting an extreme interpretation when scores tie.
    close = [h for h in hypotheses if abs(h - best_bpm) < 1.0]
    chosen = float(np.median(close)) if close else float(best_bpm)
    chosen = float(np.clip(chosen, 55, 200))
    spread = np.median([min(abs(60 * np.log2((b * f) / chosen)) for f in (0.5, 1, 2)) for b, _, _ in raw])
    methods = len({m for _, _, m in raw})
    if methods >= 2 and spread < 1.5:
        confidence = "высокая — независимые методы согласны"
    elif spread < 3.5:
        confidence = "средняя — возможен темп в 2 раза выше/ниже"
    else:
        confidence = "низкая — ритм неоднозначен"
    return chosen, confidence


def analyze_audio(audio_path: str) -> tuple[float, str, str]:
    """Analyze an audio file and return (BPM, key, confidence text)."""
    wav_path = str(Path(audio_path).with_suffix(".analysis.wav"))
    try:
        subprocess.run(["ffmpeg", "-y", "-i", audio_path, "-vn", "-ac", "2", "-ar", str(SR), wav_path],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
        y, sr = librosa.load(wav_path, sr=SR, mono=True)
        if len(y) < sr * 8:
            raise ValueError("Аудио слишком короткое для анализа (нужно хотя бы 8 секунд).")
        y, _ = librosa.effects.trim(y, top_db=45)
        if len(y) < sr * 8:
            raise ValueError("После удаления тишины осталось слишком мало аудио для анализа.")

        hop = 512
        harmonic, percussive = librosa.effects.hpss(y)
        onset_h = librosa.onset.onset_strength(y=percussive, sr=sr, hop_length=hop, aggregate=np.median)
        onset_mix = librosa.onset.onset_strength(y=y, sr=sr, hop_length=hop, aggregate=np.mean)
        # Two onset envelopes reduce dependence on either bass-heavy or transient-heavy mixes.
        candidates = _tempo_candidates(onset_h, sr, hop) + _tempo_candidates(onset_mix, sr, hop)
        bpm, bpm_conf = _choose_tempo(candidates)
        if np.max(np.abs(harmonic)) < 1e-5:
            raise ValueError("В записи недостаточно выраженной гармонической составляющей.")
        key, key_conf = _estimate_key(harmonic, sr)
        return bpm, key, f"BPM: {bpm_conf}; тональность: {key_conf}"
    finally:
        Path(wav_path).unlink(missing_ok=True)
