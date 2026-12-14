"""Single round-robin. The last settled board starts the next round transactionally."""

from collections import Counter

from django.db import transaction
from django.db.models import Count, Exists, OuterRef, Q
from django.utils import timezone

from . import access, events, matchmaking, rewards, rules
from .api import Problem, endpoint, need, number, text_field
from .models import Block, Entry, Tournament
from .security import throttle


def pairings(ids):
    """Rotate an odd ring, with the fixed player (or bye) alternating colours."""
    ring = list(ids)
    fixed = ring.pop() if len(ring) % 2 == 0 else None
    n = len(ring)
    for i, a in enumerate(ring):
        pairs = []
        if fixed is not None:
            pairs.append((a, fixed) if i % 2 == 0 else (fixed, a))
        for j in range(1, n // 2 + 1):
            pairs.append((ring[(i + j) % n], ring[(i - j) % n]))
        yield pairs


def eligible(uid):
    mine = Entry.objects.filter(event_id=OuterRef("pk"), profile_id=uid)
    return Tournament.objects.annotate(joined=Exists(mine)).filter(
        Q(joined=True)
        | (
            ~Q(owner_id__in=access.blocks(uid))
            & (Q(owner_id__in=access.friends(uid)) | Q(friends_only=False))
        )
    )


def info(event):
    return {
        "id": str(event.pk),
        "name": event.name,
        "host": event.owner.handle,
        "friends_only": event.friends_only,
        "capacity": event.capacity,
        "seconds": event.seconds,
        "increment": event.increment,
        "status": event.status,
        "round": event.round,
        "created": event.created,
        "finished": event.finished,
    }


def table(entries, games):
    """Score in half-points. Sonneborn-Berger tiebreaks are exact quarter-points."""
    points, wins, sb = Counter(), Counter(), Counter()
    finished = []
    for game in games:
        if game.result not in ("1-0", "0-1", "1/2-1/2"):
            continue
        a, b = game.white, game.black
        score = {"1-0": 2, "0-1": 0, "1/2-1/2": 1}[game.result]
        points[a] += score
        points[b] += 2 - score
        wins[a] += int(score == 2)
        wins[b] += int(score == 0)
        finished.append((a, b, score))
    for a, b, score in finished:
        sb[a] += score * points[b]
        sb[b] += (2 - score) * points[a]

    def rank(entry):
        uid = entry.profile_id
        return (points[uid], sb[uid], wins[uid])

    rows = sorted(entries, key=rank, reverse=True)
    prev = None
    for i, row in enumerate(rows, 1):
        key = rank(row)
        if key != prev:
            place = i
        prev = key
        row.place = place
        row.half_points, row.sb, row.wins = key
    return rows


def event_state(code, uid):
    event = eligible(uid).select_related("owner").filter(pk=code).first()
    need(event, "Турнир не найден", 404)
    entries = list(event.entries.select_related("profile").order_by("pk"))
    ids = [e.profile_id for e in entries]
    all_games = list(
        event.games.only("id", "white", "black", "round", "result").order_by("round", "created")
    )
    rows = table(entries, all_games)
    allowed = set(access.visible_ids(uid).filter(pk__in=ids).values_list("pk", flat=True))
    handles = {e.profile_id: e.profile.handle for e in entries}
    return {
        **info(event),
        "joined": event.joined,
        "owner": uid == event.owner_id,
        "rounds": len(ids) - (len(ids) % 2 == 0) if ids else 0,
        "standings": [
            {
                "handle": e.profile.handle,
                "name": e.profile.name,
                "me": uid == e.profile_id,
                "place": e.place if event.round else None,
                "points": e.half_points / 2,
                "wins": e.wins,
                "sb": e.sb / 4,
            }
            for e in rows
        ],
        "games": [
            {
                "round": g.round,
                "white": handles[g.white],
                "black": handles[g.black],
                "result": g.result,
                "mine": uid in (g.white, g.black),
                "id": str(g.pk)
                if uid in (g.white, g.black) or {g.white, g.black} <= allowed
                else None,
            }
            for g in all_games
        ],
    }


@endpoint("GET POST")
def tournaments(request, uid, data):
    if request.method == "GET":
        page = number(data, "page", 1, 1, 10000)
        query = eligible(uid).select_related("owner").annotate(count=Count("entries"))
        if data.get("history") == "1":
            query = query.filter(status__in=["finished", "cancelled"])
        else:
            query = query.filter(status__in=["open", "running"])
        rows = list(query.order_by("-joined", "-created")[(page - 1) * 40 : page * 40 + 1])
        return {
            "items": [{**info(e), "joined": e.joined, "count": e.count} for e in rows[:40]],
            "more": len(rows) > 40,
        }
    throttle("tournament:" + uid, 8, 3600)
    name = text_field(data, "name", 64)
    capacity = number(data, "capacity", 8, 2, 16)
    seconds, increment = rules.control(data, timed=True)
    private = data.get("friends_only", False)
    need(type(private) is bool, "Проверьте доступ")
    with transaction.atomic():
        event = Tournament.objects.create(
            name=name,
            owner_id=uid,
            capacity=capacity,
            seconds=seconds,
            increment=increment,
            friends_only=private,
        )
        Entry.objects.create(event=event, profile_id=uid)
    return event_state(event.pk, uid)


def begin_round(event, participants):
    games = list(pairings(participants))[event.round - 1]
    for a, b in games:
        r = matchmaking.create_room(
            "tournament", a, b, event.seconds, event.increment, event=event, round=event.round
        )
        for uid in (a, b):
            events.tell(uid, "start", room=str(r.pk), event=str(event.pk))
    event.save(update_fields=["status", "round"])


def notify(event):
    for uid in event.entries.values_list("profile_id", flat=True):
        events.tell(uid, "tournament", event=str(event.pk))


@endpoint("GET POST")
def tournament(request, uid, data, code):
    if request.method == "POST":
        with transaction.atomic():
            need(eligible(uid).filter(pk=code).exists(), "Турнир не найден", 404)
            event = Tournament.objects.select_for_update().get(pk=code)
            need(event.status == "open", "Регистрация закрыта", 409)
            ids = list(event.entries.order_by("pk").values_list("profile_id", flat=True))
            verb = data.get("action")
            if verb == "join":
                need(uid not in ids and len(ids) < event.capacity, "Нет свободных мест", 409)
                need(not access.blocks(uid).intersection(ids), "Регистрация недоступна", 403)
                Entry.objects.create(event=event, profile_id=uid)
            elif verb == "leave":
                need(uid in ids and uid != event.owner_id, "Организатор может отменить турнир", 403)
                event.entries.filter(profile_id=uid).delete()
                notify(event)
                return {"left": True}
            elif verb in ("start", "cancel"):
                need(uid == event.owner_id, "Только для организатора", 403)
                if verb == "cancel":
                    event.status = "cancelled"
                    event.finished = timezone.now()
                    event.save(update_fields=["status", "finished"])
                else:
                    need(len(ids) >= 2, "Нужно хотя бы два участника", 409)
                    players = rewards.locked_players(ids)
                    need(
                        not Entry.objects.filter(
                            profile_id__in=ids, event__status="running"
                        ).exists(),
                        "Один из игроков уже участвует в другом турнире",
                        409,
                    )
                    need(
                        not Block.objects.filter(owner_id__in=ids, target_id__in=ids).exists(),
                        "Один из игроков заблокировал другого участника",
                        409,
                    )
                    if event.friends_only:
                        need(
                            set(ids) - {uid} <= access.friends(uid), "Состав друзей изменился", 409
                        )
                    event.status = "running"
                    event.round = 1
                    for p in players.values():
                        rewards.bump(p.stats, "events")
                        rewards.save_progress(p)
                    begin_round(event, ids)
            else:
                raise Problem("Неизвестное действие")
            notify(event)
    return event_state(code, uid)


def scored(event):
    """The caller locks the tournament *before* updating players in the terminal transaction."""
    if event.status != "running":
        return
    entries = list(event.entries.order_by("pk"))
    games = list(event.games.only("white", "black", "result"))
    rows = table(entries, games)
    Entry.objects.bulk_update(rows, ["half_points", "wins", "place"])
    if all(g.result for g in games):
        ids = [e.profile_id for e in entries]
        if len(games) == len(ids) * (len(ids) - 1) // 2:
            event.status = "finished"
            event.finished = timezone.now()
            event.save(update_fields=["status", "finished"])
            players = rewards.locked_players(ids)
            for row in rows:
                p = players[row.profile_id]
                if row.place == 1:
                    rewards.bump(p.stats, "champion")
                if row.place <= 3 and len(ids) >= 4:
                    rewards.bump(p.stats, "podium")
                rewards.save_progress(p)
        else:
            event.round += 1
            begin_round(event, ids)
    notify(event)
