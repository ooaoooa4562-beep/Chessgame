"""Public strength scale. Old Room.level values and clients keep their profiles."""
from bisect import bisect_right
from pathlib import Path
import os
import secrets

import chess

# Milestone: name, Stockfish skill, maximum search time, depth cap (0 = time only).
MILESTONES = {
    1: ("Новичок", 0, 0.05, 1),
    10: ("Любитель", 2, 0.10, 3),
    20: ("Средний", 5, 0.30, 6),
    30: ("Опытный", 8, 0.50, 9),
    40: ("Эксперт", 12, 1.0, 12),
    50: ("Мастер", 16, 2.0, 16),
    60: ("Кошмар", 19, 3.0, 20),
    70: ("Непредсказуемый", 20, 4.0, 0),
    80: ("Невозможный", 20, 5.0, 0),
    90: ("GrandMaster", 20, 8.0, 0),
    95: ("Titan", 20, 12.0, 0),
    100: ("Absolute", 20, 15.0, 0),
    101: ("NEXUS", 20, 18.0, 0),
}
STEPS = tuple(MILESTONES)
# New games are stored in a separate range in the existing small integer field.
OFFSET = 1000
DEMO_LIMIT = 0.65


def profile(value):
    i = bisect_right(STEPS, value) - 1
    start = STEPS[i]
    label, skill, seconds, depth = MILESTONES[start]
    if value != start:
        end = STEPS[i + 1]
        _, target_skill, target_seconds, target_depth = MILESTONES[end]
        fraction = (value - start) / (end - start)
        skill = round(skill + fraction * (target_skill - skill))
        seconds = round(seconds + fraction * (target_seconds - seconds), 3)
        if depth:
            depth = round(depth + fraction * ((target_depth or 30) - depth))
    return label, skill, seconds, depth or None


PROFILES = {n: profile(n) for n in range(1, 102)}


def resolve(data, legacy):
    if "difficulty" in data:
        n = data["difficulty"]
        if "level" not in data and type(n) is int and n in PROFILES:
            return OFFSET + n
        return None
    old = data.get("level", 3)
    return old if type(old) is int and old in legacy else None


def number(level):
    n = level - OFFSET
    return n if n in PROFILES else None


def budget_for(seconds, remaining_ms, increment, board):
    """Spend less in simple positions and reserve enough time for later moves."""
    left = remaining_ms / 1000
    # Longer searches can invest a larger share of the clock, up to ~6%.
    moves = 34 - seconds
    if board.is_check() or board.fullmove_number >= 35:
        moves = max(12, moves * 0.8)
    if board.legal_moves.count() < 5:
        moves *= 2
    allowance = left / moves + 0.65 * increment
    return min(seconds, max(0.01, min(allowance, left - 0.12)))


# Short, conservative main lines, keyed by the exact history from the start.
_LINES = (
    "e4 e5 Nf3 Nc6 Bb5 a6 Ba4 Nf6 O-O Be7",
    "e4 e5 Nf3 Nc6 Bc4 Bc5 c3 Nf6 d3 d6",
    "e4 e5 Nf3 Nc6 d4 exd4 Nxd4 Nf6",
    "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 a6",
    "e4 c5 Nf3 Nc6 d4 cxd4 Nxd4 Nf6 Nc3 d6",
    "e4 c6 d4 d5 Nc3 dxe4 Nxe4 Bf5",
    "e4 e6 d4 d5 Nc3 Nf6 e5 Nfd7",
    "d4 d5 c4 e6 Nc3 Nf6 Bg5 Be7",
    "d4 d5 c4 c6 Nf3 Nf6 Nc3 dxc4",
    "d4 Nf6 c4 e6 Nc3 Bb4 e3 O-O",
    "d4 Nf6 c4 g6 Nc3 Bg7 e4 d6",
    "d4 Nf6 Nf3 d5 Bf4 e6 e3 Bd6",
    "c4 e5 Nc3 Nf6 Nf3 Nc6 g3 d5",
    "Nf3 d5 d4 Nf6 c4 e6 Nc3 Be7",
)


def _book():
    entries = {}
    for line in _LINES:
        board = chess.Board()
        for san in line.split():
            move = board.parse_san(san)
            entries.setdefault(tuple(board.move_stack), set()).add(move)
            board.push(move)
    return {key: tuple(moves) for key, moves in entries.items()}


BOOK = _book()


def opening(board):
    if len(board.move_stack) >= 10 or board.root().fen() != chess.STARTING_FEN:
        return None
    choices = BOOK.get(tuple(board.move_stack))
    if choices:
        move = secrets.choice(choices)
        if move in board.legal_moves:
            return move
    return None


def configure_engine(engine):
    # This instance shares the container with the analysis engine and Django.
    try:
        size = int(os.getenv("BOT_HASH_MB", "16"))
    except ValueError:
        size = 16
    options = {"Threads": 1, "Hash": max(16, min(size, 64))}
    tables = Path(os.getenv("SYZYGY_PATH") or "/opt/syzygy")
    if "SyzygyPath" in engine.options and (tables / "KQvK.rtbw").is_file():
        options.update(SyzygyPath=str(tables.resolve()), SyzygyProbeLimit=4)
    engine.configure(options)
