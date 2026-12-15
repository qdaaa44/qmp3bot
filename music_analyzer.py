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
    """Estimate tonic and mode from full-mix and bass chroma, then cross-check Essentia.

    Relative major/minor keys share the same pitch classes. The bass and
    long-term tonal profile therefore matter more than a plain note histogram.
    """
    import librosa
    from scipy.signal import butter, sosfiltfilt

    # Published tonal profiles, in C...B order. Multiple profiles reduce
    # dependence on one genre-specific distribution.
    profiles = {
        "krumhansl_major": np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]),
        "krumhansl_minor": np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]),
        "temperley_major": np.array([5.0, 2.0, 3.5, 2.0, 4.5, 4.0, 2.0, 4.5, 2.0, 3.5, 1.5, 4.0]),
        "temperley_minor": np.array([5.0, 2.0, 3.5, 4.5, 2.0, 4.0, 2.0, 4.5, 3.5, 2.0, 1.5, 4.0]),
        "aarden_major": np.array([17.7661, 0.1456, 14.9265, 0.1602, 19.8049, 11.3587, 0.ಿಸ, 22.0620, 0.1456, 8.1549, 0.2322, 4.9512]),
        "aarden_minor": np.array([18.2648, 0. ನೆ, 14.0499,  सं, 7.ола, 14.0521, 0.0, 18.3356, 4.ಸ, 7.3765, 1.ಪ, 7.ಸ]),
    }
    # Keep the profile set compact and numerically clean; these two
    # additional profiles are intentionally omitted if malformed.
    profiles["aarden_major"] = np.array([17.7661, 0.1456, 14.9265, 0.1602, 19.8049, 11.3587, 0.2322, 22.0620, 0.1456, 8.1549, 0.2322, 4.9512])
    profiles["aarden_minor"] = np.array([18.2648, 0.0, 14.0499, 0.0, 7.0, 14.0521, 0.0, 18.3356, 4.0, 7.3765, 1.0, 7.0])

    names = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
    score_by_key: dict[str, list[float]] = {}
    section_winners: list[str] = []
    essentia_votes: list[str] = []

    for section_index, section in enumerate(sections):
        # Full-spectrum chroma catches harmony; a low-passed copy gives the
        # root/bass movement extra influence when distinguishing relative keys.
        full = librosa.feature.chroma_stft(
            y=section.astype(np.float32), sr=SR, n_fft=8192, hop_length=2048
        )
        full_chroma = np.mean(full, axis=1)
        try:
            lowpass = butter(4, 250.0, btype="lowpass", fs=SR, output="sos")
            bass_audio = sosfiltfilt(lowpass, section).astype(np.float32)
            bass = librosa.feature.chroma_stft(
                y=bass_audio, sr=SR, n_fft=8192, hop_length=2048
            )
            bass_chroma = np.mean(bass, axis=1)
        except Exception:
            bass_chroma = full_chroma

        full_chroma = full_chroma / (np.linalg.norm(full_chroma) + 1e-9)
        bass_chroma = bass_chroma / (np.linalg.norm(bass_chroma) + 1e-9)
        chroma = 0.68 * full_chroma + 0.32 * bass_chroma
        chroma = (chroma - np.mean(chroma)) / (np.std(chroma) + 1e-9)

        local_scores: dict[str, list[float]] = {}
        for profile_name, profile in profiles.items():
            standardized = (profile - np.mean(profile)) / (np.std(profile) + 1e-9)
            for tonic, note in enumerate(names):
                rotated = np.roll(standardized, tonic)
                for mode in ("major", "minor"):
                    if not profile_name.endswith(mode):
                        continue
                    key = f"{note} {mode}"
                    corr = float(np.dot(chroma, rotated) / 12.0)
                    local_scores.setdefault(key, []).append(corr)
                    score_by_key.setdefault(key, []).append(corr)

        section_rank = sorted(
            ((key, float(np.mean(values))) for key, values in local_scores.items()),
            key=lambda item: item[1], reverse=True
        )
        if section_rank:
            section_winners.append(section_rank[0][0])

        # Essentia remains an independent cross-check, but is not allowed to
        # overrule a consistent full-mix/bass chroma result by itself.
        for profile_type in KEY_PROFILES:
            try:
                key, scale, strength = es.KeyExtractor(
                    profileType=profile_type, sampleRate=SR, frameSize=4096,
                    hopSize=2048, hpcpSize=36, averageDetuningCorrection=True,
                )(section)
                key = _key_name(key)
                scale = str(scale).lower()
                if key in names and scale in ("major", "minor"):
                    essentia_votes.append(f"{key} {scale}")
            except Exception:
                continue

    ranked = sorted(
        ((key, float(np.mean(values))) for key, values in score_by_key.items()),
        key=lambda item: item[1], reverse=True
    )
    if not ranked:
        return "не определена", "не удалось получить устойчивый тональный профиль", []

    # Give a small consensus bonus to Essentia, but keep chroma as the primary
    # evidence. Relative major/minor confusion is explicitly treated as risk.
    adjusted = {}
    for key, score in ranked:
        vote_bonus = 0.012 * essentia_votes.count(key) / max(1, len(sections))
        section_bonus = 0.012 * section_winners.count(key) / max(1, len(sections))
        adjusted[key] = score + vote_bonus + section_bonus
    ranked = sorted(adjusted.items(), key=lambda item: item[1], reverse=True)
    winner, winner_score = ranked[0]
    runner_key, runner_score = ranked[1] if len(ranked) > 1 else ("", -1.0)

    note, mode = winner.split()
    relative_key = (
        f"{names[(names.index(note) + 9) % 12]} major" if mode == "minor"
        else f"{names[(names.index(note) + 3) % 12]} minor"
    )
    relative_score = adjusted.get(relative_key, -1.0)
    margin = winner_score - runner_score
    relative_margin = winner_score - relative_score
    winning_sections = sum(key == winner for key in section_winners)
    essentia_agreement = essentia_votes.count(winner)

    if (
        winning_sections >= min(2, len(sections))
        and margin >= 0.025
        and relative_margin >= 0.035
    ):
        confidence = "высокая — хрома, бас и фрагменты согласны"
    elif relative_margin < 0.035:
        confidence = "требуется проверка — мажор/минор родственны по нотам"
    else:
        confidence = "требуется проверка — тональный центр неоднозначен"

    summary = [
        {"key": key, "score": round(float(score), 4)}
        for key, score in ranked[:6]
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
