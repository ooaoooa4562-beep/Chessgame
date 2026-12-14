"""Authoritative room transactions shared by HTTP, WebSockets and the deadline worker."""

from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from . import engine, events, rules
from .access import allow_view, blocked
from .api import Problem, need, number
from .models import Profile, Room, Tournament
from .rewards import record
from .security import cached

DRAW = "1/2-1/2"
ONLINE = ("match", "friend", "tournament")


def get_room(code, *, lock=False):
    query = Room.objects.select_for_update() if lock else Room.objects
    r = query.filter(pk=code).first()
    need(r, "Партия не найдена", 404)
    return r


def store(r, board):
    r.revision += 1
    if r.result:
        r.deadline = None
    elif r.started and r.seconds:
        ms = r.white_ms if board.turn else r.black_ms
        r.deadline = r.started + timedelta(milliseconds=ms)
    elif r.started:
        r.deadline = None
    r.save()
    events.changed(r)
    if r.deadline:
        events.wake("clocks")


def finish(r, b, result, ending, now):
    if r.result:
        return
    r.white_ms, r.black_ms = rules.clock(r, b, now)
    r.result, r.ending, r.finished, r.draw_by = result, ending, now, ""
    event = Tournament.objects.select_for_update().get(pk=r.event_id) if r.event_id else None
    store(r, b)
    record(r, b)
    if r.event_id:
        from .tournaments import scored

        scored(event)


def tick(r, b, now):
    if r.result:
        return False
    if not r.black and r.deadline and r.deadline <= now:
        finish(r, b, "*", "expired", now)
        return True
    w, k = rules.clock(r, b, now)
    if r.black and r.started and r.seconds and (w == 0 or k == 0):
        winner = w > 0
        result = DRAW if b.has_insufficient_material(winner) else ("1-0" if winner else "0-1")
        finish(r, b, result, "timeout", now)
        return True
    return False


@transaction.atomic
def expire(code):
    r = get_room(code, lock=True)
    if not r.result:
        tick(r, rules.replay(r)[0], timezone.now())
    return r


def sweep(limit=64):
    due = list(
        Room.objects.filter(result="", deadline__lte=timezone.now())
        .order_by("deadline")
        .values_list("id", flat=True)[:limit]
    )
    for code in due:
        expire(code)
    return len(due)


def readable(code, uid):
    r = get_room(code)
    players = Profile.objects.in_bulk([r.white, r.black])
    allow_view(r, uid, players)
    if r.deadline and r.deadline <= timezone.now() and not r.result:
        r = expire(code)
        players = Profile.objects.in_bulk([r.white, r.black])
        allow_view(r, uid, players)
    return r, players


def offer(by, uid):
    return ("mine" if by == uid else "incoming") if by else ""


def snapshot(code, uid, *, history=False):
    r, players = readable(code, uid)
    b, frames = rules.replay(r)
    color = "white" if uid == r.white else "black" if uid == r.black else "spectator"
    active = bool(not r.result and r.black)
    can_move = active and (r.mode == "local" or color == rules.turn(b))
    waiting = not r.black and not r.result
    legal = rules.options(b) if can_move else {"legal": [], "captures": []}
    premove = active and not can_move and color != "spectator" and r.mode != "local"
    claim, written = rules.claims(b, frames) if can_move else (False, [])
    at = timezone.now()
    w, k = rules.clock(r, b, at)
    people = {}
    for side, player_id in (("white", r.white), ("black", r.black)):
        p = players.get(player_id)
        if p and not (side == "black" and r.mode == "local"):
            here = cached("get", f"here:{r.id}:{p.pk}") if p.show_online else None
            people[side] = {
                "handle": p.handle,
                "avatar": p.avatar,
                "online": bool(here) if p.show_online else None,
            }
    participant = color != "spectator"
    changes = {}
    if r.rated and r.result:
        for entry in r.changes.all():
            changes["white" if entry.profile_id == r.white else "black"] = {
                "before": entry.before,
                "after": entry.after,
            }
    return {
        "id": str(r.id),
        "revision": r.revision,
        "fen": b.fen(),
        "turn": rules.turn(b),
        "color": color,
        "white": r.white_name,
        "black": r.black_name,
        "people": people,
        "waiting": waiting,
        "mode": r.mode,
        "level": r.level,
        "chess960": r.chess960,
        "start_fen": r.start_fen or b.root().fen(),
        "frames": frames if history else frames[-2:],
        "can_move": can_move,
        **legal,
        "premoves": rules.premoves(b) if premove else [],
        "moves": [f["san"] for f in frames],
        "last": r.moves[-1] if r.moves else "",
        "taken": "".join(f["taken"] for f in frames),
        "material": rules.material(b),
        "check": b.is_check(),
        "result": r.result,
        "ending": r.ending,
        "claim": claim,
        "claim_moves": written,
        "white_ms": w,
        "black_ms": k,
        "seconds": r.seconds,
        "increment": r.increment,
        "server_ms": round(at.timestamp() * 1000),
        "deadline": round(r.deadline.timestamp() * 1000) if r.deadline else None,
        "pool": r.pool,
        "rated": r.rated,
        "white_rating": r.white_rating,
        "black_rating": r.black_rating,
        "changes": changes,
        "event": str(r.event_id) if r.event_id else None,
        "round": r.round,
        "draw_offer": offer(r.draw_by, uid) if participant and active else "",
        "rematch_offer": offer(r.rematch_by, uid) if participant and not r.rematch_room else "",
        "rematch_room": str(r.rematch_room) if participant and r.rematch_room else "",
    }


def push(r, b, m, now, uid):
    r.white_ms, r.black_ms = rules.clock(r, b, now)
    if b.turn:
        r.white_ms += r.increment * 1000
    else:
        r.black_ms += r.increment * 1000
    r.durations.append(max(0, round((now - r.started).total_seconds() * 1000)))
    if r.draw_by and r.draw_by != uid:
        r.draw_by = ""
    r.moves.append(m.uci())
    b.push(m)
    r.started = now
    end = rules.outcome(b)
    if end:
        finish(r, b, *end, now)
    else:
        store(r, b)


def bot_reply(code, uid):
    # Never hold a SQL lock, connection transaction or user clock while Stockfish searches.
    r = get_room(code)
    need(r.mode == "bot" and uid == r.white, "Нет доступа", 403)
    if r.result or len(r.moves) % 2 == 0:
        return
    ply = len(r.moves)
    uci = engine.reply(rules.replay(r)[0], r.level)
    with transaction.atomic():
        r = get_room(code, lock=True)
        b, _ = rules.replay(r)
        now = timezone.now()
        if not r.result and len(r.moves) == ply and not tick(r, b, now):
            push(r, b, rules.legal(b, uci), now, "engine")


def negotiate(r, uid, data, field):
    by = getattr(r, field)
    verb = data.get("action")
    if verb == "offer" and not by:
        setattr(r, field, uid)
    elif verb in ("accept", "decline") and by and by != uid:
        setattr(r, field, "")
        return verb == "accept"
    elif verb == "cancel" and by == uid:
        setattr(r, field, "")
    else:
        raise Problem("Предложение изменилось", 409)
    return False


def rematch(r, b, uid, data):
    need(r.result and r.black and not r.event_id, "Реванш недоступен", 409)
    if r.rematch_room:
        return
    swap = r.mode in ONLINE
    if swap:
        need(not blocked(r.white, r.black), "Реванш недоступен", 403)
        create = negotiate(r, uid, data, "rematch_by")
    else:
        need(data.get("action") == "offer", "Неверное действие")
        create = True
    if create:
        from .matchmaking import create_room

        # Rematches are private and unrated to avoid Elo farming by a chosen pair.
        game = create_room(
            "friend" if swap else r.mode,
            r.black if swap else r.white,
            r.white if swap else r.black,
            r.seconds,
            r.increment,
            r.chess960,
            level=r.level,
        )
        r.rematch_room = game.pk
        r.rematch_by = ""
    store(r, b)


def draw(r, b, frames, uid, data, now):
    if data.get("action") == "claim":
        need(r.mode == "local" or uid == (r.white if b.turn else r.black), "Не ваш ход", 403)
        claim, written = rules.claims(b, frames)
        move = data.get("move")
        need(claim or move in written, "Нет основания для ничьей", 409)
        if not claim:
            b = b.copy()
            b.push(rules.legal(b, move))
        ending = "fifty_moves" if b.is_fifty_moves() else "threefold_repetition"
        # A written claim does not play the move or switch which clock is running.
        finish(r, rules.replay(r)[0], DRAW, ending, now)
        return
    need(r.mode in ONLINE, "Ничья по соглашению доступна в онлайн-партии", 409)
    if negotiate(r, uid, data, "draw_by"):
        finish(r, b, DRAW, "agreement", now)
    else:
        store(r, b)


@transaction.atomic
def apply(code, uid, kind, data):
    r = get_room(code, lock=True)
    need(uid in (r.white, r.black), "Нет доступа", 403)
    b, frames = rules.replay(r)
    now = timezone.now()
    if tick(r, b, now):
        return False
    if kind == "rematch":
        rematch(r, b, uid, data)
        return False
    if kind == "resign" and r.result:
        return False
    need(not r.result, "Партия завершена", 409)
    if kind == "cancel":
        need(not r.black and uid == r.white, "Соперник уже подключился", 409)
        finish(r, b, "*", "cancelled", now)
        return False
    need(r.black, "Партия не активна", 409)
    if kind == "resign":
        resign_white = b.turn if r.mode == "local" else uid == r.white
        result = (
            DRAW
            if b.has_insufficient_material(not resign_white)
            else ("0-1" if resign_white else "1-0")
        )
        finish(r, b, result, "resign", now)
    elif kind == "draw":
        draw(r, b, frames, uid, data, now)
    elif kind == "move":
        need(number(data, "ply", None, 0, 100000) == len(r.moves), "Позиция изменилась", 409)
        need(r.mode == "local" or uid == (r.white if b.turn else r.black), "Не ваш ход", 403)
        push(r, b, rules.legal(b, data.get("move")), now, uid)
        return r.mode == "bot" and not r.result
    else:
        raise Problem("Неизвестное действие")
    return False


def command(code, uid, kind, data):
    if kind == "bot" or apply(code, uid, kind, data):
        bot_reply(code, uid)
    return snapshot(code, uid)
