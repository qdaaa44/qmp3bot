# Кьюда для бота Q.mp3

Это не отдельное приложение. Это папка, которую кладёшь в тот же репозиторий, откуда Railway уже запускает бота. Старые команды не заменяются.

## Что положить в репозиторий

Рядом с `bot.py`:

- `kuda_web.py`
- папка `miniapp/` (страница и картинки)

## Что добавить в bot.py

В начало файла, к остальным импортам:

```python
from kuda_web import kuda_button, start_kuda_server
```

В `main_menu_keyboard()` добавь кнопку, не удаляя существующие:

```python
def main_menu_keyboard():
    rows = [
        [InlineKeyboardButton("🎧 Скачать музыку", callback_data="menu:download")],
        [InlineKeyboardButton("🎛️ Анализировать бит", callback_data="menu:analyze")],
        [InlineKeyboardButton("🔥 Улучшить демку (LOUD)", callback_data="menu:loud")],
        [InlineKeyboardButton("⚙️ Качество MP3", callback_data="menu:quality"),
         InlineKeyboardButton("❓ Помощь", callback_data="menu:help")],
    ]
    button = kuda_button()
    if button:
        rows.append([button])
    return InlineKeyboardMarkup(rows)
```

В `main()`, до `app.run_polling(...)`:

```python
start_kuda_server()
```

Больше ничего в обработчиках менять не нужно. `/start`, `/help`, `/quality`, `/loud`, `/cancel`, `/resetai`, ссылки YouTube и анализ файлов остаются как были.

## После пуша в GitHub

Railway должен отдать наружу тот же сервис по HTTPS. Если домен сам не подставился, в Variables добавь:

`MINIAPP_URL` = публичный https-адрес сервиса, со слэшем на конце не обязательно.

`GEMINI_API_KEY` уже должен стоять: Кьюда говорит через него и тем же смыслом, что ИИ бота. Темы те же: биты, BPM, тональность, сведение, меню бота. Файлы и ссылки он не обрабатывает сам, а отправляет в эти задачи.

В боте появится кнопка «Кьюда». Она открывает питомца внутри Telegram.
