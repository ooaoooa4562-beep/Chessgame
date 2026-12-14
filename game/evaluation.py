"""NEX analysis, version 1. See docs/ANALYSIS.md for assumptions and thresholds."""

import math

import chess
import chess.engine
from django.conf import settings

from . import rules
from .api import need


def expectation(cp):
    return 100 / (1 + math.exp(-max(-4000, min(4000, cp)) / 210))


def evaluate(uci, b):
    end = b.outcome()
    if end:
        cp = 0 if end.winner is None else (10000 if end.winner else -10000)
        return {
            "cp": cp,
            "mate": 0 if b.is_checkmate() else None,
            "lines": [],
            "depth": 0,
            "terminal": end.termination.name.lower(),
        }
    infos = uci.analyse(
        b, chess.engine.Limit(time=settings.ANALYSIS_MS / 1000, depth=18), multipv=3, game=None
    )
    lines = []
    for info in infos:
        pv = info.get("pv", [])[:6]
        if not pv or "score" not in info:
            continue
        score = info["score"].white()
        lines.append(
            {
                "move": pv[0].uci(),
                "san": b.san(pv[0]),
                "variation": b.variation_san(pv),
                "cp": score.score(mate_score=10000),
                "mate": score.mate(),
            }
        )
    need(lines, "Движок не вернул оценку", 503)
    return {
        "cp": lines[0]["cp"],
        "mate": lines[0]["mate"],
        "depth": infos[0].get("depth", 0),
        "lines": lines,
    }


def sacrifice(b, m):
    if b.is_castling(m) or b.piece_type_at(m.from_square) in (chess.KING, chess.PAWN):
        return False
    value = rules.VALUE[b.piece_at(m.from_square).symbol().lower()]
    victim = b.piece_at(m.to_square)
    if victim:
        value -= rules.VALUE[victim.symbol().lower()]
    if value < 2:
        return False
    after = b.copy(stack=False)
    after.push(m)
    return any(
        reply.to_square == m.to_square and after.is_capture(reply) for reply in after.legal_moves
    )


def classify(b, move, before, after):
    sign = 1 if b.turn else -1
    current = expectation(before["cp"] * sign)
    actual = expectation(after["cp"] * sign)
    lines = before["lines"]
    best = bool(lines and lines[0]["move"] == move.uci())
    gap = current - expectation(sign * lines[1]["cp"]) if len(lines) > 1 else 0
    loss = 0 if best else max(0, current - actual)
    if best and gap >= 8 and actual >= 50 and sacrifice(b, move):
        label = "Brilliant"
    elif best and gap >= 10:
        label = "Great"
    elif best:
        label = "Best"
    elif current >= 75 and actual <= 60:
        label = "Missed"
    elif loss >= 25:
        label = "Blunder"
    elif loss >= 12:
        label = "Mistake"
    elif loss >= 6:
        label = "Inaccuracy"
    elif loss >= 2:
        label = "Good"
    else:
        label = "Excellent"
    return {
        "class": label,
        "loss": round(loss, 2),
        "accuracy": round(100 * math.exp(-loss / 17), 1),
        "best": best,
        "color": rules.turn(b),
    }


def summary(study):
    b = rules.position(study.start_fen, study.chess960)
    moves = []
    accuracy = {"white": [], "black": []}
    for i, uci in enumerate(study.moves):
        if i + 1 >= len(study.positions):
            break
        move = rules.legal(b, uci)
        data = classify(b, move, study.positions[i], study.positions[i + 1])
        moves.append(data)
        accuracy[data["color"]].append(data["accuracy"])
        b.push(move)
    return moves, {k: round(sum(v) / len(v), 1) if v else None for k, v in accuracy.items()}
