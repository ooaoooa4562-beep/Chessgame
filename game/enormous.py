"""Fast tactical challenge. Only compare alternatives Stockfish considers close."""
import chess
import chess.engine

from .bot_strategy import build_book, move_features, opening, relative

LEVEL = 200
SEARCH_SECONDS = 0.70
DEFAULT_SECONDS = 300
INCREMENT = 1

# Sound tactical branches. Only follow a continuation if the opponent actually
# played the corresponding line. Otherwise return to a fresh engine search.
_LINES = (
    "e4 e5 Nf3 Nc6 Bc4 Nf6 Ng5 d5 exd5 Na5 Bb5+ c6 dxc6 bxc6 Be2 h6",
    "e4 e5 Nf3 Nc6 Bc4 Bc5 c3 Nf6 d4 exd4 cxd4 Bb4+ Bd2 Bxd2+ Nbxd2 d5",
    "e4 e5 Nf3 Nc6 Bb5 a6 Ba4 Nf6 O-O Be7 Re1 b5 Bb3 O-O c3 d5",
    "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 a6 Be3 e5 Nb3 Be6",
    "d4 d5 c4 e6 Nc3 Nf6 Bg5 Nbd7",
    "d4 Nf6 c4 e6 Nc3 Bb4 e3 O-O Bd3 d5",
    "c4 e5 Nc3 Nf6 Nf3 Nc6 g3 d5",
    "Nf3 d5 d4 Nf6 c4 e6 Nc3 Be7",
)


BOOK = build_book(_LINES)
# Study the defenses against early queen attacks without choosing these attacks as White.
_DEFENSES = build_book(("e4 e5 Qh5 Nc6 Bc4 g6 Qf3 Nf6", "e4 e5 Bc4 Nc6 Qh5 g6 Qf3 Nf6"))
BOOK.update({moves: replies for moves, replies in _DEFENSES.items() if len(moves) >= 3 and len(moves) % 2})


def shortcut(board):
    book_move = opening(board, BOOK)
    if book_move:
        return book_move
    moves = list(board.legal_moves)
    if len(moves) == 1:
        return moves[0]
    # Finish immediately, including online games with very little time left.
    for move in moves:
        if board.gives_check(move):
            after = board.copy(stack=False)
            after.push(move)
            if after.is_checkmate():
                return move
    return None


def _bait(board, move):
    """Can accepting the offered piece allow immediate mate or a royal fork?"""
    line = board.copy(stack=False)
    line.push(move)
    for reply in line.generate_legal_captures(to_mask=chess.BB_SQUARES[move.to_square]):
        line.push(reply)
        for counter in line.legal_moves:
            if not line.gives_check(counter):
                continue
            result = line.copy(stack=False)
            result.push(counter)
            if result.is_checkmate():
                return 60
            targets = result.queens & result.occupied_co[result.turn]
            if result.attacks_mask(counter.to_square) & targets and not result.is_attacked_by(
                result.turn, counter.to_square
            ):
                return 25
        line.pop()
    return 0


def _initiative(board, move, before):
    gains = move_features(board, move, before)
    return (
        3 * gains["forks"] + 2 * gains["pins"] + gains["pressure"]
        + gains["king_safety"] + gains["open_files"] + gains["development"]
        + _bait(board, move)
    )


def choose(board, lines):
    candidates = []
    for line in lines:
        pv, score = line.get("pv"), line.get("score")
        if not pv or score is None or pv[0] not in board.legal_moves:
            continue
        value = score.pov(board.turn).score(mate_score=100000)
        if value is not None:
            candidates.append((value, pv[0], line))
    if not candidates:
        raise chess.engine.EngineError("No legal principal variation")
    candidates.sort(key=lambda entry: entry[0], reverse=True)
    best, move, first = candidates[0]
    if len(candidates) == 1 or abs(best) >= 90000 or first.get("tbhits"):
        return move
    score, alt, second = candidates[1]
    if (
        best - score > 5 or score < 0 <= best
        or first.get("depth") != second.get("depth")
        or any(line.get(k) for line in (first, second) for k in ("lowerbound", "upperbound"))
    ):
        return move
    # Prefer a fork, pin or pressure on the king only as a near-tie breaker.
    before = relative(board, board.turn)
    if _initiative(board, alt, before) > _initiative(board, move, before) + 10:
        return alt
    return move


def search(engine, board, budget, game):
    engine.configure({"Skill Level": 20})
    limit = chess.engine.Limit(time=min(budget, SEARCH_SECONDS))
    if budget < 0.18 or chess.popcount(board.occupied) <= 6:
        return engine.play(board, limit, game=game).move
    lines = engine.analyse(board, limit, game=game, multipv=2)
    return choose(board, lines)
