# Key-estimation checks

Run `python -m unittest discover -s tests -v` from the repository root.
With the two build-pinned checkpoints installed, the integration check uses
real FFmpeg decoding and the production key model. Only the Telegram transport
and the video download are mocked. BPM code and Mini App assets are unchanged.

Validation compared the prior HPCP-profile voter and the new detector on the
same labeled recordings. A hit means an exact tonic **and** mode (enharmonic
names are equivalent); a relative-key suggestion is not counted as a hit.

| Paired sample | Tracks | Previous exact | Updated exact |
| --- | ---: | ---: | ---: |
| [GiantSteps](https://github.com/GiantSteps/giantsteps-key-dataset), held back from local parameter selection | 75 | 34 | 37 |
| [FMAK](https://github.com/stellaywong/fma_keys), FMA Small and Medium, usable clips | 105 | 51 | 56 |
| Hip-Hop within the FMAK sample | 37 | 12 | 15 |
| GiantSteps and FMAK combined (not double-counting Hip-Hop) | 180 | 85 | 93 |

These are sample results, not a population-wide accuracy claim. The sample
includes excerpts which may not have the same local key as the complete song.
No FMA or GiantSteps audio is committed to this repository. Validation also
exercised three generated beat families transposed through all 24 keys
(60/72 exact), silence, broadband noise, and a single sustained pitch.

## Parallel-mode fallback check

The old profile tiebreak no longer reverses the mode of the same tonic
when fused network and DSP scores exist. Its tonic tiebreak and the
DSP-only fallback are unchanged. During analysis of WavGrind Crown's
"Edition", the fused score ranked B minor first, but the old profile
overturned it to B major. The original WAV now returns B minor, consistent
with the source MIDI. The two Telegram handler paths were exercised with
the real WAV decoder and models; transport and downloading were mocked.

| Labeled audio | Previous exact | Updated exact |
| --- | ---: | ---: |
| FMAK hip-hop (110) | 68 | 69 |
| NDA loops (36) | 23 | 23 |
| Hit Bakerz producer-labeled beats (26) | 15 | 16 |
| Other clips with source MIDI, excluding Edition (24) | 18 | 18 |

These counts compare the first answer to the published annotations;
some source filenames disagree with their MIDI, and Edition is a
regression case, not an independent scored sample. No new audio,
checkpoints, dependencies, BPM logic, or Mini App assets are shipped.

## Adjacent major keys

When two major keys a fifth apart have a narrow fused score gap, verify the
one scale note that distinguishes each key in three separated bass sections
before preferring the runner-up. Do not override a wider gap, a different
mode, or a result supported by fewer than three sections. The audio is still
analyzed without reading its filename, ID3 tags, or supplied labels.

A privately supplied regression moved from G major to C major, as did the
corresponding label after each of four pitch transpositions. The correction
did not change any first answer on 92 GiantSteps clips (72/92 exact) or 34
Freesound excerpts (16/34 exact). The incident and its transpositions are
not independent evidence of a broad accuracy gain. No audio is included.
