"""Persist terminal facts at the same instant as the authoritative clock update."""

from datetime import timedelta

from django.db.models import Q, OuterRef, Subquery
from django.utils import timezone

from .models import Profile, Rating, RatingChange, Room


def finish(room, result, reason, now):
    if room.result:
        return
    room.result = result
    room.ending = reason
    room.finished_at = now
    room.draw_by = ""


def timeout(room, board, result):
    remaining = room.white_ms if board.turn else room.black_ms
    finish(room, result, "timeout", room.started + timedelta(milliseconds=remaining))


def facts(room, category, board):
    players = (
        [room.white] if room.mode in ("local", "bot") else [room.white, room.black]
    )
    if room.mode == "demo":
        players = []
    current = Rating.objects.filter(
        profile_id=OuterRef("pk"), category=category
    ).values("value")[:1]
    profiles = {
        uid: (photo, value)
        for uid, photo, value in Profile.objects.filter(pk__in=players)
        .annotate(current=Subquery(current))
        .values_list("pk", "avatar", "current")
    }
    changes = {}
    if room.rated and room.result:
        changes = {
            uid: (before, after)
            for uid, before, after in RatingChange.objects.filter(
                room=room
            ).values_list("rating__profile_id", "before", "after")
        }
    people = {}
    for side, uid in (("white", room.white), ("black", room.black)):
        if uid not in profiles or (side == "black" and room.mode == "local"):
            continue
        change = changes.get(uid)
        people[side] = {
            "avatar": profiles[uid][0],
            "rating": change[1] if change else profiles[uid][1] or 800,
            "delta": change[1] - change[0] if change else None,
        }
    # Old rows do not record resignation vs agreement or the real finish time.
    ending = room.ending
    if not ending and room.result and room.result != "aborted":
        outcome = board.outcome()
        if outcome and outcome.result() == room.result:
            ending = outcome.termination.name.lower()
    duration = None
    if room.finished_at and room.began_at:
        duration = max(
            0, int((room.finished_at - room.began_at).total_seconds() * 1000)
        )
    return {
        "people": people,
        "category": category,
        "ending": ending,
        "duration_ms": duration,
    }


def playing_rated(uid):
    if not uid or not uid.startswith("tg:"):
        return False
    from .views import board, tick
    from django.db import transaction

    query = Room.objects.filter(
        Q(white=uid) | Q(black=uid), rated=True, result=""
    ).exclude(black="")
    # A disconnected player should not be locked out after the flag has fallen.
    for r in query:
        if r.started and (timezone.now() - r.started).total_seconds() * 1000 >= (
            r.black_ms if len(r.moves) % 2 else r.white_ms
        ):
            with transaction.atomic():
                r = Room.objects.select_for_update().get(pk=r.pk)
                tick(r, board(r), timezone.now())
                if r.result:
                    continue
        return True
    return False
