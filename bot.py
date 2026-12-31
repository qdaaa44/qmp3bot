import asyncio
import logging
import json
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass, field
from time import monotonic
from pathlib import Path
from html import escape
from threading import Lock
from urllib.parse import parse_qs, urlparse

import yt_dlp
from PIL import Image
from music_analyzer import analyze_audio_detailed
from mix_enhancer import enhance_loud
from kuda_web import kuda_button, start_kuda_server, public_url
from kuda_pet import (
    default_pet_state, apply_time_passed, do_action,
    ask_kuda, get_image_path, update_mood
)
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update, MenuButtonWebApp, WebAppInfo
from telegram.constants import ChatAction
from telegram.error import BadRequest, RetryAfter
from telegram.ext import (
    Application, CallbackQueryHandler, CommandHandler, ContextTypes,
    MessageHandler, filters,
)

BOT_TOKEN = os.getenv("BOT_TOKEN")
MAX_FILE_MB = 45
DEFAULT_BITRATE = "320"
URL_RE = re.compile(r"https?://[^\s]+", re.IGNORECASE)
BASE_DIR = Path(__file__).resolve().parent
COVER_PATH = BASE_DIR / "QMP3_cover.png"

# Optional owner-provided YouTube cookies. The secret is supplied only through
# Railway Variables; it is never committed, printed, or sent to Telegram.
YOUTUBE_COOKIES = os.getenv("YOUTUBE_COOKIES", "")
YOUTUBE_COOKIE_FILE = None


def _cookie_json_to_netscape(raw: str) -> str:
    """Convert common Cookie-Editor JSON exports to Netscape cookie format."""
    data = json.loads(raw)
    if isinstance(data, dict):
        data = data.get("cookies", data.get("data", data))
    if isinstance(data, dict):
        # Some exporters wrap the array in a named property.
        candidates = [value for value in data.values() if isinstance(value, list)]
        if len(candidates) == 1:
            data = candidates[0]
    if not isinstance(data, list):
        raise ValueError("JSON cookie export must contain a cookie list")

    rows = ["# Netscape HTTP Cookie File"]
    for cookie in data:
        if not isinstance(cookie, dict):
            continue
        name, value = cookie.get("name"), cookie.get("value")
        domain = cookie.get("domain")
        if not all(isinstance(item, str) and item for item in (name, value, domain)):
            continue
        host_only = bool(cookie.get("hostOnly", False))
        include_subdomains = not host_only
        if include_subdomains and not domain.startswith("."):
            domain = "." + domain
        if host_only:
            domain = domain.lstrip(".")
        if bool(cookie.get("httpOnly", False)):
            domain = "#HttpOnly_" + domain
        path = cookie.get("path") if isinstance(cookie.get("path"), str) else "/"
        secure = "TRUE" if bool(cookie.get("secure", False)) else "FALSE"
        expiry = cookie.get("expirationDate", cookie.get("expires", 0))
        try:
            expiry = str(max(0, int(float(expiry or 0))))
        except (TypeError, ValueError, OverflowError):
            expiry = "0"
        rows.append("\t".join([
            domain, "TRUE" if include_subdomains else "FALSE",
            path or "/", secure, expiry, name, value
        ]))
    if len(rows) == 1:
        raise ValueError("JSON export contained no usable cookies")
    return "\n".join(rows) + "\n"


def _normalize_youtube_cookies(raw: str) -> str:
    """Accept Netscape 7/8-column and common Cookie-Editor JSON exports."""
    stripped = raw.lstrip("\ufeff \t\r\n")
    if stripped.startswith("{") or stripped.startswith("["):
        return _cookie_json_to_netscape(stripped)

    lines = stripped.splitlines()
    header_index = next((
        i for i, line in enumerate(lines[:10])
        if line.strip() in {"# Netscape HTTP Cookie File", "# HTTP Cookie File"}
    ), None)
    if header_index is None:
        raise ValueError("Unsupported cookie export; use Netscape or Cookie-Editor JSON")

    normalized = ["# Netscape HTTP Cookie File"]
    for line in lines[header_index + 1:]:
        if not line.strip():
            continue
        if line.lstrip().startswith("#") and not line.startswith("#HttpOnly_"):
            normalized.append(line)
            continue
        fields = line.split("\t")
        if len(fields) == 8:
            # Cookie-Editor variant: domain, hostOnly, path, secure,
            # httpOnly, expiry, name, value.
            domain, host_only, path, secure, http_only, expiry, name, value = fields
            if http_only.strip().lower() == "true" and not domain.startswith("#HttpOnly_"):
                domain = "#HttpOnly_" + domain
            fields = [domain, host_only, path, secure, expiry, name, value]
        if len(fields) != 7:
            raise ValueError("Unsupported Netscape cookie row")
        domain = fields[0]
        domain_check = domain[len("#HttpOnly_"):] if domain.startswith("#HttpOnly_") else domain
        # Keep hostOnly semantics where possible, but fix inconsistent flags
        # that cause Python's MozillaCookieJar parser to reject the file.
        fields[1] = "TRUE" if domain_check.startswith(".") else "FALSE"
        normalized.append("\t".join(fields))
    if len(normalized) == 1:
        raise ValueError("Netscape export contained no cookie rows")
    return "\n".join(normalized) + "\n"


if YOUTUBE_COOKIES.strip():
    try:
        normalized_cookies = _normalize_youtube_cookies(YOUTUBE_COOKIES)
        cookie_handle = tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="\n",
            prefix="qmp3-youtube-", suffix=".cookies.txt", delete=False
        )
        try:
            os.chmod(cookie_handle.name, 0o600)
            cookie_handle.write(normalized_cookies)
            cookie_handle.flush()
            YOUTUBE_COOKIE_FILE = cookie_handle.name
        finally:
            cookie_handle.close()
        import atexit
        cookie_path = YOUTUBE_COOKIE_FILE
        atexit.register(lambda: Path(cookie_path).unlink(missing_ok=True))
        logging.getLogger("qmp3").info("YouTube cookies configured from Railway secret variable.")
    except Exception as cookie_error:
        # Never log raw cookie data or parser exceptions: they may contain values.
        # Exception messages from our normalizer are structural only; never log cookie rows or values.
        safe_reason = str(cookie_error)
        if isinstance(cookie_error, json.JSONDecodeError):
            safe_reason = f"Invalid JSON syntax at line {cookie_error.lineno}, column {cookie_error.colno}"
        elif not isinstance(cookie_error, ValueError):
            safe_reason = type(cookie_error).__name__
        logging.getLogger("qmp3").error(
            "YouTube cookie export could not be normalized (%s): %s",
            type(cookie_error).__name__, safe_reason
        )
        YOUTUBE_COOKIE_FILE = None

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    level=logging.INFO,
)
# httpx logs full Telegram Bot API URLs, which contain the bot token.
# Keep request URLs out of Railway logs; application errors remain logged by qmp3.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
log = logging.getLogger("qmp3")



# --- Q.mp3 AI chat (optional; enabled when GEMINI_API_KEY is set) ---
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
AI_SYSTEM_PROMPT = """Ты — встроенный ИИ-собеседник Telegram-бота Q.mp3.
Общайся на русском, дружелюбно и естественно, как музыкальный напарник.
Стиль: живой, уверенный, с лёгким музыкальным сленгом и уместным матом,
но без грубости и оскорблений. Не называй пользователя по имени без просьбы.
Помогай с битмейкингом, BPM, тональностью, гармонией, сведением, музыкой
и обычными вопросами. Отвечай понятно и не слишком длинно.
Не выдумывай результаты анализа файлов: если нужен анализ аудио, попроси
отправить файл — это сделает отдельная функция Q.mp3.
Ты не можешь сам скачивать музыку или менять настройки бота.
"""

async def ai_chat(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    text = (message.text or "").strip()
    if not text:
        return

    if not GEMINI_API_KEY:
        await message.reply_text(
            "🤖 ИИ пока не подключён. Добавь GEMINI_API_KEY в Railway → Variables."
        )
        return

    try:
        from google import genai
        from google.genai import types

        # Keep a short per-user conversation history in Telegram's user_data.
        history = context.user_data.setdefault("ai_history", [])
        contents = []
        for item in history[-12:]:
            contents.append(types.Content(
                role=item["role"],
                parts=[types.Part.from_text(text=item["text"])]
            ))
        contents.append(types.Content(
            role="user",
            parts=[types.Part.from_text(text=text)]
        ))

        client = genai.Client(api_key=GEMINI_API_KEY)
        try:
            response = await client.aio.models.generate_content(
                model=GEMINI_MODEL,
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction=AI_SYSTEM_PROMPT,
                    max_output_tokens=500,
                ),
            )
        finally:
            await client.aio.aclose()

        answer = (response.text or "").strip()
        if not answer:
            answer = "Что-то не получилось сформулировать ответ. Спроси ещё раз."
        # Telegram messages have a 4096-character limit.
        answer = answer[:4000]

        history.extend([
            {"role": "user", "text": text[:2000]},
            {"role": "model", "text": answer},
        ])
        context.user_data["ai_history"] = history[-12:]
        await message.reply_text(answer)
    except Exception:
        log.exception("Gemini chat failed")
        await message.reply_text(
            "🤖 Сейчас ИИ не смог ответить. Возможно, временно закончился бесплатный лимит "
            "или сервис недоступен. Попробуй чуть позже."
        )


async def reset_ai_chat(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    context.user_data.pop("ai_history", None)
    await update.effective_message.reply_text("🧠 Контекст нашего разговора очищен.")
# --- end AI chat ---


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


async def setup_miniapp_menu(application: Application) -> None:
    url = public_url()
    if not url.startswith("https://"):
        log.warning("Mini App URL пока не определён; постоянная кнопка меню не настроена.")
        return
    try:
        await application.bot.set_chat_menu_button(
            menu_button=MenuButtonWebApp(
                text="Открыть Кьюду",
                web_app=WebAppInfo(url=url),
            )
        )
        log.info("Telegram Mini App menu button configured: %s", url)
    except Exception:
        log.exception("Не удалось настроить постоянную кнопку Mini App")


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


def download_mp3(url: str, folder_name: str, bitrate: str, progress=None):
    def source_hook(data):
        if data.get('status') in {'finished', 'error'}:
            log.info('YT_DLP_DOWNLOAD_FINISHED status=%s', data.get('status'))
        if progress is not None:
            progress.source(data)

    def processing_hook(data):
        log.info('YT_DLP_POSTPROCESS stage=%s status=%s', data.get('postprocessor'), data.get('status'))
        if progress is not None:
            progress.processing(data)

    folder = Path(folder_name)
    output = str(folder / "%(id)s.%(ext)s")
    options = {
        "format": "bestaudio/best",
        # Use the supported mobile-web client for which the PO-token guide
        # recommends an automatically generated GVS token.
        "extractor_args": {
            "youtube": {
                "player_client": ["mweb"],
            },
            # Use the local bgutil HTTP provider started by start.sh.
            "youtubepot-bgutilhttp": {
                "base_url": ["http://127.0.0.1:4416"],
            },
        },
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
        ],
        "socket_timeout": 30,
        "retries": 4,
        "fragment_retries": 4,
        "extractor_retries": 3,
        "file_access_retries": 3,
        "buffersize": 1024 * 1024,
        "concurrent_fragment_downloads": 10,
        "progress_hooks": [source_hook],
        "postprocessor_hooks": [processing_hook],
    }
    if YOUTUBE_COOKIE_FILE:
        options["cookiefile"] = YOUTUBE_COOKIE_FILE

    import time
    conversion_started = time.monotonic()
    with yt_dlp.YoutubeDL(options) as ydl:
        info = ydl.extract_info(url, download=True)
    log.info("YT_DLP_TOTAL_SECONDS elapsed=%.2f", time.monotonic() - conversion_started)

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
    title = str(info.get("title") or video_id)
    performer = (info.get("artist") or info.get("channel") or info.get("uploader") or "YouTube")[:64]
    return str(mp3_path), title, performer, str(thumbnail) if thumbnail else None


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    context.user_data["bitrate"] = DEFAULT_BITRATE
    caption = (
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
    elif action == "loud":
        context.user_data["awaiting_loud_mix"] = True
        await query.message.reply_text(
            "🔥 LOUD MIX ENHANCER\n\n"
            "Отправь демку аудиофайлом (MP3, WAV, M4A, OGG, FLAC или AAC).\n"
            "Я измерю громкость и пики, затем аккуратно подниму или опущу общий уровень без слепой компрессии.\n"
            "Исходник останется без изменений.\n\n"
            "Отмена: /cancel"
        )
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
        "LOUD MIX: нажми кнопку в меню или отправь /loud, затем пришли демку.\n"
        "Команда /cancel отменяет ожидание файла.\n"
        "Качество MP3 можно изменить в меню или командой /quality."
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await help_command_from_message(update.effective_message)


async def quality_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text("Выбери качество MP3:", reply_markup=quality_keyboard())


async def loud_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    context.user_data["awaiting_loud_mix"] = True
    await update.effective_message.reply_text(
        "🔥 Пришли демку аудиофайлом — измерю LUFS/True Peak и аккуратно подготовлю LOUD-версию.\n"
        "Исходник не изменяется. Для отмены: /cancel"
    )

async def cancel_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    context.user_data.pop("awaiting_loud_mix", None)
    await update.effective_message.reply_text("Окей, обработку отменил.")


async def process_loud_mix(message, context: ContextTypes.DEFAULT_TYPE, media) -> None:
    filename = getattr(media, "file_name", None) or "demo_audio"
    suffix = Path(filename).suffix.lower()
    if message.document and suffix not in {".mp3", ".wav", ".m4a", ".ogg", ".flac", ".aac"}:
        await message.reply_text("Это не похоже на аудио. Пришли MP3, WAV, M4A, OGG, FLAC или AAC.")
        return
    if media.file_size and media.file_size > 20 * 1024 * 1024:
        await message.reply_text("Демка слишком большая. Максимум для обработки — 20 МБ.")
        return

    context.user_data["awaiting_loud_mix"] = False
    status = await message.reply_text("🔥 Получил демку. Измеряю громкость и готовлю LOUD-микс…")
    await context.bot.send_chat_action(message.chat_id, ChatAction.UPLOAD_DOCUMENT)
    try:
        with tempfile.TemporaryDirectory(prefix="qmp3_loud_") as folder:
            input_path = Path(folder) / (Path(filename).name or "demo_audio")
            output_path = Path(folder) / "Q.mp3_LOUD.mp3"
            tg_file = await context.bot.get_file(media.file_id)
            await tg_file.download_to_drive(custom_path=str(input_path))
            await status.edit_text("🎚️ Измеряю LUFS и True Peak. Подбираю безопасную громкость без лишней компрессии…")
            report = await asyncio.to_thread(enhance_loud, str(input_path), str(output_path))
            await status.edit_text("✅ LOUD-версия готова. Отправляю файл…")
            report_text = (
                "🔥 Q.mp3 — LOUD MIX ГОТОВ\n\n"
                f"📊 До: {report['input_lufs']:.1f} LUFS / {report['input_true_peak']:.1f} dBTP\n"
                f"📈 После: {report['output_lufs']:.1f} LUFS / {report['output_true_peak']:.1f} dBTP\n"
                f"🎚 Изменение громкости: {report['applied_gain_db']:+.1f} dB\n"
                f"🎯 Ориентир: около {report['target_lufs']:.0f} LUFS, потолок {report['target_true_peak']:.1f} dBTP\n"
                f"📦 Размер: {report['output_size_mb']:.1f} МБ\n\n"
                f"{report['note']}. Баланс и динамика исходного микса сохранены: бот не давит звук компрессором вслепую.\n"
                "Это безопасная подготовка демки, а не полноценное сведение отдельных дорожек."
            )
            with output_path.open("rb") as audio:
                await message.reply_audio(
                    audio=audio,
                    title="Q.mp3 LOUD MIX",
                    performer="Q.mp3",
                    filename="Q.mp3_LOUD.mp3",
                    caption=report_text,
                    read_timeout=180,
                    write_timeout=180,
                    connect_timeout=30,
                )
        await status.delete()
    except Exception as exc:
        log.exception("LOUD mix enhancement failed")
        await status.edit_text(
            "Не получилось улучшить эту демку. Проверь, что файл открывается и содержит аудио.\n"
            f"Причина: {str(exc)[:250]}"
        )


async def set_quality(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    bitrate = query.data.split(":", 1)[1]
    context.user_data["bitrate"] = bitrate
    await query.edit_message_text(
        f"Качество установлено: {bitrate} kbps.",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("↩️ В меню", callback_data="menu:home")]])
    )



def format_key_result(result: dict) -> str:
    """Only show a second key when that alternative is supported by the audio."""
    def readable(key: str) -> str:
        root, sep, mode = key.partition(" ")
        flats = {"A#": "B♭"}
        if mode == "major":
            flats.update({"D#": "E♭", "G#": "A♭"})
        return flats.get(root, root) + sep + mode

    weak = (result.get("relative_key") or
            "требуется проверка" in result.get("key_confidence", ""))
    label = "Вероятная тональность" if weak and result["key"]!="не определена" else "Тональность"
    value = f"🎹 {label}: {readable(result['key'])}"
    if result.get("relative_key"):
        value += f"\n↔️ Близкий вариант: {readable(result['relative_key'])}"
    return value


async def analyze_telegram_audio(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    media = message.audio or message.voice or message.document
    if not media:
        return

    if context.user_data.get("awaiting_loud_mix"):
        await process_loud_mix(message, context, media)
        return

    filename = getattr(media, "file_name", None) or "beat_audio"
    suffix = Path(filename).suffix.lower()
    if message.document and suffix not in {".mp3", ".wav", ".m4a", ".ogg", ".flac", ".aac"}:
        await message.reply_text("Пришли аудиофайл MP3, WAV, M4A, OGG, FLAC или AAC.")
        return
    if media.file_size and media.file_size > 20 * 1024 * 1024:
        await message.reply_text("Файл слишком большой. Максимум для анализа — 20 МБ.")
        return

    analysis_progress = AnalysisProgress()
    analysis_progress.advance(0, "Получаю аудиофайл")
    status_task = asyncio.create_task(youtube_status(message, None, None, analysis_progress))
    final_text = ""
    try:
        with tempfile.TemporaryDirectory(prefix="qmp3_analysis_") as folder:
            local_path = str(Path(folder) / (Path(filename).name or "audio.bin"))
            tg_file = await context.bot.get_file(media.file_id)
            await tg_file.download_to_drive(custom_path=local_path)
            analysis_progress.advance(10, "Файл получен · подготавливаю аудио")
            # User audio is analyzed locally, never passed to Gemini.
            # Gemini remains enabled for the bot's normal chat and Kьюда features.
            result = await asyncio.to_thread(analyze_audio_detailed, local_path, analysis_progress.advance)

        log.info(
            "DSP_DIAGNOSTICS source=telegram_audio result=%s tempo_top=%s tempo_candidates=%s key_top=%s",
            json.dumps({"bpm": result["bpm"], "key": result["key"],
                        "bpm_confidence": result["bpm_confidence"],
                        "key_confidence": result["key_confidence"],
                        "candidate_count": result["candidate_count"]},
                       ensure_ascii=False, separators=(",", ":")),
            json.dumps(result["tempo_hypotheses"], ensure_ascii=False, separators=(",", ":")),
            json.dumps(result["tempo_candidates"], ensure_ascii=False, separators=(",", ":")),
            json.dumps(result["key_hypotheses"], ensure_ascii=False, separators=(",", ":")),
        )
        final_text = f"🥁 BPM: {result['bpm']:.0f}\n{format_key_result(result)}"
        analysis_progress.finish(True, final_text)
    except Exception:
        log.exception("Audio analysis failed")
        final_text = "Не получилось проанализировать файл. Попробуй WAV или MP3 подлиннее и без сильных шумов."
        analysis_progress.finish(False, final_text)
    finally:
        if not analysis_progress.done.is_set():
            analysis_progress.finish(False, "Анализ отменён")
        status_updated = await status_task
        if final_text and not status_updated:
            await message.reply_text(final_text)


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    match = URL_RE.search(message.text or "")
    if not match:
        await ai_chat(update, context)
        return
    url = match.group(0).rstrip(").,!?]")
    if not is_youtube_url(url):
        await message.reply_text("Пока поддерживаются ссылки только на YouTube.")
        return

    bitrate = context.user_data.get("bitrate", DEFAULT_BITRATE)
    application = context.application
    jobs = application.bot_data.get("youtube_jobs")
    if jobs is None:
        jobs = application.bot_data["youtube_jobs"] = YoutubeJobs()
    key = message.chat_id
    now = monotonic()
    request_key = inflight_youtube_key(message, url, bitrate)
    message_id = getattr(message, "message_id", None)
    update_key = (key, message_id) if isinstance(message_id, int) else None
    for expired in [k for k, expiry in jobs.seen_updates.items() if expiry <= now]:
        del jobs.seen_updates[expired]
    if update_key is not None and update_key in jobs.seen_updates:
        log.info("YT_JOB_DUPLICATE_UPDATE")
        return

    def remember_update():
        if update_key is not None:
            if len(jobs.seen_updates) >= 512:
                jobs.seen_updates.pop(next(iter(jobs.seen_updates)))
            jobs.seen_updates[update_key] = now + 600

    if request_key in jobs.inflight:
        remember_update()
        # The existing progress message already describes this active job.
        log.info("YT_JOB_DUPLICATE_INFLIGHT")
        return
    if sum(jobs.pending.values()) >= 8 or jobs.pending.get(key, 0) >= 2:
        remember_update()
        await message.reply_text("Очередь уже заполнена. Дождись одного MP3 и пришли ссылку ещё раз.")
        return
    remember_update()
    jobs.pending[key] = jobs.pending.get(key, 0) + 1
    jobs.inflight.add(request_key)
    job = run_youtube_job(message, url, bitrate, jobs, now, request_key)
    try:
        application.create_task(job, update=update)
    except Exception:
        job.close()
        release_youtube_job(jobs, key, request_key)
        if update_key is not None:
            jobs.seen_updates.pop(update_key, None)
        raise


@dataclass
class YoutubeJobs:
    pending: dict[int, int] = field(default_factory=dict)
    downloads: asyncio.Semaphore = field(default_factory=lambda: asyncio.Semaphore(2))
    analyses: asyncio.Semaphore = field(default_factory=lambda: asyncio.Semaphore(1))
    recent: dict = field(default_factory=dict)
    inflight: set = field(default_factory=set)
    seen_updates: dict = field(default_factory=dict)


def recent_youtube_key(message, url, bitrate):
    # Reuse only an ordinary single-video link already delivered in this DM.
    sender = getattr(message, "from_user", None)
    if getattr(getattr(message, "chat", None), "type", None) != "private" or sender is None:
        return None
    parsed = urlparse(url)
    query = parse_qs(parsed.query, keep_blank_values=True)
    if parsed.fragment or parsed.scheme != "https" or parsed.username or parsed.password:
        return None
    if parsed.hostname == "youtu.be" and set(query) <= {"si", "feature"}:
        vid = parsed.path.removeprefix("/")
    elif parsed.hostname in {"www.youtube.com", "youtube.com", "m.youtube.com"}:
        if parsed.path == "/watch" and set(query) <= {"v", "si", "feature"} and len(query.get("v", [])) == 1:
            vid = query["v"][0]
        elif parsed.path.startswith("/shorts/") and set(query) <= {"si", "feature"}:
            vid = parsed.path.removeprefix("/shorts/")
        else:
            return None
    else:
        return None
    if parsed.netloc.lower() != parsed.hostname or not re.fullmatch(r"[a-zA-Z0-9_-]{11}", vid):
        return None
    return message.chat_id, sender.id, vid, bitrate


def inflight_youtube_key(message, url, bitrate):
    canonical = recent_youtube_key(message, url, bitrate)
    if canonical is not None:
        return ("canonical", *canonical)
    sender = getattr(message, "from_user", None)
    return ("exact", message.chat_id, getattr(sender, "id", None), url, bitrate)


def release_youtube_job(jobs, chat_id, request_key=None):
    if request_key is not None:
        jobs.inflight.discard(request_key)
    remaining = jobs.pending.get(chat_id, 0) - 1
    if remaining > 0:
        jobs.pending[chat_id] = remaining
    else:
        jobs.pending.pop(chat_id, None)


async def deliver_youtube_analysis(message, result_text):
    # A connection timeout can happen after Telegram accepted the message.
    # Retrying that uncertain send can create a second result. Only retry
    # a definitive rate-limit rejection, where nothing was accepted.
    for attempt in range(3):
        try:
            await message.reply_text(result_text, read_timeout=30, write_timeout=30, connect_timeout=15)
            return True
        except RetryAfter as exc:
            value = exc.retry_after
            delay = value.total_seconds() if hasattr(value, "total_seconds") else float(value)
            if attempt < 2 and 0 <= delay <= 10:
                await asyncio.sleep(delay)
                continue
            log.warning("YT_JOB_RESULT_DELIVERY_FAILED error=RetryAfter")
            return False
        except Exception as exc:
            log.warning("YT_JOB_RESULT_DELIVERY_UNCONFIRMED error=%s", type(exc).__name__)
            return False


def format_progress_section(title: str, percent: int, stage: str, terminal: bool):
    filled = percent // 10
    walker = "🕴🏿" if percent == 100 and terminal else "🚶🏻‍♂️‍➡️"
    bar = "▰" * filled + walker + "▱" * (10 - filled)
    safe_stage = escape(stage)
    if not terminal:
        safe_stage = f"<i>{safe_stage}</i>"
    return f"<b>{escape(title)}</b>\n{bar}  <b>{percent}%</b>\n{safe_stage}"


class Mp3Progress:
    """Stage readiness, with measured source bytes when available.

    Percentage is a stage-weighted indicator, not an ETA. Only confirmed
    delivery is 100%. The downloader thread only publishes local state.
    """
    def __init__(self):
        self._state = (0, "Ожидаю загрузку", False)
        self._lock = Lock()
        self.done = asyncio.Event()

    def advance(self, percent, stage):
        with self._lock:
            current, _, terminal = self._state
            if not terminal and current <= percent < 100:
                self._state = (percent, stage, False)

    def source(self, data):
        status = data.get("status")
        if status == "finished":
            self.advance(80, "Исходник получен · готовлю MP3")
        elif status == "downloading":
            try:
                total = int(data.get("total_bytes") or data.get("total_bytes_estimate") or 0)
                downloaded = max(0, int(data.get("downloaded_bytes") or 0))
            except (TypeError, ValueError, OverflowError):
                return
            if total > 0:
                ratio = min(1.0, downloaded / total)
                marker = "" if data.get("total_bytes") else "≈"
                self.advance(min(79, int(ratio * 80)),
                             f"Скачивание исходника: {marker}{min(99, int(ratio * 100))}%")
            else:
                self.advance(0, "Скачиваю исходник · размер неизвестен")

    def processing(self, data):
        if data.get("postprocessor") == "ExtractAudio":
            if data.get("status") == "started":
                self.advance(80, "Конвертирую в MP3")
            elif data.get("status") == "finished":
                self.advance(90, "MP3 создан · оформляю файл")

    def finish(self, success, notice=""):
        with self._lock:
            current, _, terminal = self._state
            if not terminal:
                self._state = (100 if success else current,
                               (notice or "Файл отправлен") if success else notice, True)
        self.done.set()

    def render(self, bitrate):
        with self._lock:
            percent, stage, terminal = self._state
        title = f"MP3 · {bitrate} kbps"
        if terminal and percent != 100:
            title += " · ОШИБКА"
        return format_progress_section(title, percent, stage, terminal), terminal


class AnalysisProgress(Mp3Progress):
    """Stage readiness for the independent, local BPM/key analysis."""
    def __init__(self):
        super().__init__()
        self._state = (0, "Ожидаю аудио", False)

    def finish(self, success, notice=""):
        super().finish(success, notice or ("Результат отправлен" if success else "Не удалось завершить анализ"))

    def render(self, standalone=False):
        with self._lock:
            percent, stage, terminal = self._state
        title = "BPM + KEY"
        if terminal and percent != 100:
            title += " · Анализ не завершён"
        return format_progress_section(title, percent, stage, terminal), terminal


async def youtube_status(message, bitrate, progress, analysis=None):
    def render():
        parts = []
        terminal = True
        if progress is not None:
            text, done = progress.render(bitrate)
            parts.append(text)
            terminal = terminal and done
        if analysis is not None:
            text, done = analysis.render(standalone=progress is None)
            parts.append(text)
            terminal = terminal and done
        return "<b>Q.MP3 AUDIO</b>\n\n" + "\n\n".join(parts), terminal

    last, terminal = render()
    try:
        # Status traffic never blocks the audio upload.
        status = await asyncio.wait_for(message.reply_text(last, parse_mode="HTML"), timeout=4)
    except Exception as exc:
        log.info("YT_JOB_STATUS_UNAVAILABLE error=%s", type(exc).__name__)
        return False
    if terminal:
        return bool(status)
    if status is None:
        return False
    while True:
        text, terminal = render()
        updated = True
        if text != last:
            try:
                await asyncio.wait_for(status.edit_text(
                    text, parse_mode="HTML", read_timeout=4, write_timeout=4, connect_timeout=3
                ), timeout=4)
            except Exception as exc:
                updated = False
                log.info("YT_JOB_STATUS_EDIT_UNAVAILABLE error=%s", type(exc).__name__)
            last = text
        if terminal:
            return updated
        # Coalesce updates; no requests are made on every downloaded chunk.
        try:
            event = (progress.done if progress is not None and
                     (analysis is None or not progress.done.is_set()) else analysis.done)
            await asyncio.wait_for(event.wait(), timeout=2.5)
        except asyncio.TimeoutError:
            pass


def original_mp3_filename(title: str) -> str:
    """Preserve the supplied title for a saved MP3, including Unicode."""
    # Windows cannot save these characters; use visually equivalent forms.
    stem = str(title or "audio").translate(str.maketrans({
        '<': '＜', '>': '＞', ':': '：', '"': '＂', '/': '／',
        '\\': '＼', '|': '｜', '?': '？', '*': '＊',
    }))
    stem = re.sub(r"[\x00-\x1f\x7f]", " ", stem).rstrip(" .")
    if stem.lower().endswith(".mp3"):
        stem = stem[:-4].rstrip(" .")
    if not stem or stem in {".", ".."}:
        stem = "audio"
    # Windows device names cannot be used even with a file extension.
    if re.fullmatch(r"(?i)(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])",
                    stem.split(".", 1)[0].rstrip(" ")):
        stem = "_" + stem
    # Stay within common filesystem limits, without splitting UTF-8 characters.
    stem = stem.encode("utf-8")[:251].decode("utf-8", errors="ignore").rstrip(" .")
    return (stem or "audio") + ".mp3"


async def run_youtube_job(message, url, bitrate, jobs, requested_at, request_key=None):
    status_task = None
    progress = Mp3Progress()
    analysis_progress = AnalysisProgress()
    delivered = False
    try:
        now = monotonic()
        for key in [key for key, entry in jobs.recent.items() if entry[0] <= now]:
            del jobs.recent[key]
        cache_key = recent_youtube_key(message, url, bitrate)
        cached = jobs.recent.get(cache_key)
        if cached is not None:
            _, audio_id, result_text = cached
            try:
                await message.reply_audio(audio=audio_id, read_timeout=20, write_timeout=20, connect_timeout=10)
            except BadRequest:
                # The server explicitly rejected the file reference. Rebuild normally.
                jobs.recent.pop(cache_key, None)
            else:
                delivered = True
                log.info("YT_JOB_MP3_REUSED total_s=%.2f", monotonic() - requested_at)
                await deliver_youtube_analysis(message, result_text)
                return

        status_task = asyncio.create_task(youtube_status(message, bitrate, progress, analysis_progress))
        with tempfile.TemporaryDirectory(prefix="qmp3_") as folder:
            async with jobs.downloads:
                started = monotonic()
                progress.advance(0, "Подключаюсь к источнику")
                path, title, performer, thumbnail_path = await asyncio.to_thread(
                    download_mp3, url, folder, bitrate, progress
                )
                log.info(
                    "YT_JOB_CONVERTED queue_s=%.2f convert_s=%.2f size_bytes=%d",
                    started - requested_at, monotonic() - started, Path(path).stat().st_size,
                )

            async def analyze():
                analysis_progress.advance(0, "Ожидаю очередь анализа")
                async with jobs.analyses:
                    return await asyncio.to_thread(analyze_audio_detailed, path, analysis_progress.advance)

            analysis_task = asyncio.create_task(analyze())
            upload_started = monotonic()
            progress.advance(95, "Отправляю файл в Telegram")
            try:
                with open(path, "rb") as audio:
                    send_options = dict(audio=audio, title=title[:64], performer=performer,
                                        filename=original_mp3_filename(title),
                                        read_timeout=120, write_timeout=120, connect_timeout=30)
                    if thumbnail_path:
                        with open(thumbnail_path, "rb") as thumbnail:
                            sent = await message.reply_audio(thumbnail=thumbnail, **send_options)
                    else:
                        sent = await message.reply_audio(**send_options)
                delivered = True
                progress.finish(True)
                log.info("YT_JOB_MP3_SENT upload_s=%.2f total_s=%.2f",
                         monotonic() - upload_started, monotonic() - requested_at)
            except Exception:
                progress.finish(False, "Не удалось отправить MP3. Попробуй ещё раз.")
                analysis_progress.finish(False, "Отправка MP3 не состоялась")
                raise
            finally:
                # The decoder may be reading the file even when Telegram upload
                # fails. Keep the temporary directory until decoding stops.
                result, = await asyncio.gather(analysis_task, return_exceptions=True)

            if isinstance(result, BaseException):
                log.warning("YT_JOB_ANALYSIS_FAILED error=%s", type(result).__name__)
                result_text = (
                    "✅ MP3 готов и отправлен, но BPM и тональность определить не удалось. "
                    "Можешь прислать аудио отдельно для повторного анализа."
                )
            else:
                log.info("DSP_DIAGNOSTICS source=youtube_mp3 result=%s tempo_top=%s tempo_candidates=%s key_top=%s",
                         json.dumps({"bpm": result["bpm"], "key": result["key"],
                                     "bpm_confidence": result["bpm_confidence"],
                                     "key_confidence": result["key_confidence"],
                                     "candidate_count": result["candidate_count"]},
                                    ensure_ascii=False, separators=(",", ":")),
                         json.dumps(result["tempo_hypotheses"], ensure_ascii=False, separators=(",", ":")),
                         json.dumps(result["tempo_candidates"], ensure_ascii=False, separators=(",", ":")),
                         json.dumps(result["key_hypotheses"], ensure_ascii=False, separators=(",", ":")))
                result_text = f"🎛️ Анализ бита\n🥁 BPM: {result['bpm']:.0f}\n{format_key_result(result)}"
            log.info("YT_JOB_ANALYSIS_READY total_s=%.2f", monotonic() - requested_at)
            file_id = getattr(getattr(sent, "audio", None), "file_id", None)
            if cache_key is not None and isinstance(file_id, str) and file_id and not isinstance(result, BaseException):
                if len(jobs.recent) >= 128:
                    jobs.recent.pop(next(iter(jobs.recent)))
                jobs.recent[cache_key] = (monotonic() + 300, file_id, result_text)
            result_delivered = await deliver_youtube_analysis(message, result_text)
            if isinstance(result, BaseException):
                analysis_progress.finish(False, "Не удалось определить BPM и тональность")
            else:
                analysis_progress.finish(result_delivered,
                                         "Результат отправлен" if result_delivered else "Доставка результата не подтверждена")
    except Exception as exc:
        # Exception strings may contain authentication material; log only the type.
        log.warning("YT_JOB_FAILED stage=%s error=%s", "after_upload" if delivered else "mp3", type(exc).__name__)
        notice = ("MP3 отправлен, но не удалось показать результат анализа." if delivered else
                  "Не удалось скачать или отправить MP3. Попробуй прислать ссылку ещё раз.")
        if not delivered:
            progress.finish(False, notice)
        if not analysis_progress.done.is_set():
            analysis_progress.finish(False, notice)
        try:
            status_updated = await status_task if status_task is not None else False
            if delivered or not status_updated:
                await message.reply_text(notice, read_timeout=10, connect_timeout=5)
        except Exception as notify_error:
            log.warning("YT_JOB_FAILURE_NOTICE_UNAVAILABLE error=%s", type(notify_error).__name__)
    finally:
        try:
            if status_task is not None:
                if not progress.done.is_set():
                    progress.finish(False, "Операция отменена")
                if not analysis_progress.done.is_set():
                    analysis_progress.finish(False, "Анализ отменён")
                await status_task
        finally:
            release_youtube_job(jobs, message.chat_id, request_key)


# ==================== КЬЮДА — ИИ-питомец ====================
async def pet_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/pet — показать текущего Кьюду и статы"""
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
    cmd = (update.effective_message.text or "").split()[0].lstrip("/").lower()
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
    prompt_map = {
        "feed": "Тебя покормили. Реакция.",
        "play": "С тобой поиграли. Реакция.",
        "pet": "Тебя погладили. Ты не очень любишь, но терпишь.",
        "smoke": "Тебе дали покурить. Ты доволен.",
        "sleep": "Тебя укладывают спать.",
    }
    prompt = prompt_map[action]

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
    """/kuda текст — поговорить с Кьюдой"""
    text = update.effective_message.text or ""
    user_msg = text[5:].strip() if text.lower().startswith("/kuda") else ""
    if not user_msg:
        user_msg = "Привет"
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

    img = get_image_path(state.get("mood", "idle"))
    if img and img.exists():
        with img.open("rb") as photo:
            await update.effective_message.reply_photo(photo=photo, caption=reply)
    else:
        await update.effective_message.reply_text(reply)
# ==================== конец Кьюды ====================


def main() -> None:
    if not BOT_TOKEN:
        raise RuntimeError("Не задан BOT_TOKEN. Добавь его в переменные окружения хостинга.")
    app = Application.builder().token(BOT_TOKEN).post_init(setup_miniapp_menu).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("quality", quality_command))
    app.add_handler(CommandHandler("loud", loud_command))
    app.add_handler(CommandHandler("cancel", cancel_command))
    app.add_handler(CommandHandler("resetai", reset_ai_chat))
    # Кьюда
    app.add_handler(CommandHandler("pet", pet_command))
    app.add_handler(CommandHandler(["feed", "play", "petme", "smoke", "sleep"], pet_action_command))
    app.add_handler(CommandHandler("kuda", pet_chat))
    # конец Кьюды
    app.add_handler(CallbackQueryHandler(set_quality, pattern=r"^q:(128|192|320)$"))
    app.add_handler(CallbackQueryHandler(menu_callback, pattern=r"^menu:(download|analyze|loud|quality|help|home)$"))
    app.add_handler(MessageHandler(filters.AUDIO | filters.VOICE | filters.Document.ALL, analyze_telegram_audio))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    # Запускаем веб-сервер Mini App в том же Railway-сервисе.
    start_kuda_server()
    log.info("Q.mp3 bot and Kuda Mini App started")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
