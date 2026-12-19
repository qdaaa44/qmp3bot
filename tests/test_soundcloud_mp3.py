import io
import shutil
import subprocess
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

from soundcloud_mp3 import is_soundcloud_url, maybe_convert_pending, soundcloud_link, uploaded_mp3_command


def fixture_wav():
    data = io.BytesIO()
    with wave.open(data, "wb") as f:
        f.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        f.writeframes(b"\0\0" * 16000)
    return data.getvalue()


def message(**kw):
    return NS(**{"audio": None, "document": None, "voice": None, "chat_id": 1,
                 "reply_to_message": None, "reply_text": AsyncMock(), **kw})


class SoundCloudTests(unittest.IsolatedAsyncioTestCase):
    async def test_link_hand_off_without_fetch(self):
        for url in ("https://soundcloud.com/music/test", "https://on.soundcloud.com/abc",
                    "https://m.soundcloud.com/music/test", "https://snd.sc/test"):
            self.assertTrue(is_soundcloud_url(url))
            msg = message()
            await soundcloud_link(msg, url)
            self.assertEqual(msg.reply_text.call_args.kwargs["reply_markup"].inline_keyboard[0][0].url, url)
        for url in ("https://soundcloud.com.bad.test/music/test", "https://evil@soundcloud.com/a",
                    "https://evil.test/soundcloud.com/x", "https://soundcloud.com:999/x",
                    "https://youtu.be/abc", "https://soundcloud.com/", "ftp://soundcloud.com/track"):
            self.assertFalse(is_soundcloud_url(url))

    async def test_oversize_rejected_before_downloading(self):
        media = NS(file_size=21 * 1024 ** 2, file_name="beat.wav")
        msg = message(reply_to_message=message(audio=media))
        ctx = NS(user_data={}, bot=NS(get_file=AsyncMock()))
        await uploaded_mp3_command(NS(effective_message=msg), ctx)
        ctx.bot.get_file.assert_not_awaited()
        self.assertIn("20 МБ", msg.reply_text.call_args.args[0])

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
    async def test_command_to_document_with_real_ffmpeg(self):
        async def receive(custom_path):
            Path(custom_path).write_bytes(fixture_wav())

        async def send(document, filename, **kw):
            self.assertEqual(filename, "Тест.mp3")
            with tempfile.TemporaryDirectory() as folder:
                file = Path(folder) / filename
                file.write_bytes(document.read())
                result = subprocess.check_output(
                    ["ffprobe", "-v", "error", "-show_entries", "stream=codec_name",
                     "-of", "csv=p=0", str(file)], text=True)
                self.assertEqual(result.strip(), "mp3")

        media = NS(file_size=32100, file_name="Тест.wav", file_id="fixture")
        msg = message(document=media, reply_document=AsyncMock(side_effect=send))
        ctx = NS(user_data={"bitrate": "128"}, bot=NS(
            get_file=AsyncMock(return_value=NS(download_to_drive=AsyncMock(side_effect=receive)))))
        await uploaded_mp3_command(NS(effective_message=msg), ctx)
        self.assertFalse(await maybe_convert_pending(message(chat_id=2), ctx, media))
        self.assertTrue(await maybe_convert_pending(msg, ctx, media))
        msg.reply_document.assert_awaited_once()
        self.assertFalse(await maybe_convert_pending(msg, ctx, media))

    async def test_soundcloud_route_does_not_run_youtube_download(self):
        from unittest.mock import patch
        from bot import handle_text

        msg = message(text="Вот трек: https://on.soundcloud.com/test")
        with patch("bot.download_mp3") as yt, patch("bot.ai_chat", new_callable=AsyncMock) as ai:
            await handle_text(NS(effective_message=msg), NS(user_data={}))
        yt.assert_not_called()
        ai.assert_not_awaited()
        self.assertIn("SoundCloud", msg.reply_text.call_args.args[0])
