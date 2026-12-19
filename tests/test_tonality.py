"""Small integration checks; run with the pinned models installed for CNN coverage."""
import asyncio
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import numpy as np
from scipy.io.wavfile import write

from bot import analyze_telegram_audio, handle_text, format_key_result
from key_analyzer import analyze_key, _adjacent_major_bass_preference, _apply_profile_tiebreak, _relative, KEYS

SR=44100


def fixture():
    """An unambiguous A-minor beat: A-C-E, steady low A, quiet percussion."""
    t=np.arange(12*SR)/SR
    root=.28*np.sin(2*np.pi*55*t)
    chord=sum(.095*np.sin(2*np.pi*f*t)+.035*np.sin(4*np.pi*f*t)
              for f in (220,261.6256,329.6276))
    beat_t=t % (60/137)
    knock=.13*np.sin(2*np.pi*48*beat_t)*np.exp(-beat_t*43)
    return (np.tanh(root+chord+knock)*26000).astype(np.int16)


class Tonality(unittest.TestCase):
    def test_refuses_noise_and_one_note(self):
        t=np.arange(9*SR)/SR
        clips=[np.zeros_like(t),np.random.default_rng(42).normal(0,.15,t.size),.2*np.sin(2*np.pi*110*t)]
        for audio in clips:
            with self.subTest(peak=float(np.max(abs(audio)))):
                key,why,_,other=analyze_key(audio.astype(np.float32),SR)
                self.assertEqual(key,"не определена")
                self.assertEqual(other,"")

    def test_relative_pair_is_a_different_mode_not_an_enharmonic_alias(self):
        for i,k in enumerate(KEYS):
            j=_relative(i)
            self.assertEqual(_relative(j),i)
            self.assertNotEqual(KEYS[j].split()[1],k.split()[1])
        self.assertEqual(KEYS[_relative(KEYS.index("G minor"))],"A# major")
        self.assertEqual(KEYS[_relative(KEYS.index("A minor"))],"C major")

    def test_legacy_profile_cannot_flip_fused_mode_for_same_tonic(self):
        for tonic in range(12):
            for winner, candidate in ((tonic, tonic + 12), (tonic + 12, tonic)):
                with self.subTest(winner=KEYS[winner]):
                    scores = np.zeros(24)
                    scores[winner], scores[candidate] = 2.6, 2.35
                    _apply_profile_tiebreak(scores, KEYS[candidate], has_network=True)
                    self.assertEqual(int(np.argmax(scores)), winner)
                    self.assertEqual(scores[candidate], 2.35)
                    _apply_profile_tiebreak(scores, KEYS[candidate], has_network=False)
                    self.assertEqual(int(np.argmax(scores)), candidate)

    def test_legacy_profile_can_still_break_a_tonic_tie(self):
        scores = np.zeros(24)
        scores[0], scores[7] = 2.6, 2.35
        _apply_profile_tiebreak(scores, KEYS[7], has_network=True)
        self.assertEqual(int(np.argmax(scores)), 7)

    def test_close_major_fifth_uses_the_distinguishing_note_in_three_sections(self):
        audio = np.zeros(60 * SR, dtype=np.float32)
        fused = np.zeros(24)
        c, g = KEYS.index("C major"), KEYS.index("G major")
        fused[g], fused[c] = 1.4, 1.2
        supports_c = np.zeros(12)
        supports_c[5:7] = [.13, .006]  # F versus F-sharp, not C versus G loudness.
        contradicts_c = supports_c.copy()
        contradicts_c[5:7] = [.006, .13]
        with patch("key_analyzer._segment", return_value=(None, supports_c)):
            self.assertTrue(_adjacent_major_bass_preference(audio, SR, fused, g, c))
            self.assertFalse(_adjacent_major_bass_preference(audio[:20*SR], SR, fused, g, c))
            self.assertFalse(_adjacent_major_bass_preference(audio, SR, fused, g, c+12))
            fused[g] = 2.
            self.assertFalse(_adjacent_major_bass_preference(audio, SR, fused, g, c))
        fused[g] = 1.4
        with patch("key_analyzer._segment", side_effect=[(None, supports_c), (None, supports_c), (None, contradicts_c)]):
            self.assertFalse(_adjacent_major_bass_preference(audio, SR, fused, g, c))

    def test_key_message_has_no_empty_alternative_or_internal_rating(self):
        line=format_key_result({"key":"A# minor","relative_key":"","key_confidence":"требуется проверка"})
        self.assertEqual(line,"🎹 Вероятная тональность: B♭ minor")
        line=format_key_result({"key":"A minor","relative_key":"C major"})
        self.assertIn("Близкий вариант: C major",line)

    def test_uploaded_audio_and_post_conversion_use_same_key_estimator(self):
        async def exercise(path):
            src=Path(path)
            async def copy_file(custom_path):
                shutil.copyfile(src,custom_path)
            status=SimpleNamespace(edit_text=AsyncMock(),delete=AsyncMock())
            msg=SimpleNamespace(audio=SimpleNamespace(file_name="key-test.wav",file_size=src.stat().st_size,file_id="local"),
                voice=None,document=None,reply_text=AsyncMock(return_value=status),reply_audio=AsyncMock(),
                text="https://youtu.be/0123456789A",chat_id=1)
            transport=SimpleNamespace(get_file=AsyncMock(return_value=SimpleNamespace(download_to_drive=copy_file)),
                send_chat_action=AsyncMock())
            tasks=[]
            app=SimpleNamespace(bot_data={}, create_task=lambda coro, **_: tasks.append(asyncio.create_task(coro)))
            context=SimpleNamespace(bot=transport,user_data={},application=app)
            update=SimpleNamespace(effective_message=msg)
            await analyze_telegram_audio(update,context)
            upload=status.edit_text.await_args.args[0]
            self.assertIn("Тональность: A minor",upload)
            self.assertNotIn("Близкий вариант",upload)
            self.assertIn("BPM:",upload)

            with patch("bot.download_mp3",return_value=(str(src),"local","test",None)):
                await handle_text(update,context)
                await asyncio.gather(*tasks)
            msg.reply_audio.assert_awaited_once()
            output=[c.args[0] for c in msg.reply_text.await_args_list if c.args and "Тональность: " in c.args[0]]
            self.assertEqual(len(output),1)
            self.assertIn("Тональность: A minor",output[0])
            self.assertEqual(upload.split("🥁 BPM: ")[1].splitlines()[0],
                             output[0].split("🥁 BPM: ")[1].splitlines()[0])

        with tempfile.TemporaryDirectory() as folder:
            audiofile=Path(folder)/"A-minor.wav"
            write(audiofile,SR,fixture())
            asyncio.run(exercise(audiofile))
