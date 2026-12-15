"""Bounded, on-demand Stockfish analysis of completed participant games."""

import math, os, threading
import chess
import chess.engine
from django.core.cache import cache
from django.db.models import Q
from django.http import JsonResponse
from django.views.decorators.http import require_GET, require_POST
from .models import Room, MoveAnalysis
from .results import playing_rated
from .views import player, body, err, parse_move

ENGINE_SLOT = threading.BoundedSemaphore(1)
MATERIAL = {1: 1, 2: 3, 3: 3, 4: 5, 5: 9, 6: 0}


def classify(loss, best, played, same, forced, sacrifice):
    # NEX heuristics; not the Chess.com proprietary classifier.
    if best >= 90000 and played < 90000:
        return "Missed"
    if forced:
        return "Great"
    if same and sacrifice and played >= 0:
        return "Brilliant"
    if same:
        return "Best"
    if loss <= 15:
        return "Excellent"
    if loss <= 50:
        return "Good"
    if loss <= 100:
        return "Inaccuracy"
    if loss <= 200:
        return "Mistake"
    return "Blunder"


def analyze(b, move, deep=False):
    with chess.engine.SimpleEngine.popen_uci(
        os.getenv("STOCKFISH_PATH", "/usr/games/stockfish"), timeout=5
    ) as e:
        e.configure({"Threads": 1, "Hash": 16})
        turn = b.turn
        limit = chess.engine.Limit(time=0.8 if deep else 0.25, depth=19 if deep else 14)
        best = e.analyse(b, limit)
        chosen = best["pv"][0]
        played = (
            best
            if chosen == move
            else e.analyse(
                b, limit, root_moves=[move]
            )
        )
        best_cp = best["score"].pov(turn).score(mate_score=100000)
        played_cp = played["score"].pov(turn).score(mate_score=100000)
        loss = max(0, best_cp - played_cp)
        piece = b.piece_at(move.from_square)
        victim = b.piece_at(move.to_square)
        best_san = b.san(chosen)
        played_san = b.san(move)
        after = b.copy(stack=False)
        after.push(move)
        # Deliberately conservative sacrifice hint: piece is attacked, undefended,
        # worth at least three pawns, and capture material is smaller.
        sacrifice = bool(
            piece
            and MATERIAL[piece.piece_type] >= 3
            and (
                not victim
                or MATERIAL[piece.piece_type] > MATERIAL[victim.piece_type] + 1
            )
            and after.is_attacked_by(not turn, move.to_square)
            and not after.is_attacked_by(turn, move.to_square)
        )
        pv = best.get("pv", [])[:5]
        return {
            "best": best_san,
            "played": played_san,
            "best_uci": chosen.uci(),
            "pv": [m.uci() for m in pv],
            "best_cp": best_cp,
            "played_cp": played_cp,
            "loss": loss,
            "white_cp": played_cp if turn else -played_cp,
            "classification": classify(
                loss,
                best_cp,
                played_cp,
                chosen == move,
                b.legal_moves.count() == 1,
                sacrifice,
            ),
            "accuracy": round(100 * math.exp(-min(loss, 3000) / 180), 1),
            "depth": played.get("depth", 0),
        }


def accessible(uid, code):
    return (
        Room.objects.filter(Q(white=uid) | Q(black=uid), pk=code)
        .exclude(result="")
        .first()
    )


@require_GET
def cached(request, code):
    uid = player(request)
    if not uid:
        return err("Сначала войдите", 401)
    if playing_rated(uid):
        return err("Заверши активную рейтинговую партию", 409)
    r = accessible(uid, code)
    if not r:
        return err("Завершённая партия не найдена", 404)
    return JsonResponse(
        {
            "items": [
                {"ply": m.ply, **m.data}
                for m in MoveAnalysis.objects.filter(room=r).order_by("ply")
            ],
            "total": len(r.moves),
        }
    )


@require_POST
def move_analysis(request, code):
    uid = player(request)
    if not uid:
        return err("Сначала войдите", 401)
    if playing_rated(uid):
        return err("Заверши активную рейтинговую партию", 409)
    r = accessible(uid, code)
    if not r:
        return err("Завершённая партия не найдена", 404)
    i = body(request).get("ply")
    if type(i) is not int or not 1 <= i <= len(r.moves):
        return err("Неверный номер хода")
    found = MoveAnalysis.objects.filter(room=r, ply=i).first()
    if found:
        return JsonResponse({"ply": i, **found.data})
    # Local rate limiter appropriate for the documented single process.
    key = "analysis:" + uid
    if not cache.add(key, 1, 60):
        try:
            count = cache.incr(key)
        except ValueError:
            cache.add(key, 1, 60)
            count = 1
        if count > 20:
            return err("Лимит анализа: 20 новых ходов в минуту", 429)
    if not ENGINE_SLOT.acquire(blocking=False):
        return err("Движок занят, повтори запрос", 429)
    try:
        b = chess.Board()
        for uci in r.moves[: i - 1]:
            b.push_uci(uci)
        move = chess.Move.from_uci(r.moves[i - 1])
        data = analyze(b, move)
        row, _ = MoveAnalysis.objects.get_or_create(
            room=r, ply=i, defaults={"data": data}
        )
        return JsonResponse({"ply": i, **row.data})
    except (OSError, chess.engine.EngineError, TimeoutError, ValueError):
        return err("Анализ временно недоступен", 503)
    finally:
        ENGINE_SLOT.release()


@require_GET
def retry_position(request, code):
    uid = player(request)
    if not uid:
        return err("Сначала войдите", 401)
    if playing_rated(uid):
        return err("Заверши активную рейтинговую партию", 409)
    r = accessible(uid, code)
    if not r:
        return err("Партия не найдена", 404)
    try:
        i = int(request.GET.get("ply", ""))
    except ValueError:
        return err("Неверный ход")
    a = MoveAnalysis.objects.filter(room=r, ply=i).first()
    if (
        not a
        or not 1 <= i <= len(r.moves)
        or a.data.get("classification")
        not in ("Inaccuracy", "Mistake", "Missed", "Blunder")
    ):
        return err("Сначала проанализируй ошибку", 404)
    b = chess.Board()
    for uci in r.moves[: i - 1]:
        b.push_uci(uci)
    return JsonResponse(
        {
            "fen": b.fen(),
            "legal": [m.uci() for m in b.legal_moves],
            "captures": [m.uci() for m in b.legal_moves if b.is_capture(m)],
            "turn": "white" if b.turn else "black",
        }
    )


@require_POST
def retry_move(request, code):
    uid = player(request)
    if not uid:
        return err("Сначала войдите", 401)
    if playing_rated(uid):
        return err("Заверши активную рейтинговую партию", 409)
    r = accessible(uid, code)
    if not r:
        return err("Партия не найдена", 404)
    data = body(request)
    i = data.get("ply")
    if type(i) is not int or not 1 <= i <= len(r.moves):
        return err("Неверный ход")
    a = MoveAnalysis.objects.filter(room=r, ply=i).first()
    if not a or a.data.get("classification") not in (
        "Inaccuracy",
        "Mistake",
        "Missed",
        "Blunder",
    ):
        return err("Сначала проанализируй ошибку", 404)
    b = chess.Board()
    for uci in r.moves[: i - 1]:
        b.push_uci(uci)
    try:
        m = parse_move(data.get("move", ""))
    except (ValueError, TypeError):
        return err("Некорректный ход")
    if m not in b.legal_moves:
        return err("Недопустимый ход")
    correct = m.uci() == a.data.get("best_uci")
    b.push(m)
    return JsonResponse(
        {
            "correct": correct,
            "fen": b.fen(),
            "message": "Отлично! Это лучший ход по сохранённому анализу."
            if correct
            else "Это допустимый ход, но не найденный движком лучший. Попробуй ещё.",
        }
    )


@require_POST
def deep_analysis(request, code):
    from .premium import active
    uid = player(request)
    if not uid:
        return err("Сначала войдите",401)
    if not active(uid):
        return err("Premium required",403)
    if playing_rated(uid):
        return err("Заверши активную рейтинговую партию",409)
    r=accessible(uid,code)
    if not r:
        return err("Завершённая партия не найдена",404)
    i=body(request).get("ply")
    if type(i) is not int or not 1<=i<=len(r.moves):
        return err("Неверный номер хода")
    key="premium-deep:"+uid+":"+str(code)+":"+str(i)
    found=cache.get(key)
    if found is not None:
        return JsonResponse(found)
    rate="premium-deep-rate:"+uid
    if not cache.add(rate,1,60):
        try:
            if cache.incr(rate)>6:
                return err("Deep analysis limit: 6 new moves/min",429)
        except ValueError:
            cache.set(rate,1,60)
    if not ENGINE_SLOT.acquire(blocking=False):
        return err("Движок занят, повтори запрос",429)
    try:
        b=chess.Board()
        for uci in r.moves[:i-1]:
            b.push_uci(uci)
        result={"ply":i,**analyze(b,chess.Move.from_uci(r.moves[i-1]),deep=True),"deep":True}
        cache.set(key,result,3600)
        return JsonResponse(result)
    except (OSError,chess.engine.EngineError,TimeoutError,ValueError):
        return err("Анализ временно недоступен",503)
    finally:
        ENGINE_SLOT.release()
