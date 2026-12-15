"""Gemini interpretation layer for Q.mp3 audio measurements.

DSP/Librosa remain responsible for numeric BPM/key estimates. Gemini receives
those measurements and audio loudness metrics and turns them into concise,
non-fabricated musical guidance; it does not invent or overwrite measurements.
"""
from __future__ import annotations

import os
import logging

log = logging.getLogger("qmp3.music_ai")


def music_ai_commentary(bpm: float, key: str, confidence: str) -> str | None:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        return None

    model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    prompt = (
        "Ты музыкальный аналитик Q.mp3. Ниже приведены результаты DSP-анализа. "
        "Не меняй числовые значения, не выдавай предположения за факты и не утверждай, "
        "что прослушал аудио: тебе доступны только измерения. Объясни кратко, что они "
        "значат для битмейкера: возможное ощущение темпа, гармоническую применимость "
        "тональности и что стоит проверить на слух. Если уверенность низкая, прямо "
        "скажи об этом. Максимум 3 коротких предложения, русский язык.\n\n"
        f"BPM: {bpm:.1f}\nТональность: {key}\nУверенность DSP: {confidence}"
    )
    client = None
    try:
        from google import genai
        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(model=model, contents=prompt)
        answer = (getattr(response, "text", None) or "").strip()
        return answer[:900] if answer else None
    except Exception:
        log.exception("Gemini music commentary failed")
        return None
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass
