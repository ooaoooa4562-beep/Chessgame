"""Server-owned puzzle challenges, weekly divisions and opt-in spectator feeds."""

import random
from datetime import timedelta
import chess
from django.db import transaction
from django.db.models import Max, Q, F
from django.utils import timezone
from django.http import JsonResponse
from django.views.decorators.http import require_GET, require_POST
from .models import Profile, Room, PuzzleRun, PuzzleResult, LeagueWeek
from .competition import user, error, puzzles
from .realtime import notify
from .views import body, board, clock, tick, parse_move

TIERS = (
    "Деревянная",
    "Каменная",
    "Бронзовая",
    "Серебряная",
    "Кристальная",
    "Элитная",
    "Чемпионская",
    "Легендарная",
)
# Points required during a completed UTC week to advance one tier.
PROMOTION = (12, 18, 24, 30, 36, 45, 60, 0)


def monday():
    d = timezone.now().date()
    return d - timedelta(days=d.weekday())


def week_for(profile):
    # Caller locks the profile row. Missed weeks do not cause demotion.
    week = monday()
    current = LeagueWeek.objects.filter(profile=profile, week=week).first()
    if current:
        return current
    prev = (
        LeagueWeek.objects.filter(profile=profile, week__lt=week)
        .order_by("-week")
        .first()
    )
    tier = prev.tier if prev else 0
    if prev and tier < 7 and prev.points >= PROMOTION[tier]:
        tier += 1
    return LeagueWeek.objects.create(profile=profile, week=week, tier=tier)


def award_league(profile, score):
    # Called exclusively during idempotent Elo settlement under profile locks.
    row = week_for(profile)
    row.points += 3 if score == 1 else 1 if score == 0.5 else 0
    row.save(update_fields=["points"])


@require_GET
def leagues(request):
    p = user(request)
    if not p:
        return error("Сначала войдите", 401)
    if not p.pk.startswith("tg:"):
        return JsonResponse({"eligible": False, "tiers": list(TIERS)})
    with transaction.atomic():
        p = Profile.objects.select_for_update().get(pk=p.pk)
        row = week_for(p)
        qs = LeagueWeek.objects.filter(week=row.week, tier=row.tier, points__gt=0)
        rank = 1 + qs.filter(points__gt=row.points).count() if row.points else None
        leaders = [
            {"name": r.profile.name, "points": r.points, "mine": r.profile_id == p.pk}
            for r in qs.select_related("profile").order_by("-points", "profile_id")[:30]
        ]
        return JsonResponse(
            {
                "eligible": True,
                "tier": row.tier,
                "tiers": list(TIERS),
                "points": row.points,
                "target": PROMOTION[row.tier],
                "rank": rank,
                "ends": (row.week + timedelta(days=7)).isoformat(),
                "leaders": leaders,
            }
        )


def catalog():
    return {key: (fen, move) for key, fen, move in puzzles()}


def expire(run, now):
    if not run.finished and (
        run.mistakes >= 3
        or run.cursor >= len(run.order)
        or (run.deadline and now >= run.deadline)
    ):
        run.finished = now
        run.save(update_fields=["finished"])


def run_data(run):
    now = timezone.now()
    item = None
    if not run.finished and run.cursor < len(run.order):
        key = run.order[run.cursor]
        fen, _ = catalog()[key]
        b = chess.Board(fen)
        item = {
            "id": key,
            "title": "Задача " + str(run.cursor + 1),
            "description": "Найди мат в один ход.",
            "task": "Белые начинают и ставят мат.",
            "fen": fen,
            "legal": [m.uci() for m in b.legal_moves],
            "captures": [m.uci() for m in b.legal_moves if b.is_capture(m)],
        }
    return {
        "id": str(run.id),
        "mode": run.mode,
        "duration": run.duration,
        "score": run.score,
        "mistakes": run.mistakes,
        "cursor": run.cursor,
        "finished": bool(run.finished),
        "remaining": max(0, (run.deadline - now).total_seconds())
        if run.deadline
        else None,
        "item": item,
    }


@require_POST
def start_run(request):
    p = user(request)
    if not p:
        return error("Сначала войдите", 401)
    data = body(request)
    mode = data.get("mode")
    duration = data.get("duration", 180)
    if mode not in ("rush", "survival") or (
        mode == "rush" and (type(duration) is not int or duration not in (180, 300))
    ):
        return error("Неизвестный режим")
    with transaction.atomic():
        p = Profile.objects.select_for_update().get(pk=p.pk)
        old = (
            PuzzleRun.objects.filter(profile=p, finished__isnull=True)
            .order_by("-started")
            .first()
        )
        if old:
            expire(old, timezone.now())
            if not old.finished:
                return JsonResponse(run_data(old))
        keys = list(catalog())
        random.SystemRandom().shuffle(keys)
        if not keys:
            return error("Задачи недоступны", 503)
        duration = duration if mode == "rush" else 0
        run = PuzzleRun.objects.create(
            profile=p,
            mode=mode,
            order=keys,
            duration=duration,
            deadline=timezone.now() + timedelta(seconds=duration) if duration else None,
        )
        return JsonResponse(run_data(run))


@require_GET
def run_status(request, code):
    p = user(request)
    if not p:
        return error("Сначала войдите", 401)
    with transaction.atomic():
        run = PuzzleRun.objects.select_for_update().filter(pk=code, profile=p).first()
        if not run:
            return error("Попытка не найдена", 404)
        expire(run, timezone.now())
        return JsonResponse(run_data(run))


@require_POST
def run_move(request, code):
    p = user(request)
    if not p:
        return error("Сначала войдите", 401)
    data = body(request)
    with transaction.atomic():
        run = PuzzleRun.objects.select_for_update().filter(pk=code, profile=p).first()
        if not run:
            return error("Попытка не найдена", 404)
        expire(run, timezone.now())
        if run.finished:
            return JsonResponse(run_data(run))
        if type(data.get("cursor")) is not int or data["cursor"] != run.cursor:
            return error("Задача уже изменилась", 409)
        key = run.order[run.cursor]
        fen, solution = catalog()[key]
        try:
            m = parse_move(data.get("move", ""))
        except (ValueError, TypeError):
            return error("Некорректный ход")
        b = chess.Board(fen)
        if m not in b.legal_moves:
            return error("Недопустимый ход")
        correct = m.uci() == solution
        record = False
        if correct:
            record = not PuzzleRun.objects.filter(
                profile=p, mode=run.mode, duration=run.duration, score__gt=run.score
            ).exclude(pk=run.pk).exists()
            run.score += 1
            PuzzleResult.objects.get_or_create(profile=p, puzzle=key)
        else:
            run.mistakes += 1
        # Each submission consumes one position; stale requests cannot score twice.
        run.cursor += 1
        run.save(update_fields=["score", "mistakes", "cursor"])
        expire(run, timezone.now())
        return JsonResponse({**run_data(run), "correct": correct, "record": record})


@require_POST
def stop_run(request, code):
    p = user(request)
    if not p:
        return error("Сначала войдите", 401)
    with transaction.atomic():
        r = PuzzleRun.objects.select_for_update().filter(pk=code, profile=p).first()
        if not r:
            return error("Попытка не найдена", 404)
        if not r.finished:
            r.finished = timezone.now()
            r.save(update_fields=["finished"])
        return JsonResponse(run_data(r))


@require_GET
def run_records(request):
    p = user(request)
    if not p:
        return error("Сначала войдите", 401)
    records = []
    for mode, duration in (("rush", 180), ("rush", 300), ("survival", 0)):
        best = (
            PuzzleRun.objects.filter(profile=p, mode=mode, duration=duration).aggregate(
                best=Max("score")
            )["best"]
            or 0
        )
        records.append({"mode": mode, "duration": duration, "best": best})
    active = (
        PuzzleRun.objects.filter(profile=p, finished=None)
        .filter(Q(deadline=None) | Q(deadline__gt=timezone.now()))
        .order_by("-started")
        .first()
    )
    return JsonResponse(
        {"records": records, "active": run_data(active) if active else None}
    )


def open_rooms():
    return (
        Room.objects.filter(
            mode__in=["match", "friend"],
            rated=False,
            watch_white=True,
            watch_black=True,
        )
        .exclude(black="")
        .exclude(white=F("black"))
    )


@require_GET
def watch_list(request):
    if not user(request):
        return error("Сначала войдите", 401)
    return JsonResponse(
        {
            "items": [
                {
                    "id": str(r.pk),
                    "white": r.white_name,
                    "black": r.black_name,
                    "plies": len(r.moves),
                }
                for r in open_rooms().filter(result="").order_by("-created")[:30]
            ]
        }
    )


@require_GET
def watch(request, code):
    if not user(request):
        return error("Сначала войдите", 401)
    r = open_rooms().filter(pk=code).first()
    if not r:
        return error("Трансляция недоступна", 404)
    b = board(r)
    w, k = clock(r, b, timezone.now())
    if not r.result and r.seconds and min(w, k) <= 0:
        with transaction.atomic():
            r = open_rooms().select_for_update().filter(pk=code).first()
            if not r:
                return error("Трансляция недоступна", 404)
            b = board(r)
            now = timezone.now()
            tick(r, b, now)
            w, k = clock(r, b, now)
    # Read-only payload: no user identifiers, invitation, legal-move hints or actions.
    return JsonResponse(
        {
            "id": str(r.pk),
            "fen": b.fen(),
            "white": r.white_name,
            "black": r.black_name,
            "turn": "white" if b.turn else "black",
            "white_ms": w,
            "black_ms": k,
            "seconds": r.seconds,
            "result": r.result,
            "plies": len(r.moves),
            "last": r.moves[-1] if r.moves else "",
        }
    )


@require_POST
def watch_consent(request, code):
    p = user(request)
    if not p:
        return error("Сначала войдите", 401)
    allowed = body(request).get("allow")
    if type(allowed) is not bool:
        return error("Неверная настройка")
    with transaction.atomic():
        r = (
            Room.objects.select_for_update()
            .filter(
                Q(white=p.pk) | Q(black=p.pk),
                pk=code,
                mode__in=["match", "friend"],
                rated=False,
            )
            .first()
        )
        if not r:
            return error("Настройка недоступна", 404)
        field = "watch_white" if r.white == p.pk else "watch_black"
        setattr(r, field, allowed)
        r.save(update_fields=[field])
        notify(r.pk)
        return JsonResponse(
            {"allowed": allowed, "public": r.watch_white and r.watch_black}
        )
