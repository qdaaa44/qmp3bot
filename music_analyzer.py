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

from trailmix_shadow import detect_trailmix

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

def _key_analysis(sections: list[np.ndarray]) -> tuple[str, str, list[dict]]:
    """Estimate key with harmonic CQT, spectral chroma, bass roots and phrase endings.

    Relative major/minor share the same pitch classes; mode selection therefore
    needs evidence about tonal gravity, not only a global pitch-class histogram.
    """
    import librosa
    from scipy.signal import butter, sosfiltfilt

    profiles = {
        "krumhansl_major": np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]),
        "krumhansl_minor": np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]),
        "temperley_major": np.array([5.0, 2.0, 3.5, 2.0, 4.5, 4.0, 2.0, 4.5, 2.0, 3.5, 1.5, 4.0]),
        "temperley_minor": np.array([5.0, 2.0, 3.5, 4.5, 2.0, 4.0, 2.0, 4.5, 3.5, 2.0, 1.5, 4.0]),
    }
    names = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
    score_by_key: dict[str, list[float]] = {}
    root_by_key: dict[str, list[float]] = {}
    triad_by_key: dict[str, list[float]] = {}
    section_winners: list[str] = []
    section_diagnostics: list[dict] = []
    essentia_votes: list[str] = []
    essentia_profile_votes: list[dict] = []
    chord_key_scores: dict[str, list[float]] = {}
    ending_tonic_by_key: dict[str, list[float]] = {}

    for section_index, section in enumerate(sections):
        y = section.astype(np.float32)
        # Separate harmonic material from drums before extracting pitch classes.
        harmonic = librosa.effects.harmonic(y, margin=2.0)
        stft_chroma = librosa.feature.chroma_stft(
            y=harmonic, sr=SR, n_fft=8192, hop_length=2048
        )
        cqt_chroma = librosa.feature.chroma_cqt(
            y=harmonic, sr=SR, hop_length=2048, fmin=librosa.note_to_hz("C1"),
            n_octaves=7, bins_per_octave=12
        )
        full_stft = np.mean(stft_chroma, axis=1)
        full_cqt = np.mean(cqt_chroma, axis=1)
        # CENS smooths short transients and emphasizes stable harmonic pitch
        # classes, providing a third chroma view independent of STFT/CQT.
        cens_frames = librosa.feature.chroma_cens(
            y=harmonic, sr=SR, hop_length=2048, n_chroma=12
        )
        full_cens = np.mean(cens_frames, axis=1)
        full_stft /= np.linalg.norm(full_stft) + 1e-9
        full_cqt /= np.linalg.norm(full_cqt) + 1e-9
        full_cens /= np.linalg.norm(full_cens) + 1e-9
        full_chroma = 0.25 * full_stft + 0.50 * full_cqt + 0.25 * full_cens
        # Chord timeline adds harmonic-function evidence for relative major/minor.
        for chord_key, value in _chord_key_evidence(cqt_chroma).items():
            chord_key_scores.setdefault(chord_key, []).append(float(value))

        try:
            lowpass = butter(4, 180.0, btype="lowpass", fs=SR, output="sos")
            bass_audio = sosfiltfilt(lowpass, y).astype(np.float32)
            bass_chroma_frames = librosa.feature.chroma_cqt(
                y=bass_audio, sr=SR, hop_length=2048,
                fmin=librosa.note_to_hz("C1"), n_octaves=4, bins_per_octave=12
            )
            # Emphasize sustained bass fundamentals, not short percussive hits.
            bass_chroma = np.mean(np.maximum(bass_chroma_frames, 0.0), axis=1)
            bass_chroma /= np.linalg.norm(bass_chroma) + 1e-9

            # Phrase-ending tonic gravity: weight the sustained final bass and
            # harmony separately from global pitch counts.
            tail_frames = max(4, int(round(1.5 * SR / 2048)))
            bass_tail = np.mean(np.maximum(bass_chroma_frames[:, -tail_frames:], 0.0), axis=1)
            bass_tail /= np.linalg.norm(bass_tail) + 1e-9
            harmonic_tail = np.mean(np.maximum(cqt_chroma[:, -tail_frames:], 0.0), axis=1)
            harmonic_tail /= np.linalg.norm(harmonic_tail) + 1e-9
            ending_tonic = 0.75 * bass_tail + 0.25 * harmonic_tail
            ending_tonic /= np.linalg.norm(ending_tonic) + 1e-9
        except Exception:
            bass_chroma = full_chroma
            ending_tonic = full_chroma

        # Bass is useful, but a dominant/fifth bass note must not hijack the
        # global key. Keep the full harmonic spectrum as the primary evidence.
        combined = 0.82 * full_chroma + 0.18 * bass_chroma
        standardized = (combined - np.mean(combined)) / (np.std(combined) + 1e-9)

        local_scores: dict[str, list[float]] = {}
        local_roots: dict[str, list[float]] = {}
        local_triads: dict[str, list[float]] = {}
        for profile_name, profile in profiles.items():
            template = (profile - np.mean(profile)) / (np.std(profile) + 1e-9)
            mode = profile_name.rsplit("_", 1)[-1]
            for tonic, note in enumerate(names):
                key = f"{note} {mode}"
                corr = float(np.dot(standardized, np.roll(template, tonic)) / 12.0)
                local_scores.setdefault(key, []).append(corr)
                # Root strength in both harmonic mix and low-frequency CQT.
                # The bass fundamental is a stronger clue to tonal center than
                # a global chroma histogram, especially for relative keys.
                # Tonal center needs stronger fundamental/bass evidence than
                # a relative major whose third is prominent in the full mix.
                # Keep harmonic chroma involved so a sub-bass note alone cannot
                # dictate the answer.
                local_roots.setdefault(key, []).append(
                    float(0.72 * bass_chroma[tonic] + 0.28 * full_chroma[tonic])
                )
                third = 3 if mode == "minor" else 4
                triad_strength = (
                    combined[tonic]
                    + combined[(tonic + third) % 12]
                    + combined[(tonic + 7) % 12]
                ) / 3.0
                local_triads.setdefault(key, []).append(float(triad_strength))
                triad_by_key.setdefault(key, []).append(float(triad_strength))

        # Weight profile consensus and root evidence within each excerpt.
        section_scores = {}
        for key, values in local_scores.items():
            root_evidence = float(np.mean(local_roots[key]))
            triad_evidence = float(np.mean(local_triads[key]))
            section_scores[key] = (
                float(np.mean(values)) + 0.62 * root_evidence + 0.10 * triad_evidence
            )
            score_by_key.setdefault(key, []).append(float(np.mean(values)))
            root_by_key.setdefault(key, []).append(root_evidence)
            ending_tonic_by_key.setdefault(key, []).append(float(ending_tonic[names.index(key.split()[0])]))
        if section_scores:
            section_winner = max(section_scores, key=section_scores.get)
            section_winners.append(section_winner)
            section_ranked = sorted(section_scores.items(), key=lambda item: item[1], reverse=True)
            section_diagnostics.append({
                "winner": section_winner,
                "margin": round(
                    float(section_ranked[0][1] - section_ranked[1][1]), 4
                ) if len(section_ranked) > 1 else 0.0,
                "top": [{"key": key, "score": round(float(score), 4)}
                        for key, score in section_ranked[:5]],
            })

        # Run independent key profiles on harmonic-only audio, not the
        # original drum-heavy mix. This reduces kick/snare spectral bias.
        for profile_type in KEY_PROFILES:
            try:
                key, scale, strength = es.KeyExtractor(
                    profileType=profile_type, sampleRate=SR, frameSize=4096,
                    hopSize=2048, hpcpSize=36, averageDetuningCorrection=True,
                )(harmonic.astype(np.float32))
                key = _key_name(key)
                scale = str(scale).lower()
                if key in names and scale in ("major", "minor"):
                    vote = f"{key} {scale}"
                    essentia_votes.append(vote)
                    essentia_profile_votes.append({
                        "section": section_index,
                        "profile": profile_type,
                        "key": vote,
                        "strength": round(float(strength), 4),
                    })
            except Exception:
                continue

    adjusted = {}
    for key, values in score_by_key.items():
        profile_score = float(np.mean(values))
        root_score = float(np.mean(root_by_key.get(key, [0.0])))
        section_support = section_winners.count(key) / max(1, len(sections))
        essentia_support = essentia_votes.count(key) / max(1, len(sections) * len(KEY_PROFILES))
        triad_score = float(np.mean(triad_by_key.get(key, [0.0])))
        chord_score = float(np.mean(chord_key_scores.get(key, [0.0])))
        ending_tonic_score = float(np.mean(ending_tonic_by_key.get(key, [0.0])))
        adjusted[key] = (
            profile_score + 0.62 * root_score + 0.10 * triad_score
            + 0.045 * section_support + 0.12 * essentia_support
            + 0.12 * chord_score + 0.10 * ending_tonic_score
        )

    if not adjusted:
        return "не определена", "не удалось получить устойчивый тональный профиль", []

    ranked = sorted(adjusted.items(), key=lambda item: item[1], reverse=True)
    winner, winner_score = ranked[0]

    # If independent Essentia votes strongly identify one relative-key pair,
    # choose the mode within that pair instead of an unrelated bass-biased key.
    def relative_for(key: str) -> str:
        note_name, key_mode = key.split()
        offset = 3 if key_mode == "minor" else 9
        relative_mode = "major" if key_mode == "minor" else "minor"
        return f"{names[(names.index(note_name) + offset) % 12]} {relative_mode}"

    vote_total = len(essentia_votes)
    pair_choice = None
    if vote_total:
        checked_pairs = set()
        for candidate_key in adjusted:
            mate = relative_for(candidate_key)
            pair = frozenset((candidate_key, mate))
            if pair in checked_pairs or mate not in adjusted:
                continue
            checked_pairs.add(pair)
            pair_votes = essentia_votes.count(candidate_key) + essentia_votes.count(mate)
            if pair_votes / vote_total >= 0.60:
                pair_keys = [key for key in (candidate_key, mate) if key in adjusted]
                # Essentia may agree strongly on a relative-key pair that is
                # contradicted by the harmonic timeline. Only let that vote
                # choose the mode when the pair itself has section support
                # and is competitive with the best overall tonal candidate.
                pair_best_score = max(adjusted[key] for key in pair_keys)
                pair_has_section_support = any(
                    section_winners.count(key) > 0 for key in pair_keys
                )
                globally_competitive = pair_best_score >= ranked[0][1] - 0.04
                if not pair_has_section_support or not globally_competitive:
                    continue
                chosen = max(pair_keys, key=lambda key: (adjusted[key], essentia_votes.count(key)))
                if pair_choice is None or pair_votes > pair_choice[0]:
                    pair_choice = (pair_votes, chosen)

    if pair_choice is not None:
        winner = pair_choice[1]
        winner_score = adjusted[winner]
        mate = relative_for(winner)
        runner_key = mate if mate in adjusted else ""
        runner_score = adjusted.get(runner_key, -1.0)
    else:
        runner_key, runner_score = ranked[1] if len(ranked) > 1 else ("", -1.0)
    note, mode = winner.split()
    relative_key = (
        f"{names[(names.index(note) + 3) % 12]} major" if mode == "minor"
        else f"{names[(names.index(note) + 9) % 12]} minor"
    )
    relative_score = adjusted.get(relative_key, -1.0)
    relative_margin = winner_score - relative_score
    margin = winner_score - runner_score
    winning_sections = section_winners.count(winner)
    essentia_agreement = essentia_votes.count(winner)
    relative_essentia = essentia_votes.count(relative_key)
    # Repeated section winners alone are not enough: a narrow lead over a
    # competing key means the tonal center is ambiguous, even if all sections
    # happen to select the same candidate.
    section_margins = [item.get("margin", 0.0) for item in section_diagnostics]
    section_margin_ok = (
        len(section_margins) >= min(2, len(sections))
        and all(value >= 0.06 for value in section_margins)
    )

    # Never label the result highly reliable if independent extractors split
    # between a key and its relative major/minor.
    mode_disagreement = relative_essentia > essentia_agreement
    essentia_conflict = vote_total > 0 and essentia_agreement / vote_total < 0.50
    if (
        winning_sections >= min(2, len(sections))
        and margin >= 0.025
        and relative_margin >= 0.045
        and section_margin_ok
        and not mode_disagreement
        and not essentia_conflict
    ):
        confidence = "высокая — CQT, бас, фрагменты и независимый анализ согласны"
    elif essentia_conflict:
        confidence = "требуется проверка — Essentia расходится с гармоническим анализом"
    elif relative_margin < 0.045 or mode_disagreement:
        confidence = "требуется проверка — относительные мажор/минор неразличимы уверенно"
    elif not section_margin_ok:
        confidence = "требуется проверка — близкие конкурирующие тональные центры в отдельных фрагментах"
    else:
        confidence = "требуется проверка — тональный центр неоднозначен"

    # Expose the evidence behind the winner so relative-key mistakes can be
    # diagnosed from Railway logs instead of changing weights blindly.
    diagnostic_keys = set(key for key, _ in ranked[:8])
    diagnostic_keys.update((winner, relative_key))
    score_breakdown = {}
    for diagnostic_key in diagnostic_keys:
        profile_component = float(np.mean(score_by_key.get(diagnostic_key, [0.0])))
        root_component = float(np.mean(root_by_key.get(diagnostic_key, [0.0])))
        triad_component = float(np.mean(triad_by_key.get(diagnostic_key, [0.0])))
        chord_component = float(np.mean(chord_key_scores.get(diagnostic_key, [0.0])))
        ending_tonic_component = float(np.mean(ending_tonic_by_key.get(diagnostic_key, [0.0])))
        score_breakdown[diagnostic_key] = {
            "total": round(float(adjusted.get(diagnostic_key, 0.0)), 4),
            "profile": round(profile_component, 4),
            "bass_root": round(root_component, 4),
            "triad": round(triad_component, 4),
            "chord_motion": round(chord_component, 4),
            "phrase_ending_tonic": round(ending_tonic_component, 4),
            "essentia_votes": essentia_votes.count(diagnostic_key),
            "section_wins": section_winners.count(diagnostic_key),
        }

    summary = [{"key": key, "score": round(float(score), 4)} for key, score in ranked[:8]]
    summary.append({
        "score_breakdown": score_breakdown,
        "section_diagnostics": section_diagnostics,
        "essentia_votes": essentia_votes,
        "essentia_profile_votes": essentia_profile_votes,
        "section_winners": section_winners,
        "relative_mode_check": {
            "winner": winner,
            "relative_key": relative_key,
            "winner_score": round(float(winner_score), 4),
            "relative_score": round(float(relative_score), 4),
            "winner_essentia_votes": essentia_agreement,
            "relative_essentia_votes": relative_essentia,
            "winner_sections": winning_sections,
            "total_sections": len(sections),
        },
    })
    return winner, confidence, summary, relative_key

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

        # trail mix runs in shadow mode: private comparison only. It never
        # changes the public Q.mp3 answer until validated against reference beats.
        trailmix_key = None
        trailmix_details = {}
        try:
            trailmix_key, trailmix_details = detect_trailmix(audio_path)
            logging.info(
                "TRAILMIX_SHADOW key=%s details=%s",
                trailmix_key,
                json.dumps(trailmix_details, ensure_ascii=False, separators=(",", ":")),
            )
        except Exception:
            logging.exception("TRAILMIX_SHADOW inference failed; primary key result remains unchanged")

        return {
            "bpm": float(bpm),
            "key": key,
            "relative_key": relative_key,
            "trailmix_key": trailmix_key,
            "trailmix_details": trailmix_details,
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
            "engine": "BeatDL-style 40-band spectral flux + Essentia key analysis",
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
