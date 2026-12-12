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
    # Use three separated excerpts so a long intro/outro cannot dominate.
    max_len = 65 * SR
    if len(y) > max_len:
        part = max_len // 3
        starts = np.linspace(0, len(y)-part, 3, dtype=int)
        y = np.concatenate([y[s:s+part] for s in starts])
    harmonic, _ = librosa.effects.hpss(y)
    if np.max(np.abs(harmonic)) < 1e-5:
        return "не определена", "низкая — мало гармонической информации"
    tuning = librosa.estimate_tuning(y=harmonic, sr=SR)
    reps = [
        librosa.feature.chroma_cqt(y=harmonic, sr=SR, tuning=tuning, fmin=librosa.note_to_hz("C2"), n_octaves=6, hop_length=1024),
        librosa.feature.chroma_cqt(y=harmonic, sr=SR, tuning=tuning, fmin=librosa.note_to_hz("C3"), n_octaves=5, hop_length=1024),
        librosa.feature.chroma_stft(y=harmonic, sr=SR, tuning=tuning, hop_length=1024),
    ]
    keys = [(n,m) for n in KEY_NAMES for m in ("major","minor")]
    all_scores = {k: [] for k in keys}; winners=[]
    for chroma in reps:
        # 15-second overlapping windows
        win = max(1, int(15 * chroma.shape[1] / max(len(harmonic)/SR, 1e-6)))
        starts = list(range(0, max(1, chroma.shape[1]-win+1), max(1,win//2)))
        starts.append(max(0,chroma.shape[1]-win))
        local={k:[] for k in keys}
        for s in sorted(set(starts)):
            v=_norm(np.mean(chroma[:,s:min(chroma.shape[1],s+win)],axis=1))
            scores={}
            for i,n in enumerate(KEY_NAMES):
                scores[(n,"major")] = (np.dot(v,_norm(np.roll(MAJOR,i)))+np.dot(v,_norm(np.roll(TEMPERLEY_MAJOR,i))))/24
                scores[(n,"minor")] = (np.dot(v,_norm(np.roll(MINOR,i)))+np.dot(v,_norm(np.roll(TEMPERLEY_MINOR,i))))/24
            for k,val in scores.items(): local[k].append(float(val)); all_scores[k].append(float(val))
        winners.append(max(((k,float(np.median(v))) for k,v in local.items()),key=lambda x:x[1])[0])
    agg={k:float(np.median(v)) for k,v in all_scores.items()}
    ranked=sorted(agg.items(),key=lambda x:x[1],reverse=True); best,score=ranked[0]
    margin=score-ranked[1][1]; agree=sum(k==best for k in winners)/len(winners)
    conf="высокая" if margin>=.075 and agree>=.67 else "средняя" if margin>=.035 and agree>=.33 else "низкая — гармония неоднозначна"
    return f"{best[0]} {best[1]}", conf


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
    # Tempo is measured from full mix and percussive stem, and from several
    # time windows. This reduces errors from intros, drops and melodic loops.
    y2=librosa.resample(y,orig_sr=SR,target_sr=TEMPO_SR)
    _, percussive=librosa.effects.hpss(y2)
    signals=[("full",y2),("percussive",percussive)]
    candidates=[]
    for label,sig in signals:
        duration=len(sig)/TEMPO_SR
        sections=[sig]
        if duration>24:
            width=min(24.0,duration/2)
            for start in (max(0,duration*.15),max(0,duration*.55)):
                a=int(start*TEMPO_SR); b=min(len(sig),a+int(width*TEMPO_SR))
                if b-a>TEMPO_SR*8: sections.append(sig[a:b])
        for si,section in enumerate(sections):
            env=librosa.onset.onset_strength(y=section,sr=TEMPO_SR,hop_length=HOP,aggregate=np.mean)
            tag=f"{label}_part{si+1}"
            candidates.extend(_extract_peaks(env,TEMPO_SR,HOP,"autocorr_"+tag))
            try:
                tempo,beats=librosa.beat.beat_track(onset_envelope=env,sr=TEMPO_SR,hop_length=HOP,trim=False,units="time")
                val=float(np.asarray(tempo).reshape(-1)[0])
                if 45<=val<=240:
                    candidates.append({"bpm":val,"strength":min(1.0,len(beats)/12),"method":"beat_track_"+tag})
            except Exception: pass
            try:
                plp=librosa.beat.plp(onset_envelope=env,sr=TEMPO_SR,hop_length=HOP)
                candidates.extend(_extract_peaks(plp,TEMPO_SR,HOP,"plp_"+tag,max_peaks=4))
            except Exception: pass
    if not candidates: raise ValueError("Не удалось выделить устойчивую ритмическую сетку.")
    # Cluster direct BPMs on a log scale; separately expose half/double-time
    # interpretations. Never average 70 and 140 into a meaningless 105.
    hypotheses=[]
    for c in candidates:
        for factor in (.5,1,2):
            h=c["bpm"]*factor
            if 55<=h<=200: hypotheses.append(h)
    scored=[]
    for h in hypotheses:
        vote=0.0; direct=0
        for c in candidates:
            d=min(abs(60*np.log2((c["bpm"]*f)/h)) for f in (.5,1,2))
            w=max(.08,min(1.0,c["strength"]))
            vote += w*np.exp(-.5*(d/2.0)**2)
            if abs(60*np.log2(c["bpm"]/h))<1.5: direct+=1
        scored.append((vote+direct*.015,h,direct))
    scored.sort(reverse=True)
    # Deduplicate near-identical hypotheses and keep top 3 for Gemini.
    ranked=[]
    for score,h,direct in scored:
        if all(abs(60*np.log2(h/x["bpm"]))>1.5 for x in ranked):
            ranked.append({"bpm":round(float(h),2),"score":round(float(score),3),"direct_votes":int(direct)})
        if len(ranked)==3: break
    best=ranked[0]["bpm"]
    spread=float(np.median([min(abs(60*np.log2((c["bpm"]*f)/best)) for f in (.5,1,2)) for c in candidates]))
    methods=len({c["method"].split("_")[0] for c in candidates})
    conf="высокая — методы и фрагменты согласны" if spread<1.5 and methods>=3 else "средняя — возможен half-time/double-time" if spread<3.5 else "низкая — ритм неоднозначен"
    return best,conf,ranked,candidates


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
