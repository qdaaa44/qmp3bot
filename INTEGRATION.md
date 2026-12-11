# Интеграция Кьюды в Q.mp3 бот

## Файлы
1. Положи `kuda_pet.py` рядом с `bot.py`
2. Создай папку `kuda_images/` рядом с `bot.py` и положи туда все .jpg из архива

## Что добавить в bot.py

В начало файла (после импортов):
```python
from kuda_pet import (
    default_pet_state, apply_time_passed, do_action,
    ask_kuda, get_image_path, update_mood
)
```

Добавь эти обработчики (можно перед `def main()`):

```python
async def pet_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/pet — показать Кьюду"""
    state = context.user_data.setdefault("kuda", default_pet_state())
    state = apply_time_passed(state)
    state["mood"] = update_mood(state)
    context.user_data["kuda"] = state

    img = get_image_path(state["mood"])
    caption = (
        f"🐾 Кьюда\n"
        f"Голод: {state['hunger']:.0f}\n"
        f"Счастье: {state['happiness']:.0f}\n"
        f"Энергия: {state['energy']:.0f}"
    )
    if img and img.exists():
        with img.open("rb") as photo:
            await update.effective_message.reply_photo(photo=photo, caption=caption)
    else:
        await update.effective_message.reply_text(caption)


async def pet_action_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/feed /play /petme /smoke /sleep"""
    cmd = update.effective_message.text.split()[0].lstrip("/").lower()
    action_map = {
        "feed": "feed",
        "play": "play",
        "petme": "pet",
        "smoke": "smoke",
        "sleep": "sleep",
    }
    action = action_map.get(cmd)
    if not action:
        return

    state = context.user_data.setdefault("kuda", default_pet_state())
    state = apply_time_passed(state)
    state = do_action(state, action)
    context.user_data["kuda"] = state

    history = state.setdefault("history", [])
    prompt = {
        "feed": "Тебя покормили. Реакция.",
        "play": "С тобой поиграли. Реакция.",
        "pet": "Тебя погладили. Ты не очень любишь, но терпишь.",
        "smoke": "Тебе дали покурить. Ты доволен.",
        "sleep": "Тебя укладывают спать.",
    }[action]

    reply = await ask_kuda(prompt, state, history)
    history.extend([
        {"role": "user", "text": prompt},
        {"role": "model", "text": reply},
    ])
    state["history"] = history[-10:]

    img = get_image_path(state["mood"])
    if img and img.exists():
        with img.open("rb") as photo:
            await update.effective_message.reply_photo(photo=photo, caption=reply)
    else:
        await update.effective_message.reply_text(reply)


async def pet_chat(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Опционально: если пользователь пишет /kuda текст"""
    text = update.effective_message.text or ""
    if not text.lower().startswith("/kuda"):
        return
    user_msg = text[5:].strip() or "Привет"
    state = context.user_data.setdefault("kuda", default_pet_state())
    state = apply_time_passed(state)
    history = state.setdefault("history", [])
    reply = await ask_kuda(f"Пользователь сказал: «{user_msg}». Ответь как Кьюда.", state, history)
    history.extend([
        {"role": "user", "text": user_msg},
        {"role": "model", "text": reply},
    ])
    state["history"] = history[-10:]
    context.user_data["kuda"] = state
    await update.effective_message.reply_text(reply)
```

В `main()` добавь обработчики:
```python
app.add_handler(CommandHandler("pet", pet_command))
app.add_handler(CommandHandler(["feed", "play", "petme", "smoke", "sleep"], pet_action_command))
app.add_handler(CommandHandler("kuda", pet_chat))
```

## Команды в боте
- `/pet` — показать текущего Кьюду + статы
- `/feed` — покормить
- `/play` — поиграть
- `/petme` — погладить
- `/smoke` — дать покурить
- `/sleep` — уложить спать
- `/kuda привет` — поговорить с ним

Состояние хранится в `context.user_data["kuda"]` (на пользователя).  
Использует тот же `GEMINI_API_KEY`, что и основной чат.
