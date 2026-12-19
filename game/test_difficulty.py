import os
from pathlib import Path
from unittest import skipUnless
from unittest.mock import patch

import chess
import chess.engine
from django.test import TestCase

from . import difficulty
from .models import Room
from .views import close_bot, engine_reply, requested_level

ENGINE = os.getenv("STOCKFISH_PATH", "/usr/games/stockfish")


class DifficultyTests(TestCase):
    def setUp(self):
        self.post("auth", initData="")

    def post(self, path, **data):
        return self.client.post("/api/" + path, data, content_type="application/json")

    def test_profiles(self):
        previous_skill, previous_time = -1, 0
        for n in range(1, 102):
            _, skill, seconds, depth = difficulty.PROFILES[n]
            self.assertTrue(previous_skill <= skill <= 20)
            self.assertTrue(previous_time < seconds <= 18)
            if n >= 70:
                self.assertEqual(skill, 20)
                self.assertIsNone(depth)
            previous_skill, previous_time = skill, seconds
        for n, limit in [(90, 8), (95, 12), (100, 15), (101, 18)]:
            self.assertEqual(difficulty.PROFILES[n][2], limit)

    def test_scale_and_legacy_ids_are_distinct(self):
        for n in (1, 10, 22, 37, 70, 90, 95, 100, 101):
            data = self.post("new", mode="bot", difficulty=n, seconds=0).json()
            self.assertEqual(data["difficulty"], n)
            self.assertEqual(data["level"], n)
            self.assertIn(difficulty.PROFILES[n][0], data["black"])
            self.assertFalse(data["grandmaster"])
            self.assertEqual(Room.objects.get(pk=data["id"]).level, difficulty.OFFSET + n)
        old = self.post("new", mode="bot", level=22, seconds=0).json()
        self.assertIsNone(old["difficulty"])
        self.assertIn("GrandMaster", old["black"])

    def test_invalid_difficulty(self):
        for n in (None, 0, -1, 102, 1001, "100", True, 1.5, {}, []):
            self.assertEqual(self.post("new", mode="bot", difficulty=n).status_code, 400)
        self.assertEqual(self.post("new", mode="bot", level=3, difficulty=80).status_code, 400)
        self.assertEqual(self.post("new", mode="match", difficulty=101).status_code, 400)
        self.assertEqual(self.post("new", mode="bot", difficulty=101, grandmaster=True).status_code, 403)

    def test_rematch_and_openings(self):
        data = self.post("new", mode="bot", color="black", difficulty=101, seconds=0).json()
        self.assertEqual(len(data["moves"]), 1)
        self.assertEqual(data["turn"], "black")
        path = "room/" + data["id"]
        self.post(path + "/resign")
        new = self.post(path + "/rematch", action="offer").json()
        self.assertEqual(new["difficulty"], 101)
        self.assertEqual(len(new["moves"]), 1)
        for moves, choices in difficulty.BOOK.items():
            board = chess.Board()
            for move in moves:
                board.push(move)
            self.assertTrue(all(move in board.legal_moves for move in choices))
        board = chess.Board()
        board.push_uci("a2a3")
        self.assertIsNone(difficulty.opening(board))

    def test_clock_and_demo_caps(self):
        board = chess.Board()
        board.push_uci("a2a3")
        self.assertLess(difficulty.budget_for(18, 1000, 0, board), 0.1)
        self.assertLess(difficulty.budget_for(18, 1000, 60, board), 1)
        with patch("game.views._bot_engine") as engine:
            self.addCleanup(close_bot)
            room = Room(level=requested_level({"difficulty": 101}), seconds=0)
            engine_reply(room, board)
            self.assertEqual(engine.play.call_args.args[1].time, 18)
            engine_reply(room, board, max_budget=difficulty.DEMO_LIMIT)
            self.assertEqual(engine.play.call_args.args[1].time, 0.65)

    @skipUnless(Path(ENGINE).is_file(), "Stockfish unavailable")
    def test_every_strength_out_of_book(self):
        self.addCleanup(close_bot)
        board = chess.Board()
        board.push_uci("a2a3")
        for n in difficulty.PROFILES:
            with self.subTest(difficulty=n):
                room = Room(level=requested_level({"difficulty": n}, allow_unreal=True), seconds=0)
                self.assertIn(engine_reply(room, board, max_budget=0.03), board.legal_moves)

    @skipUnless(Path(ENGINE).is_file() and (Path(os.getenv("SYZYGY_PATH", "/opt/syzygy")) / "KPvK.rtbw").is_file(), "Syzygy unavailable")
    def test_tablebase_probe(self):
        with chess.engine.SimpleEngine.popen_uci(ENGINE) as engine:
            difficulty.configure_engine(engine)
            board = chess.Board("8/8/8/8/4k3/8/4P3/4K3 w - - 0 1")
            info = engine.analyse(board, chess.engine.Limit(time=0.2))
            self.assertGreater(info.get("tbhits", 0), 0)
