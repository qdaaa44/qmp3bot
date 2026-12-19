import asyncio
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import bot


def analysis_result():
    return dict(bpm=150, key="A minor", bpm_confidence="", key_confidence="", relative_key="",
                candidate_count=0, tempo_hypotheses=[], tempo_candidates=[], key_hypotheses=[])


class YouTubeDelivery(unittest.IsolatedAsyncioTestCase):
    async def test_stalled_status_and_first_analysis_do_not_block_two_mp3_uploads(self):
        first_upload = asyncio.Event()
        second_upload = asyncio.Event()
        status_release = asyncio.Event()
        analysis_release = threading.Event()
        analysis_started = threading.Event()
        tasks = []
        app = SimpleNamespace(bot_data={}, create_task=lambda coro, **_: tasks.append(asyncio.create_task(coro)))
        ctx = SimpleNamespace(user_data={"bitrate": "320"}, application=app)

        async def hold_status(text, **_):
            if text.startswith("Получил ссылку"):
                await status_release.wait()
                return SimpleNamespace(delete=AsyncMock(), edit_text=AsyncMock())

        def download(url, folder, bitrate):
            self.assertEqual(bitrate, "320")
            file = Path(folder) / "download.mp3"
            file.write_bytes(url.encode())
            return str(file), "Title", "Artist", None

        def analyze(path):
            analysis_started.set()
            if not analysis_release.wait(5):
                raise TimeoutError("test stalled")
            self.assertTrue(Path(path).exists())
            return analysis_result()

        async def submit(url, uploaded):
            async def upload(audio, **kwargs):
                self.assertEqual(audio.read(), url.encode())
                self.assertEqual(kwargs["filename"], "Q.mp3")
                uploaded.set()

            msg = SimpleNamespace(text=url, chat_id=42, reply_text=AsyncMock(side_effect=hold_status),
                                  reply_audio=AsyncMock(side_effect=upload))
            await bot.handle_text(SimpleNamespace(effective_message=msg), ctx)
            return msg

        with patch("bot.download_mp3", side_effect=download), patch("bot.analyze_audio_detailed", side_effect=analyze):
            try:
                first = await submit("https://youtu.be/0123456789A", first_upload)
                await asyncio.wait_for(first_upload.wait(), 2)
                self.assertTrue(await asyncio.to_thread(analysis_started.wait, 1))
                second = await submit("https://youtu.be/0123456789B", second_upload)
                await asyncio.wait_for(second_upload.wait(), 2)
                self.assertFalse(status_release.is_set())
                self.assertFalse(analysis_release.is_set())
                self.assertEqual(len(tasks), 2)
                denied = await submit("https://youtu.be/0123456789C", asyncio.Event())
                self.assertIn("Очередь уже заполнена", denied.reply_text.await_args.args[0])
            finally:
                status_release.set()
                analysis_release.set()
                await asyncio.gather(*tasks)
            for msg in (first, second):
                self.assertIn("150", msg.reply_text.await_args.args[0])
            self.assertEqual(app.bot_data["youtube_jobs"].pending, {})

    async def test_upload_and_dsp_overlap(self):
        analyses = threading.Event()

        def run_dsp(path):
            self.assertTrue(Path(path).exists())
            analyses.set()
            return analysis_result()

        async def upload(**_):
            self.assertTrue(await asyncio.to_thread(analyses.wait, 2))

        msg = SimpleNamespace(chat_id=42, reply_text=AsyncMock(return_value=SimpleNamespace(delete=AsyncMock())),
                              reply_audio=AsyncMock(side_effect=upload))
        jobs = bot.YoutubeJobs(pending={42: 1})
        with tempfile.TemporaryDirectory() as folder:
            audio = Path(folder) / "fixture.mp3"
            audio.touch()
            with patch("bot.download_mp3", return_value=(str(audio), "fixture", "artist", None)), \
                 patch("bot.analyze_audio_detailed", side_effect=run_dsp):
                await bot.run_youtube_job(msg, "https://youtu.be/0123456789A", "320", jobs, bot.monotonic())
        self.assertIn("150", msg.reply_text.await_args.args[0])
