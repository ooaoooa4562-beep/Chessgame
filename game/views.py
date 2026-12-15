import os
import uuid

import chess
from django.db.models import Q
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from . import arena, matchmaking, puzzles, rewards, rules
from .access import participants, visible_ids
from .api import endpoint, identifier, need, number, text_field
from .models import Profile, Report, Room
from .security import alive, telegram, throttle


@require_GET
@never_cache
def home(request):
    return render(
        request,
        "index.html",
        {"csrf": get_token(request), "bot_username": os.getenv("BOT_USERNAME", "").lstrip("@")},
    )


@require_GET
def health(request):
    return JsonResponse({"ok": True})


def summary(r, uid):
    return {
        "id": str(r.pk),
        "white": r.white_name,
        "black": r.black_name,
        "mode": r.mode,
        "result": r.result,
        "ending": r.ending,
        "plies": len(r.moves),
        "color": "white" if uid == r.white else "black" if uid == r.black else "spectator",
        "seconds": r.seconds,
        "increment": r.increment,
        "pool": r.pool,
        "rated": r.rated,
        "created": r.created,
        "chess960": r.chess960,
        "event": r.event_id,
    }


def active(uid):
    return (
        Room.objects.filter(participants(uid), result="")
        .filter(Q(deadline=None) | Q(deadline__gt=timezone.now()))
        .order_by("-rated", "-started", "-created")
    )


@endpoint("POST", auth=False)
def auth(request, uid, data):
    raw = data.get("initData", "")
    need(isinstance(raw, str) and len(raw) <= 16384, "Некорректные данные")
    if raw:
        uid, name, avatar = telegram(raw)
        p, _ = Profile.objects.update_or_create(
            player=uid, defaults={"name": name, "avatar": avatar}
        )
    else:
        uid = uid or "guest:" + uuid.uuid4().hex
        p, _ = Profile.objects.get_or_create(
            player=uid, defaults={"name": request.session.get("name", "Гость")}
        )
    if request.session.get("player") != uid:
        request.session.flush()
    request.session["player"] = uid
    request.session["name"] = p.name
    alive(uid)
    return {
        "name": p.name,
        "handle": p.handle,
        "avatar": p.avatar,
        "telegram": uid.startswith("tg:"),
        "active": [summary(r, uid) for r in active(uid)[:8]],
        "presets": rules.PRESETS,
        "ratings": rewards.ratings(p),
        "preview": {"fen": chess.STARTING_FEN, **rules.options(chess.Board())},
        "daily": puzzles.catalog()[puzzles.daily_key()]["mate"],
        "unread": p.medals.filter(seen=False).exists(),
    }


@endpoint("POST")
def new(request, uid, data):
    r = matchmaking.new_game(uid, data)
    alive(uid, r.pk)
    return arena.snapshot(r.pk, uid)


@endpoint("POST")
def join(request, uid, data):
    r = matchmaking.join(uid, identifier(data.get("id")))
    alive(uid, r.pk)
    return arena.snapshot(r.pk, uid)


@endpoint()
def room(request, uid, data, code):
    state = arena.snapshot(code, uid, history=data.get("history") == "1")
    alive(uid, code)
    return state


@endpoint("POST")
def action(request, uid, data, code, kind):
    throttle("actions:" + uid, 45, 10)
    return arena.command(code, uid, kind, data)


@endpoint()
def history(request, uid, data):
    page = number(data, "page", 1, 1, 100000)
    rooms = Room.objects.filter(participants(uid)).exclude(result="*").order_by("-created")
    if data.get("rated") == "1":
        rooms = rooms.filter(rated=True)
    if data.get("pool") in (*rules.POOLS, "unlimited"):
        rooms = rooms.filter(pool=data["pool"])
    items = list(rooms[(page - 1) * 50 : page * 50 + 1])
    return {"games": [summary(r, uid) for r in items[:50]], "more": len(items) > 50}


@endpoint()
def live(request, uid, data):
    visible = visible_ids(uid)
    rooms = (
        Room.objects.filter(white__in=visible, black__in=visible, result="", mode__in=arena.ONLINE)
        .exclude(participants(uid))
        .filter(Q(deadline=None) | Q(deadline__gt=timezone.now()))
        .order_by("-started")
    )
    return {"games": [summary(r, uid) for r in rooms[:40]]}


@endpoint("POST")
def report(request, uid, data, code):
    throttle("report:" + uid, 8, 3600)
    r = arena.get_room(code)
    need(uid in (r.white, r.black) and r.black and r.mode in arena.ONLINE, "Нет доступа", 403)
    reason = data.get("reason")
    need(reason in ("fair_play", "abuse", "name", "other"), "Выберите причину")
    details = text_field(data, "details", 600, required=False)
    row, created = Report.objects.get_or_create(
        room=r,
        reporter_id=uid,
        target_id=r.white if r.black == uid else r.black,
        defaults={"reason": reason, "details": details},
    )
    return {"status": row.status, "created": created}
