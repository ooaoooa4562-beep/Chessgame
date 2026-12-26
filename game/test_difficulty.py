from unittest.mock import patch

import chess
from django.test import TestCase

from . import difficulty
from .models import Room
from .views import engine_reply, requested_level


class DifficultyTests(TestCase):
    def setUp(self):
        self.post("auth", initData="")

    def post(self, path, **data):
        return self.client.post("/api/" + path, data, content_type="application/json")

    def test_profiles(self):
        self.assertEqual(list(difficulty.PROFILES), list(range(1, 201)))
        previous_time, previous_depth = 0, 0
        for n, (_, strength, seconds, depth) in difficulty.PROFILES.items():
            self.assertEqual(strength, n)
            self.assertTrue(previous_time < seconds <= 0.7)
            self.assertGreaterEqual(depth, previous_depth)
            previous_time, previous_depth = seconds, depth

    def test_scale_and_legacy_ids_are_distinct(self):
        for n in (1, 10, 22, 37, 70, 90, 95, 100, 101, 102, 157, 199, 200):
            data = self.post("new", mode="bot", difficulty=n, seconds=0).json()
            self.assertEqual(data["difficulty"], n)
            self.assertEqual(data["level"], n)
            self.assertIn(difficulty.PROFILES[n][0], data["black"])
            self.assertFalse(data["grandmaster"])
            self.assertEqual(
                Room.objects.get(pk=data["id"]).level, difficulty.OFFSET + n
            )
        old = self.post("new", mode="bot", level=22, seconds=0).json()
        self.assertIsNone(old["difficulty"])
        self.assertIn("GrandMaster", old["black"])

    def test_invalid_difficulty(self):
        for n in (None, 0, -1, 201, 1001, "100", True, 1.5, {}, []):
            self.assertEqual(
                self.post("new", mode="bot", difficulty=n).status_code, 400
            )
        self.assertEqual(
            self.post("new", mode="bot", level=3, difficulty=80).status_code, 400
        )
        self.assertEqual(
            self.post("new", mode="match", difficulty=101).status_code, 400
        )
        self.assertEqual(
            self.post("new", mode="bot", difficulty=101, grandmaster=True).status_code,
            403,
        )

    def test_rematch_and_openings(self):
        data = self.post(
            "new", mode="bot", color="black", difficulty=101, seconds=0
        ).json()
        self.assertEqual(len(data["moves"]), 1)
        self.assertEqual(data["turn"], "black")
        path = "room/" + data["id"]
        self.post(path + "/resign")
        old = Room.objects.filter(pk=data["id"])
        old.update(white_name="Previous engine")
        response = self.post(path + "/rematch", action="offer").json()
        new = self.client.get("/api/room/" + response["rematch_room"]).json()
        self.assertEqual(new["difficulty"], 101)
        self.assertEqual(new["white"], "Vektor · NEXUS")
        self.assertEqual(old.get().white_name, "Previous engine")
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
        with patch("game.views.vektor.play") as play:
            room = Room(level=requested_level({"difficulty": 199}), seconds=0)
            engine_reply(room, board)
            self.assertEqual(play.call_args.args[2], difficulty.PROFILES[199][2])
            engine_reply(room, board, max_budget=difficulty.DEMO_LIMIT)
            self.assertEqual(play.call_args.args[2], 0.65)

    def test_every_strength_out_of_book(self):
        board = chess.Board()
        board.push_uci("a2a3")
        for n in difficulty.PROFILES:
            with self.subTest(difficulty=n):
                room = Room(
                    level=requested_level({"difficulty": n}, allow_unreal=True),
                    seconds=0,
                )
                self.assertIn(
                    engine_reply(room, board, max_budget=0.015), board.legal_moves
                )
