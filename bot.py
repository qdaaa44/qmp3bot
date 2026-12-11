import asyncio
import logging
import os
import re
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import urlparse

import librosa
import numpy as np
import yt_dlp
from PIL import Image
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
KEY_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
MAJOR_PROFILE = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MINOR_PROFILE = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
BASE_DIR = Path(__file__).resolve().parent
COVER_PATH = BASE_DIR / "QMP3_cover.png"

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    level=logging.INFO,
)
log = logging.getLogger("qmp3")


def main_menu_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🎧 Скачать музыку", callback_data="menu:download")],
        [InlineKeyboardButton("🎛️ Анализировать бит", callback_data="menu:analyze")],
        [InlineKeyboardButton("⚙️ Качество MP3", callback_data="menu:quality"),
         InlineKeyboardButton("❓ Помощь", callback_data="menu:help")],
    ])


def quality_keyboard():
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("128 kbps", callback_data="q:128"),
        InlineKeyboardButton("192 kbps", callback_data="q:192"),
        InlineKeyboardButton("320 kbps", callback_data="q:320"),
    ], [InlineKeyboardButton("↩️ В меню", callback_data="menu:home")]])


def is_youtube_url(url: str) -> bool:
    try:
        host = (urlparse(url).hostname or "").lower()
        return host == "youtu.be" or host == "youtube.com" or host.endswith(".youtube.com")
    except ValueError:
        return False


def prepare_thumbnail(folder: Path, video_id: str):
    candidates = [
        p for p in folder.iterdir()
        if p.is_file() and p.stem == video_id and p.suffix.lower() in {
            ".jpg", ".jpeg", ".png", ".webp"
        }
    ]
    if not candidates:
        return None
    try:
        thumb_path = folder / "telegram_thumb.jpg"
        with Image.open(candidates[0]) as image:
            converted = image.convert("RGB")
            converted.thumbnail((320, 320))
            converted.save(thumb_path, "JPEG", quality=85, optimize=True)
        if thumb_path.stat().st_size <= 200 * 1024:
            return thumb_path
    except Exception:
        log.exception("Could not prepare thumbnail")
    return None


def analyze_audio(audio_path: str):
    """Estimate tempo and musical key. Results are approximate, especially for short/noisy loops."""
    wav_path = str(Path(audio_path).with_suffix(".analysis.wav"))
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-i", audio_path, "-vn", "-ac", "1",
             "-ar", "22050", "-t", "180", wav_path],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=90,
        )
        y, sr = librosa.load(wav_path, sr=22050, mono=True)
        if len(y) < sr * 5:
            raise ValueError("Аудио слишком короткое для анализа (нужно хотя бы 5 секунд).")

        tempo, _ = librosa.beat.beat_track(y=y, sr=sr)
        bpm = float(np.asarray(tempo).reshape(-1)[0])

        chroma = librosa.feature.chroma_cqt(y=y, sr=sr)
        chroma_mean = np.mean(chroma, axis=1)
        chroma_mean = (chroma_mean - chroma_mean.mean()) / (chroma_mean.std() + 1e-9)

        candidates = []
        for i, name in enumerate(KEY_NAMES):
            major = np.roll(MAJOR_PROFILE, i)
            minor = np.roll(MINOR_PROFILE, i)
            major = (major - major.mean()) / major.std()
            minor = (minor - minor.mean()) / minor.std()
            candidates.append((float(np.corrcoef(chroma_mean, major)[0, 1]), f"{name} major"))
            candidates.append((float(np.corrcoef(chroma_mean, minor)[0, 1]), f"{name} minor"))

        candidates.sort(reverse=True)
        key = candidates[0][1]
        confidence_gap = candidates[0][0] - candidates[1][0]
        confidence = "уверенно" if confidence_gap > 0.08 else "приблизительно"
        return bpm, key, confidence
    finally:
        try:
            Path(wav_path).unlink(missing_ok=True)
        except Exception:
            pass


def download_mp3(url: str, folder_name: str, bitrate: str):
    folder = Path(folder_name)
    output = str(folder / "%(id)s.%(ext)s")
    options = {
        "format": "bestaudio/best",
        "outtmpl": output,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "restrictfilenames": True,
        "max_filesize": MAX_FILE_MB * 1024 * 1024,
        "writethumbnail": True,
        "js_runtimes": {"deno": {}},
        "remote_components": {"ejs:github"},
        "postprocessors": [
            {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": bitrate},
            {"key": "FFmpegMetadata"},
            {"key": "EmbedThumbnail"},
        ],
        "socket_timeout": 30,
        "retries": 2,
    }
    with yt_dlp.YoutubeDL(options) as ydl:
        info = ydl.extract_info(url, download=True)

    video_id = str(info.get("id", "audio"))
    mp3_path = folder / f"{video_id}.mp3"
    if not mp3_path.exists():
        matches = list(folder.glob("*.mp3"))
        if not matches:
            raise RuntimeError("MP3-файл не был создан.")
        mp3_path = matches[0]
    if mp3_path.stat().st_size > MAX_FILE_MB * 1024 * 1024:
        raise RuntimeError(f"Файл больше лимита {MAX_FILE_MB} МБ.")

    thumbnail = prepare_thumbnail(folder, video_id)
    title = (info.get("title") or "Q.mp3")[:64]
    performer = (info.get("artist") or info.get("channel") or info.get("uploader") or "YouTube")[:64]
    return str(mp3_path), title, performer, str(thumbnail) if thumbnail else None


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    context.user_data["bitrate"] = DEFAULT_BITRATE
    caption = (
        "Q.MP3 — ТВОЯ МУЗЫКА. ТВОИ ПРАВИЛА.\n\n"
        "🎧 Скачивай треки с YouTube в MP3.\n"
        "🎛️ Отправляй бит — определю BPM и тональность.\n\n"
        "Выбирай, что будем делать:"
    )
    if COVER_PATH.is_file():
        with COVER_PATH.open("rb") as cover:
            await update.effective_message.reply_photo(
                photo=cover, caption=caption, reply_markup=main_menu_keyboard()
            )
    else:
        log.error("Cover image not found: %s", COVER_PATH)
        await update.effective_message.reply_text(caption, reply_markup=main_menu_keyboard())


async def menu_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    action = query.data.split(":", 1)[1]
    if action == "download":
        await query.message.reply_text("🎧 Пришли ссылку на YouTube — я подготовлю MP3.")
    elif action == "analyze":
        await query.message.reply_text("🎛️ Отправь аудиофайл (MP3, WAV, M4A, OGG, FLAC или AAC) — определю BPM и тональность.")
    elif action == "quality":
        await query.message.reply_text("⚙️ Выбери качество MP3:", reply_markup=quality_keyboard())
    elif action == "help":
        await help_command_from_message(query.message)
    elif action == "home":
        await query.message.reply_text("Главное меню Q.mp3:", reply_markup=main_menu_keyboard())


async def help_command_from_message(message) -> None:
    await message.reply_text(
        "YouTube-ссылка — конвертация в MP3.\n"
        "Аудиофайл (MP3, WAV, M4A, OGG, FLAC) — анализ BPM и тональности.\n"
        "Качество MP3 можно изменить в меню или командой /quality."
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await help_command_from_message(update.effective_message)


async def quality_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text("Выбери качество MP3:", reply_markup=quality_keyboard())


async def set_quality(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    bitrate = query.data.split(":", 1)[1]
    context.user_data["bitrate"] = bitrate
    await query.edit_message_text(
        f"Качество установлено: {bitrate} kbps.",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("↩️ В меню", callback_data="menu:home")]])
    )


async def analyze_telegram_audio(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    media = message.audio or message.voice or message.document
    if not media:
        return

    filename = getattr(media, "file_name", None) or "beat_audio"
    suffix = Path(filename).suffix.lower()
    if message.document and suffix not in {".mp3", ".wav", ".m4a", ".ogg", ".flac", ".aac"}:
        await message.reply_text("Пришли аудиофайл MP3, WAV, M4A, OGG, FLAC или AAC.")
        return
    if media.file_size and media.file_size > 20 * 1024 * 1024:
        await message.reply_text("Файл слишком большой. Максимум для анализа — 20 МБ.")
        return

    status = await message.reply_text("Анализирую бит: определяю BPM и тональность… 🎛️")
    try:
        with tempfile.TemporaryDirectory(prefix="qmp3_analysis_") as folder:
            local_path = str(Path(folder) / (Path(filename).name or "audio.bin"))
            tg_file = await context.bot.get_file(media.file_id)
            await tg_file.download_to_drive(custom_path=local_path)
            bpm, key, confidence = await asyncio.to_thread(analyze_audio, local_path)
        await status.edit_text(
            f"🎛️ Анализ Q.mp3 завершён\n\n"
            f"🥁 BPM: {bpm:.0f}\n"
            f"🎹 Тональность: {key}\n"
            f"📊 Оценка: {confidence}\n\n"
            "Результат автоматический и может ошибаться на коротких или мелодически неоднозначных битах."
        )
    except Exception:
        log.exception("Audio analysis failed")
        await status.edit_text(
            "Не получилось проанализировать файл. Попробуй WAV или MP3 подлиннее и без сильных шумов."
        )


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    match = URL_RE.search(message.text or "")
    if not match:
        await message.reply_text("Пришли ссылку на YouTube или аудиофайл для анализа.")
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
            path, title, performer, thumbnail_path = await asyncio.to_thread(
                download_mp3, url, folder, bitrate
            )
            bpm, key, confidence = await asyncio.to_thread(analyze_audio, path)
            await message.reply_text(
                f"🎛️ Анализ бита\n🥁 BPM: {bpm:.0f}\n🎹 Тональность: {key}\n📊 Оценка: {confidence}"
            )
            with open(path, "rb") as audio:
                if thumbnail_path:
                    with open(thumbnail_path, "rb") as thumbnail:
                        await message.reply_audio(
                            audio=audio, title=title, performer=performer,
                            thumbnail=thumbnail, filename="Q.mp3",
                            read_timeout=120, write_timeout=120, connect_timeout=30,
                        )
                else:
                    await message.reply_audio(
                        audio=audio, title=title, performer=performer, filename="Q.mp3",
                        read_timeout=120, write_timeout=120, connect_timeout=30,
                    )
        await status.delete()
    except Exception:
        log.exception("Conversion or analysis failed")
        await status.edit_text(
            "Не удалось обработать ссылку. Попробуй другое видео или отправь аудиофайл напрямую."
        )


def main() -> None:
    if not BOT_TOKEN:
        raise RuntimeError("Не задан BOT_TOKEN. Добавь его в переменные окружения хостинга.")
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("quality", quality_command))
    app.add_handler(CallbackQueryHandler(set_quality, pattern=r"^q:(128|192|320)$"))
    app.add_handler(CallbackQueryHandler(menu_callback, pattern=r"^menu:(download|analyze|quality|help|home)$"))
    app.add_handler(MessageHandler(filters.AUDIO | filters.VOICE | filters.Document.ALL, analyze_telegram_audio))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    log.info("Q.mp3 bot started")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
