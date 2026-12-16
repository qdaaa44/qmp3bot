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
KEY_PROFILES = ("temperley", "krumhansl", "edma")  # Same three full-track profiles exposed by Essentia MusicExtractor.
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
    """Pass the full waveform; the fast key extractor samples three short windows."""
    return [audio]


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


# KeyNet CNN checkpoint from rekordcloud/openkeyscan-analyzer (MIT repository).
# The 24 output classes follow the Camelot ordering used by its training dataset.
_KEYNET_URL = (
    "https://raw.githubusercontent.com/rekordcloud/openkeyscan-analyzer/"
    "6a2915f43b3bf2c825ddf508e2a703ffd4df8fb6/checkpoints/keynet.pt"
)
_KEYNET_GIT_BLOB_SHA1 = "c3c4d4f923041af3059288cac0bed12c6566617e"
_KEYNET_LABELS = (
    "G# minor", "D# minor", "A# minor", "F minor",
    "C minor", "G minor", "D minor", "A minor",
    "E minor", "B minor", "F# minor", "C# minor",
    "B major", "F# major", "C# major", "G# major",
    "D# major", "A# major", "F major", "C major",
    "G major", "D major", "A major", "E major",
)
_KEYNET_MODEL = None


def _keynet_model():
    """Load and cache the small pretrained CNN; verify the pinned Git object."""
    global _KEYNET_MODEL
    if _KEYNET_MODEL is not None:
        return _KEYNET_MODEL

    import hashlib
    import urllib.request
    import torch
    import torch.nn as nn

    class BasicConv2d(nn.Module):
        def __init__(self, in_channels, out_channels, kernel_size):
            super().__init__()
            self.conv = nn.Conv2d(
                in_channels, out_channels, kernel_size,
                padding="same", bias=False
            )
            self.bn = nn.BatchNorm2d(out_channels)
            self.elu = nn.ELU(inplace=True)

        def forward(self, x):
            return self.elu(self.bn(self.conv(x)))

    class KeyNet(nn.Module):
        def __init__(self):
            super().__init__()
            nf = 20
            self.conv1 = BasicConv2d(1, nf, 5)
            self.conv2 = BasicConv2d(nf, nf, 3)
            self.pool1 = nn.MaxPool2d(2)
            self.dropout1 = nn.Dropout2d(p=0.5)
            self.conv3 = BasicConv2d(nf, 2 * nf, 3)
            self.conv4 = BasicConv2d(2 * nf, 2 * nf, 3)
            self.pool2 = nn.MaxPool2d(2)
            self.dropout2 = nn.Dropout2d(p=0.5)
            self.conv5 = BasicConv2d(2 * nf, 4 * nf, 3)
            self.conv6 = BasicConv2d(4 * nf, 4 * nf, 3)
            self.pool3 = nn.MaxPool2d(2)
            self.dropout3 = nn.Dropout2d(p=0.5)
            self.conv7 = BasicConv2d(4 * nf, 8 * nf, 3)
            self.dropout4 = nn.Dropout2d(p=0.5)
            self.conv8 = BasicConv2d(8 * nf, 8 * nf, 3)
            self.dropout5 = nn.Dropout2d(p=0.5)
            self.conv9 = BasicConv2d(8 * nf, 24, 1)
            self.global_avgpool = nn.AdaptiveAvgPool2d((1, 1))

        def forward(self, x):
            x = self.dropout1(self.pool1(self.conv2(self.conv1(x))))
            x = self.dropout2(self.pool2(self.conv4(self.conv3(x))))
            x = self.dropout3(self.pool3(self.conv6(self.conv5(x))))
            x = self.dropout4(self.conv7(x))
            x = self.dropout5(self.conv8(x))
            x = self.conv9(x)
            return torch.flatten(self.global_avgpool(x), 1)

    model_path = Path("/tmp/qmp3-keynet-cnn.pt")
    valid = False
    if model_path.exists():
        try:
            data = model_path.read_bytes()
            git_sha = hashlib.sha1(
                b"blob " + str(len(data)).encode("ascii") + b"\0" + data
            ).hexdigest()
            valid = git_sha == _KEYNET_GIT_BLOB_SHA1
        except OSError:
            valid = False
    if not valid:
        model_path.unlink(missing_ok=True)
        request = urllib.request.Request(
            _KEYNET_URL, headers={"User-Agent": "Qmp3-KeyAnalyzer/1.0"}
        )
        with urllib.request.urlopen(request, timeout=25) as response:
            data = response.read()
        git_sha = hashlib.sha1(
            b"blob " + str(len(data)).encode("ascii") + b"\0" + data
        ).hexdigest()
        if git_sha != _KEYNET_GIT_BLOB_SHA1:
            raise RuntimeError("KeyNet checkpoint checksum mismatch")
        model_path.write_bytes(data)

    torch.set_num_threads(2)
    model = KeyNet()
    state = torch.load(str(model_path), map_location="cpu", weights_only=True)
    model.load_state_dict(state, strict=True)
    model.eval()
    _KEYNET_MODEL = model
    logging.info("KEYNET_CNN loaded pretrained 24-class model; checkpoint verified")
    return _KEYNET_MODEL


def _key_analysis(sections: list[np.ndarray]) -> tuple[str, str, list[dict], str]:
    """Estimate key with Essentia HPCP/chroma and established tonal profiles.

    EDM/Beatport-derived profiles are emphasized for beat-oriented material;
    Temperley and Krumhansl provide independent classical-profile checks.
    Each profile votes once per excerpt, preventing a single profile family
    from dominating simply because it emits many correlated measurements.
    """
    audio = np.concatenate(sections).astype(np.float32) if sections else np.array([], dtype=np.float32)
    if len(audio) < int(8.0 * SR):
        return "не определена", "слишком короткий фрагмент для анализа тональности", [], ""

    # Analyze the whole track plus up to three evenly distributed excerpts.
    # This preserves global context while checking whether the tonic is stable.
    width = min(len(audio), int(30.0 * SR))
    if width == len(audio):
        excerpts = [audio]
    else:
        last = len(audio) - width
        starts = sorted(set((0, last // 2, last)))
        excerpts = [audio[pos:pos + width] for pos in starts]
    analysis_audio = [audio] + excerpts

    # These are documented Essentia Key profile types. EDMA is optimized for
    # electronic dance music; BRAW/BGATE are derived from Beatport material.
    profile_weights = {
        "edma": 0.40,
        "bgate": 0.175,
        "braw": 0.175,
        "temperley": 0.125,
        "krumhansl": 0.125,
    }

    try:
        profile_votes: dict[str, dict[str, float]] = {}
        diagnostics = []
        for profile, profile_weight in profile_weights.items():
            extractor = es.KeyExtractor(
                profileType=profile,
                averageDetuningCorrection=True,
                frameSize=4096,
                hopSize=2048,
                hpcpSize=36,
                maximumSpectralPeaks=60,
                maxFrequency=3500.0,
                windowType="hann",
            )
            counts: dict[str, int] = {}
            profile_results = []
            for excerpt_index, excerpt in enumerate(analysis_audio):
                key_note, scale, strength = extractor(excerpt.astype(np.float32))
                note = _key_name(str(key_note))
                mode = str(scale).lower()
                if mode not in ("major", "minor"):
                    continue
                canonical = f"{note} {mode}"
                counts[canonical] = counts.get(canonical, 0) + 1
                strength_value = float(strength)
                profile_results.append({
                    "excerpt": excerpt_index,
                    "key": canonical,
                    "strength": round(strength_value, 5),
                })

            if not counts:
                continue
            total = float(len(profile_results))
            profile_votes[profile] = {
                key: count / total for key, count in counts.items()
            }
            diagnostics.append({
                "profile": profile,
                "weight": profile_weight,
                "results": profile_results,
                "winner": max(counts, key=counts.get),
                "agreement": round(max(counts.values()) / total, 4),
            })

        if not profile_votes:
            return "не определена", "Essentia не смогла извлечь устойчивую хромаграмму", [], ""

        # Weighted, profile-balanced consensus across all 24 key/mode labels.
        combined: dict[str, float] = {}
        for profile, votes in profile_votes.items():
            weight = profile_weights[profile]
            for key, fraction in votes.items():
                combined[key] = combined.get(key, 0.0) + weight * fraction

        ranked = sorted(combined.items(), key=lambda item: item[1], reverse=True)
        winner, winner_score = ranked[0]
        second_score = ranked[1][1] if len(ranked) > 1 else 0.0
        margin = winner_score - second_score

        note, mode = winner.split()
        relative_note = PITCH_NAMES[
            (PITCH_NAMES.index(_key_name(note)) + (3 if mode == "minor" else 9)) % 12
        ]
        relative_mode = "major" if mode == "minor" else "minor"
        relative_key = f"{relative_note} {relative_mode}"

        diagnostics.append({
            "engine": "Essentia HPCP/Chroma multi-profile consensus",
            "profiles_used": list(profile_votes),
            "winner": winner,
            "score": round(float(winner_score), 5),
            "margin": round(float(margin), 5),
            "top3": [
                {"key": key, "score": round(float(score), 5)}
                for key, score in ranked[:3]
            ],
            "excerpt_count": len(analysis_audio),
        })
        logging.info(
            "KEY_ESSENTIA_HPCP winner=%s score=%.5f margin=%.5f profiles=%s top3=%s",
            winner, winner_score, margin, list(profile_votes), ranked[:3],
        )

        if len(profile_votes) < 4 or winner_score < 0.40 or margin < 0.10:
            confidence = "требуется проверка — профили не согласны по тональному центру"
        elif winner_score >= 0.65 and margin >= 0.22:
            confidence = "высокая — EDM/Beatport и классические профили согласны"
        else:
            confidence = "умеренная — большинство тональных профилей поддерживает результат"
        return winner, confidence, diagnostics, relative_key

    except Exception as exc:
        logging.exception("ESSENTIA_HPCP_KEY failed")
        return "не определена", f"ошибка анализа тональности: {type(exc).__name__}", [], ""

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
