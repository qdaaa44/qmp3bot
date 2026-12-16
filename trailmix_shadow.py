"""Private shadow inference using the trail mix Rust analyzer.

The upstream project and bundled reranker are MIT OR Apache-2.0.
This module logs a second key estimate without changing the public answer.
"""
from __future__ import annotations

import json
import subprocess


def detect_trailmix(audio_path: str) -> tuple[str | None, dict]:
    """Run trailmix-cli and return its learned key plus diagnostic metadata."""
    result = subprocess.run(
        ["trailmix-cli", audio_path],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    payload = json.loads(result.stdout)
    key_data = payload.get("key") or {}
    selected = key_data.get("key")
    if not isinstance(selected, dict):
        raise ValueError("trail mix returned no global key")

    tonic = str(selected.get("tonic", ""))
    mode = str(selected.get("mode", "")).lower()
    tonic_names = {
        "CSharp": "C#", "DSharp": "D#", "FSharp": "F#",
        "GSharp": "G#", "ASharp": "A#",
    }
    tonic = tonic_names.get(tonic, tonic)
    if not tonic or mode not in ("major", "minor"):
        raise ValueError(f"Unexpected trail mix key payload: {selected}")

    key = f"{tonic} {mode}"
    dsp_key = key_data.get("dsp_key")
    if isinstance(dsp_key, dict):
        dsp_tonic = tonic_names.get(str(dsp_key.get("tonic", "")), str(dsp_key.get("tonic", "")))
        dsp_mode = str(dsp_key.get("mode", "")).lower()
        dsp_key = f"{dsp_tonic} {dsp_mode}" if dsp_tonic and dsp_mode else None

    details = {
        "estimator": key_data.get("estimator"),
        "confidence": round(float(key_data.get("confidence", 0.0)), 4),
        "dsp_key": dsp_key,
        "multi_key": bool(key_data.get("multi_key", False)),
        "segments": [
            {
                "start": round(float(item.get("start_seconds", 0.0)), 1),
                "end": round(float(item.get("end_seconds", 0.0)), 1),
                "key": str(item.get("key", {})),
            }
            for item in (key_data.get("segments") or [])[:8]
        ],
    }
    return key, details
