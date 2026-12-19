"""NEX strategic move selector. Stockfish supplies tactical search scores.

The positional layer never invents moves: only legal engine candidates qualify.
It is deterministic for a given position and evaluated candidate list.
"""

import secrets

import chess

VALUES = {
    chess.PAWN: 100,
    chess.KNIGHT: 320,
    chess.BISHOP: 330,
    chess.ROOK: 500,
    chess.QUEEN: 900,
}
CENTER = (chess.D4, chess.E4, chess.D5, chess.E5)
# Number of root candidates, shallow search cap and maximum acceptable loss
# (centipawns) relative to the best searched candidate. Not measured Elo.
PROFILES = {
    1: (4, 2, 180),
    3: (4, 3, 125),
    5: (3, 4, 90),
    8: (3, 6, 55),
    12: (3, 8, 35),
    18: (2, 10, 15),
}


def build_book(lines):
    entries = {}
    for line in lines:
        board = chess.Board()
        for san in line.split():
            move = board.parse_san(san)
            entries.setdefault(tuple(board.move_stack), set()).add(move)
            board.push(move)
    return {key: tuple(moves) for key, moves in entries.items()}


def opening(board, book):
    if len(board.move_stack) >= 16 or board.root().fen() != chess.STARTING_FEN:
        return None
    choices = book.get(tuple(board.move_stack))
    if choices:
        move = secrets.choice(choices)
        if move in board.legal_moves:
            return move
    return None


def advance(square, color):
    rank = chess.square_rank(square)
    return rank if color else 7 - rank


def material(board, color):
    return sum(
        len(board.pieces(piece, color)) * value for piece, value in VALUES.items()
    )


def phase(board):
    total = sum(
        len(board.pieces(p, c)) * w
        for c in (chess.WHITE, chess.BLACK)
        for p, w in (
            (chess.KNIGHT, 1),
            (chess.BISHOP, 1),
            (chess.ROOK, 2),
            (chess.QUEEN, 4),
        )
    )
    if total >= 18 and board.fullmove_number <= 14:
        return "opening"
    return "endgame" if total <= 8 else "middlegame"


def features(board, color):
    enemy = not color
    stage = phase(board)
    center = sum(min(2, len(board.attackers(color, sq))) * 5 for sq in CENTER)
    center += sum(9 for sq in CENTER if board.color_at(sq) == color)
    development = (
        sum(
            10
            for p in (chess.KNIGHT, chess.BISHOP)
            for sq in board.pieces(p, color)
            if advance(sq, color) > 0
        )
        if stage == "opening"
        else 0
    )
    king = board.king(color)
    safety = 0
    if king is not None and stage != "endgame":
        ring = board.attacks(king)
        safety = -sum(7 for sq in ring if board.is_attacked_by(enemy, sq))
        safety += sum(
            7 for sq in ring if board.piece_at(sq) == chess.Piece(chess.PAWN, color)
        )
        if advance(king, color) == 0 and chess.square_file(king) in (1, 2, 6, 7):
            safety += 14
    pawns = board.pieces(chess.PAWN, color)
    enemy_pawns = board.pieces(chess.PAWN, enemy)
    pawn = 0
    for sq in pawns:
        file = chess.square_file(sq)
        ahead = advance(sq, color)
        passed = not any(
            abs(chess.square_file(t) - file) <= 1 and advance(t, color) > ahead
            for t in enemy_pawns
        )
        pawn += ahead * (5 if passed else 1)
        if passed:
            pawn += 12 + max(0, ahead - 3) * 8
        if not any(abs(chess.square_file(t) - file) == 1 for t in pawns):
            pawn -= 7
    for file in range(8):
        pawn -= max(0, sum(chess.square_file(s) == file for s in pawns) - 1) * 10
    pressure = 0
    exposed = 0
    for sq, p in board.piece_map().items():
        if p.piece_type == chess.KING:
            continue
        attackers = board.attackers(not p.color, sq)
        defenders = board.attackers(p.color, sq)
        if not attackers:
            continue
        value = VALUES[p.piece_type]
        cheapest = min(VALUES.get(board.piece_type_at(a), 2000) for a in attackers)
        # A rough threat signal, not a substitute for tactical search or SEE.
        danger = (
            min(30, value // 20)
            if not defenders
            else min(18, max(0, value - cheapest) // 30)
        )
        if p.color == color:
            exposed += danger
        else:
            pressure += danger
    mobility = sum(
        min(12, len(board.attacks(sq) & ~board.occupied_co[color]))
        for p in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN)
        for sq in board.pieces(p, color)
    )
    king_activity = 0
    if king is not None and stage == "endgame":
        king_activity = 12 - 4 * min(chess.square_distance(king, sq) for sq in CENTER)
    open_files = sum(
        10
        for sq in board.pieces(chess.ROOK, color)
        if not chess.BB_FILES[chess.square_file(sq)] & board.pawns
    )
    pins = sum(
        9
        for sq in chess.scan_forward(board.occupied_co[enemy] & ~board.kings)
        if board.is_pinned(enemy, sq)
    )
    forks = 0
    targets = board.occupied_co[enemy] & ~board.pawns
    for sq in chess.scan_forward(board.occupied_co[color] & ~board.kings):
        if chess.popcount(
            board.attacks_mask(sq) & targets
        ) >= 2 and not board.is_pinned(color, sq):
            forks += 12
    return {
        "open_files": open_files,
        "pins": pins,
        "forks": forks,
        "material": material(board, color) // 25,
        "center": center,
        "development": development,
        "king_safety": safety,
        "pawns": pawn,
        "pressure": pressure,
        "defense": -exposed,
        "mobility": mobility,
        "king_activity": king_activity,
    }


def relative(board, color):
    own, other = features(board, color), features(board, not color)
    return {key: own[key] - other[key] for key in own}


def move_features(board, move, before=None):
    color = board.turn
    before = before if before is not None else relative(board, color)
    after = board.copy(stack=False)
    capture = board.is_capture(move)
    castle = board.is_castling(move)
    check = board.gives_check(move)
    captured = board.piece_type_at(move.to_square) or (chess.PAWN if capture else None)
    after.push(move)
    result = relative(after, color)
    gains = {key: result[key] - before[key] for key in before}
    if castle:
        gains["king_safety"] += 18
    if check:
        gains["pressure"] += 5
    if capture:
        gains["capture"] = min(25, VALUES.get(captured, 100) // 25)
    if move.promotion:
        gains["promotion"] = 40
    if after.is_checkmate():
        gains["mate"] = 10000
    return gains


def choose_candidate(board, infos, level):
    legal = set(board.legal_moves)
    candidates = []
    for info in infos:
        pv = info.get("pv", [])
        score = info.get("score")
        if not pv or pv[0] not in legal or score is None:
            continue
        pov = score.pov(board.turn)
        cp = pov.score(mate_score=100000)
        if cp is not None:
            candidates.append((cp, pv[0]))
    if not candidates:
        return None
    candidates.sort(key=lambda pair: (-pair[0], pair[1].uci()))
    best = candidates[0][0]
    # A known forced mate takes priority; never trade it for a positional bonus.
    if abs(best) > 90000:
        return candidates[0][1]
    if level >= 19:
        return candidates[0][1]
    tolerance = PROFILES[level][2]
    before = relative(board, board.turn)
    scored = []
    for cp, move in candidates:
        if level >= 12 and best >= 0 and cp < 0:
            continue
        if best - cp > tolerance or cp < -90000:
            continue
        gains = move_features(board, move, before)
        if gains.get("mate"):
            return move
        strategy = sum(gains.values())
        # Stronger profiles give engine evaluation more influence.
        weight = 1.6 if level <= 5 else 0.95 if level <= 12 else 0.45
        scored.append((cp + weight * max(-75, min(75, strategy)), cp, move.uci(), move))
    return (
        max(scored, key=lambda x: (x[0], x[1], x[2]))[3] if scored else candidates[0][1]
    )


def select_move(engine, board, level, skill, budget, depth, game):
    import chess.engine

    if level not in PROFILES or budget < 0.055:
        engine.configure({"Skill Level": skill})
        return engine.play(
            board, chess.engine.Limit(time=budget, depth=depth), game=game
        ).move
    count, cap, _ = PROFILES[level]
    engine.configure({"Skill Level": 20})
    infos = engine.analyse(
        board,
        chess.engine.Limit(time=budget, depth=cap),
        multipv=min(count, board.legal_moves.count()),
        game=game,
    )
    if isinstance(infos, dict):
        infos = [infos]
    choice = choose_candidate(board, infos, level)
    if choice is not None:
        return choice
    # An incomplete analysis can omit scores; a legal PV is still usable.
    for info in infos:
        pv = info.get("pv", [])
        if pv and pv[0] in board.legal_moves:
            return pv[0]
    engine.configure({"Skill Level": skill})
    return engine.play(board, chess.engine.Limit(time=0.02), game=game).move


def last_move_goal(board):
    """Describe observed effect, not a claim about Stockfish's private reasoning."""
    if not board.move_stack:
        return ""
    before = board.copy(stack=True)
    move = before.pop()
    gains = move_features(before, move)
    if "mate" in gains:
        return "mate"
    if "promotion" in gains:
        return "promotion"
    if before.is_castling(move):
        return "king_safety"
    if before.is_check():
        return "defense"
    if before.is_capture(move):
        target = before.piece_type_at(move.to_square) or chess.PAWN
        return (
            "capture_queen"
            if target == chess.QUEEN
            else "capture_pawn"
            if target == chess.PAWN
            else "capture"
        )
    key = max(gains, key=gains.get)
    return key if gains[key] > 0 else "position"
