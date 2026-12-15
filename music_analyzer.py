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
    """Fast 12-bin chroma key estimate from representative track sections.

    Avoids full-track HPSS: that decomposition was a major CPU bottleneck.
    Three short sections retain intro/middle/outro coverage while keeping the
    spectral workload bounded. Krumhansl-Kessler profiles still score all 24 keys.
    """
    if len(y) < SR * 8:
        return "не определена", "низкая — недостаточно гармонической информации"

    # Analyze up to 3 x 14 seconds instead of decomposing the entire recording.
    width = min(SR * 14, len(y))
    if len(y) > width + SR * 2:
        starts = [0, max(0, (len(y) - width) // 2), max(0, len(y) - width)]
    else:
        starts = [0]
    sections = [y[a:a + width] for a in starts]
    section_chroma = []

    n_fft = 4096
    hop = 2048
    freqs = librosa.fft_frequencies(sr=SR, n_fft=n_fft)
    valid = (freqs >= 65.0) & (freqs <= 2200.0)
    freqs = freqs[valid]
    midi = 69.0 + 12.0 * np.log2(np.maximum(freqs, 1e-8) / 440.0)
    nearest = np.rint(midi)
    cents = midi - nearest
    weights = np.exp(-0.5 * (cents / 0.22) ** 2).astype(np.float32)
    pitch_classes = nearest.astype(np.int32) % 12

    for section in sections:
        # Direct STFT is substantially cheaper than HPSS + STFT. Percussion
        # leakage is controlled by averaging several musical sections.
        spectrum = np.abs(librosa.stft(
            section.astype(np.float32), n_fft=n_fft, hop_length=hop,
            window="hann", center=True
        )).astype(np.float32)[valid, :]
        weighted = spectrum * weights[:, None]
        chroma_part = np.zeros(12, dtype=np.float64)
        for pc in range(12):
            mask = pitch_classes == pc
            if np.any(mask):
                chroma_part[pc] = float(np.sum(weighted[mask]))
        if np.any(chroma_part > 0):
            section_chroma.append(chroma_part / max(float(chroma_part.sum()), 1e-10))

    if not section_chroma:
        return "не определена", "низкая — недостаточно гармонической информации"

    # Equal-weight sections prevent a loud chorus from hiding the tonal center.
    chroma = np.mean(section_chroma, axis=0)
    chroma = np.log1p(chroma * 1000.0)
    chroma -= chroma.mean()
    norm = float(np.linalg.norm(chroma))
    if norm <= 1e-10:
        return "не определена", "низкая — гармония неоднозначна"
    chroma /= norm

    ks_major = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09,
                         2.52, 5.19, 2.39, 3.66, 2.29, 2.88], dtype=np.float64)
    ks_minor = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53,
                         2.54, 4.75, 3.98, 2.69, 3.34, 3.17], dtype=np.float64)

    ranked = []
    for i, note in enumerate(KEY_NAMES):
        for mode, profile in (("major", ks_major), ("minor", ks_minor)):
            template = np.roll(profile, i)
            template -= template.mean()
            score = float(np.dot(chroma, template / max(float(np.linalg.norm(template)), 1e-10)))
            ranked.append(((note, mode), score))

    ranked.sort(key=lambda item: item[1], reverse=True)
    best, top = ranked[0]
    runner_up = ranked[1][1]
    margin = top - runner_up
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
    """Fast consensus tempo estimate; resample only the excerpts being analyzed."""
    duration = len(y) / SR
    width = min(20.0, duration)
    if duration > width + 3:
        starts = [0.0, max(0.0, (duration - width) * 0.5), max(0.0, duration - width)]
    else:
        starts = [0.0]

    candidates = []
    for si, start in enumerate(starts):
        a = int(start * SR)
        section = y[a:min(len(y), a + int(width * SR))]
        if len(section) < SR * 8:
            continue
        # Resampling the whole song was wasteful; only the selected 20s windows
        # are needed for tempo estimation.
        section = librosa.resample(section, orig_sr=SR, target_sr=TEMPO_SR)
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
            elif abs(delta - 60.0) < 1.8:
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
