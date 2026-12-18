"""Original Q.mp3 tonal-profile voter, retained only as a close-call tie-break."""
from __future__ import annotations
import logging
import numpy as np
import essentia.standard as es

SR = 44100
PITCH_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
ENHARMONIC = {
    "Db": "C#", "Eb": "D#", "Gb": "F#", "Ab": "G#", "Bb": "A#",
    "B#": "C", "E#": "F", "Cb": "B", "Fb": "E",
}


def _key_name(note: str) -> str:
    note = str(note).strip()
    return ENHARMONIC.get(note, note)


def profile_key(sections: list[np.ndarray]) -> tuple[str, str, list[dict], str]:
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

