"""Run with python -m unittest checks.voice_generator. No network or generated fixtures in Git."""

import asyncio
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

import generate_voices as g


class VoiceCompilerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.sample = next((g.PUBLIC / "ru").glob("*.mp3"))
        self.voice = "ru-RU-DmitryNeural"
        self.text = "Тема"
        self.dest = self.root / (g.key(self.text, self.voice, "normal") + ".mp3")

    def test_only_missing_tool_is_reported(self):
        with patch.object(g, "executable", side_effect=lambda name: {"node": "node", "ffmpeg": None}[name]), patch(
            "subprocess.check_output", return_value="v24.0.0"
        ):
            self.assertEqual(g.check_tools(True), ["imageio-ffmpeg"])
            self.assertEqual(g.check_tools(False), [])

    def test_extract_without_dom(self):
        for lang, voices, words in g.sources():
            self.assertGreater(len(words), 800)
            self.assertEqual(len(voices), 2)
            self.assertTrue(all(v.startswith(lang + "-") for v in voices))

    def test_normalize_pack_restore_and_corruption(self):
        g.normalize(self.sample, self.dest)
        with patch.object(g, "PUBLIC", self.root / "public"):
            tracks = {self.text: self.dest}
            phrases = {self.text: "normal"}
            g.publish("ru-m", self.voice, tracks)
            self.assertTrue(g.check_pack("ru-m", self.voice, phrases))
            self.assertFalse(g.check_pack("ru-m", self.voice, {self.text: "urgent"}))
            self.dest.write_bytes(b"bad audio")
            self.assertFalse(g.valid(self.dest))
            g.restore("ru-m", tracks, repair=True)
            self.assertTrue(g.valid(self.dest))
            next((g.PUBLIC / "packs").glob("*.bin")).write_bytes(b"broken")
            self.assertFalse(g.check_pack("ru-m", self.voice, phrases))

    def test_retry_1006_then_success(self):
        from edge_tts.exceptions import ConnectionClosedBeforeAudio

        pacing = g.Pacing()
        attempts = []

        async def respond(client, filename):
            attempts.append(client)
            if len(attempts) == 1:
                raise ConnectionClosedBeforeAudio("no data", close_code=1006)
            Path(filename).write_bytes(self.sample.read_bytes())

        with patch("edge_tts.Communicate.save", respond), patch(
            "asyncio.sleep", new_callable=AsyncMock
        ) as sleep, self.assertLogs(level="ERROR"):
            self.assertTrue(asyncio.run(g.synth(self.text, self.voice, "normal", self.dest, pacing)))
            self.assertEqual(len(attempts), 2)
            self.assertIn(sleep.await_args.args[0], range(15, 18))
            self.assertTrue(g.valid(self.dest))
            self.assertEqual(pacing.delay, 4)
            for _ in range(10):
                asyncio.run(pacing.after_success())
            self.assertEqual(pacing.delay, 3)

    def test_eta_uses_completed_requests(self):
        self.assertIn("расчёт", g.remaining_time([12], 934))
        self.assertEqual(g.remaining_time([6] * 10, 650), "~1 ч 5 мин")

    def test_retries_never_replace_working_audio_on_failure(self):
        self.dest.write_bytes(self.sample.read_bytes())
        save = AsyncMock(side_effect=ConnectionError("close code 1006"))
        with patch("edge_tts.Communicate.save", save), patch(
            "asyncio.sleep", new_callable=AsyncMock
        ) as sleep:
            with self.assertLogs(level="ERROR"):
                self.assertFalse(asyncio.run(g.synth(self.text, self.voice, "normal", self.dest)))
            self.assertEqual(save.await_count, 4)
            waits = [c.args[0] for c in sleep.await_args_list]
            self.assertTrue(all(a <= b <= a+2 for a, b in zip([15, 45, 120], waits)))
            self.assertEqual(self.dest.read_bytes(), self.sample.read_bytes())
