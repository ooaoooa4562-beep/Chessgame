"""Deterministic tactical checks for the local model and its analysis adapter."""

import random

import chess
from django.test import SimpleTestCase

from . import vektor
from .analysis import analyze
from .position import FEATURES


class VektorTests(SimpleTestCase):
    def test_symmetry_and_material(self):
        board = chess.Board()
        board.push_san("e4")
        board.remove_piece_at(chess.D1)
        self.assertEqual(len(FEATURES), len(vektor.WEIGHTS))
        self.assertGreater(vektor.evaluate(board), 800)
        self.assertEqual(vektor.evaluate(board.mirror()), vektor.evaluate(board))

    def test_mate_in_two_and_stalemate(self):
        board = chess.Board("8/8/8/8/6Q1/2K5/8/k7 w - - 0 1")
        best = vektor.Search(board, 2, 3).run(3)[0]
        self.assertEqual(best.value, vektor.MATE - 3)
        for move in best.moves:
            self.assertIn(move, board.legal_moves)
            board.push(move)
        self.assertTrue(board.is_checkmate())
        self.assertIsNone(vektor.play(board, 200, 0.01, 3))
        board = chess.Board("8/8/8/8/8/1Q6/2K5/k7 b - - 0 1")
        self.assertTrue(board.is_stalemate())
        self.assertIsNone(vektor.play(board, 200, 0.01, 3))

    def test_review_detects_missed_mate_without_changing_history(self):
        board = chess.Board()
        for san in ("f3", "e5", "g4"):
            board.push_san(san)
        snapshot = board.copy()
        report = analyze(board, board.parse_san("Nc6"))
        self.assertEqual(report["best"], "Qh4#")
        self.assertEqual(report["classification"], "Missed")
        self.assertEqual(report["white_cp"], -report["played_cp"])
        self.assertEqual(report["engine"], "Vektor")
        self.assertEqual(board.fen(), snapshot.fen())
        self.assertEqual(board.move_stack, snapshot.move_stack)

    def test_timeout_leaves_input_intact(self):
        board = chess.Board()
        board.push_san("a3")
        snapshot = board.copy()
        self.assertIn(vektor.play(board, 200, 0, 9), board.legal_moves)
        self.assertEqual(board.fen(), snapshot.fen())
        self.assertEqual(board.move_stack, snapshot.move_stack)

    def test_exploration_decreases_with_strength(self):
        board = chess.Board("4k3/8/8/8/8/8/4r3/3QK3 w - - 0 1")
        capture = board.parse_san("Qxe2+")
        # Both levels see the capture. Only the beginner sometimes declines it.
        for strength in (1, 199):
            rng = random.Random(42)
            choices = {vektor.play(board, strength, 0.2, 1, rng=rng) for _ in range(40)}
            self.assertIn(capture, choices)
            self.assertEqual(len(choices) > 1, strength == 1)

    def test_promotion(self):
        board = chess.Board("8/P7/8/8/8/8/7k/4K3 w - - 0 1")
        move = vektor.play(board, 200, 0.5, 2)
        self.assertEqual(move.promotion, chess.QUEEN)
