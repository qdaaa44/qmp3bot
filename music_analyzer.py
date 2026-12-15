"""Q.mp3 multi-method BPM/key analyzer.

DSP creates measured tempo hypotheses. Gemini may adjudicate only between
those hypotheses after listening to the audio; it cannot invent a BPM.
Public analyze_audio() signature remains backward compatible.
"""
from __future__ import annotations
import subprocess
from pathlib import Path
import numpy as np
import librosa

KEY_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
MAJOR = np.array([6.35,2.23,3.48,2.33,4.38,4.09,2.52,5.19,2.39,3.66,2.29,2.88])
MINOR = np.array([6.33,2.68,3.52,5.38,2.60,3.53,2.54,4.75,3.98,2.69,3.34,3.17])
TEMPERLEY_MAJOR = np.array([5,2,3.5,2,4.5,4,2,4.5,2,3.5,1.5,2.5])
TEMPERLEY_MINOR = np.array([5,2.5,3.5,4.5,2.5,3.5,2,4,3,3.5,2,3.5])
SR = 22050
TEMPO_SR = 11025
HOP = 256


def _norm(v):
    v = np.asarray(v, dtype=np.float64).reshape(12)
    v = np.nan_to_num(v); v -= v.mean(); s = v.std()
    return v / s if s > 1e-8 else np.zeros(12)


def _key_estimate(y):
    """Krumhansl-Schmuckler key profile matching over a full-track STFT chroma.

    This follows the documented, browser-style BPM Finder approach as closely
    as possible from public information: FFT -> 12-bin pitch-class profile ->
    correlation against all 24 major/minor tonal templates. The site's private
    implementation is not published, so this is a compatible DSP approach,
    not a byte-for-byte copy.
    """
    if len(y) < SR * 8:
        return "не определена", "низкая — недостаточно гармонической информации"

    # Use the whole track, but cap the analysis rate and FFT frame count for
    # predictable runtime on longer files.
    max_samples = SR * 180
    if len(y) > max_samples:
        # Evenly spaced slices preserve intro, middle and ending while limiting CPU.
        width = SR * 60
        starts = [0, max(0, (len(y) - width) // 2), max(0, len(y) - width)]
        y = np.concatenate([y[s:s + width] for s in starts])

    # Remove percussion transients; key detection should be driven by pitched content.
    harmonic, _ = librosa.effects.hpss(y)
    if float(np.max(np.abs(harmonic))) < 1e-5:
        return "не определена", "низкая — мало гармонической информации"

    # 4096-point STFT, overlapping frames. This mirrors the common browser
    # chroma pipeline while remaining efficient in NumPy/librosa.
    n_fft = 4096
    hop = 2048
    spectrum = np.abs(librosa.stft(
        harmonic.astype(np.float32), n_fft=n_fft, hop_length=hop,
        window="hann", center=True
    )).astype(np.float32)
    freqs = librosa.fft_frequencies(sr=SR, n_fft=n_fft)
    valid = (freqs >= 65.0) & (freqs <= 2200.0)
    freqs = freqs[valid]
    spectrum = spectrum[valid, :]
    if spectrum.size == 0:
        return "не определена", "низкая — недостаточно гармонической информации"

    # Fold spectral energy into 12 equal-tempered pitch classes around A4=440 Hz.
    midi = 69.0 + 12.0 * np.log2(np.maximum(freqs, 1e-8) / 440.0)
    nearest = np.rint(midi)
    cents = midi - nearest
    # Gaussian weighting reduces leakage into neighbouring semitones.
    weights = np.exp(-0.5 * (cents / 0.22) ** 2).astype(np.float32)
    pitch_classes = (nearest.astype(np.int32) % 12)
    chroma = np.zeros(12, dtype=np.float64)
    weighted = spectrum * weights[:, None]
    for pc in range(12):
        mask = pitch_classes == pc
        if np.any(mask):
            chroma[pc] = float(np.sum(weighted[mask]))

    if not np.any(chroma > 0):
        return "не определена", "низкая — недостаточно гармонической информации"

    # Mild compression prevents a few loud resonances from dominating.
    chroma = np.log1p(chroma)
    chroma -= chroma.mean()
    norm = float(np.linalg.norm(chroma))
    if norm <= 1e-10:
        return "не определена", "низкая — гармония неоднозначна"
    chroma /= norm

    # Krumhansl-Kessler tonal profiles; compare all 24 rotated templates.
    ks_major = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09,
                         2.52, 5.19, 2.39, 3.66, 2.29, 2.88], dtype=np.float64)
    ks_minor = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53,
                         2.54, 4.75, 3.98, 2.69, 3.34, 3.17], dtype=np.float64)

    ranked = []
    for i, note in enumerate(KEY_NAMES):
        for mode, profile in (("major", ks_major), ("minor", ks_minor)):
            template = np.roll(profile, i)
            template = template - template.mean()
            template_norm = float(np.linalg.norm(template))
            score = float(np.dot(chroma, template / max(template_norm, 1e-10)))
            ranked.append(((note, mode), score))

    ranked.sort(key=lambda item: item[1], reverse=True)
    best, top = ranked[0]
    second, runner_up = ranked[1]
    margin = top - runner_up

    # Confidence is based on the separation from the runner-up, not a fake
    # probability. Relative major/minor ambiguity is explicitly conservative.
    relative = (
        (best[0], "minor") if best[1] == "major"
        else (best[0], "major")
    )
    relative_root_index = (KEY_NAMES.index(best[0]) + (9 if best[1] == "major" else 3)) % 12
    relative = (KEY_NAMES[relative_root_index], "minor" if best[1] == "major" else "major")
    relative_score = next((score for key, score in ranked if key == relative), -1.0)
    relative_gap = top - relative_score

    if margin >= 0.10 and relative_gap >= 0.08:
        confidence = "высокая"
    elif margin >= 0.045 and relative_gap >= 0.035:
        confidence = "средняя"
    else:
        confidence = "низкая — возможна относительная тональность"

    return f"{best[0]} {best[1]}", confidence

def _extract_peaks(env, sr, hop, method, max_peaks=8):
    if len(env) < 10 or float(np.max(env)) <= 1e-9: return []
    ac = librosa.autocorrelate(env.astype(np.float32), max_size=min(len(env)-1, 1800))
    fps=sr/hop; lo=max(1,int(round(fps*60/240))); hi=min(len(ac)-1,int(round(fps*60/45)))
    if hi<=lo: return []
    region=ac[lo:hi+1]; loc=librosa.util.localmax(region); inds=np.flatnonzero(loc)+lo
    if not len(inds): inds=np.array([int(np.argmax(region))+lo])
    inds=sorted(inds,key=lambda i:float(ac[i]),reverse=True)[:max_peaks]
    out=[]
    for idx in inds:
        bpm=60*fps/idx
        strength=float(ac[idx]/max(float(ac[0]),1e-9))
        if 45<=bpm<=240: out.append({"bpm":float(bpm),"strength":strength,"method":method})
    return out


def _tempo_analysis(y):
    """Fast consensus tempo estimate from several representative excerpts."""
    y2 = librosa.resample(y, orig_sr=SR, target_sr=TEMPO_SR)
    duration = len(y2) / TEMPO_SR
    # Three short excerpts catch changes between intro, groove and drop.
    width = min(20.0, duration)
    if duration > width + 3:
        starts = [0.0, max(0.0, (duration - width) * 0.5), max(0.0, duration - width)]
    else:
        starts = [0.0]
    candidates = []
    for si, start in enumerate(starts):
        a = int(start * TEMPO_SR)
        section = y2[a:min(len(y2), a + int(width * TEMPO_SR))]
        if len(section) < TEMPO_SR * 8:
            continue
        env = librosa.onset.onset_strength(
            y=section, sr=TEMPO_SR, hop_length=HOP, aggregate=np.mean
        )
        candidates.extend(_extract_peaks(env, TEMPO_SR, HOP, f"autocorr_part{si+1}", max_peaks=6))
        try:
            tempo, beats = librosa.beat.beat_track(
                onset_envelope=env, sr=TEMPO_SR, hop_length=HOP,
                trim=False, units="frames"
            )
            value = float(np.asarray(tempo).reshape(-1)[0])
            if 45 <= value <= 240 and len(beats) >= 4:
                candidates.append({
                    "bpm": value, "strength": min(1.0, len(beats) / 24),
                    "method": f"beat_track_part{si+1}"
                })
        except Exception:
            pass

    if not candidates:
        raise ValueError("Не удалось выделить устойчивую ритмическую сетку.")

    # Score explicit tempo candidates; harmonic alternatives are retained,
    # but a direct measured match gets a stronger vote to reduce octave errors.
    hypotheses = []
    for c in candidates:
        for factor in (0.5, 1.0, 2.0):
            value = c["bpm"] * factor
            if 55 <= value <= 200:
                hypotheses.append(value)

    scored = []
    for h in hypotheses:
        support = 0.0
        direct = 0.0
        for c in candidates:
            weight = max(0.05, min(1.0, c["strength"]))
            delta = abs(60.0 * np.log2(c["bpm"] / h))
            if delta < 1.8:
                direct += weight
                support += weight * np.exp(-0.5 * (delta / 1.2) ** 2)
            elif abs(delta - 60.0) < 1.8 or abs(delta + 60.0) < 1.8:
                support += weight * 0.22
        scored.append((support + direct * 0.8, h, direct))
    scored.sort(reverse=True)

    ranked = []
    for score, value, direct in scored:
        if all(abs(60 * np.log2(value / item["bpm"])) > 2.0 for item in ranked):
            ranked.append({
                "bpm": round(float(value), 2),
                "score": round(float(score), 3),
                "direct_votes": round(float(direct), 2)
            })
        if len(ranked) >= 3:
            break

    best = ranked[0]["bpm"]
    direct_support = ranked[0]["direct_votes"]
    spread = float(np.median([
        min(abs(60 * np.log2(c["bpm"] / best)),
            abs(60 * np.log2((c["bpm"] * 2) / best)),
            abs(60 * np.log2((c["bpm"] * 0.5) / best)))
        for c in candidates
    ]))
    methods = len({c["method"].split("_")[0] for c in candidates})
    confidence = (
        "высокая — фрагменты и методы согласны"
        if spread < 1.5 and direct_support >= 1.5 and methods >= 2
        else "средняя — возможен half-time/double-time"
        if spread < 3.5
        else "низкая — ритм неоднозначен"
    )
    return best, confidence, ranked, candidates

def analyze_audio_detailed(audio_path: str) -> dict:
    wav=Path(audio_path).with_suffix(".qmp3_analysis.wav")
    try:
        subprocess.run(["ffmpeg","-y","-i",str(audio_path),"-vn","-ac","1","-ar",str(SR),str(wav)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=120)
        y,_=librosa.load(str(wav),sr=SR,mono=True)
        if len(y)<SR*8: raise ValueError("Нужно хотя бы 8 секунд аудио для надёжного анализа.")
        y,_=librosa.effects.trim(y,top_db=45)
        if len(y)<SR*8: raise ValueError("После удаления тишины осталось слишком мало аудио.")
        bpm,bpm_conf,ranked,candidates=_tempo_analysis(y)
        key,key_conf=_key_estimate(y)
        return {"bpm":float(bpm),"key":key,"bpm_confidence":bpm_conf,"key_confidence":key_conf,"tempo_hypotheses":ranked,"candidate_count":len(candidates)}
    finally: wav.unlink(missing_ok=True)


def analyze_audio(audio_path: str):
    """Backward-compatible API: (BPM, key, confidence)."""
    d=analyze_audio_detailed(audio_path)
    return d["bpm"],d["key"],f"BPM: {d['bpm_confidence']}; тональность: {d['key_confidence']}"
