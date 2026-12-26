"""Local Vektor search. No engine process, shared game state or network calls."""

from dataclasses import dataclass
import math
import random
import time

import chess
import chess.engine

from . import bot_strategy, enormous
from .position import features, score
from .vektor_weights import WEIGHTS

MATE = 100000
INF = MATE + 1
VALUES = (0, 100, 320, 332, 510, 940, 20000)


def evaluate(board):
    return score(features(board), WEIGHTS) * (1 if board.turn else -1)


@dataclass(frozen=True)
class Line:
    value: int
    moves: tuple
    depth: int

    def info(self, turn):
        return {
            "pv": self.moves,
            "depth": self.depth,
            "score": chess.engine.PovScore(chess.engine.Cp(self.value), turn),
        }


def priority(b, move):
    if move.promotion:
        return 20000 + VALUES[move.promotion]
    if b.is_capture(move):
        victim = b.piece_type_at(move.to_square) or chess.PAWN
        return 10000 + 10 * VALUES[victim] - VALUES[b.piece_type_at(move.from_square)]
    return 1 if b.is_castling(move) else 0


class Search:
    def __init__(self, board, seconds, tactical_depth):
        self.deadline = time.monotonic() + seconds
        self.board = board.copy()
        self.tactical_depth = tactical_depth
        self.preferred = {}

    def visit(self, depth, alpha, beta, ply):
        if time.monotonic() >= self.deadline:
            raise TimeoutError
        b = self.board
        check = b.is_check()
        # Mate takes precedence over a draw on the last move.
        if check and not any(b.legal_moves):
            return -MATE + ply, ()
        if (
            b.is_insufficient_material()
            or b.halfmove_clock >= 100
            or (b.halfmove_clock >= 8 and b.is_repetition(3))
        ):
            return 0, ()
        full = depth > 0 or check
        best, pv = -INF, ()
        if not full:
            if not any(b.legal_moves):
                return 0, ()
            best = evaluate(b)
            if best >= beta or depth <= -self.tactical_depth:
                return best, ()
            alpha = max(alpha, best)
        elif depth < -self.tactical_depth:
            return evaluate(b), ()
        if full:
            moves = list(b.legal_moves)
            if not moves:
                return 0, ()
        else:
            # Include quiet promotions along with exchanges at the horizon.
            moves = list(
                b.generate_legal_moves(
                    to_mask=b.occupied_co[not b.turn]
                    | (chess.BB_SQUARES[b.ep_square] if b.ep_square is not None else 0)
                    | (chess.BB_RANK_8 if b.turn else chess.BB_RANK_1)
                )
            )
            moves = [m for m in moves if m.promotion or b.is_capture(m)]
        # History from earlier iterations affects move order only, never scores.
        key = (
            b.occupied_co[0],
            b.occupied_co[1],
            b.pawns,
            b.knights,
            b.bishops,
            b.rooks,
            b.queens,
            b.turn,
            b.castling_rights,
            b.ep_square,
        )
        hint = self.preferred.get(key)
        moves.sort(key=lambda m: (m == hint, priority(b, m)), reverse=True)
        for move in moves:
            b.push(move)
            value, tail = self.visit(depth - 1, -beta, -alpha, ply + 1)
            b.pop()
            if -value > best:
                best, pv = -value, (move,) + tail
                if depth > 0:
                    self.preferred[key] = move
                alpha = max(alpha, best)
                if alpha >= beta:
                    break
        return best, pv

    def run(self, max_depth, margin=0, played=None):
        """Return only completed iterations. Score a requested move first with a full window."""
        b = self.board
        if b.is_game_over():
            return []
        moves = sorted(b.legal_moves, key=lambda m: priority(b, m), reverse=True)
        if played is not None and played not in moves:
            raise ValueError("Illegal move")
        complete = []
        for depth in range(1, max_depth + 1):
            lines = []
            alpha = -INF
            if played is not None:
                moves.remove(played)
                moves.insert(0, played)
            try:
                for move in moves:
                    b.push(move)
                    value, tail = self.visit(depth - 1, -INF, -alpha, 1)
                    b.pop()
                    # A fail-low bound cannot be sampled as an exact score.
                    if -value > alpha:
                        lines.append(Line(-value, (move,) + tail, depth))
                        alpha = max(alpha, -value - margin - 1)
            except TimeoutError:
                # This search owns a disposable copy, even on a nested timeout.
                break
            complete = sorted(lines, key=lambda line: line.value, reverse=True)
            winner = complete[0]
            if winner.value >= MATE - depth and played is None:
                break
            moves.remove(winner.moves[0])
            moves.insert(0, winner.moves[0])
        return complete


def play(board, strength, seconds, depth, legacy=None, rng=None):
    if board.is_game_over():
        return None
    rng = rng or random
    # Lower levels explore wider score bands and resolve fewer exchanges.
    temperature = 210 * ((200 - strength) / 199) ** 3
    margin = max(5, round(4 * temperature))
    tactical_depth = min(5, strength // 35)
    lines = Search(board, seconds, tactical_depth).run(depth, margin)
    if not lines:
        return max(board.legal_moves, key=lambda m: priority(board, m))
    best = lines[0]
    if abs(best.value) >= 90000:
        return best.moves[0]
    candidates = [line for line in lines if line.value >= best.value - margin]
    if strength == enormous.LEVEL:
        return enormous.choose(
            board, [line.info(board.turn) for line in candidates[:2]]
        )
    if legacy in bot_strategy.PROFILES:
        return bot_strategy.choose_candidate(
            board, [line.info(board.turn) for line in candidates[:4]], legacy
        )
    weights = [math.exp((line.value - best.value) / temperature) for line in candidates]
    return rng.choices(candidates, weights=weights, k=1)[0].moves[0]


def review(board, move, deep):
    lines = Search(board, 1.6 if deep else 0.45, 5 if deep else 3).run(
        8 if deep else 4, played=move
    )
    if not lines:
        raise TimeoutError
    return lines[0], next(line for line in lines if line.moves[0] == move)
