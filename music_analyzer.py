"""Q.mp3 audio analysis powered by Essentia's native MIR algorithms.

The analyzer uses independent rhythm estimators and multiple tonal profiles
over representative sections. Confidence reflects agreement; it is never
artificially forced to "high".
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np
import essentia.standard as es

SR = 44100
MIN_AUDIO_SECONDS = 8.0
SECTION_SECONDS = 24.0
KEY_PROFILES = ("edma", "bgate", "krumhansl")
PITCH_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
ENHARMONIC = {
    "Db": "C#", "Eb": "D#", "Gb": "F#", "Ab": "G#", "Bb": "A#",
    "B#": "C", "E#": "F", "Cb": "B", "Fb": "E",
}


def _key_name(note: str) -> str:
    note = str(note).strip()
    return ENHARMONIC.get(note, note)


def _sections(audio: np.ndarray) -> list[np.ndarray]:
    """Return up to three evenly distributed, non-overlapping analysis excerpts."""
    width = min(len(audio), int(SECTION_SECONDS * SR))
    if width == len(audio):
        return [audio]
    last = max(0, len(audio) - width)
    starts = sorted(set((0, last // 2, last)))
    return [audio[start:start + width] for start in starts]


def _tempo_candidates(section: np.ndarray, section_index: int) -> list[dict]:
    found = []
    # Multi-feature beat tracking combines several onset/beat cues.
    try:
        bpm, ticks, confidence, estimates, intervals = es.RhythmExtractor2013(
            method="multifeature", minTempo=40, maxTempo=250
        )(section)
        bpm = float(bpm)
        confidence = float(confidence)
        if 30.0 <= bpm <= 300.0:
            found.append({
                "bpm": bpm,
                "weight": max(0.15, min(1.0, confidence)),
                "method": f"rhythm_multifeature_{section_index}",
            })
        for value in np.asarray(estimates, dtype=float).reshape(-1):
            value = float(value)
            if 30.0 <= value <= 300.0:
                found.append({
                    "bpm": value,
                    "weight": 0.35,
                    "method": f"rhythm_distribution_{section_index}",
                })
    except Exception:
        pass

    # Percival's autocorrelation/pulse-train estimator is independent of the
    # multi-feature beat tracker and is useful for electronic/loop-based beats.
    try:
        bpm = float(es.PercivalBpmEstimator(
            minBPM=30, maxBPM=300, sampleRate=SR
        )(section))
        if 30.0 <= bpm <= 300.0:
            found.append({
                "bpm": bpm,
                "weight": 0.85,
                "method": f"percival_{section_index}",
            })
    except Exception:
        pass
    return found


def _tempo_analysis(sections: list[np.ndarray]) -> tuple[float, str, list[dict], list[dict]]:
    raw = []
    for index, section in enumerate(sections):
        raw.extend(_tempo_candidates(section, index))

    if not raw:
        raise ValueError("Essentia не смогла выделить устойчивую ритмическую сетку.")

    # Half/double-time alternatives are normal in music production. Vote in
    # log-tempo space, but retain direct estimates as the strongest evidence.
    expanded = []
    for item in raw:
        for factor, factor_weight in ((0.5, 0.72), (1.0, 1.0), (2.0, 0.72)):
            value = item["bpm"] * factor
            if 30.0 <= value <= 300.0:
                expanded.append({
                    "bpm": value,
                    "weight": item["weight"] * factor_weight,
                    "method": item["method"],
                    "direct": factor == 1.0,
                })

    clusters = []
    for candidate in sorted(expanded, key=lambda x: x["weight"], reverse=True):
        match = next(
            (cluster for cluster in clusters
             if abs(60.0 * np.log2(candidate["bpm"] / cluster["center"])) <= 1.5),
            None,
        )
        if match is None:
            clusters.append({
                "center": candidate["bpm"],
                "members": [candidate],
            })
        else:
            match["members"].append(candidate)
            weights = np.array([m["weight"] for m in match["members"]], dtype=float)
            bpms = np.array([m["bpm"] for m in match["members"]], dtype=float)
            match["center"] = float(np.exp(np.average(np.log(bpms), weights=weights)))

    ranked = []
    for cluster in clusters:
        members = cluster["members"]
        score = sum(m["weight"] * (1.0 if m["direct"] else 0.65) for m in members)
        direct_methods = {m["method"].split("_")[0] for m in members if m["direct"]}
        section_ids = {m["method"].rsplit("_", 1)[-1] for m in members}
        ranked.append({
            "bpm": round(cluster["center"], 2),
            "score": round(float(score), 3),
            "direct_methods": len(direct_methods),
            "sections": len(section_ids),
        })
    ranked.sort(key=lambda x: (x["score"], x["direct_methods"], x["sections"]), reverse=True)
    best = ranked[0]
    direct_values = [m["bpm"] for m in raw if abs(60 * np.log2(m["bpm"] / best["bpm"])) <= 1.5]
    spread = (
        float(np.std([60 * np.log2(value / best["bpm"]) for value in direct_values]))
        if len(direct_values) > 1 else 99.0
    )
    if best["direct_methods"] >= 2 and best["sections"] >= min(2, len(sections)) and spread < 1.0:
        confidence = "высокая — независимые алгоритмы и фрагменты согласны"
    elif best["direct_methods"] >= 2:
        confidence = "требуется проверка — алгоритмы согласны не во всех фрагментах"
    else:
        confidence = "неоднозначный ритм — возможен half-time/double-time"
    return float(best["bpm"]), confidence, ranked[:5], raw


def _key_analysis(sections: list[np.ndarray]) -> tuple[str, str, list[dict]]:
    observations = []
    for section_index, section in enumerate(sections):
        # A profile vote helps avoid relying on one genre-specific tonal model.
        for profile in KEY_PROFILES:
            try:
                key, scale, strength = es.KeyExtractor(
                    profileType=profile,
                    sampleRate=SR,
                    frameSize=4096,
                    hopSize=2048,
                    hpcpSize=36,
                    averageDetuningCorrection=True,
                )(section)
                key = _key_name(key)
                scale = str(scale).lower()
                strength = float(strength)
                if key in PITCH_NAMES and scale in ("major", "minor"):
                    observations.append({
                        "key": f"{key} {scale}",
                        "strength": max(0.0, min(1.0, strength)),
                        "profile": profile,
                        "section": section_index,
                    })
            except Exception:
                continue

    if not observations:
        return "не определена", "не удалось получить устойчивый тональный профиль", []

    scores: dict[str, float] = {}
    for item in observations:
        # Strength is useful but bounded so one profile cannot dominate.
        scores[item["key"]] = scores.get(item["key"], 0.0) + 0.35 + item["strength"]
    ranked = sorted(scores.items(), key=lambda pair: pair[1], reverse=True)
    winner, winner_score = ranked[0]
    runner_score = ranked[1][1] if len(ranked) > 1 else 0.0
    winners = [item for item in observations if item["key"] == winner]
    profile_count = len({item["profile"] for item in winners})
    section_count = len({item["section"] for item in winners})
    margin = (winner_score - runner_score) / max(winner_score, 1e-9)
    mean_strength = float(np.mean([item["strength"] for item in winners]))
    if profile_count >= 2 and section_count >= min(2, len(sections)) and margin >= 0.16 and mean_strength >= 0.25:
        confidence = "высокая — профили и фрагменты согласны"
    else:
        confidence = "требуется проверка — тональный центр неоднозначен"
    summary = [
        {"key": key, "score": round(float(score), 3)}
        for key, score in ranked[:5]
    ]
    return winner, confidence, summary


def analyze_audio_detailed(audio_path: str) -> dict:
    wav = Path(audio_path).with_suffix(".qmp3_essentia.wav")
    try:
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(audio_path), "-vn", "-ac", "1",
                "-ar", str(SR), "-sample_fmt", "s16", str(wav),
            ],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=90,
        )
        audio = np.asarray(es.MonoLoader(filename=str(wav), sampleRate=SR)(), dtype=np.float32)
        if audio.ndim != 1 or len(audio) < int(MIN_AUDIO_SECONDS * SR):
            raise ValueError("Нужно хотя бы 8 секунд аудио для анализа.")
        peak = float(np.max(np.abs(audio))) if len(audio) else 0.0
        if peak < 1e-5:
            raise ValueError("В аудиофайле практически нет слышимого сигнала.")
        # Remove leading/trailing silence without altering internal timing.
        active = np.flatnonzero(np.abs(audio) > max(peak * 0.012, 1e-5))
        if len(active):
            audio = audio[max(0, active[0] - SR // 2):min(len(audio), active[-1] + SR // 2)]
        if len(audio) < int(MIN_AUDIO_SECONDS * SR):
            raise ValueError("После удаления тишины осталось слишком мало аудио.")

        sections = _sections(audio)
        bpm, bpm_confidence, tempo_hypotheses, candidates = _tempo_analysis(sections)
        key, key_confidence, key_hypotheses = _key_analysis(sections)
        return {
            "bpm": float(bpm),
            "key": key,
            "bpm_confidence": bpm_confidence,
            "key_confidence": key_confidence,
            "tempo_hypotheses": tempo_hypotheses,
            "key_hypotheses": key_hypotheses,
            "candidate_count": len(candidates),
            "engine": "Essentia",
        }
    finally:
        wav.unlink(missing_ok=True)


def analyze_audio(audio_path: str):
    """Backward-compatible API: (BPM, key, confidence)."""
    result = analyze_audio_detailed(audio_path)
    confidence = (
        f"BPM: {result['bpm_confidence']}; "
        f"тональность: {result['key_confidence']}"
    )
    return result["bpm"], result["key"], confidence
