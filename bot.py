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


def _normalise_chroma(chroma: np.ndarray) -> np.ndarray:
    """Robustly normalise a 12-bin chroma vector before key-profile matching."""
    vector = np.asarray(chroma, dtype=np.float64).reshape(12)
    vector = np.nan_to_num(vector, nan=0.0, posinf=0.0, neginf=0.0)
    vector = vector - np.mean(vector)
    scale = np.std(vector)
    if scale < 1e-8:
        return np.zeros(12, dtype=np.float64)
    return vector / scale


def _profile_scores(chroma_vector: np.ndarray):
    """Score all 24 keys against two independent key-profile families."""
    profiles = (
        ("Krumhansl", MAJOR_PROFILE, MINOR_PROFILE),
        ("Temperley",
         np.array([5.0, 2.0, 3.5, 2.0, 4.5, 4.0, 2.0, 4.5, 2.0, 3.5, 1.5, 2.5]),
         np.array([5.0, 2.5, 3.5, 4.5, 2.5, 3.5, 2.0, 4.0, 3.0, 3.5, 2.0, 3.5])),
    )
    scores = {}
    for family, major_profile, minor_profile in profiles:
        for index, name in enumerate(KEY_NAMES):
            for mode, base in (("major", major_profile), ("minor", minor_profile)):
                template = np.roll(base, index)
                template = _normalise_chroma(template)
                score = float(np.dot(chroma_vector, template) / 12.0)
                scores[(name, mode, family)] = score
    return scores


def _estimate_key(harmonic: np.ndarray, sr: int):
    """Ensemble key estimate using CQT/STFT/CENS, multiple sections and profiles."""
    tuning = librosa.estimate_tuning(y=harmonic, sr=sr)
    representations = []
    representations.append(librosa.feature.chroma_cqt(y=harmonic, sr=sr, tuning=tuning))
    representations.append(librosa.feature.chroma_stft(y=harmonic, sr=sr, tuning=tuning))
    representations.append(librosa.feature.chroma_cens(y=harmonic, sr=sr, tuning=tuning))

    duration = len(harmonic) / sr
    # Analyse overlapping passages: a single chorus or intro should not decide the whole track.
    window_seconds = min(24.0, duration)
    window = max(1, int(window_seconds * sr))
    hop = max(1, int(window * 0.5))
    starts = list(range(0, max(1, len(harmonic) - window + 1), hop))
    final_start = max(0, len(harmonic) - window)
    if not starts or starts[-1] != final_start:
        starts.append(final_start)

    key_votes = []
    all_scores = {}
    for chroma in representations:
        rep_name = "cqt" if len(representations) and chroma is representations[0] else (
            "stft" if chroma is representations[1] else "cens"
        )
        rep_votes = []
        for start_sample in starts:
            end_sample = min(len(harmonic), start_sample + window)
            # Chroma frame rates differ by feature implementation; map sample bounds by duration.
            frame_rate = chroma.shape[1] / max(duration, 1e-9)
            a = max(0, min(chroma.shape[1] - 1, int(start_sample / sr * frame_rate)))
            b = max(a + 1, min(chroma.shape[1], int(end_sample / sr * frame_rate)))
            segment_vector = _normalise_chroma(np.mean(chroma[:, a:b], axis=1))
            scores = _profile_scores(segment_vector)
            combined = {}
            for key_name in KEY_NAMES:
                for mode in ("major", "minor"):
                    combined[(key_name, mode)] = float(np.mean([
                        scores[(key_name, mode, "Krumhansl")],
                        scores[(key_name, mode, "Temperley")],
                    ]))
            ranked = sorted(combined.items(), key=lambda item: item[1], reverse=True)
            rep_votes.append((ranked[0][0], ranked[0][1], ranked[1][1]))
            for key, value in combined.items():
                all_scores.setdefault((rep_name, key), []).append(value)
        key_votes.append(rep_votes)

    # Average across representations and use the median across sections to reduce outlier influence.
    aggregate = {}
    for key in [(n, m) for n in KEY_NAMES for m in ("major", "minor")]:
        values = []
        for rep_name in ("cqt", "stft", "cens"):
            values.extend(all_scores.get((rep_name, key), []))
        aggregate[key] = float(np.median(values)) if values else -1.0

    ranked = sorted(aggregate.items(), key=lambda item: item[1], reverse=True)
    best_key, best_score = ranked[0]
    margin = best_score - ranked[1][1]

    # Confidence also requires agreement between feature methods and across track sections.
    representation_winners = []
    for rep_name in ("cqt", "stft", "cens"):
        rep_ranked = sorted(
            [(key, float(np.median(values))) for (name, key), values in all_scores.items()
             if name == rep_name],
            key=lambda item: item[1], reverse=True,
        )
        if rep_ranked:
            representation_winners.append(rep_ranked[0][0])
    agreement = sum(vote == best_key for vote in representation_winners)
    section_votes = [vote[0] for group in key_votes for vote in group]
    section_agreement = (sum(vote == best_key for vote in section_votes) / len(section_votes)) if section_votes else 0.0

    if margin >= 0.075 and agreement == 3 and section_agreement >= 0.65:
        confidence = "высокая — методы и фрагменты совпали"
    elif margin >= 0.035 and agreement >= 2 and section_agreement >= 0.45:
        confidence = "средняя — возможна соседняя тональность"
    else:
        confidence = "низкая — тональность неоднозначна, не выдаю её за точную"

    return f"{best_key[0]} {best_key[1]}", confidence


def analyze_audio(audio_path: str):
    """Estimate tempo and musical key; key confidence is based on an ensemble, not a guarantee."""
    wav_path = str(Path(audio_path).with_suffix(".analysis.wav"))
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-i", audio_path, "-vn", "-ac", "2",
             "-ar", "22050", "-t", "180", wav_path],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=90,
        )
        y, sr = librosa.load(wav_path, sr=22050, mono=True)
        if len(y) < sr * 8:
            raise ValueError("Аудио слишком короткое для анализа (нужно хотя бы 8 секунд).")

        tempo, _ = librosa.beat.beat_track(y=y, sr=sr)
        bpm = float(np.asarray(tempo).reshape(-1)[0])

        harmonic, _ = librosa.effects.hpss(y)
        if np.max(np.abs(harmonic)) < 1e-5:
            raise ValueError("В записи недостаточно выраженной гармонической составляющей.")
        key, confidence = _estimate_key(harmonic, sr)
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
            "Тональность оценивается несколькими методами. Если уверенность низкая, в бите может не хватать однозначной гармонии."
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
                f"🎛️ Анализ бита\n🥁 BPM: {bpm:.0f}\n🎹 Тональность: {key}\n📊 Надёжность: {confidence}"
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
