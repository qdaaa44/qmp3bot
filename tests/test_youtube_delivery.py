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


class FilenameTests(unittest.TestCase):
    def test_exact_filename_preserves_full_unicode_title(self):
        title = "Beat " + "длинное название " * 5 + "🎧"
        self.assertEqual(bot.original_mp3_filename(title), title + ".mp3")
        self.assertEqual(bot.original_mp3_filename("Song.mp3"), "Song.mp3")

    def test_unsafe_windows_names_and_utf8_limit(self):
        self.assertEqual(bot.original_mp3_filename("Beat: A/B?"), "Beat： A／B？.mp3")
        self.assertEqual(bot.original_mp3_filename("CON"), "_CON.mp3")
        self.assertEqual(bot.original_mp3_filename(""), "audio.mp3")
        name = bot.original_mp3_filename("🎧" * 100)
        self.assertLessEqual(len(name.encode("utf-8")), 255)
        self.assertTrue(name.endswith(".mp3"))


class StatusDesignTests(unittest.TestCase):
    def test_walker_moves_left_to_right_at_each_tenth(self):
        for percent in range(0, 101, 10):
            with self.subTest(percent=percent):
                filled = percent // 10
                walker = "🕴🏿" if percent == 100 else "🚶🏻‍♂️‍➡️"
                expected = "▰" * filled + walker + "▱" * (10 - filled)
                rendered = bot.format_progress_section("MP3", percent, "test", percent == 100)
                self.assertIn(expected + f"  <b>{percent}%</b>", rendered)
                self.assertEqual(rendered.count(walker), 1)
                self.assertNotIn("🚶🏻‍♂️‍➡️" if percent == 100 else "🕴🏿", rendered)


    def test_finish_pose_only_when_complete(self):
        for progress in (bot.Mp3Progress(), bot.AnalysisProgress()):
            progress.advance(99, "test")
            self.assertIn("🚶🏻‍♂️‍➡️", progress.render("320")[0])
            self.assertNotIn("🕴🏿", progress.render("320")[0])
            progress.finish(True)
            self.assertIn("🕴🏿", progress.render("320")[0])
            self.assertNotIn("🚶🏻‍♂️‍➡️", progress.render("320")[0])

    def test_design_keeps_standard_bar_and_escapes_text(self):
        mp3 = bot.Mp3Progress()
        analysis = bot.AnalysisProgress()
        mp3.advance(50, "Скачивание & запись")
        analysis.advance(30, "Анализ <файла>")
        self.assertIn("<b>MP3 · 320 kbps</b>", mp3.render("320")[0])
        self.assertIn("▰▰▰▰▰🚶🏻‍♂️‍➡️▱▱▱▱▱  <b>50%</b>", mp3.render("320")[0])
        self.assertIn("<i>Скачивание &amp; запись</i>", mp3.render("320")[0])
        self.assertIn("<b>BPM + KEY</b>", analysis.render()[0])
        self.assertIn("<i>Анализ &lt;файла&gt;</i>", analysis.render()[0])
        self.assertIn("<b>BPM + KEY</b>", analysis.render(standalone=True)[0])


class ProgressTests(unittest.IsolatedAsyncioTestCase):
    async def test_byte_progress_and_stage_completion(self):
        progress = bot.Mp3Progress()
        progress.source({"status": "downloading", "downloaded_bytes": 100})
        self.assertIn("размер неизвестен", progress.render("320")[0])
        progress.source({"status": "downloading", "downloaded_bytes": 50, "total_bytes": 100})
        self.assertIn("40%", progress.render("320")[0])
        progress.source({"status": "downloading", "downloaded_bytes": 20, "total_bytes": 100})
        self.assertIn("40%", progress.render("320")[0])
        progress.source({"status": "finished"})
        progress.processing({"postprocessor": "ExtractAudio", "status": "started"})
        self.assertIn("80%", progress.render("320")[0])
        progress.processing({"postprocessor": "ExtractAudio", "status": "finished"})
        self.assertIn("90%", progress.render("320")[0])
        progress.advance(95, "Отправляю файл в Telegram")
        self.assertNotIn("100%", progress.render("320")[0])
        progress.finish(True)
        self.assertIn("100%", progress.render("320")[0])
        self.assertTrue(progress.render("320")[1])

    async def test_progress_updates_one_message_until_file_is_sent(self):
        upload_started = asyncio.Event()
        upload_release = asyncio.Event()
        status = SimpleNamespace(edit_text=AsyncMock())
        async def upload(**_):
            upload_started.set()
            await upload_release.wait()
            return SimpleNamespace(audio=SimpleNamespace(file_id="file"))
        msg = SimpleNamespace(chat_id=42, reply_text=AsyncMock(return_value=status),
                              reply_audio=AsyncMock(side_effect=upload))
        jobs = bot.YoutubeJobs(pending={42: 1})
        with tempfile.TemporaryDirectory() as folder:
            audio = Path(folder) / "fixture.mp3"
            audio.touch()
            with patch("bot.download_mp3", return_value=(str(audio), "fixture", "artist", None)), \
                 patch("bot.analyze_audio_detailed", return_value=analysis_result()):
                task = asyncio.create_task(bot.run_youtube_job(msg, "https://youtu.be/0123456789A", "320", jobs, bot.monotonic()))
                try:
                    await asyncio.wait_for(upload_started.wait(), 2)
                    for _ in range(40):
                        if any("95%" in a.args[0] for a in status.edit_text.await_args_list):
                            break
                        await asyncio.sleep(.1)
                    self.assertTrue(any("95%" in a.args[0] for a in status.edit_text.await_args_list))
                    self.assertFalse(any("100%" in a.args[0] for a in status.edit_text.await_args_list))
                finally:
                    upload_release.set()
                    await asyncio.wait_for(task, 5)
        self.assertIn("100%", status.edit_text.await_args.args[0])
        self.assertEqual(msg.reply_text.await_count, 2)
        self.assertEqual(msg.reply_text.await_args_list[0].kwargs["parse_mode"], "HTML")
        self.assertEqual(status.edit_text.await_args.kwargs["parse_mode"], "HTML")
        self.assertEqual(jobs.pending, {})

    async def test_failed_upload_does_not_show_success(self):
        status = SimpleNamespace(edit_text=AsyncMock())
        msg = SimpleNamespace(chat_id=42, reply_text=AsyncMock(return_value=status),
                              reply_audio=AsyncMock(side_effect=RuntimeError("test upload failure")))
        jobs = bot.YoutubeJobs(pending={42: 1})
        with tempfile.TemporaryDirectory() as folder:
            audio = Path(folder) / "fixture.mp3"
            audio.touch()
            with patch("bot.download_mp3", return_value=(str(audio), "fixture", "artist", None)), \
                 patch("bot.analyze_audio_detailed", return_value=analysis_result()):
                await bot.run_youtube_job(msg, "https://youtu.be/0123456789A", "320", jobs, bot.monotonic())
        self.assertIn("Не удалось", status.edit_text.await_args.args[0])
        self.assertNotIn("100%", status.edit_text.await_args.args[0])
        self.assertEqual(jobs.pending, {})


    async def test_analysis_continues_after_mp3_delivery(self):
        analysis_waiting = threading.Event()
        analysis_release = threading.Event()
        delivered_audio = asyncio.Event()
        status = SimpleNamespace(edit_text=AsyncMock())

        def analyze(path, report):
            report(65, "Определяю тональность")
            analysis_waiting.set()
            if not analysis_release.wait(5):
                raise TimeoutError("test stalled")
            report(95, "Анализ завершён")
            return analysis_result()

        async def upload(**_):
            delivered_audio.set()
            return SimpleNamespace(audio=SimpleNamespace(file_id="file"))

        msg = SimpleNamespace(chat_id=42, reply_text=AsyncMock(return_value=status),
                              reply_audio=AsyncMock(side_effect=upload))
        jobs = bot.YoutubeJobs(pending={42: 1})
        with tempfile.TemporaryDirectory() as folder:
            audio = Path(folder) / "fixture.mp3"
            audio.touch()
            with patch("bot.download_mp3", return_value=(str(audio), "fixture", "artist", None)), \
                 patch("bot.analyze_audio_detailed", side_effect=analyze):
                task = asyncio.create_task(bot.run_youtube_job(msg, "https://youtu.be/0123456789A", "320", jobs, bot.monotonic()))
                try:
                    await asyncio.wait_for(delivered_audio.wait(), 2)
                    self.assertTrue(await asyncio.to_thread(analysis_waiting.wait, 1))
                    for _ in range(40):
                        if any("65%" in a.args[0] and "100%" in a.args[0] for a in status.edit_text.await_args_list):
                            break
                        await asyncio.sleep(.1)
                    self.assertTrue(any("65%" in a.args[0] and "100%" in a.args[0] for a in status.edit_text.await_args_list))
                finally:
                    analysis_release.set()
                    await asyncio.wait_for(task, 5)
        self.assertEqual(status.edit_text.await_args.args[0].count("100%"), 2)
        self.assertEqual(msg.reply_text.await_count, 2)

    async def test_failed_result_does_not_show_analysis_100(self):
        status = SimpleNamespace(edit_text=AsyncMock())
        msg = SimpleNamespace(chat_id=42, reply_text=AsyncMock(return_value=status),
                              reply_audio=AsyncMock(return_value=SimpleNamespace(audio=None)))
        jobs = bot.YoutubeJobs(pending={42: 1})
        with tempfile.TemporaryDirectory() as folder:
            audio = Path(folder) / "fixture.mp3"
            audio.touch()
            with patch("bot.download_mp3", return_value=(str(audio), "fixture", "artist", None)), \
                 patch("bot.analyze_audio_detailed", return_value=analysis_result()), \
                 patch("bot.deliver_youtube_analysis", new=AsyncMock(return_value=False)):
                await bot.run_youtube_job(msg, "https://youtu.be/0123456789A", "320", jobs, bot.monotonic())
        self.assertIn("Анализ не завершён", status.edit_text.await_args.args[0])
        self.assertEqual(status.edit_text.await_args.args[0].count("100%"), 1)

    async def test_uploaded_audio_shows_progress_and_final_result(self):
        status = SimpleNamespace(edit_text=AsyncMock())
        waiting = threading.Event()
        release = threading.Event()
        msg = SimpleNamespace(audio=SimpleNamespace(file_name="fixture.mp3", file_size=20, file_id="file"),
                              voice=None, document=None, reply_text=AsyncMock(return_value=status))
        tg_file = SimpleNamespace(download_to_drive=AsyncMock())
        ctx = SimpleNamespace(user_data={}, bot=SimpleNamespace(get_file=AsyncMock(return_value=tg_file)))

        def analyze(path, report):
            report(65, "Определяю тональность")
            waiting.set()
            if not release.wait(5):
                raise TimeoutError("test stalled")
            return analysis_result()

        with patch("bot.analyze_audio_detailed", side_effect=analyze):
            task = asyncio.create_task(bot.analyze_telegram_audio(SimpleNamespace(effective_message=msg), ctx))
            try:
                self.assertTrue(await asyncio.to_thread(waiting.wait, 2))
                for _ in range(40):
                    messages = msg.reply_text.await_args_list + status.edit_text.await_args_list
                    if any("65%" in a.args[0] for a in messages):
                        break
                    await asyncio.sleep(.1)
                self.assertTrue(any("65%" in a.args[0] for a in msg.reply_text.await_args_list + status.edit_text.await_args_list))
            finally:
                release.set()
                await asyncio.wait_for(task, 5)
        final = status.edit_text.await_args.args[0]
        self.assertIn("100%", final)
        self.assertIn("BPM: 150", final)
        self.assertIn("A minor", final)
        self.assertEqual(msg.reply_text.await_count, 1)


class AnalyzerProgressTests(unittest.TestCase):
    def test_optional_observer_does_not_change_results(self):
        import numpy as np
        import music_analyzer as ma
        audio = np.full(ma.SR * 9, 0.1, dtype=np.float32)
        tempo = (150.0, "test", [], [{"bpm": 150, "weight": 1, "method": "test"}])
        key = ("A minor", "test", [], "")
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / "fixture.wav")
            with patch.object(ma.subprocess, "run"), \
                 patch.object(ma.es, "MonoLoader", return_value=lambda: audio), \
                 patch.object(ma, "_tempo_analysis", return_value=tempo), \
                 patch.object(ma, "analyze_key", return_value=key):
                baseline = ma.analyze_audio_detailed(path)
                events = []
                observed = ma.analyze_audio_detailed(path, lambda p, s: events.append((p, s)))
                broken = ma.analyze_audio_detailed(path, lambda *_: 1 / 0)
        self.assertEqual(baseline, observed)
        self.assertEqual(baseline, broken)
        self.assertEqual([p for p, _ in events], [10, 30, 65, 95])


class DeduplicationTests(unittest.IsolatedAsyncioTestCase):
    async def test_same_link_while_analyzing_and_replayed_update_are_ignored(self):
        analysis_waiting = threading.Event()
        release = threading.Event()
        mp3_sent = asyncio.Event()
        tasks = []
        app = SimpleNamespace(bot_data={}, create_task=lambda coro, **_: tasks.append(asyncio.create_task(coro)))
        ctx = SimpleNamespace(user_data={"bitrate": "320"}, application=app)

        def download(url, folder, bitrate, progress):
            file = Path(folder) / "fixture.mp3"
            file.write_bytes(b"fixture")
            return str(file), "fixture", "artist", None

        def analyze(path, report):
            analysis_waiting.set()
            if not release.wait(5):
                raise TimeoutError("test stalled")
            return analysis_result()

        async def upload(**_):
            mp3_sent.set()
            return SimpleNamespace(audio=SimpleNamespace(file_id="telegram-file-id"))

        def message(url, message_id):
            return SimpleNamespace(text=url, chat_id=42, chat=SimpleNamespace(type="private"),
                                   from_user=SimpleNamespace(id=42), message_id=message_id,
                                   reply_text=AsyncMock(return_value=SimpleNamespace(edit_text=AsyncMock())),
                                   reply_audio=AsyncMock(side_effect=upload))

        first = message("https://youtu.be/0123456789A?si=share", 1)
        duplicate = message("https://www.youtube.com/watch?v=0123456789A", 2)
        with patch("bot.download_mp3", side_effect=download) as dl, \
             patch("bot.analyze_audio_detailed", side_effect=analyze) as analyzer:
            try:
                await bot.handle_text(SimpleNamespace(effective_message=first), ctx)
                await asyncio.wait_for(mp3_sent.wait(), 2)
                self.assertTrue(await asyncio.to_thread(analysis_waiting.wait, 1))
                await bot.handle_text(SimpleNamespace(effective_message=duplicate), ctx)
                self.assertEqual(len(tasks), 1)
                duplicate.reply_text.assert_not_awaited()
                duplicate.reply_audio.assert_not_awaited()
            finally:
                release.set()
                await asyncio.gather(*tasks)
            self.assertEqual(first.reply_audio.await_count, 1)
            self.assertEqual(first.reply_text.await_count, 2)
            dl.assert_called_once()
            analyzer.assert_called_once()
            jobs = app.bot_data["youtube_jobs"]
            self.assertEqual(jobs.inflight, set())
            self.assertEqual(jobs.pending, {})

            # Telegram may replay an already consumed message ID.
            await bot.handle_text(SimpleNamespace(effective_message=first), ctx)
            await bot.handle_text(SimpleNamespace(effective_message=duplicate), ctx)
            self.assertEqual(len(tasks), 1)
            self.assertEqual(first.reply_text.await_count, 2)
            # A deliberate new message after completion can reuse the cached file.
            repeat = message("https://youtu.be/0123456789A", 3)
            await bot.handle_text(SimpleNamespace(effective_message=repeat), ctx)
            await tasks[-1]
            self.assertEqual(len(tasks), 2)
            self.assertEqual(repeat.reply_audio.await_args.kwargs["audio"], "telegram-file-id")
            dl.assert_called_once()
            analyzer.assert_called_once()

    async def test_uncertain_delivery_is_not_retried(self):
        msg = SimpleNamespace(reply_text=AsyncMock(side_effect=TimeoutError("ambiguous response")))
        self.assertFalse(await bot.deliver_youtube_analysis(msg, "result"))
        msg.reply_text.assert_awaited_once()

    async def test_explicit_rate_limit_rejection_can_retry(self):
        msg = SimpleNamespace(reply_text=AsyncMock(side_effect=[bot.RetryAfter(0), None]))
        self.assertTrue(await bot.deliver_youtube_analysis(msg, "result"))
        self.assertEqual(msg.reply_text.await_count, 2)

    async def test_upload_failure_releases_request_key(self):
        status = SimpleNamespace(edit_text=AsyncMock())
        msg = SimpleNamespace(chat_id=42, chat=SimpleNamespace(type="private"),
                              from_user=SimpleNamespace(id=42), reply_text=AsyncMock(return_value=status),
                              reply_audio=AsyncMock(side_effect=RuntimeError("test failure")))
        url = "https://youtu.be/0123456789A"
        request_key = bot.inflight_youtube_key(msg, url, "320")
        jobs = bot.YoutubeJobs(pending={42: 1}, inflight={request_key})
        with tempfile.TemporaryDirectory() as folder:
            audio = Path(folder) / "fixture.mp3"
            audio.touch()
            with patch("bot.download_mp3", return_value=(str(audio), "fixture", "artist", None)), \
                 patch("bot.analyze_audio_detailed", return_value=analysis_result()):
                await bot.run_youtube_job(msg, url, "320", jobs, bot.monotonic(), request_key)
        self.assertEqual(jobs.inflight, set())
        self.assertEqual(jobs.pending, {})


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
            if text.startswith("<b>Q.MP3 AUDIO</b>"):
                await status_release.wait()
                return SimpleNamespace(delete=AsyncMock(), edit_text=AsyncMock())

        def download(url, folder, bitrate, progress):
            self.assertEqual(bitrate, "320")
            file = Path(folder) / "download.mp3"
            file.write_bytes(url.encode())
            return str(file), "Название трека 🎧 — Original", "Artist", None

        def analyze(path, progress=None):
            analysis_started.set()
            if not analysis_release.wait(5):
                raise TimeoutError("test stalled")
            self.assertTrue(Path(path).exists())
            return analysis_result()

        async def submit(url, uploaded):
            async def upload(audio, **kwargs):
                self.assertEqual(audio.read(), url.encode())
                self.assertEqual(kwargs["filename"], "Название трека 🎧 — Original.mp3")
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

        def run_dsp(path, progress=None):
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

    async def test_repeat_reuses_same_file_without_downloading_or_encoding(self):
        chat = SimpleNamespace(type="private")
        status = SimpleNamespace(delete=AsyncMock(), edit_text=AsyncMock())
        msg = SimpleNamespace(chat=chat, chat_id=42, from_user=SimpleNamespace(id=42),
                              reply_text=AsyncMock(return_value=status),
                              reply_audio=AsyncMock(return_value=SimpleNamespace(
                                  audio=SimpleNamespace(file_id="telegram-file-id"))))
        jobs = bot.YoutubeJobs(pending={42: 2})
        url = "https://youtu.be/0123456789A?si=share"
        repeat = "https://www.youtube.com/watch?v=0123456789A"
        with tempfile.TemporaryDirectory() as folder:
            audio = Path(folder) / "fixture.mp3"
            audio.touch()
            with patch("bot.download_mp3", return_value=(str(audio), "fixture", "artist", None)) as dl, \
                 patch("bot.analyze_audio_detailed", return_value=analysis_result()) as analyze:
                await bot.run_youtube_job(msg, url, "320", jobs, bot.monotonic())
                await bot.run_youtube_job(msg, repeat, "320", jobs, bot.monotonic())
            dl.assert_called_once()
            analyze.assert_called_once()
        self.assertEqual(msg.reply_audio.await_args.kwargs["audio"], "telegram-file-id")
        self.assertEqual(jobs.pending, {})

        good = bot.recent_youtube_key(msg, repeat, "320")
        self.assertNotEqual(good, bot.recent_youtube_key(msg, repeat, "128"))
        self.assertIsNone(bot.recent_youtube_key(msg, repeat + "&t=10", "320"))
        self.assertIsNone(bot.recent_youtube_key(msg, repeat + "&list=playlist", "320"))
        msg.from_user.id = 43
        self.assertNotEqual(good, bot.recent_youtube_key(msg, repeat, "320"))
        msg.chat.type = "group"
        self.assertIsNone(bot.recent_youtube_key(msg, repeat, "320"))

    async def test_invalid_cached_reference_and_expiration_use_original_path(self):
        msg = SimpleNamespace(chat=SimpleNamespace(type="private"), chat_id=42,
                              from_user=SimpleNamespace(id=42),
                              reply_text=AsyncMock(return_value=SimpleNamespace(delete=AsyncMock())))
        url = "https://youtu.be/0123456789A"
        key = bot.recent_youtube_key(msg, url, "320")
        for age in (-1, 200):
            jobs = bot.YoutubeJobs(pending={42: 1}, recent={key: (bot.monotonic() + age, "old", "old result")})
            async def send(audio, **kwargs):
                if isinstance(audio, str):
                    raise bot.BadRequest("wrong file identifier")
                return SimpleNamespace(audio=SimpleNamespace(file_id="new"))
            msg.reply_audio = AsyncMock(side_effect=send)
            with tempfile.TemporaryDirectory() as folder:
                audio = Path(folder) / "fixture.mp3"
                audio.touch()
                with patch("bot.download_mp3", return_value=(str(audio), "fixture", "artist", None)) as dl, \
                     patch("bot.analyze_audio_detailed", return_value=analysis_result()):
                    await bot.run_youtube_job(msg, url, "320", jobs, bot.monotonic())
                    dl.assert_called_once()
            self.assertEqual(jobs.recent[key][1], "new")
            self.assertEqual(msg.reply_audio.await_count, 1 if age < 0 else 2)
