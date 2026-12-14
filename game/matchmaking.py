"""Room creation, rating bands and serialised assignment of the only free seat."""

from datetime import timedelta

from django.db import connection, transaction
from django.db.models import F, Q
from django.db.models.functions import Abs
from django.utils import timezone

from . import arena, events, rules
from .access import active_rated, blocked, blocks, friendship
from .api import need, number, text_field
from .models import Friendship, Profile, Rating, Room, Study
from .rewards import locked_players
from .security import throttle


def serialize_queue():
    # A matching row might not yet exist. Locking only SELECT FOR UPDATE would
    # allow two first arrivals to each create a waiting room. SQLite uses IMMEDIATE.
    if connection.vendor == "postgresql":
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [5093453])


def value(uid, pool):
    return (
        Rating.objects.filter(profile_id=uid, pool=pool).values_list("value", flat=True).first()
        or 800
    )


def create_room(
    mode,
    white,
    black,
    seconds,
    increment,
    variant=False,
    *,
    rated=False,
    level=3,
    invited="",
    event=None,
    round=0,
):
    ps = Profile.objects.in_bulk([white, black])
    pool = rules.pool(seconds, increment)
    ratings = dict(
        Rating.objects.filter(profile_id__in=ps, pool=pool).values_list("profile_id", "value")
    )
    now = timezone.now()
    deadline = None
    if black and seconds:
        deadline = now + timedelta(seconds=seconds)
    elif not black:
        deadline = now + (timedelta(minutes=3) if mode == "match" else timedelta(days=1))
    r = Room.objects.create(
        white=white,
        black=black,
        white_name=ps[white].name,
        black_name=(
            "Stockfish"
            if mode == "bot"
            else "Чёрные"
            if mode == "local"
            else ps[black].name
            if black
            else ""
        ),
        white_rating=ratings.get(white, 800),
        black_rating=ratings.get(black, 800),
        mode=mode,
        level=level,
        seconds=seconds,
        increment=increment,
        pool=pool,
        rated=rated,
        white_ms=seconds * 1000,
        black_ms=seconds * 1000,
        chess960=variant,
        start_fen=rules.initial(variant),
        started=now if black else None,
        deadline=deadline,
        invited=invited,
        event=event,
        round=round,
    )
    if deadline:
        events.wake("queue" if mode == "match" and not black else "clocks")
    if invited:
        events.tell(invited, "invite", room=str(r.pk))
    return r


def check_rated(*uids):
    locked_players(uids)
    for uid in uids:
        need(uid.startswith("tg:"), "Рейтинг доступен при входе через Telegram", 403)
        need(not active_rated(uid), "Завершите текущую рейтинговую партию", 409)
        need(
            not Study.objects.filter(
                owner_id=uid, status__in=["queued", "running", "stopping"]
            ).exists(),
            "Дождитесь завершения анализа",
            409,
        )


def seat(r, uid):
    need(not blocked(r.white, uid), "Игрок недоступен", 403)
    if r.rated:
        check_rated(r.white, uid)
    p = Profile.objects.get(pk=uid)
    r.black = uid
    r.black_name = p.name
    r.black_rating = value(uid, r.pool)
    r.started = timezone.now()
    arena.store(r, rules.replay(r)[0])
    for player in (uid, r.white):
        events.tell(player, "start", room=str(r.id))
    return r


def candidates(uid, seconds, inc, variant, rated, rating, now):
    return (
        Room.objects.filter(
            mode="match",
            black="",
            result="",
            seconds=seconds,
            increment=inc,
            chess960=variant,
            rated=rated,
            deadline__gt=now,
        )
        .exclude(white__in=blocks(uid) | {uid})
        .annotate(gap=Abs(F("white_rating") - rating))
        .order_by("gap", "created")
    )


def close_enough(r, now):
    # Expand by 10 points/s after an initial 150 point window.
    return r.pool == "unlimited" or r.gap <= 150 + 10 * (now - r.created).total_seconds()


@transaction.atomic
def new_game(uid, data):
    mode = data.get("mode")
    need(mode in ("friend", "match", "local", "bot"), "Неизвестный режим")
    seconds, inc = rules.control(data)
    level = number(data, "level", 3, 1, 20)
    variant = data.get("chess960", False)
    rated = data.get("rated", False)
    need(type(variant) is bool and type(rated) is bool, "Неверные настройки")
    need(
        not rated or (mode == "match" and not variant and (seconds, inc) in rules.PRESETS),
        "Рейтинговые игры доступны только через подбор со стандартным контролем",
    )
    throttle("create:" + uid, 24)
    invited = ""
    if mode == "match":
        serialize_queue()
        now = timezone.now()
        previous = (
            Room.objects.select_for_update()
            .filter(Q(white=uid) | Q(black=uid), mode="match", result="")
            .order_by("-created")
            .first()
        )
        if previous and not arena.tick(previous, rules.replay(previous)[0], now):
            return previous
        if rated:
            check_rated(uid)
        rating = value(uid, rules.pool(seconds, inc))
        waiting = candidates(uid, seconds, inc, variant, rated, rating, now)
        for r in waiting.select_for_update()[:32]:
            if close_enough(r, now):
                return seat(r, uid)
    elif mode == "friend" and data.get("invite"):
        handle = text_field(data, "invite", 24).lower()
        friend = Profile.objects.filter(handle=handle).first()
        need(
            friend
            and Friendship.objects.filter(friendship(friend.pk, uid), accepted=True).exists()
            and not blocked(uid, friend.pk),
            "Друг не найден",
            404,
        )
        invited = friend.pk
        existing = Room.objects.filter(
            white=uid, invited=invited, result="", black="", deadline__gt=timezone.now()
        ).first()
        if existing:
            return existing
    return create_room(
        mode,
        uid,
        {"bot": "engine", "local": uid}.get(mode, ""),
        seconds,
        inc,
        variant,
        rated=rated,
        level=level,
        invited=invited,
    )


@transaction.atomic
def join(uid, code):
    r = arena.get_room(code, lock=True)
    if uid in (r.white, r.black):
        return r
    need(
        r.mode == "friend" and not r.rated and (not r.invited or r.invited == uid),
        "Это приглашение недоступно",
        403,
    )
    need(
        not r.black and not r.result and (not r.deadline or r.deadline > timezone.now()),
        "Комната закрыта",
        409,
    )
    return seat(r, uid)


@transaction.atomic
def expand_queue():
    """Pair two existing requests as their windows widen. Keep the old id as a redirect."""
    now = timezone.now()
    waiting = Room.objects.filter(mode="match", black="", result="", deadline__gt=now)
    if waiting.count() < 2:
        return False
    serialize_queue()
    for first in waiting.select_for_update().order_by("created")[:64]:
        second = (
            candidates(
                first.white,
                first.seconds,
                first.increment,
                first.chess960,
                first.rated,
                first.white_rating,
                now,
            )
            .select_for_update()
            .first()
        )
        if not second or second.gap > 150 + 10 * (now - first.created).total_seconds():
            continue
        # Both snapshots now point to the same game, including after losing a WS event.
        second.rematch_room = first.pk
        arena.finish(second, rules.replay(second)[0], "*", "matched", now)
        seat(first, second.white)
        return True
    return False
