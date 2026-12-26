"""Public strength scale. Preserve legacy room IDs and labels."""

from bisect import bisect_right

from . import bot_strategy, enormous

# Public labels remain stable for existing rooms.
LABELS = {
    1: "Новичок",
    10: "Любитель",
    20: "Средний",
    30: "Опытный",
    40: "Эксперт",
    50: "Мастер",
    60: "Кошмар",
    70: "Непредсказуемый",
    80: "Невозможный",
    90: "GrandMaster",
    95: "Titan",
    100: "Absolute",
    101: "NEXUS",
    120: "Pulse",
    140: "Orbit",
    160: "Zenith",
    180: "Apex",
    190: "Omega",
    enormous.LEVEL: "Enormous",
}
STEPS = tuple(LABELS)
OFFSET = 1000
DEMO_LIMIT = 0.65


def profile(value):
    """Label, strength, wall-clock ceiling, iterative depth limit."""
    if type(value) is not int or not 1 <= value <= enormous.LEVEL:
        raise ValueError("Invalid strength")
    label = LABELS[STEPS[bisect_right(STEPS, value) - 1]]
    seconds = 0.02 + (enormous.SEARCH_SECONDS - 0.02) * (value - 1) / (
        enormous.LEVEL - 1
    )
    return label, value, round(seconds, 4), 1 + value // 25


PROFILES = {n: profile(n) for n in range(1, enormous.LEVEL + 1)}
MILESTONES = {n: PROFILES[n] for n in STEPS}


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


BOOK = bot_strategy.build_book(_LINES)


def opening(board):
    return bot_strategy.opening(board, BOOK)
