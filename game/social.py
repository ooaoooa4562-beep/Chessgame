import re

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from . import access, events, rewards, rules
from .api import Problem, endpoint, identifier, need, number, text_field
from .models import Block, Friendship, Medal, Profile, Rating, Room
from .rules import POOLS
from .security import cached, throttle
from .views import summary


def identity(p):
    return {
        "name": p.name,
        "handle": p.handle,
        "avatar": p.avatar,
        "online": bool(cached("get", "online:" + p.pk)) if p.show_online else None,
    }


def public(p, own=False, pool="blitz", page=1):
    s = p.stats
    played, wins, draws = (s.get(k, 0) for k in ("played", "wins", "draws"))
    friend_count = len(access.friends(p.pk))
    data = {
        **identity(p),
        "played": played,
        "wins": wins,
        "draws": draws,
        "losses": played - wins - draws,
        "win_rate": round(wins * 100 / played, 1) if played else 0,
        "friends": friend_count,
        "learned": len(set(p.lessons)),
        "solved": s.get("solved", 0),
        "ratings": rewards.ratings(p),
        "achievements": rewards.awards(p),
    }
    if own:
        changes = list(
            p.changes.filter(pool=pool)
            .order_by("-created", "-pk")
            .values("before", "after", "created", "room_id")[(page - 1) * 100 : page * 100 + 1]
        )
        data.update(
            code=str(p.code),
            visibility=p.visibility,
            show_online=p.show_online,
            allow_requests=p.allow_requests,
            telegram=p.pk.startswith("tg:"),
            changes=list(reversed(changes[:100])),
            more=len(changes) > 100,
            pool=pool,
        )
    return data


@endpoint("GET POST")
def profile(request, uid, data):
    pool = data.get("pool", "blitz")
    need(pool in POOLS, "Неизвестная категория")
    if request.method == "POST":
        try:
            with transaction.atomic():
                p = Profile.objects.select_for_update().get(pk=uid)
                if "handle" in data:
                    handle = text_field(data, "handle", 24).lower()
                    need(
                        re.fullmatch(r"[a-z][a-z0-9_]{2,23}", handle)
                        and handle not in ("stockfish", "admin", "nex"),
                        "Имя должно начинаться с латинской буквы и содержать 3–24 знака. Допустимы цифры и _",
                    )
                    p.handle = handle
                if "visibility" in data:
                    need(
                        data["visibility"] in ("public", "friends", "private"),
                        "Проверьте видимость",
                    )
                    p.visibility = data["visibility"]
                for field in ("show_online", "allow_requests"):
                    if field in data:
                        need(type(data[field]) is bool, "Проверьте настройки")
                        setattr(p, field, data[field])
                p.save()
        except IntegrityError:
            raise Problem("Имя уже занято", 409) from None
    else:
        p = Profile.objects.get(pk=uid)
    return public(p, True, pool, number(data, "page", 1, 1, 10000))


@endpoint()
def leaders(request, uid, data):
    pool = data.get("pool", "blitz")
    need(pool in POOLS, "Неизвестная категория")
    page = number(data, "page", 1, 1, 10000)
    query = Rating.objects.filter(pool=pool, games__gt=0).exclude(profile_id__in=access.blocks(uid))
    if data.get("friends") == "1":
        query = query.filter(profile_id__in=access.friends(uid) | {uid})
    rows = list(
        query.select_related("profile").order_by("-value", "-games", "profile__handle")[
            (page - 1) * 50 : page * 50 + 1
        ]
    )
    return {
        "pool": pool,
        "more": len(rows) > 50,
        "items": [
            {
                "place": i + (page - 1) * 50 + 1,
                "name": r.profile.name,
                "handle": r.profile.handle,
                "avatar": r.profile.avatar,
                "value": r.value,
                "games": r.games,
                "me": r.profile_id == uid,
            }
            for i, r in enumerate(rows[:50])
        ],
    }


@endpoint()
def friends(request, uid, data):
    rows = (
        Friendship.objects.filter(Q(sender_id=uid) | Q(receiver_id=uid))
        .select_related("sender", "receiver")
        .order_by("-created")
    )
    invites = Room.objects.filter(
        invited=uid, black="", result="", deadline__gt=timezone.now()
    ).exclude(white__in=access.blocks(uid))
    return {
        "items": [
            {
                "id": r.id,
                **identity(r.receiver if r.sender_id == uid else r.sender),
                "status": "accepted"
                if r.accepted
                else "outgoing"
                if r.sender_id == uid
                else "incoming",
            }
            for r in rows
        ],
        "invites": [summary(r, uid) for r in invites],
        "blocked": list(
            Block.objects.filter(owner_id=uid).values_list("target__handle", flat=True)
        ),
    }


@endpoint()
def friend_profile(request, uid, data, pk):
    row = (
        Friendship.objects.filter(Q(sender_id=uid) | Q(receiver_id=uid), pk=pk, accepted=True)
        .select_related("sender", "receiver")
        .first()
    )
    need(row, "Друг не найден", 404)
    return public(row.receiver if row.sender_id == uid else row.sender)


def target(data):
    if "handle" in data:
        handle = text_field(data, "handle", 25).lstrip("@").lower()
        person = Profile.objects.filter(handle=handle).first()
    else:
        person = Profile.objects.filter(code=identifier(data.get("code"))).first()
    need(person, "Игрок не найден", 404)
    return person


@endpoint("POST")
@transaction.atomic
def friend_request(request, uid, data):
    throttle("friend:" + uid, 20, 3600)
    other = target(data)
    need(other.pk != uid, "Нельзя добавить себя")
    people = rewards.locked_players([uid, other.pk])
    need(
        people[other.pk].allow_requests and not access.blocked(uid, other.pk),
        "Заявки недоступны",
        403,
    )
    need(
        not Friendship.objects.filter(access.friendship(uid, other.pk)).exists(),
        "Заявка или дружба уже существует",
        409,
    )
    Friendship.objects.create(sender_id=uid, receiver=other)
    events.tell(other.pk, "friend")
    return {"ok": True}


@endpoint("POST")
@transaction.atomic
def friend_action(request, uid, data, pk):
    row = Friendship.objects.filter(Q(sender_id=uid) | Q(receiver_id=uid), pk=pk).first()
    need(row, "Заявка не найдена", 404)
    people = rewards.locked_players([row.sender_id, row.receiver_id])
    row = Friendship.objects.select_for_update().filter(pk=pk).first()
    need(row, "Заявка изменилась", 409)
    action = data.get("action")
    if action == "accept" and row.receiver_id == uid and not row.accepted:
        row.accepted = True
        row.save(update_fields=["accepted"])
        for p in people.values():
            p.stats["friends"] = max(p.stats.get("friends", 0), len(access.friends(p.pk)))
            rewards.save_progress(p)
    elif action == "remove":
        row.delete()
    else:
        raise Problem("Недопустимое действие", 403)
    events.tell(next(key for key in people if key != uid), "friend")
    return {"ok": True}


@endpoint("POST")
@transaction.atomic
def block(request, uid, data):
    other = target(data)
    need(other.pk != uid, "Нельзя заблокировать себя")
    rewards.locked_players([uid, other.pk])
    if data.get("action") == "block":
        Block.objects.get_or_create(owner_id=uid, target=other)
        Friendship.objects.filter(access.friendship(uid, other.pk)).delete()
        Room.objects.filter(
            Q(white=uid, invited=other.pk) | Q(white=other.pk, invited=uid), result="", black=""
        ).update(result="*", ending="cancelled", finished=timezone.now(), deadline=None)
    elif data.get("action") == "unblock":
        Block.objects.filter(owner_id=uid, target=other).delete()
    else:
        raise Problem("Неизвестное действие")
    return {"ok": True}


@endpoint("GET POST")
def notifications(request, uid, data):
    current = Medal.objects.filter(profile_id=uid, seen=False)
    if request.method == "POST":
        keys = data.get("keys")
        need(
            isinstance(keys, list)
            and len(keys) <= len(rewards.AWARDS)
            and all(isinstance(k, str) and k in rewards.TITLES for k in keys),
            "Проверьте список наград",
        )
        current.filter(key__in=keys).update(seen=True)
    return {
        "items": [
            {"id": m.key, "title": rewards.TITLES[m.key]}
            for m in current.order_by("created")
            if m.key in rewards.TITLES
        ]
    }


LESSONS = [
    (
        "pawn",
        "Пешка",
        "Пешка движется прямо, а берёт по диагонали. С начальной клетки можно пройти две.",
        "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
        ["e2e4"],
        "Передвинь пешку e2 на e4.",
    ),
    (
        "knight",
        "Конь",
        "Конь ходит буквой Г и может перепрыгивать фигуры.",
        "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
        ["g1f3"],
        "Выведи коня g1 на f3.",
    ),
    (
        "bishop",
        "Слон",
        "Слон движется по диагоналям.",
        "4k3/8/8/8/8/8/8/2B1K3 w - - 0 1",
        ["c1g5"],
        "Передвинь слона c1 на g5.",
    ),
    (
        "rook",
        "Ладья",
        "Ладья движется по горизонтали и вертикали.",
        "4k3/8/8/8/8/8/8/R3K3 w - - 0 1",
        ["a1a7"],
        "Передвинь ладью a1 на a7.",
    ),
    (
        "queen",
        "Ферзь",
        "Ферзь сочетает ходы ладьи и слона.",
        "4k3/8/8/8/8/8/8/3QK3 w - - 0 1",
        ["d1h5"],
        "Передвинь ферзя d1 на h5.",
    ),
    (
        "king",
        "Король",
        "Король ходит на одну клетку и не может идти под шах.",
        "4k3/8/8/8/8/8/8/4K3 w - - 0 1",
        ["e1e2"],
        "Передвинь короля e1 на e2.",
    ),
    (
        "capture",
        "Взятие",
        "Пешка может взять чужую фигуру на соседней диагональной клетке.",
        "4k3/8/8/3p4/4P3/8/8/4K3 w - - 0 1",
        ["e4d5"],
        "Возьми чёрную пешку d5.",
    ),
    (
        "castle",
        "Рокировка",
        "При короткой рокировке король переходит на g1, ладья — на f1.",
        "4k3/8/8/8/8/8/8/4K2R w K - 0 1",
        ["e1g1"],
        "Сделай короткую рокировку.",
    ),
    (
        "mate",
        "Мат",
        "Мат — шах, от которого нет законного спасения.",
        "7k/5Q2/6K1/8/8/8/8/8 w - - 0 1",
        ["f7g7"],
        "Поставь мат ходом ферзя на g7.",
    ),
]


@endpoint()
def lessons(request, uid, data):
    learned = Profile.objects.get(pk=uid).lessons
    return {
        "items": [
            {
                "id": key,
                "title": title,
                "description": desc,
                "fen": fen,
                **rules.options(rules.position(fen)),
                "done": key in learned,
                "task": task,
            }
            for key, title, desc, fen, solution, task in LESSONS
        ]
    }


@endpoint("POST")
@transaction.atomic
def lesson_move(request, uid, data, key):
    row = next((r for r in LESSONS if r[0] == key), None)
    need(row, "Урок не найден", 404)
    b = rules.position(row[3])
    m = rules.legal(b, data.get("move"))
    if m.uci() not in row[4]:
        return {"correct": False, "message": row[2] + " " + row[5]}
    p = Profile.objects.select_for_update().get(pk=uid)
    if key not in p.lessons:
        p.lessons.append(key)
        p.save(update_fields=["lessons"])
        p.stats["learned"] = len(set(p.lessons))
        rewards.save_progress(p)
    b.push(m)
    return {"correct": True, "fen": b.fen(), "message": "Урок пройден."}
