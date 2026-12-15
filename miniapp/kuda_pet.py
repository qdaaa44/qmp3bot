"""
Кьюда — ИИ-питомец для Telegram-бота Q.mp3
Использует тот же GEMINI_API_KEY, что и основной чат.
"""

import os
import random
import time
from pathlib import Path

from google import genai
from google.genai import types

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")

BASE_DIR = Path(__file__).resolve().parent
IMAGES_DIR = BASE_DIR / "kuda_images"

PET_SYSTEM_PROMPT = """Ты — Кьюда, пушистый вязаный вуду-плюш с пуговичными глазами, швами на лице, большой меховой шапкой, полосатым шарфом и сигаретой. На футболке написано «КЬЮДА».
Характер: немного грубый, саркастичный, любит курить, не любит, когда его слишком много гладят, но в глубине души ценит внимание.
Говоришь коротко (1-2 предложения максимум). Часто используешь действия в звёздочках (*пыхтит*, *смотрит*, *зевает*).
Отвечай от первого лица как Кьюда. Не выходи из роли. Общайся на русском.
"""

# Картинки по состоянию
IMAGE_MAP = {
    "idle": "idle.jpg",
    "neutral": "neutral.jpg",
    "happy": "happy.jpg",
    "angry": "angry.jpg",
    "sleep": "sleep.jpg",
    "walk": "walk.jpg",
    "jump": "jump.jpg",
    "closeup": "closeup.jpg",
}


def get_image_path(mood: str) -> Path | None:
    name = IMAGE_MAP.get(mood, "idle.jpg")
    path = IMAGES_DIR / name
    return path if path.exists() else None


def default_pet_state() -> dict:
    return {
        "hunger": 40,
        "happiness": 60,
        "energy": 70,
        "mood": "idle",
        "last_update": time.time(),
        "history": [],
    }


def apply_time_passed(state: dict) -> dict:
    hours = (time.time() - state.get("last_update", time.time())) / 3600
    state["hunger"] = min(100, state["hunger"] + hours * 6)
    state["happiness"] = max(0, state["happiness"] - hours * 3)
    state["energy"] = max(0, state["energy"] - hours * 4)
    state["last_update"] = time.time()
    return state


def update_mood(state: dict) -> str:
    if state["energy"] < 15:
        return "sleep"
    if state["happiness"] < 25 or state["hunger"] > 85:
        return "angry"
    if state["happiness"] > 80:
        return "happy"
    return "idle"


async def ask_kuda(user_text: str, state: dict, history: list) -> str:
    if not GEMINI_API_KEY:
        return random.choice([
            "*смотрит пуговицами*",
            "*пыхтит сигаретой*",
            "Чё надо?",
            "Скучно...",
        ])

    status = (
        f"Текущее состояние: голод {state['hunger']:.0f}, "
        f"счастье {state['happiness']:.0f}, энергия {state['energy']:.0f}, "
        f"настроение {state['mood']}."
    )

    contents = []
    for item in history[-8:]:
        contents.append(types.Content(
            role=item["role"],
            parts=[types.Part.from_text(text=item["text"])]
        ))
    contents.append(types.Content(
        role="user",
        parts=[types.Part.from_text(text=f"{status}\n\n{user_text}")]
    ))

    client = genai.Client(api_key=GEMINI_API_KEY)
    try:
        response = await client.aio.models.generate_content(
            model=GEMINI_MODEL,
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=PET_SYSTEM_PROMPT,
                max_output_tokens=180,
                temperature=0.85,
            ),
        )
        answer = (response.text or "").strip() or "*молчит*"
        return answer[:500]
    except Exception:
        return "*что-то пошло не так в голове*"
    finally:
        await client.aio.aclose()


def do_action(state: dict, action: str) -> dict:
    if action == "feed":
        state["hunger"] = max(0, state["hunger"] - 28)
        state["happiness"] = min(100, state["happiness"] + 7)
        state["mood"] = "happy"
    elif action == "play":
        state["happiness"] = min(100, state["happiness"] + 16)
        state["energy"] = max(0, state["energy"] - 12)
        state["mood"] = "happy"
    elif action == "pet":
        state["happiness"] = min(100, state["happiness"] + 9)
        state["mood"] = "happy"
    elif action == "smoke":
        state["happiness"] = min(100, state["happiness"] + 12)
        state["mood"] = "happy"
    elif action == "sleep":
        state["energy"] = min(100, state["energy"] + 40)
        state["mood"] = "sleep"
    state["mood"] = update_mood(state)
    return state
