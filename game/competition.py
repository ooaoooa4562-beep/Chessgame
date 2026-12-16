"""Server-side Elo, study and replay; no external services."""

import chess
import chess.pgn
from functools import lru_cache
from django.db import transaction
from django.db.models import Q, Count
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST
from .models import Room, Profile, Friendship, Rating, RatingChange, Medal, PuzzleResult

CATEGORIES = ("bullet", "blitz", "rapid", "classical")


def category(seconds, increment=0):
    total = seconds + 40 * increment
    return (
        "bullet"
        if total < 180
        else "blitz"
        if total < 600
        else "rapid"
        if total < 1800
        else "classical"
    )


def rating_value(uid, cat):
    return (
        Rating.objects.filter(profile_id=uid, category=cat)
        .values_list("value", flat=True)
        .first()
        or 800
    )


def settle(r):
    # All callers hold the room row lock. Separate records enforce idempotency.
    if not r.rated or r.rating_done or r.result not in ("1-0", "0-1", "1/2-1/2"):
        return
    if (
        not r.white.startswith("tg:")
        or not r.black.startswith("tg:")
        or r.white == r.black
    ):
        return
    with transaction.atomic():
        locked = Room.objects.select_for_update().get(pk=r.pk)
        if locked.rating_done or locked.result not in ("1-0", "0-1", "1/2-1/2"):
            return
        if len(locked.moves) < 2:
            # No rating or league rewards for instant aborts / pre-move agreements.
            locked.rating_done = True
            locked.save(update_fields=["rating_done"])
            r.rating_done = True
            return
        ps = list(
            Profile.objects.select_for_update()
            .filter(pk__in=[r.white, r.black])
            .order_by("pk")
        )
        if len(ps) != 2:
            return
        cat = category(r.seconds, r.increment)
        ratings = {
            p.player: Rating.objects.get_or_create(profile=p, category=cat)[0]
            for p in ps
        }
        w, b = ratings[r.white], ratings[r.black]
        expected = 1 / (1 + 10 ** ((b.value - w.value) / 400))
        score = {"1-0": 1, "0-1": 0, "1/2-1/2": 0.5}[r.result]
        change = round(32 * (score - expected))
        for rr, delta in ((w, change), (b, -change)):
            previous = rr.value
            rr.value = max(100, rr.value + delta)
            rr.games += 1
            rr.save(update_fields=["value", "games"])
            RatingChange.objects.create(
                rating=rr, room=r, before=previous, after=rr.value
            )
        locked.rating_done = True
        locked.save(update_fields=["rating_done"])
        r.rating_done = True
        from .play_modes import award_league

        for p in ps:
            award_league(p, score if p.player == r.white else 1 - score)
            medals(p)


def medals(p, counts=None):
    games = (
        Room.objects.filter(Q(white=p.player) | Q(black=p.player))
        .exclude(mode__in=["local", "demo"])
        .filter(assisted=False)
        .filter(result__in=["1-0", "0-1", "1/2-1/2"])
        .exclude(moves=[])
    )
    wins = games.filter(
        Q(white=p.player, result="1-0") | Q(black=p.player, result="0-1")
    )
    counts = counts or {
        "games": games.count(),
        "wins": wins.count(),
        "draws": games.filter(result="1/2-1/2").count(),
        "friends": Friendship.objects.filter(
            Q(sender=p) | Q(receiver=p), accepted=True
        ).count(),
        "puzzles": PuzzleResult.objects.filter(profile=p).count(),
        "rating": max(
            [800, *Rating.objects.filter(profile=p).values_list("value", flat=True)]
        ),
    }
    rows = []
    labels = {
        "games": "Заверши партий",
        "wins": "Побед",
        "draws": "Ничьих",
        "friends": "Друзей",
        "puzzles": "Задач",
        "rating": "Рейтинг",
    }
    for k, thresholds in {
        "games": [1, 5, 10, 20, 50, 100, 250, 500],
        "wins": [1, 5, 10, 25, 50, 100, 250, 500],
        "draws": [1, 5, 10, 25],
        "friends": [1, 3, 5, 10],
        "puzzles": [1, 5, 10, 20, 30, 50],
        "rating": [900, 1000, 1200, 1500, 1800, 2000],
    }.items():
        for target in thresholds:
            rows.append(
                (
                    k + "_" + str(target),
                    labels[k] + " · " + str(target),
                    counts[k],
                    target,
                )
            )
    # Preserve legacy medal identifiers.
    rows.extend(
        [
            ("first_game", "Первый ход", counts["games"], 1),
            ("first_win", "Первая победа", counts["wins"], 1),
            ("five_wins", "Победитель", counts["wins"], 5),
            ("ten_wins", "Мастер побед", counts["wins"], 10),
            ("marathon", "Марафонец", counts["games"], 20),
            ("friend", "Командный игрок", counts["friends"], 1),
        ]
    )
    earned = set(Medal.objects.filter(profile=p).values_list("key", flat=True))
    specials = wins.aggregate(
        black_wins=Count("pk", filter=Q(black=p.pk)),
        rated_wins=Count("pk", filter=Q(rated=True)),
        mates=Count("pk", filter=Q(ending="checkmate")),
    )
    if "first_mate" in earned or specials["mates"]:
        mate = 1
    else:
        mate = 0
        for moves in wins.filter(ending="").values_list("moves", flat=True).iterator():
            b = chess.Board()
            for m in moves:
                b.push_uci(m)
            if b.is_checkmate():
                mate = 1
                break
    rows.append(("first_mate", "Шах и мат", mate, 1))
    rows.extend(
        [
            ("dark_horse", "Три победы чёрными", specials["black_wins"], 3),
            ("tournament", "Пять рейтинговых побед", specials["rated_wins"], 5),
            ("finisher", "Десять побед матом", specials["mates"], 10),
        ]
    )
    new = {k for k, title, v, t in rows if v >= t and k not in earned}
    if new:
        Medal.objects.bulk_create(
            [Medal(profile=p, key=k) for k in sorted(new)], ignore_conflicts=True
        )
        earned.update(new)
    return [
        {
            "id": k,
            "title": title,
            "description": title,
            "progress": t if k in earned else min(v, t),
            "target": t,
            "unlocked": k in earned,
            "newly_earned": k in new,
        }
        for k, title, v, t in rows
    ]


def user(request):
    uid = request.session.get("player")
    return Profile.objects.filter(pk=uid).first() if uid else None


def error(msg, status=400):
    return JsonResponse({"error": msg}, status=status)


@require_GET
def ratings(request):
    p = user(request)
    if not p:
        return error("Сначала войдите", 401)
    data = {c: 800 for c in CATEGORIES}
    data.update(dict(Rating.objects.filter(profile=p).values_list("category", "value")))
    history = [
        {
            "category": h.rating.category,
            "before": h.before,
            "after": h.after,
            "date": h.created.isoformat(),
        }
        for h in RatingChange.objects.filter(rating__profile=p)
        .select_related("rating")
        .order_by("-created")[:100]
    ]
    return JsonResponse({"ratings": data, "history": history})


@require_GET
def leaders(request):
    p = user(request)
    if not p:
        return error("Сначала войдите", 401)
    c = request.GET.get("category", "blitz")
    if c not in CATEGORIES:
        return error("Неизвестный режим")
    qs = Rating.objects.filter(category=c, games__gt=0).select_related("profile")
    if request.GET.get("friends") == "1":
        ids = [p.pk]
        for f in Friendship.objects.filter(Q(sender=p) | Q(receiver=p), accepted=True):
            ids.append(f.receiver_id if f.sender_id == p.pk else f.sender_id)
        qs = qs.filter(profile_id__in=ids)
    return JsonResponse(
        {
            "items": [
                {"name": r.profile.name, "rating": r.value, "games": r.games}
                for r in qs.order_by("-value", "profile_id")[:50]
            ]
        }
    )


@lru_cache(maxsize=1)
def puzzles():
    # Deterministic synthetic KQK/KRK endgame exercises. Every solution
    # is verified by python-chess; only distinct positions with exactly one mate.
    rows = []
    for piece in (chess.QUEEN, chess.ROOK):
        found = 0
        for bk in (chess.A8, chess.H8, chess.A1, chess.H1):
            if found >= 25:
                break
            for wk in chess.SQUARES:
                if found >= 25:
                    break
                if (
                    chess.square_distance(wk, bk) > 3
                    or chess.square_distance(wk, bk) < 2
                ):
                    continue
                for sq in chess.SQUARES:
                    if sq in (bk, wk):
                        continue
                    b = chess.Board(None)
                    b.set_piece_at(bk, chess.Piece(chess.KING, chess.BLACK))
                    b.set_piece_at(wk, chess.Piece(chess.KING, chess.WHITE))
                    b.set_piece_at(sq, chess.Piece(piece, chess.WHITE))
                    if not b.is_valid() or b.is_game_over():
                        continue
                    solutions = []
                    for m in list(b.legal_moves):
                        b.push(m)
                        mate = b.is_checkmate()
                        b.pop()
                        if mate:
                            solutions.append(m.uci())
                    if len(solutions) == 1:
                        rows.append(
                            (f"endgame-{len(rows) + 1:02}", b.fen(), solutions[0])
                        )
                        found += 1
                        if found >= 25:
                            break
    return tuple(rows)


@require_GET
def puzzle_list(request):
    p = user(request)
    if not p:
        return error("Сначала войдите", 401)
    solved = set(
        PuzzleResult.objects.filter(profile=p).values_list("puzzle", flat=True)
    )
    items = []
    for key, fen, solution in puzzles():
        b = chess.Board(fen)
        items.append(
            {
                "id": key,
                "title": "Мат в один · " + key.split("-")[-1],
                "description": "Найди единственный ход, ставящий мат.",
                "task": "Белые начинают и ставят мат.",
                "fen": fen,
                "legal": [m.uci() for m in b.legal_moves],
                "captures": [m.uci() for m in b.legal_moves if b.is_capture(m)],
                "done": key in solved,
                "puzzle": True,
            }
        )
    return JsonResponse({"items": items, "daily": daily_key()})


def daily_key():
    entries = puzzles()
    return (
        entries[timezone.now().date().toordinal() % len(entries)][0]
        if entries
        else None
    )


def competitive_run(profile):
    from .models import PuzzleRun

    return (
        PuzzleRun.objects.filter(profile=profile, finished=None)
        .filter(Q(deadline=None) | Q(deadline__gt=timezone.now()))
        .exists()
    )


@require_POST
def puzzle_move(request, key):
    p = user(request)
    if not p:
        return error("Сначала войдите", 401)
    if competitive_run(p):
        return error("Сначала заверши испытание", 409)
    row = next((r for r in puzzles() if r[0] == key), None)
    if not row:
        return error("Задача не найдена", 404)
    from .views import parse_move, body

    try:
        m = parse_move(body(request).get("move"))
    except (ValueError, TypeError, KeyError):
        return error("Некорректный ход")
    b = chess.Board(row[1])
    if m not in b.legal_moves:
        return error("Недопустимый ход")
    b.push(m)
    if not b.is_checkmate():
        return JsonResponse({"correct": False, "message": "Попробуй другой ход."})
    PuzzleResult.objects.get_or_create(profile=p, puzzle=key)
    medals(p)
    return JsonResponse(
        {
            "correct": True,
            "fen": b.fen(),
            "message": "Мат! Задача решена.",
            "daily": timezone.now().date().isoformat() if key == daily_key() else None,
        }
    )


@require_GET
def replay(request, code):
    p = user(request)
    if not p:
        return error("Сначала войдите", 401)
    r = (
        Room.objects.filter(Q(white=p.pk) | Q(black=p.pk), pk=code)
        .exclude(result="")
        .first()
    )
    if not r:
        return error("Завершённая партия не найдена", 404)
    b = chess.Board()
    game = chess.pgn.Game()
    safe_name = lambda name: " ".join(
        name.replace(chr(34), "").replace(chr(92), "").split()
    )
    game.headers.update(
        {
            "Event": "Chess",
            "Date": r.created.strftime("%Y.%m.%d"),
            "TimeControl": (str(r.seconds) + "+" + str(r.increment))
            if r.seconds
            else "-",
            "White": safe_name(
                r.white_name.replace("NEX Auto · ", "Chess Auto · ")
                if r.mode == "demo"
                else r.white_name
            ),
            "Black": safe_name(
                r.black_name.replace("NEX Auto · ", "Chess Auto · ")
                if r.mode == "demo"
                else r.black_name
            ),
            "Result": r.result if r.result in ("1-0", "0-1", "1/2-1/2") else "*",
        }
    )
    node = game
    frames = [{"fen": b.fen(), "san": "Старт"}]
    for uci in r.moves:
        m = chess.Move.from_uci(uci)
        san = b.san(m)
        node = node.add_variation(m)
        b.push(m)
        frames.append({"fen": b.fen(), "san": san, "uci": uci})
    return JsonResponse(
        {
            "frames": frames,
            "pgn": game.accept(
                chess.pgn.StringExporter(headers=True, variations=False, comments=False)
            ),
        }
    )


@require_GET
def active(request):
    p = user(request)
    if not p:
        return error("Сначала войдите", 401)
    from .views import board, tick

    with transaction.atomic():
        rooms = (
            Room.objects.select_for_update()
            .filter(Q(white=p.pk) | Q(black=p.pk), result="")
            .order_by("-rated", "-created")[:30]
        )
        for r in rooms:
            tick(r, board(r), timezone.now())
            if not r.result:
                return JsonResponse({"id": str(r.pk)})
    return JsonResponse({"id": None})


@require_GET
def puzzle_hint(request, key):
    from .results import playing_rated

    if playing_rated(request.session.get("player")):
        return error("Заверши активную рейтинговую партию", 409)
    p = user(request)
    if not p:
        return error("Сначала войдите", 401)
    if competitive_run(p):
        return error("Сначала заверши испытание", 409)
    row = next((r for r in puzzles() if r[0] == key), None)
    if not row:
        return error("Задача не найдена", 404)
    return JsonResponse({"square": row[2][:2]})
