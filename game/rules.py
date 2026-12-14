"""Pure chess logic. All live moves and imported variations pass through legal()."""

import secrets
from collections import Counter
from functools import lru_cache

import chess

from .api import Problem, need, number

POOLS = ("bullet", "blitz", "rapid", "classical")
PRESETS = (
    (60, 0),
    (60, 1),
    (120, 1),
    (180, 0),
    (180, 2),
    (300, 0),
    (300, 3),
    (600, 0),
    (600, 5),
    (900, 10),
    (1800, 0),
    (1800, 20),
    (3600, 30),
)
VALUE = {"p": 1, "n": 3, "b": 3, "r": 5, "q": 9, "k": 0}


def pool(seconds, increment=0):
    if not seconds:
        return "unlimited"
    length = seconds + 40 * increment
    if length < 180:
        return "bullet"
    if length < 600:
        return "blitz"
    if length < 1800:
        return "rapid"
    return "classical"


def control(data, timed=False):
    seconds = number(data, "seconds", 300, 0, 21600)
    increment = number(data, "increment", 0, 0, 180)
    need(
        seconds >= 10 or (not seconds and not increment and not timed), "Проверьте контроль времени"
    )
    return seconds, increment


def initial(chess960):
    return chess.Board.from_chess960_pos(secrets.randbelow(960)).shredder_fen() if chess960 else ""


def position(fen="", variant=False):
    try:
        b = chess.Board(fen or chess.STARTING_FEN, chess960=variant)
        need(
            b.is_valid() and b.fullmove_number <= 10000 and b.halfmove_clock <= 10000,
            "Некорректная шахматная позиция",
        )
        return b
    except (ValueError, TypeError, AttributeError, OverflowError):
        raise Problem("Проверьте запись FEN") from None


def legal(b, uci):
    try:
        m = chess.Move.from_uci(uci)
    except (ValueError, TypeError, AttributeError, IndexError):
        raise Problem("Некорректный ход") from None
    need(m and not m.drop and m in b.legal_moves, "Недопустимый ход")
    return m


def paths(b, m):
    if not b.is_castling(m):
        return [m.uci()[:4]]
    rank = "1" if b.turn else "8"
    short = b.is_kingside_castling(m)
    rook = chess.square_name(m.to_square) if b.chess960 else ("h" if short else "a") + rank
    return [
        chess.square_name(m.from_square) + ("g" if short else "c") + rank,
        rook + ("f" if short else "d") + rank,
    ]


def advance(b, m):
    captured = ""
    if b.is_capture(m):
        captured = (
            ("p" if b.turn else "P") if b.is_en_passant(m) else b.piece_at(m.to_square).symbol()
        )
    frame = {
        "ply": len(b.move_stack) + 1,
        "uci": m.uci(),
        "paths": paths(b, m),
        "taken": captured,
        "san": b.san(m),
    }
    b.push(m)
    return {**frame, "fen": b.fen(), "check": b.is_check()}


@lru_cache(maxsize=96)
def _replay(start_fen, variant, moves):
    # No callers receive this Board: is_repetition temporarily mutates its stack.
    b = position(start_fen, variant)
    frames = []
    for uci in moves:
        frames.append(advance(b, legal(b, uci)))
    return b, tuple(frames)


def replay(r):
    moves = tuple(r.moves)
    build = _replay if len(moves) <= 400 else _replay.__wrapped__
    b, frames = build(r.start_fen, r.chess960, moves)
    return b.copy(), frames


def material(b):
    return sum(VALUE[p.symbol().lower()] * (1 if p.color else -1) for p in b.piece_map().values())


def turn(b):
    return "white" if b.turn else "black"


def options(b):
    moves = list(b.legal_moves)
    return {
        "legal": [m.uci() for m in moves],
        "captures": [m.uci() for m in moves if b.is_capture(m)],
    }


def premoves(b):
    # A hint only. The next board must independently admit the move.
    p = b.copy(stack=False)
    p.turn = not b.turn
    p.ep_square = None
    moves = {m.uci() for m in p.generate_pseudo_legal_moves()}
    for sq in p.pieces(chess.PAWN, p.turn):
        for dst in p.attacks(sq):
            if p.color_at(dst) != p.turn:
                for promo in "qrbn" if chess.square_rank(dst) in (0, 7) else [""]:
                    moves.add(chess.square_name(sq) + chess.square_name(dst) + promo)
    return sorted(moves)


def claims(b, frames):
    """An existing claim and/or all legal written moves satisfying FIDE 9.2/9.3."""
    if len(frames) < 7 and b.halfmove_clock < 99:
        return False, []
    if b.is_fifty_moves() or b.is_repetition(3):
        return True, []
    # FEN's default en-passant field exists only when capture is legal.
    if b.halfmove_clock < 99:
        repeated = Counter(f["fen"].rsplit(" ", 2)[0] for f in frames)
        repeated[b.root().fen().rsplit(" ", 2)[0]] += 1
        if all(n < 2 for n in repeated.values()):
            return False, []
    written = []
    for m in list(b.legal_moves):
        if b.is_irreversible(m) and b.halfmove_clock < 99:
            continue
        b.push(m)
        if b.is_fifty_moves() or b.is_repetition(3):
            written.append(m.uci())
        b.pop()
    return False, written


def outcome(b):
    end = b.outcome(claim_draw=False)
    if end:
        return end.result(), end.termination.name.lower()
    return None


def clock(r, b, now):
    w, k = r.white_ms, r.black_ms
    if r.started and r.seconds and not r.result:
        elapsed = max(0, int((now - r.started).total_seconds() * 1000))
        if b.turn:
            w = max(0, w - elapsed)
        else:
            k = max(0, k - elapsed)
    return w, k
