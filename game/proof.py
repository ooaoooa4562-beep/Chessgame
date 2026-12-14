"""Exhaustive forced-mate search for the offline course compiler and audit."""

import chess


def wins_after(b, move, depth):
    b.push(move)
    try:
        if depth == 1:
            return b.is_check() and not any(b.legal_moves)
        replies = list(b.legal_moves)
        if not replies:
            return b.is_check()
        if b.is_insufficient_material() or b.is_seventyfive_moves():
            return False
        for reply in replies:
            b.push(reply)
            try:
                if not any(wins_after(b, m, depth - 1) for m in b.generate_legal_moves()):
                    return False
            finally:
                b.pop()
        return True
    finally:
        b.pop()


def winners(board, depth):
    return [m for m in board.generate_legal_moves() if wins_after(board, m, depth)]


def verify(puzzle):
    """All defences, shortest length, one key per step, any final checkmate."""
    b = chess.Board(puzzle["fen"])
    n = puzzle["mate"]
    line = puzzle["line"]
    if (
        not b.is_valid()
        or b.is_game_over()
        or n not in (1, 2, 3)
        or len(line) != 2 * n - 1
        or b.halfmove_clock >= 95
    ):
        raise ValueError("Invalid position or length")
    for i, uci in enumerate(line):
        move = chess.Move.from_uci(uci)
        if move not in b.legal_moves:
            raise ValueError("Illegal continuation")
        if i % 2 == 0:
            remaining = n - i // 2
            if remaining > 1 and wins_after(b, move, remaining - 1):
                raise ValueError("Shorter mate")
            if i == 0 or remaining > 1:
                if winners(b, remaining) != [move]:
                    raise ValueError("No unique forced key")
        b.push(move)
    if not b.is_checkmate():
        raise ValueError("Missing mate")
