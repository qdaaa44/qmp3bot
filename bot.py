import asyncio
import logging
import os
import re
import tempfile
from pathlib import Path
from urllib.parse import urlparse

import yt_dlp
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatAction
from telegram.ext import (
    Application, CallbackQueryHandler, CommandHandler, ContextTypes,
    MessageHandler, filters,
)

BOT_TOKEN = os.getenv("BOT_TOKEN")
MAX_FILE_MB = 45
DEFAULT_BITRATE = "320"
URL_RE = re.compile(r"https?://[^\s]+", re.IGNORECASE)

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    level=logging.INFO,
)
log = logging.getLogger("qmp3")


def is_youtube_url(url: str) -> bool:
    try:
        host = (urlparse(url).hostname or "").lower()
        return host == "youtu.be" or host == "youtube.com" or host.endswith(".youtube.com")
    except ValueError:
        return False


def quality_keyboard():
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("128 kbps", callback_data="q:128"),
        InlineKeyboardButton("192 kbps", callback_data="q:192"),
        InlineKeyboardButton("320 kbps", callback_data="q:320"),
    ]])


def download_mp3(url: str, folder: str, bitrate: str) -> str:
    output = str(Path(folder) / "%(id)s.%(ext)s")
    options = {
        "format": "bestaudio/best",
        "outtmpl": output,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "restrictfilenames": True,
        "max_filesize": MAX_FILE_MB * 1024 * 1024,
        "postprocessors": [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": "mp3",
            "preferredquality": bitrate,
        }],
        "socket_timeout": 30,
        "retries": 2,
    }
    with yt_dlp.YoutubeDL(options) as ydl:
        ydl.download([url])

    files = list(Path(folder).glob("*.mp3"))
    if not files:
        raise RuntimeError("MP3-файл не был создан.")
    path = max(files, key=lambda p: p.stat().st_size)
    if path.stat().st_size > MAX_FILE_MB * 1024 * 1024:
        raise RuntimeError(f"Файл больше лимита {MAX_FILE_MB} МБ.")
    return str(path)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    context.user_data["bitrate"] = DEFAULT_BITRATE
    await update.effective_message.reply_text(
        "Привет! Это Q.mp3 🎵\n\n"
        "Пришли ссылку на YouTube — подготовлю MP3.\n"
        "Сначала выбери качество:",
        reply_markup=quality_keyboard(),
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(
        "Отправь ссылку на видео YouTube. Перед конвертацией выбери 128, 192 или 320 kbps командой /quality.\n"
        f"Максимальный размер файла — {MAX_FILE_MB} МБ."
    )


async def quality_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(
        "Выбери качество MP3:", reply_markup=quality_keyboard()
    )


async def set_quality(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    bitrate = query.data.split(":", 1)[1]
    if bitrate not in {"128", "192", "320"}:
        await query.edit_message_text("Неизвестное качество. Используй /quality.")
        return
    context.user_data["bitrate"] = bitrate
    await query.edit_message_text(
        f"Качество установлено: {bitrate} kbps. Теперь отправь ссылку на YouTube 🎧"
    )


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    match = URL_RE.search(message.text or "")
    if not match:
        await message.reply_text("Пришли ссылку на YouTube или используй /help.")
        return

    url = match.group(0).rstrip(").,!?]")
    if not is_youtube_url(url):
        await message.reply_text("Пока поддерживаются ссылки только на YouTube.")
        return

    bitrate = context.user_data.get("bitrate", DEFAULT_BITRATE)
    status = await message.reply_text(f"Получил ссылку. Готовлю MP3 ({bitrate} kbps)… 🎧")
    await context.bot.send_chat_action(message.chat_id, ChatAction.UPLOAD_DOCUMENT)

    try:
        with tempfile.TemporaryDirectory(prefix="qmp3_") as folder:
            path = await asyncio.to_thread(download_mp3, url, folder, bitrate)
            with open(path, "rb") as audio:
                await message.reply_audio(
                    audio=audio,
                    title=Path(path).stem[:64],
                    filename="Q.mp3",
                    read_timeout=120,
                    write_timeout=120,
                    connect_timeout=30,
                )
        await status.delete()
    except Exception:
        log.exception("Conversion failed")
        await status.edit_text(
            "Не удалось обработать видео. Возможно, оно недоступно, защищено ограничениями "
            "или слишком большое. Попробуй другую ссылку."
        )


def main() -> None:
    if not BOT_TOKEN:
        raise RuntimeError("Не задан BOT_TOKEN. Добавь его в переменные окружения хостинга.")
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("quality", quality_command))
    app.add_handler(CallbackQueryHandler(set_quality, pattern=r"^q:(128|192|320)$"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    log.info("Q.mp3 bot started")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
