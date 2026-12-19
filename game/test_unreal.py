from datetime import timedelta
from unittest.mock import Mock, patch

import chess
import chess.engine
from django.test import TestCase
from django.utils import timezone

from . import difficulty, enormous
from .models import Room
from .views import engine_reply, finish_move


class UnrealTests(TestCase):
    def setUp(self):
        self.post("auth", initData="")

    def post(self, path, **data):
        return self.client.post("/api/" + path, data, content_type="application/json")

    def test_secret_mode_is_a_separate_unrated_challenge(self):
        self.assertNotIn(200, difficulty.MILESTONES)
        for n in (102, 199, 201, "200", 200.0):
            self.assertEqual(self.post("new", mode="bot", difficulty=n).status_code, 400)
        for mode in ("match", "friend", "local"):
            self.assertEqual(self.post("new", mode=mode, difficulty=200).status_code, 400)
        result = self.post("new", mode="bot", seconds=0, difficulty=200, rated=True).json()
        self.assertTrue(result["unreal"])
        self.assertFalse(result["rated"])
        self.assertEqual(result["black"], "Enormous")
        self.assertEqual((result["seconds"], result["increment"]), (300, 1))
        ordinary = self.post("new", mode="bot", difficulty=101, seconds=180, increment=2).json()
        self.assertFalse(ordinary["unreal"])
        self.assertEqual(ordinary["increment"], 2)

    def test_opening_and_rematch_as_black(self):
        with patch("game.views._open_engine") as engine:
            data = self.post("new", mode="bot", color="black", difficulty=200, seconds=180, increment=10).json()
            self.assertEqual(data["white"], "Enormous")
            self.assertEqual(data["turn"], "black")
            self.assertEqual(len(data["moves"]), 1)
            self.assertEqual(data["increment"], 1)
            path = "room/" + data["id"]
            self.post(path + "/resign")
            other = self.post(path + "/rematch", action="offer").json()
            self.assertEqual(other["difficulty"], 200)
            self.assertEqual((other["seconds"], other["increment"]), (180, 1))
            self.assertEqual(other["turn"], "black")
            engine.assert_not_called()

    def test_increment_only_for_mover_and_no_double_credit(self):
        data = self.post("new", mode="bot", seconds=60, difficulty=200).json()
        room = Room.objects.get(pk=data["id"])
        board = chess.Board()
        now = timezone.now()
        room.started = now
        finish_move(room, board, chess.Move.from_uci("e2e4"), now + timedelta(milliseconds=250))
        self.assertEqual((room.white_ms, room.black_ms), (60750, 60000))
        finish_move(room, board, chess.Move.from_uci("e7e5"), now + timedelta(milliseconds=850))
        self.assertEqual((room.white_ms, room.black_ms), (60750, 60400))
        path = "room/" + data["id"] + "/move"
        self.assertEqual(self.post(path, move="e2e5", ply=0).status_code, 400)
        self.assertEqual(self.post(path, move="e2e4", ply=0).status_code, 200)
        room.refresh_from_db()
        clocks = room.white_ms, room.black_ms
        self.assertEqual(self.post(path, move="e2e4", ply=0).status_code, 409)
        room.refresh_from_db()
        self.assertEqual((room.white_ms, room.black_ms), clocks)

    def test_mate_and_early_queen_defense(self):
        b = chess.Board()
        for san in ("f3", "e5", "g4"):
            b.push_san(san)
        self.assertEqual(b.san(enormous.shortcut(b)), "Qh4#")
        b.reset()
        for san in ("e4", "e5", "Qh5", "Nc6", "Bc4"):
            b.push_san(san)
        self.assertEqual(b.san(enormous.shortcut(b)), "g6")
        for moves, replies in enormous.BOOK.items():
            b.reset()
            for move in moves:
                b.push(move)
            self.assertTrue(all(move in b.legal_moves for move in replies))

    def test_trap_only_breaks_close_ties(self):
        b = chess.Board("6k1/5ppp/4n3/8/8/2Q5/8/R5K1 w - - 0 1")
        quiet, bait = b.parse_san("Ra2"), b.parse_san("Qc5")
        # Qc5 invites ...Nxc5, which allows Ra8#.
        def line(move, score):
            return {"pv": [move], "depth": 12, "score": chess.engine.PovScore(score, b.turn)}

        first = line(quiet, chess.engine.Cp(30))
        trap = line(bait, chess.engine.Cp(28))
        self.assertEqual(enormous.choose(b, [first, trap]), bait)
        self.assertEqual(enormous.choose(b, [first, line(bait, chess.engine.Cp(20))]), quiet)
        self.assertEqual(enormous.choose(b, [line(quiet, chess.engine.Mate(3)), trap]), quiet)
        self.assertFalse(b.move_stack)

    def test_fast_search_and_shared_engine_contention(self):
        b = chess.Board()
        b.push_san("a3")
        room = Room(level=difficulty.OFFSET + 200, seconds=300, black_ms=300000, increment=1)
        engine = Mock()
        move = b.parse_san("e5")
        engine.analyse.return_value = [
            {"score": chess.engine.PovScore(chess.engine.Cp(18), b.turn), "pv": [move]}
        ]
        with patch("game.views._bot_lock") as lock, patch("game.views._open_engine") as spare:
            lock.acquire.return_value = False
            spare.return_value.__enter__.return_value = engine
            self.assertEqual(engine_reply(room, b), move)
        engine.configure.assert_called_with({"Skill Level": 20})
        self.assertLessEqual(engine.analyse.call_args.args[1].time, 0.7)
        self.assertEqual(engine.analyse.call_args.kwargs["multipv"], 2)
        self.assertEqual(lock.acquire.call_count, 1)
        engine.play.return_value.move = move
        self.assertEqual(enormous.search(engine, b, 0.05, "short"), move)
        self.assertEqual(engine.play.call_args.args[1].time, 0.05)
