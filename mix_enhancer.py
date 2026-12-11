"""Conservative adaptive loudness preparation for Q.mp3.

Measures the complete stereo file, applies gain only as far as both the
Apple Music Sound Check reference and true-peak headroom allow, and avoids
blind compression/EQ that can damage an already mixed demo.
"""
from __future__ import annotations

import json
import math
import re
import subprocess
from pathlib import Path

MAX_OUTPUT_MB = 45
TARGET_LUFS = -16.0       # commonly reported Apple Music Sound Check reference
TARGET_TRUE_PEAK = -1.0   # dBTP safety ceiling for lossy encoding


def _run(command: list[str], timeout: int = 900) -> subprocess.CompletedProcess:
    return subprocess.run(
        command, check=True, capture_output=True, text=True, timeout=timeout
    )


def _last_loudnorm_stats(stderr: str) -> dict:
    blocks = re.findall(r'\{\s*"input_i".*?\}', stderr, flags=re.S)
    if not blocks:
        raise RuntimeError("FFmpeg не вернул измерения громкости.")
    try:
        return json.loads(blocks[-1])
    except json.JSONDecodeError as exc:
        raise RuntimeError("Не удалось прочитать измерения громкости.") from exc


def _measure(path: Path) -> dict:
    result = _run([
        "ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-vn",
        "-af", f"loudnorm=I={TARGET_LUFS}:TP={TARGET_TRUE_PEAK}:LRA=11:print_format=json",
        "-f", "null", "-",
    ])
    return _last_loudnorm_stats(result.stderr)


def _number(stats: dict, key: str) -> float:
    try:
        value = float(stats[key])
    except (KeyError, TypeError, ValueError) as exc:
        raise RuntimeError(f"Не удалось измерить параметр {key}.") from exc
    if not math.isfinite(value):
        raise RuntimeError("В демке слишком мало звука для надёжного измерения.")
    return value


def enhance_loud(input_path: str, output_path: str) -> dict[str, float | str]:
    """Apply safe adaptive gain; do not compress or EQ the stereo mix blindly."""
    source = Path(input_path)
    target = Path(output_path)
    if not source.is_file() or source.stat().st_size == 0:
        raise ValueError("Исходный аудиофайл пустой или не найден.")

    measured = _measure(source)
    input_lufs = _number(measured, "input_i")
    input_tp = _number(measured, "input_tp")

    # Desired gain to reach the reference loudness.
    loudness_gain = TARGET_LUFS - input_lufs
    # But never raise the measured true peak above the safety ceiling.
    peak_limited_gain = TARGET_TRUE_PEAK - input_tp
    applied_gain = min(loudness_gain, peak_limited_gain)
    # Do not attenuate a very quiet source just because it has unusual metadata.
    # The min() above only attenuates when the source is already louder than target.
    applied_gain = max(-24.0, min(36.0, applied_gain))

    # Gain-only processing preserves the original balance and dynamics. The
    # limiter is a final sample-peak guard, not a loudness-making compressor.
    filter_chain = (
        f"volume={applied_gain:.5f}dB:precision=double,"
        "alimiter=limit=0.891251:level=false:attack=5:release=80"
    )
    _run([
        "ffmpeg", "-y", "-hide_banner", "-nostats", "-i", str(source),
        "-vn", "-af", filter_chain, "-codec:a", "libmp3lame", "-b:a", "320k",
        "-ar", "44100", "-id3v2_version", "3", str(target),
    ])

    if not target.is_file() or target.stat().st_size == 0:
        raise RuntimeError("Обработанный MP3 не был создан.")
    if target.stat().st_size > MAX_OUTPUT_MB * 1024 * 1024:
        target.unlink(missing_ok=True)
        raise RuntimeError(
            f"Готовый файл превышает лимит Telegram ({MAX_OUTPUT_MB} МБ). "
            "Пришли более короткую демку или файл меньшего размера."
        )

    output_stats = _measure(target)
    output_lufs = _number(output_stats, "input_i")
    output_tp = _number(output_stats, "input_tp")

    return {
        "input_lufs": input_lufs,
        "input_true_peak": input_tp,
        "output_lufs": output_lufs,
        "output_true_peak": output_tp,
        "target_lufs": TARGET_LUFS,
        "target_true_peak": TARGET_TRUE_PEAK,
        "applied_gain_db": applied_gain,
        "output_size_mb": target.stat().st_size / (1024 * 1024),
        "note": "Цель достигнута" if abs(output_lufs - TARGET_LUFS) <= 1.0 else "Громкость ограничена запасом по пикам — динамика сохранена",
    }
