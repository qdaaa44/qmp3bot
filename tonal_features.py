"""Small, local tonal feature extractor for Q.mp3. No inference service is called."""
from __future__ import annotations

import numpy as np
from scipy import fft, signal

PITCHES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
KEYS = tuple(f"{note} {mode}" for mode in ("major", "minor") for note in PITCHES)
_SR = 11025
_N = 8192
_HOP = 1024
_HANN = np.hanning(_N).astype(np.float32)
# Pitch inventories, chord qualities and Krumhansl-Kessler probe-tone profiles.
_KK = np.array([[6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88],
                [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]])
_TEMPERLEY = np.array([[5, 2, 3.5, 2, 4.5, 4, 2, 4.5, 2, 3.5, 1.5, 4],
                       [5, 2, 3.5, 4.5, 2, 4, 2, 4.5, 3.5, 2, 1.5, 4]])
_SCALE = np.zeros((2,12),dtype=np.float32)
_SCALE[0,[0,2,4,5,7,9,11]]=1
_SCALE[1,[0,2,3,5,7,8,10]]=1
# Dominant V in minor still routinely uses a raised leading note.
_SCALE[1,11]=.55
_TRIAD = np.zeros((2,12),dtype=np.float32)
_TRIAD[0,[0,4,7]]=[1,.87,.77]
_TRIAD[1,[0,3,7]]=[1,.87,.77]


def _rotate(profiles):
    return np.asarray([np.roll(profiles[mode], root) for mode in range(2) for root in range(12)])


def _unit(a):
    a=a-np.mean(a,axis=-1,keepdims=True)
    return a/np.maximum(np.linalg.norm(a,axis=-1,keepdims=True),1e-8)


_KK_ROWS = _unit(_rotate(_KK))
_TEMPERLEY_ROWS = _unit(_rotate(_TEMPERLEY))
_SCALE_ROWS = _rotate(_SCALE)
_CHORD_ROWS = _rotate(_TRIAD)
_ROOTS = np.tile(np.arange(12),2)
_THIRDS = np.array([4]*12+[3]*12)
_OTHER_THIRDS = 7-_THIRDS
_DOM = (_ROOTS+7)%12


def windows(audio: np.ndarray, sr: int, maximum_seconds: float=15.0) -> list[np.ndarray]:
    """Sample three non-overlapping parts, preserving audio boundaries and context."""
    width=min(audio.size,int(maximum_seconds*sr))
    if not width:return []
    if audio.size<width*1.6:return [audio[:min(audio.size,int(sr*(maximum_seconds+4)))]]
    count=min(3,audio.size//width)
    starts=np.rint(np.linspace(min((audio.size-width*count)//2,int(5*sr)),
        audio.size-width-min((audio.size-width*count)//2,int(5*sr)),count)).astype(int)
    return [audio[i:i+width] for i in starts]


def _hist(pitches: np.ndarray, weights: np.ndarray, count: int, frames: np.ndarray) -> np.ndarray:
    return np.bincount(frames*12+pitches,weights=weights,minlength=count*12).reshape(count,12)


def _row_share(x):
    return x/np.maximum(x.sum(axis=-1,keepdims=True),1e-9)


def _segment(audio: np.ndarray, sr: int):
    audio=signal.resample_poly(audio, _SR, sr).astype(np.float32,copy=False)
    if audio.size<_N:audio=np.pad(audio,(0,_N-audio.size))
    chunks=np.lib.stride_tricks.sliding_window_view(audio,_N)[::_HOP]
    mag=np.abs(fft.rfft(chunks*_HANN,axis=1))
    # Spectral peaks, with sub-bin interpolation; broad drum energy gets no votes.
    peak=(mag[:,1:-1]>mag[:,:-2]) & (mag[:,1:-1]>=mag[:,2:])
    peak[:,:22]=False
    peak[:,3400:]=False
    peak &= mag[:,1:-1] > np.maximum(.020*mag.max(axis=1,keepdims=True),.009)
    row,bb=np.nonzero(peak)
    b=bb+1
    if not b.size:return None
    l=np.log(np.maximum(1e-9,mag[row,b-1])); m=np.log(np.maximum(1e-9,mag[row,b])); r=np.log(np.maximum(1e-9,mag[row,b+1]))
    bin_=b+np.clip(.5*(l-r)/np.minimum(l-2*m+r,-1e-8),-.5,.5)
    freq=bin_*(_SR/_N)
    midi=69+12*np.log2(freq/440)
    norm_mag=mag[row,b]/np.maximum(.01,mag.max(axis=1)[row])
    stable=(freq>=72)&(freq<=2400)
    # A quiet, detuned transient is not a reliable global tuning reference.
    phase=np.sum(np.exp(2j*np.pi*midi[stable])*norm_mag[stable]**.66)
    tuning=np.angle(phase)/(2*np.pi) if abs(phase)>.05 else 0
    pitched=midi-tuning
    integer=np.rint(pitched)
    # Off-pitch peaks (noise, unstable kick transients) have little weight.
    hit=np.maximum(0.,1-np.abs(pitched-integer)*1.8)**1.85
    pc=integer.astype(int)%12
    # Discount an overtone if a lower fundamental is strong in the same frame.
    sub=np.minimum(np.rint(bin_/2).astype(int),mag.shape[1]-1)
    sub2=np.minimum(np.rint(bin_/3).astype(int),mag.shape[1]-1)
    harmonic=np.maximum(mag[row,sub]*.65,mag[row,sub2]*.86)
    partial_gain=np.clip(mag[row,b]/(harmonic+1e-6),.21,1)
    tonal=norm_mag**.68*hit*partial_gain
    # Bass is separate evidence: compressed enough that one loud 808 doesn't erase the chords.
    bass_mask=(freq>=30)&(freq<225)
    bass_w=norm_mag**.86*hit*(np.maximum(45,freq)/80)**(-.25)*bass_mask*partial_gain
    broad_w=tonal*(freq>=53)*(np.maximum(95,freq)/350)**(-.11)
    chroma=_hist(pc,broad_w,len(chunks),row)
    low=_hist(pc,bass_w,len(chunks),row)
    rms=np.sqrt(np.mean(chunks*chunks,axis=1))
    use=(rms>max(.00008,float(rms.max())*.055)) & (chroma.max(axis=1)>.065)
    if use.sum()<8:return None
    v=_row_share(chroma[use]); bass=_row_share(low[use])
    # Pool spectral evidence across time. Bass and treble votes are capped per frame.
    top=v.mean(axis=0); lowmean=bass.mean(axis=0)
    peak_note=np.bincount(np.argmax(v,axis=1),minlength=12)/len(v)
    raw=v@_CHORD_ROWS.T + .12*bass[:,_ROOTS] - .14*v[:,(_ROOTS+_OTHER_THIRDS)%12]
    # Smooth quick note changes before treating them as whole chord changes.
    raw=signal.convolve(raw,np.ones((5,1))*.2,mode="same")
    # A chord vote only has a mode if a third is actually audible.
    strength=np.maximum(0.,raw.max(axis=1)-np.quantile(raw,.65,axis=1))
    top_chords=np.argmax(raw,axis=1)
    chords=np.bincount(top_chords,weights=strength,minlength=24)
    chords/=max(chords.sum(),1e-9)
    # Count changes with a direct dominant-to-tonic arrival instead of treating every frame as a cadence.
    roots=top_chords%12
    switches=(roots[1:]!=roots[:-1])
    cadence=np.bincount(roots[1:][switches & ((roots[:-1]-roots[1:])%12==7)],
                        minlength=12)
    cadence=cadence/max(cadence.sum(),1)
    energy=np.mean(np.sort(v,axis=1)[:,-3:].sum(axis=1))
    band=mag[use,34:1600]+1e-8
    flatness=float(np.median(np.exp(np.log(band).mean(axis=1))/band.mean(axis=1)))
    tail=max(8,min(len(v)//4,19))
    end=(v[-tail:].mean(axis=0)@_CHORD_ROWS.T +
         .52*bass[-tail:,_ROOTS].mean(axis=0))
    head=(v[:tail].mean(axis=0)@_CHORD_ROWS.T +
          .40*bass[:tail,_ROOTS].mean(axis=0))
    return top,lowmean,peak_note,chords,cadence,energy,float(np.max(strength)),end,head,flatness


def describe(audio: np.ndarray, sr: int):
    parts=[p for section in windows(audio,sr) if (p:=_segment(section,sr)) is not None]
    if not parts:return None,None
    treble,bass,peaks,chords,resolve=(
      np.mean([p[i] for p in parts],axis=0) for i in range(5))
    treble_s=_unit(treble)
    exact_third=treble[(_ROOTS+_THIRDS)%12]-treble[(_ROOTS+_OTHER_THIRDS)%12]
    feature=np.column_stack((
        _KK_ROWS@treble_s,
        _TEMPERLEY_ROWS@treble_s,
        _SCALE_ROWS@treble,
        bass[_ROOTS],
        treble[_ROOTS],
        peaks[_ROOTS],
        chords,
        chords[:12][_DOM],
        exact_third,
        resolve[_ROOTS],
        parts[-1][7] if audio.size<=sr*20 else np.mean([p[7] for p in parts],axis=0),
        parts[0][8] if audio.size<=sr*20 else np.mean([p[8] for p in parts],axis=0),
    ))
    stats={"sections":len(parts),"chroma_focus":float(np.mean([p[5] for p in parts])),
           "tonic_contrast":float(np.ptp(treble)), "strongest_chord":float(max(p[6] for p in parts)),
           "spectral_flatness":float(np.mean([p[9] for p in parts])),
           "audible_notes":int(np.count_nonzero(treble > max(.023,.16*np.max(treble))))}
    return feature,stats
