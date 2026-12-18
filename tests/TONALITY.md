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
