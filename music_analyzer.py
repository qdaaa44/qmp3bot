"""Q.mp3 audio analysis powered by Essentia's native MIR algorithms.

The analyzer uses independent rhythm estimators and multiple tonal profiles
over representative sections. Confidence reflects agreement; it is never
artificially forced to "high".
"""
from __future__ import annotations

import json
import logging
import subprocess
from pathlib import Path

import numpy as np
import essentia.standard as es


SR = 44100
MIN_AUDIO_SECONDS = 8.0
SECTION_SECONDS = 24.0
KEY_PROFILES = ("krumhansl", "edma", "bgate")  # Three genuinely different Essentia tonal profiles; consensus is preferred over a single vote.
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
    # Two well-separated excerpts provide temporal validation without the
    # cost of analyzing three long, overlapping chunks.
    starts = sorted(set((0, last)))
    return [audio[start:start + width] for start in starts]


def _key_sections(audio: np.ndarray) -> list[np.ndarray]:
    """Use longer, separated excerpts: short 8-second windows often confuse relative keys."""
    width = min(len(audio), int(16.0 * SR))
    if width == len(audio):
        return [audio]
    last = max(0, len(audio) - width)
    starts = sorted(set((0, last)))
    return [audio[start:start + width] for start in starts]


def _tempo_candidates(section: np.ndarray, section_index: int) -> list[dict]:
    """BeatDL-style tempo candidates from 40-band log-frequency spectral flux.

    The onset curve is evaluated in the modulation-frequency domain. Each
    tempo score pools energy at its first four rhythmic harmonics, reducing
    the classic half/double-time ambiguity.
    """
    import librosa
    from scipy.ndimage import gaussian_filter1d
    from scipy.signal import butter, sosfiltfilt, find_peaks

    target_sr = 22050
    y = section.astype(np.float32)
    if SR != target_sr:
        y = librosa.resample(y, orig_sr=SR, target_sr=target_sr)
    if len(y) < target_sr * 6:
        return []

    hop = 256
    n_fft = 4096
    spectrum = np.abs(librosa.stft(
        y, n_fft=n_fft, hop_length=hop, window="hann", center=True
    ))
    frequencies = librosa.fft_frequencies(sr=target_sr, n_fft=n_fft)
    edges = np.geomspace(35.0, min(10000.0, target_sr / 2.0), 41)

    # Equalize the 40 logarithmic bands before summing positive spectral
    # changes, so loud bass energy cannot completely hide hats and percussion.
    band_energy = np.zeros((40, spectrum.shape[1]), dtype=np.float64)
    for band in range(40):
        mask = (frequencies >= edges[band]) & (frequencies < edges[band + 1])
        if np.any(mask):
            band_energy[band] = np.sqrt(np.mean(spectrum[mask] ** 2, axis=0))

    log_energy = np.log1p(band_energy)
    flux = np.maximum(0.0, np.diff(log_energy, axis=1))
    if flux.shape[1] < 32:
        return []
    band_scale = np.percentile(flux, 95, axis=1, keepdims=True)
    flux = flux / np.maximum(band_scale, 1e-8)
    onset = np.sum(flux, axis=0)
    onset = gaussian_filter1d(onset, sigma=1.0)

    frame_rate = target_sr / hop
    # Remove slow changes in loudness, then analyze rhythmic modulation.
    try:
        highpass = butter(2, 0.5, btype="highpass", fs=frame_rate, output="sos")
        onset = sosfiltfilt(highpass, onset)
    except Exception:
        onset = onset - np.mean(onset)
    onset = onset - np.mean(onset)
    if np.max(np.abs(onset)) < 1e-10:
        return []

    windowed = onset * np.hanning(len(onset))
    fft_size = max(65536, 2 ** int(np.ceil(np.log2(len(windowed) * 8))))
    modulation = np.abs(np.fft.rfft(windowed, n=fft_size)) ** 2
    modulation_freqs = np.fft.rfftfreq(fft_size, d=1.0 / frame_rate)

    # Score each candidate from normalized energy at its first four
    # harmonics. Add beat-period autocorrelation as an accent check: when a
    # half-time candidate has nearly the same harmonic energy but a clearly
    # stronger full-beat pulse, prefer the musically accented slower tempo.
    bpm_grid = np.arange(40.0, 250.0001, 0.25)
    scores = np.zeros_like(bpm_grid)
    modulation_peak = max(float(np.max(modulation)), 1e-12)
    for harmonic, weight in ((1, 1.0), (2, 0.75), (3, 0.50), (4, 0.35)):
        target_freqs = bpm_grid * harmonic / 60.0
        peak_values = np.zeros_like(target_freqs)
        for i, target in enumerate(target_freqs):
            radius = max(0.025, target * 0.012)
            left = np.searchsorted(modulation_freqs, max(0.0, target - radius))
            right = np.searchsorted(modulation_freqs, target + radius, side="right")
            if right > left:
                peak_values[i] = float(np.max(modulation[left:right]))
        scores += weight * peak_values / modulation_peak

    autocorrelation = np.correlate(onset, onset, mode="full")[len(onset) - 1:]
    autocorrelation /= max(float(autocorrelation[0]), 1e-12)
    beat_lags = np.rint(frame_rate * 60.0 / bpm_grid).astype(int)
    valid_lags = beat_lags < len(autocorrelation)
    beat_strength = np.zeros_like(scores)
    beat_strength[valid_lags] = autocorrelation[beat_lags[valid_lags]]

    # Resolve a close half/double-time tie by checking alternating beat accents.
    # A true half-time grid has stronger energy at its full beat interval than
    # at the intervening subdivision; an even double-time pulse does not.
    for i, bpm in enumerate(bpm_grid):
        if bpm < 80.0:
            continue
        half_bpm = bpm / 2.0
        half_index = int(round((half_bpm - bpm_grid[0]) / 0.25))
        if not (0 <= half_index < len(bpm_grid)):
            continue
        if scores[half_index] >= scores[i] * 0.65:
            if beat_strength[half_index] > beat_strength[i] + 0.03:
                scores[half_index] = max(scores[half_index], scores[i] * 1.05)

    peaks, _ = find_peaks(scores, distance=6, prominence=0.02)
    if len(peaks) == 0:
        peaks = np.array([int(np.argmax(scores))])
    ranked = sorted(peaks, key=lambda idx: float(scores[idx]), reverse=True)[:8]
    maximum = max(float(scores[ranked[0]]), 1e-9)
    found = []
    for idx in ranked:
        bpm = float(bpm_grid[idx])
        # Parabolic interpolation gives sub-grid precision around the peak.
        if 0 < idx < len(scores) - 1:
            left, center, right = scores[idx - 1:idx + 2]
            denominator = left - 2.0 * center + right
            if abs(denominator) > 1e-12:
                offset = 0.5 * (left - right) / denominator
                bpm += float(np.clip(offset, -1.0, 1.0)) * 0.25
        relative = float(scores[idx]) / maximum
        found.append({
            "bpm": bpm,
            "weight": max(0.20, min(1.0, relative)),
            "method": f"beatdl_spectral_flux_{section_index}",
        })
    return found

def _tempo_analysis(sections: list[np.ndarray]) -> tuple[float, str, list[dict], list[dict]]:
    raw = []
    for index, section in enumerate(sections):
        # Native Essentia rhythm tracking: TuneBat's public documentation
        # identifies the MTG/Essentia technology family. Keep this as an
        # independent estimator alongside Q.mp3's spectral-flux detector.
        raw.extend(_tempo_candidates(section, index))
        try:
            rhythm_bpm, ticks, rhythm_confidence, estimates, intervals = (
                es.RhythmExtractor2013(
                    method="multifeature", minTempo=40, maxTempo=250
                )(section.astype(np.float32))
            )
            rhythm_bpm = float(rhythm_bpm)
            rhythm_confidence = float(rhythm_confidence)
            if np.isfinite(rhythm_bpm) and 40.0 <= rhythm_bpm <= 250.0:
                raw.append({
                    "bpm": rhythm_bpm,
                    "weight": max(0.35, min(1.0, 0.55 + 0.45 * rhythm_confidence)),
                    "method": f"rhythm_multifeature_{index}",
                })
        except Exception:
            # A failed beat tracker must not block the independent detector.
            pass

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

        # Count each genuinely independent estimator only once per excerpt.
        # RhythmExtractor's distribution can contain many near-duplicate
        # estimates; summing them used to overwhelm agreement from Percival
        # and onset autocorrelation and could select 93 instead of 140 BPM.
        support_by_section: dict[str, dict[str, float]] = {}
        for member in members:
            if not member["direct"]:
                continue
            method = member["method"]
            section_id = method.rsplit("_", 1)[-1]
            if method.startswith(("rhythm_multifeature", "rhythm_distribution")):
                family = "rhythm"
            elif method.startswith("onset_autocorrelation"):
                family = "onset"
            elif method.startswith("percival"):
                family = "percival"
            elif method.startswith("librosa_tempo"):
                family = "librosa"
            else:
                family = method.rsplit("_", 1)[0]
            section_support = support_by_section.setdefault(section_id, {})
            section_support[family] = max(
                section_support.get(family, 0.0), float(member["weight"])
            )

        direct_methods = {
            family
            for section_support in support_by_section.values()
            for family in section_support
        }
        supported_sections = {
            section_id for section_id, support in support_by_section.items()
            if support
        }
        # Reward independent agreement and repeatability before raw score.
        # This prevents duplicate estimates from one algorithm becoming
        # artificial votes while preserving estimator confidence as a tiebreak.
        score = sum(
            sum(section_support.values())
            for section_support in support_by_section.values()
        )
        ranked.append({
            "bpm": round(cluster["center"], 2),
            "score": round(float(score), 3),
            "direct_methods": len(direct_methods),
            "sections": len(supported_sections),
        })
    ranked.sort(
        key=lambda x: (x["direct_methods"], x["sections"], x["score"]),
        reverse=True,
    )
    best = ranked[0]

    # Resolve half-time ambiguity only when an independent onset peak at
    # double tempo is stronger than the half-time peak in the same excerpt.
    selected_bpm = float(best["bpm"])
    octave_promoted = False
    onset_items = [m for m in raw if m["method"].startswith("onset_autocorrelation")]
    doubled_by_section = {}
    base_by_section = {}
    for item in onset_items:
        section_id = item["method"].rsplit("_", 1)[-1]
        value = float(item["bpm"])
        if abs(60.0 * np.log2(value / (selected_bpm * 2.0))) <= 2.5:
            doubled_by_section[section_id] = max(doubled_by_section.get(section_id, 0.0), float(item["weight"]))
        if abs(60.0 * np.log2(value / selected_bpm)) <= 2.5:
            base_by_section[section_id] = max(base_by_section.get(section_id, 0.0), float(item["weight"]))
    supported_double_sections = [
        section_id for section_id, weight in doubled_by_section.items()
        if weight >= 0.50 and weight > base_by_section.get(section_id, 0.0) * 1.10
    ]
    if supported_double_sections:
        selected_bpm *= 2.0
        octave_promoted = True
        ranked.insert(0, {
            "bpm": round(selected_bpm, 2),
            "score": round(float(best["score"]), 3),
            "direct_methods": 1,
            "sections": len(supported_double_sections),
            "reason": "strong_direct_double_time_onset",
        })


    direct_values = [
        m["bpm"] for m in raw
        if abs(60 * np.log2(m["bpm"] / selected_bpm)) <= 2.5
    ]
    spread = (
        float(np.std([60 * np.log2(value / selected_bpm) for value in direct_values]))
        if len(direct_values) > 1 else 99.0
    )
    if octave_promoted:
        confidence = "требуется проверка — обнаружен сильный double-time импульс при half-time голосовании"
    elif best["sections"] >= min(2, len(sections)) and spread < 1.0:
        confidence = "высокая — spectral flux и отдельные фрагменты согласны"
    elif best["sections"] >= 2:
        confidence = "требуется проверка — фрагменты дают разные оценки"
    else:
        confidence = "неоднозначный ритм — недостаточно устойчивых фрагментов"
    return float(selected_bpm), confidence, ranked[:5], raw


def _chord_key_evidence(chroma_frames: np.ndarray) -> dict[str, float]:
    """Score keys from chord occupancy, harmonic motion and phrase-ending tonic."""
    from scipy.ndimage import median_filter

    frames = np.asarray(chroma_frames, dtype=np.float64)
    if frames.ndim != 2 or frames.shape[0] != 12 or frames.shape[1] < 8:
        return {}
    norms = np.linalg.norm(frames, axis=0)
    valid = norms > 1e-8
    if np.count_nonzero(valid) < 8:
        return {}
    frames = frames[:, valid] / norms[valid][None, :]

    templates, labels = [], []
    for root in range(12):
        for mode, third in (("major", 4), ("minor", 3)):
            template = np.zeros(12, dtype=np.float64)
            template[root] = 1.0
            template[(root + third) % 12] = 0.85
            template[(root + 7) % 12] = 0.75
            template /= np.linalg.norm(template)
            templates.append(template)
            labels.append((root, mode))

    similarities = np.asarray(templates) @ frames
    winners = median_filter(np.argmax(similarities, axis=0), size=7, mode="nearest")
    # Ignore very weak frames rather than assigning a random chord to silence.
    strength = np.max(similarities, axis=0)
    winners = winners[strength >= np.percentile(strength, 25)]
    if len(winners) < 6:
        return {}

    chord_ids = [labels[int(index)] for index in winners]
    counts = np.bincount(winners, minlength=len(labels)).astype(np.float64)
    occupancy = {label: counts[i] / max(1.0, counts.sum())
                 for i, label in enumerate(labels)}

    # Count changes between stable chords; repeated frames do not create
    # artificial transition votes.
    changes = []
    previous = None
    for chord in chord_ids:
        if chord != previous:
            if previous is not None:
                changes.append((previous, chord))
            previous = chord
    transition_total = max(1, len(changes))
    transition_scores = {}
    terminal = chord_ids[-1]

    result = {}
    for tonic, note in enumerate(PITCH_NAMES):
        role_sets = {
            "major": (
                (tonic, "major", 1.00), ((tonic + 7) % 12, "major", 0.65),
                ((tonic + 5) % 12, "major", 0.35), ((tonic + 2) % 12, "minor", 0.20),
                ((tonic + 9) % 12, "minor", 0.20),
            ),
            "minor": (
                # Natural-minor harmony includes its relative-major III chord.
                # Count it as minor-key evidence, not only as the relative key's tonic.
                (tonic, "minor", 1.00), ((tonic + 3) % 12, "major", 0.60),
                ((tonic + 7) % 12, "major", 0.55),
                ((tonic + 5) % 12, "minor", 0.40), ((tonic + 8) % 12, "major", 0.30),
                ((tonic + 10) % 12, "major", 0.25),
            ),
        }
        for mode, roles in role_sets.items():
            role_map = {(root, chord_mode): weight for root, chord_mode, weight in roles}
            occupancy_score = sum(
                occupancy.get(chord, 0.0) * weight
                for chord, weight in role_map.items()
            )
            # Strongly reward characteristic dominant-to-tonic motion and
            # tonic arrival; this helps separate relative major/minor keys.
            tonic_chord = (tonic, mode)
            dominant = ((tonic + 7) % 12, "major")
            subdominant = ((tonic + 5) % 12, "major" if mode == "major" else "minor")
            leading = ((tonic + 11) % 12, "major") if mode == "major" else ((tonic + 7) % 12, "major")
            cadence = 0.0
            for source, target in changes:
                if (source, target) == (dominant, tonic_chord):
                    cadence += 1.0
                elif (source, target) == (subdominant, tonic_chord):
                    cadence += 0.55
                elif mode == "minor" and source == ((tonic + 8) % 12, "major") and target == tonic_chord:
                    cadence += 0.65
                elif source == leading and target == tonic_chord:
                    cadence += 0.35
            cadence_score = cadence / transition_total
            ending_score = 1.0 if terminal == tonic_chord else (
                0.35 if terminal == dominant else 0.0
            )
            result[f"{note} {mode}"] = (
                occupancy_score + 0.75 * cadence_score + 0.30 * ending_score
            )
    return result

def _key_analysis(sections: list[np.ndarray]) -> tuple[str, str, list[dict], str]:
    """Fast native Essentia key detection using EDM-specific HPCP profiles."""
    profiles = ("bgate", "braw", "edma")
    audio = np.concatenate(sections).astype(np.float32) if sections else np.array([], dtype=np.float32)
    if len(audio) < int(6.0 * SR):
        return "не определена", "слишком короткий фрагмент для анализа тональности", [], ""

    width = min(len(audio), int(12.0 * SR))
    if len(audio) <= width:
        starts = [0]
    else:
        last = len(audio) - width
        starts = sorted(set((0, last // 2, last)))

    votes: list[dict] = []
    for section_index, start in enumerate(starts):
        excerpt = np.ascontiguousarray(audio[start:start + width], dtype=np.float32)
        if len(excerpt) < int(6.0 * SR):
            continue
        for profile in profiles:
            try:
                key, scale, strength = es.KeyExtractor(
                    profileType=profile, sampleRate=SR, frameSize=4096,
                    hopSize=2048, hpcpSize=36,
                    averageDetuningCorrection=True, pcpThreshold=0.08,
                    weightType="cosine",
                )(excerpt)
                key = _key_name(key)
                scale = str(scale).strip().lower()
                strength = float(strength)
                if key not in PITCH_NAMES or scale not in ("major", "minor") or not np.isfinite(strength):
                    continue
                votes.append({
                    "section": section_index, "profile": profile,
                    "key": f"{key} {scale}", "strength": round(strength, 5),
                })
            except Exception:
                logging.exception("ESSENTIA_FAST_KEY profile=%s section=%s failed", profile, section_index)

    if not votes:
        return "не определена", "Essentia не смогла получить тональный профиль", [], ""

    scores: dict[str, float] = {}
    counts: dict[str, int] = {}
    for item in votes:
        candidate = item["key"]
        scores[candidate] = scores.get(candidate, 0.0) + max(0.01, item["strength"])
        counts[candidate] = counts.get(candidate, 0) + 1

    ranked = sorted(scores.items(), key=lambda item: (counts[item[0]], item[1]), reverse=True)
    winner, winner_score = ranked[0]
    note, mode = winner.split()
    relative_note = PITCH_NAMES[(PITCH_NAMES.index(note) + (3 if mode == "minor" else 9)) % 12]
    relative_mode = "major" if mode == "minor" else "minor"
    relative_key = f"{relative_note} {relative_mode}"
    relative_score = scores.get(relative_key, 0.0)
    total = len(votes)
    winner_votes = counts.get(winner, 0)
    relative_votes = counts.get(relative_key, 0)
    section_count = len({v["section"] for v in votes})
    sections_with_winner = len({v["section"] for v in votes if v["key"] == winner})

    if winner_votes >= max(2, int(np.ceil(total * 0.67))) and relative_votes == 0:
        confidence = "высокая — EDM-профили Essentia согласны"
    elif relative_votes:
        confidence = "требуется проверка — профили расходятся между относительными мажором и минором"
    elif sections_with_winner < section_count:
        confidence = "требуется проверка — разные фрагменты дают разные тональности"
    else:
        confidence = "предварительная — недостаточно независимых совпадений"

    diagnostics = [
        {"key": key, "votes": counts[key], "score": round(float(scores[key]), 5)}
        for key, _ in ranked[:8]
    ]
    diagnostics.append({
        "engine": "Essentia KeyExtractor HPCP", "profiles": list(profiles),
        "sections": section_count, "votes": votes, "relative_key": relative_key,
        "winner_votes": winner_votes, "relative_votes": relative_votes,
        "winner_score": round(float(winner_score), 5),
        "relative_score": round(float(relative_score), 5),
    })
    logging.info("ESSENTIA_FAST_KEY winner=%s diagnostics=%s", winner, json.dumps(diagnostics[-1], ensure_ascii=False))
    return winner, confidence, diagnostics, relative_key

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
        key, key_confidence, key_hypotheses, relative_key = _key_analysis(_key_sections(audio))

        return {
            "bpm": float(bpm),
            "key": key,
            "relative_key": relative_key,
            "bpm_confidence": bpm_confidence,
            "key_confidence": key_confidence,
            "tempo_hypotheses": tempo_hypotheses,
            "tempo_candidates": sorted(
                [{"bpm": round(float(item["bpm"]), 2),
                  "weight": round(float(item["weight"]), 3),
                  "method": item["method"]} for item in candidates],
                key=lambda item: item["weight"], reverse=True
            )[:30],
            "key_hypotheses": key_hypotheses,
            "candidate_count": len(candidates),
            "engine": "BeatDL-style 40-band spectral flux + fast Essentia EDM key analysis",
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
