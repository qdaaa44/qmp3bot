"""Private shadow inference using the trail mix Rust analyzer.

The upstream JSON schema is Analysis { beat, key: KeyAnalysis, waveform }.
This adapter records the real KeyAnalysis fields without changing the public answer.
"""
from __future__ import annotations

import json
import subprocess


PITCH_CLASSES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")


def _format_key(value) -> str | None:
    if not isinstance(value, dict):
        return None
    tonic = str(value.get("tonic", "")).strip()
    mode = str(value.get("mode", "")).strip().lower()
    if not tonic or mode not in ("major", "minor"):
        return None
    return f"{tonic} {mode}"


def detect_trailmix(audio_path: str) -> tuple[str | None, dict]:
    """Run trailmix-cli and return its global key plus real schema diagnostics."""
    result = subprocess.run(
        ["trailmix-cli", audio_path],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    payload = json.loads(result.stdout)
    key_data = payload.get("key") or {}
    selected = _format_key(key_data.get("key"))
    if selected is None:
        raise ValueError(f"Trail Mix returned no valid global key: {key_data.get('key')!r}")

    chroma = key_data.get("chroma") or []
    chroma_top = []
    if isinstance(chroma, list) and len(chroma) == 12:
        chroma_top = [
            {"pitch": PITCH_CLASSES[index], "value": round(float(chroma[index]), 5)}
            for index in sorted(range(12), key=lambda i: float(chroma[i]), reverse=True)[:6]
        ]

    segments = []
    for item in (key_data.get("segments") or [])[:12]:
        if not isinstance(item, dict):
            continue
        segments.append({
            "start": round(float(item.get("start_seconds", 0.0)), 1),
            "end": round(float(item.get("end_seconds", 0.0)), 1),
            "key": _format_key(item.get("key")),
            "confidence": round(float(item.get("confidence", 0.0)), 4),
        })

    details = {
        "schema_version": key_data.get("version"),
        "confidence": round(float(key_data.get("confidence", 0.0)), 4),
        "multi_key": bool(key_data.get("multi_key", False)),
        "alternate_key": _format_key(key_data.get("alternate_key")),
        "alternate_coverage": round(float(key_data.get("alternate_coverage", 0.0)), 4),
        "chroma_top": chroma_top,
        "segments": segments,
        "duration_seconds": round(float(payload.get("duration_seconds", 0.0)), 2),
    }
    return selected, details
