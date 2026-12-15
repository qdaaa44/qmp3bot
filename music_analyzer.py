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
    """Fast, multi-window key estimate using harmonic chroma from two methods."""
    # A bounded, representative sample avoids spending time on long intros/outros.
    duration = len(y) / SR
    if duration > 48:
        width = 24 * SR
        starts = [int(duration * p) for p in (0.18, 0.52)]
        chunks = [y[s:min(len(y), s + width)] for s in starts]
        y = np.concatenate([c for c in chunks if len(c) >= 8 * SR])
    harmonic, _ = librosa.effects.hpss(y)
    if np.max(np.abs(harmonic)) < 1e-5:
        return "не определена", "низкая — мало гармонической информации"

    # One CQT + one STFT chroma pass. Larger hop reduces CPU without
    # materially affecting key estimation.
    tuning = librosa.estimate_tuning(y=harmonic, sr=SR)
    chroma_cqt = librosa.feature.chroma_cqt(
        y=harmonic, sr=SR, tuning=tuning,
        fmin=librosa.note_to_hz("C2"), n_octaves=6, hop_length=2048
    )
    chroma_stft = librosa.feature.chroma_stft(
        y=harmonic, sr=SR, tuning=tuning, hop_length=2048
    )
    keys = [(n, m) for n in KEY_NAMES for m in ("major", "minor")]
    scores = {k: [] for k in keys}
    # Evaluate overlapping 12-second windows; median makes the result robust
    # to a short intro, fill, or a single chord.
    win = max(1, int(round(12 * SR / 2048)))
    starts = list(range(0, max(1, chroma_cqt.shape[1] - win + 1), max(1, win // 2)))
    starts.append(max(0, chroma_cqt.shape[1] - win))
    winners = []
    for s in sorted(set(starts)):
        e = min(chroma_cqt.shape[1], s + win)
        a = _norm(np.mean(chroma_cqt[:, s:e], axis=1))
        b = _norm(np.mean(chroma_stft[:, s:e], axis=1))
        v = _norm(0.65 * a + 0.35 * b)
        local = {}
        for i, n in enumerate(KEY_NAMES):
            local[(n, "major")] = (
                np.dot(v, _norm(np.roll(MAJOR, i))) * 0.6
                + np.dot(v, _norm(np.roll(TEMPERLEY_MAJOR, i))) * 0.4
            )
            local[(n, "minor")] = (
                np.dot(v, _norm(np.roll(MINOR, i))) * 0.6
                + np.dot(v, _norm(np.roll(TEMPERLEY_MINOR, i))) * 0.4
            )
        for k, value in local.items():
            scores[k].append(float(value))
        winners.append(max(local.items(), key=lambda item: item[1])[0])

    ranked = sorted(
        ((k, float(np.median(v))) for k, v in scores.items() if v),
        key=lambda item: item[1], reverse=True
    )
    if not ranked:
        return "не определена", "низкая — недостаточно гармонической информации"
    best, top = ranked[0]
    margin = top - ranked[1][1]
    agreement = sum(k == best for k in winners) / max(1, len(winners))
    confidence = (
        "высокая" if margin >= 0.12 and agreement >= 0.70
        else "средняя" if margin >= 0.055 and agreement >= 0.40
        else "низкая — гармония неоднозначна"
    )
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
