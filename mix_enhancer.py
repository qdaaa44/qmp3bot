"""LOUD demo enhancer for Q.mp3. Uses FFmpeg only; no paid AI/API required."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

MAX_OUTPUT_MB = 45


def _run(command: list[str], timeout: int = 900) -> subprocess.CompletedProcess:
    return subprocess.run(
        command, check=True, capture_output=True, text=True, timeout=timeout
    )


def _last_loudnorm_stats(stderr: str) -> dict:
    """Extract the final loudnorm JSON block from FFmpeg diagnostics."""
    blocks = re.findall(r"\{\s*\"input_i\".*?\}", stderr, flags=re.S)
    if not blocks:
        raise RuntimeError("FFmpeg не вернул измерения громкости.")
    try:
        return json.loads(blocks[-1])
    except json.JSONDecodeError as exc:
        raise RuntimeError("Не удалось прочитать измерения громкости.") from exc


def enhance_loud(input_path: str, output_path: str) -> dict[str, float | str]:
    """Create a louder, controlled MP3 demo and return loudness report."""
    source = Path(input_path)
    target = Path(output_path)
    if not source.is_file() or source.stat().st_size == 0:
        raise ValueError("Исходный аудиофайл пустой или не найден.")

    # Gentle peak control first, then a two-pass loudness stage.
    pre_chain = (
        "highpass=f=28: p=2,"
        "acompressor=threshold=0.125:ratio=2.0:attack=18:release=140:"
        "makeup=1.25:knee=2.5:link=average"
    )
    first_pass = _run([
        "ffmpeg", "-hide_banner", "-nostats", "-i", str(source), "-vn",
        "-af", pre_chain + ",loudnorm=I=-10:TP=-1.0:LRA=8:print_format=json",
        "-f", "null", "-",
    ])
    measured = _last_loudnorm_stats(first_pass.stderr)

    second_filter = (
        pre_chain + ",loudnorm=I=-10:TP=-1.0:LRA=8:"
        f"measured_I={measured['input_i']}:"
        f"measured_TP={measured['input_tp']}:"
        f"measured_LRA={measured['input_lra']}:"
        f"measured_thresh={measured['input_thresh']}:"
        f"offset={measured['target_offset']}:linear=true:print_format=summary"
    )
    _run([
        "ffmpeg", "-y", "-hide_banner", "-nostats", "-i", str(source),
        "-vn", "-af", second_filter, "-codec:a", "libmp3lame", "-b:a", "320k",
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

    try:
        input_lufs = float(measured.get("input_i", "nan"))
    except (TypeError, ValueError):
        input_lufs = float("nan")
    try:
        input_peak = float(measured.get("input_tp", "nan"))
    except (TypeError, ValueError):
        input_peak = float("nan")

    return {
        "input_lufs": input_lufs,
        "input_true_peak": input_peak,
        "target_lufs": -10.0,
        "target_true_peak": -1.0,
        "output_size_mb": target.stat().st_size / (1024 * 1024),
    }
