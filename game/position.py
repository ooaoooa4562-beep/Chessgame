"""Vektor evaluation features. Each difference is from White's perspective."""

import chess

# Centralization, pawn progress and shelter, indexed from the player's side.
CENTER = tuple(
    7 - abs(2 * (s % 8) - 7) // 2 - abs(2 * (s // 8) - 7) // 2 for s in range(64)
)
TABLE = (
    (),
    tuple((s // 8) ** 2 + 2 * CENTER[s] for s in range(64)),
    tuple(8 * CENTER[s] for s in range(64)),
    tuple(4 * CENTER[s] for s in range(64)),
    tuple(15 if s // 8 == 6 else 0 for s in range(64)),
    tuple(CENTER),
    tuple(25 * (s in (1, 2, 6)) - 5 * CENTER[s] for s in range(64)),
)
END_KING = tuple(7 * c for c in CENTER)
FEATURES = (
    "pawn",
    "knight",
    "bishop",
    "rook",
    "queen",
    "placement",
    "pair",
    "doubled",
    "shield",
    "activity",
    "tempo",
)
PRIOR = (100, 320, 332, 510, 940, 1, 28, -14, 11, 3, 8)


def features(b):
    endgame = chess.popcount(b.occupied & ~b.pawns) <= 7
    result = [0] * 10
    for color, sign, flip in ((True, 1, 0), (False, -1, 56)):
        own = b.occupied_co[color]
        pawns = own & b.pawns
        placement = activity = 0
        for kind in chess.PIECE_TYPES:
            pieces = b.pieces_mask(kind, color)
            if kind != chess.KING:
                result[kind - 1] += sign * chess.popcount(pieces)
            table = END_KING if endgame and kind == chess.KING else TABLE[kind]
            for sq in chess.scan_forward(pieces):
                placement += table[sq ^ flip]
                if kind in (2, 3, 4):
                    activity += chess.popcount(b.attacks_mask(sq) & ~own)
                elif kind == chess.KING and not endgame:
                    result[8] += sign * chess.popcount(
                        chess.BB_KING_ATTACKS[sq] & pawns
                    )
        result[5] += sign * placement
        result[6] += sign * (chess.popcount(own & b.bishops) >= 2)
        files = pawns | (pawns >> 32)
        files |= files >> 16
        files |= files >> 8
        result[7] += sign * (chess.popcount(pawns) - chess.popcount(files & 255))
        result[9] += sign * activity
    return (*result, 1 if b.turn else -1)


def score(vector, weights):
    return round(sum(x * w for x, w in zip(vector, weights)))
