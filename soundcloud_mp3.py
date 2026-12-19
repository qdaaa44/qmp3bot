"""SoundCloud link handoff and conversion of a user-supplied audio file.

No network fetch of SoundCloud links or streaming audio happens here.
"""
import asyncio
import logging
import re
import subprocess
import tempfile
from pathlib import Path
from time import monotonic
from urllib.parse import urlsplit

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

log = logging.getLogger(__name__)
HOSTS = {"soundcloud.com", "www.soundcloud.com", "m.soundcloud.com",
         "on.soundcloud.com", "snd.sc"}
INPUT_LIMIT = 20 * 1024 ** 2
OUTPUT_LIMIT = 45 * 1024 ** 2
SUFFIXES = {".aac", ".aif", ".aiff", ".flac", ".m4a", ".mp3", ".ogg", ".opus", ".wav"}
DEMUXERS = "aac,aiff,flac,mp3,mov,mp4,m4a,3gp,3g2,mj2,ogg,wav"


def is_soundcloud_url(url):
    try:
        u = urlsplit(url)
        return (u.scheme in {"http", "https"} and u.hostname in HOSTS
                and not u.username and not u.password and u.port in {None, 80, 443}
                and not any(c in url for c in ("\\", "\r", "\n", "\t"))
                and bool(u.path.strip("/")))
    except ValueError:
        return False


async def soundcloud_link(message, url):
    await message.reply_text(
        "Открой трек в SoundCloud. Если автор разрешил скачивание, "
        "в веб-версии на компьютере после входа есть кнопка «Download file».\n\n"
        "Если нужен именно MP3, пришли скачанный файл сюда, затем ответь на него командой /mp3.",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("Открыть в SoundCloud", url=url)]]),
    )


def render_mp3(src, dest, bitrate):
    codec = ["-c:a", "copy"] if src.suffix == ".mp3" else ["-c:a", "libmp3lame", "-b:a", f"{bitrate}k"]
    subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-xerror",
         "-protocol_whitelist", "file", "-format_whitelist", DEMUXERS,
         "-i", str(src), "-map", "0:a:0", "-vn", "-sn", "-dn",
         *codec, "-fs", str(OUTPUT_LIMIT + 1024 ** 2), "-f", "mp3", str(dest)],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        timeout=60, check=True,
    )
    if not 0 < dest.stat().st_size <= OUTPUT_LIMIT:
        raise ValueError("output_size")


def _media(message):
    return (message.audio or message.document or message.voice) if message else None


async def _convert_and_send(message, context, media):
    if media.file_size and media.file_size > INPUT_LIMIT:
        await message.reply_text("Для конвертации через Telegram пришли файл до 20 МБ.")
        return
    original = getattr(media, "file_name", None) or "Трек.ogg"
    suffix = Path(original).suffix.lower()
    if suffix not in SUFFIXES:
        await message.reply_text("Пришли MP3, WAV, FLAC, M4A, AIFF, AAC, OGG или OPUS.")
        return
    stem = re.sub(r'[^\w .()\-]', '_', Path(original).stem)[:60].strip(" .") or "Трек"
    bitrate = context.user_data.get("bitrate", "320")
    if bitrate not in {"128", "192", "320"}:
        bitrate = "320"
    try:
        with tempfile.TemporaryDirectory(prefix="qmp3-file-") as wd:
            source, output = Path(wd) / ("input" + suffix), Path(wd) / "output.mp3"
            remote = await context.bot.get_file(media.file_id)
            await remote.download_to_drive(custom_path=source)
            if source.stat().st_size > INPUT_LIMIT:
                await message.reply_text("Для конвертации через Telegram пришли файл до 20 МБ.")
                return
            await asyncio.to_thread(render_mp3, source, output, bitrate)
            with output.open("rb") as mp3:
                await message.reply_document(
                    document=mp3, filename=stem + ".mp3",
                    caption="На iPhone: «Поделиться» → «Сохранить в Файлы» → iCloud Drive.",
                    read_timeout=120, write_timeout=120, connect_timeout=20,
                )
    except ValueError as error:
        if str(error) != "output_size":
            raise
        await message.reply_text("MP3 больше 45 МБ. Выбери 128 kbps через /quality и попробуй снова.")
    except Exception as error:
        log.warning("File-to-MP3 request failed: %s", type(error).__name__)
        await message.reply_text("Не получилось подготовить или отправить MP3. Попробуй другой аудиофайл.")


async def uploaded_mp3_command(update, context):
    message = update.effective_message
    media = _media(message.reply_to_message)
    if media:
        context.user_data.pop("file_mp3_pending", None)
        await _convert_and_send(message, context, media)
    else:
        context.user_data.pop("awaiting_loud_mix", None)
        context.user_data["file_mp3_pending"] = (message.chat_id, monotonic() + 300)
        await message.reply_text("Пришли аудиофайл в этот чат. Я верну его в формате MP3.")


async def maybe_convert_pending(message, context, media):
    pending = context.user_data.get("file_mp3_pending")
    if pending and pending[1] < monotonic():
        context.user_data.pop("file_mp3_pending", None)
        pending = None
    if not pending or pending[0] != message.chat_id:
        return False
    context.user_data.pop("file_mp3_pending", None)
    await _convert_and_send(message, context, media)
    return True
