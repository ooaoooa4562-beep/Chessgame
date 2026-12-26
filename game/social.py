import uuid
from broadcasts.models import Bulletin
from django.db import transaction
from django.db.models import Q, Count
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST
from .models import Profile, Friendship, Room
from . import competition, results
from .realtime import notify
from .admin_access import switch_enabled, blocked
from .views import player, body, err, payload, board, clock, tick, bot_name


def me(request):
    uid = player(request)
    if not uid:
        return None
    p, _ = Profile.objects.get_or_create(
        player=uid, defaults={"name": request.session.get("name", "Игрок")}
    )
    return p


def public(p, own=False):
    games = (
        Room.objects.filter(Q(white=p.player) | Q(black=p.player))
        .exclude(mode__in=["local", "demo"])
        .filter(assisted=False)
        .filter(result__in=["1-0", "0-1", "1/2-1/2"])
        .exclude(moves=[])
    )
    stats = games.aggregate(
        played=Count("pk"),
        wins=Count(
            "pk",
            filter=Q(white=p.player, result="1-0") | Q(black=p.player, result="0-1"),
        ),
        draws=Count("pk", filter=Q(result="1/2-1/2")),
    )
    played, wins, draws = stats["played"], stats["wins"], stats["draws"]
    friends = Friendship.objects.filter(
        Q(sender=p) | Q(receiver=p), accepted=True
    ).count()
    favorite = (
        games.values("mode").annotate(n=Count("pk")).order_by("-n", "mode").first()
    )
    from django.db.models import F

    ordered = games.order_by(F("finished_at").desc(nulls_last=True), "-created")
    streak = 0
    recent = []
    for pk, white, black, w, b, result in ordered.values_list(
        "pk", "white", "black", "white_name", "black_name", "result"
    ).iterator(chunk_size=64):
        won = result == ("1-0" if white == p.pk else "0-1")
        if streak == len(recent) and won:
            streak += 1
        recent.append(
            {
                "id": str(pk),
                "opponent": b if p.pk == white else w,
                "score": "draw" if result == "1/2-1/2" else "win" if won else "loss",
            }
        )
        if len(recent) >= 5 and streak < len(recent):
            break
    from .models import Rating, PuzzleResult

    ratings = dict.fromkeys(competition.CATEGORIES, 800)
    ratings.update(Rating.objects.filter(profile=p).values_list("category", "value"))
    solved = PuzzleResult.objects.filter(profile=p).count()
    counts = {
        "games": played,
        "wins": wins,
        "draws": draws,
        "friends": friends,
        "puzzles": solved,
        "rating": max(800, *ratings.values()),
    }
    data = {
        "avatar": p.avatar,
        "streak": streak,
        "recent": recent[:5] if own else [],
        "favorite": favorite["mode"] if favorite else None,
        "solved": solved,
        "name": p.name,
        "played": played,
        "wins": wins,
        "draws": draws,
        "losses": played - wins - draws,
        "friends": friends,
        "achievements": competition.medals(p, counts),
        "ratings": ratings,
    }
    if own:
        from .models import RatingChange, MoveAnalysis
        from django.db.models import Max, Avg, FloatField
        from django.db.models.functions import Cast, Mod

        # Select our own plies in completed, unassisted games. Avoid pulling
        # JSON analysis payloads and every move of every game into Python.
        samples = (
            MoveAnalysis.objects.filter(room__in=games, data__accuracy__isnull=False)
            .annotate(parity=Mod("ply", 2))
            .filter(Q(room__white=p.pk, parity=1) | Q(room__black=p.pk, parity=0))
        )
        precision = samples.aggregate(
            count=Count("pk"), mean=Avg(Cast("data__accuracy", FloatField()))
        )
        peak = RatingChange.objects.filter(rating__profile=p).aggregate(
            top=Max("after"), prior=Max("before")
        )
        data.update(
            code=str(p.code),
            peak=max(peak["top"] or 0, peak["prior"] or 0, *ratings.values()),
            accuracy=round(precision["mean"], 1) if precision["count"] else None,
            analyzed=precision["count"],
            mates=games.filter(ending="checkmate")
            .filter(Q(white=p.pk, result="1-0") | Q(black=p.pk, result="0-1"))
            .count(),
        )
    return data


@require_GET
def profile(request):
    p = me(request)
    if not p:
        return err("Сначала войдите", 401)
    return JsonResponse(public(p, True))


@require_GET
def friends(request):
    p = me(request)
    if not p:
        return err("Сначала войдите", 401)
    rows = (
        Friendship.objects.filter(Q(sender=p) | Q(receiver=p))
        .select_related("sender", "receiver")
        .order_by("-created")
    )
    return JsonResponse(
        {
            "items": [
                {
                    "id": r.id,
                    "name": (r.receiver if r.sender_id == p.player else r.sender).name,
                    "status": "accepted"
                    if r.accepted
                    else "outgoing"
                    if r.sender_id == p.player
                    else "incoming",
                }
                for r in rows
            ]
        }
    )


@require_GET
def friend_profile(request, pk):
    p = me(request)
    if not p:
        return err("Сначала войдите", 401)
    f = (
        Friendship.objects.filter(Q(sender=p) | Q(receiver=p), pk=pk, accepted=True)
        .select_related("sender", "receiver")
        .first()
    )
    if not f:
        return err("Друг не найден", 404)
    return JsonResponse(public(f.receiver if f.sender_id == p.player else f.sender))


@require_POST
def friend_request(request):
    from .admin_access import switch_enabled

    if not switch_enabled("friend-requests"):
        return err("New friend requests disabled", 503)
    p = me(request)
    if not p:
        return err("Сначала войдите", 401)
    try:
        code = uuid.UUID(str(body(request).get("code", "")))
    except ValueError:
        return err("Неверный код друга")
    target = Profile.objects.filter(code=code).first()
    if not target or target.player == p.player:
        return err("Игрок не найден")
    with transaction.atomic():
        list(
            Profile.objects.select_for_update()
            .filter(pk__in=[p.player, target.player])
            .order_by("pk")
        )
        row = Friendship.objects.filter(
            Q(sender=p, receiver=target) | Q(sender=target, receiver=p)
        ).first()
        if row:
            return err("Заявка или дружба уже существует", 409)
        Friendship.objects.create(sender=p, receiver=target)
    return JsonResponse({"ok": True})


@require_POST
def friend_action(request, pk):
    p = me(request)
    if not p:
        return err("Сначала войдите", 401)
    action = body(request).get("action")
    with transaction.atomic():
        f = (
            Friendship.objects.select_for_update()
            .filter(Q(sender=p) | Q(receiver=p), pk=pk)
            .first()
        )
        if not f:
            return err("Заявка не найдена", 404)
        if action == "accept" and f.receiver_id == p.player and not f.accepted:
            f.accepted = True
            f.save(update_fields=["accepted"])
            competition.medals(f.sender)
            competition.medals(f.receiver)
        elif action == "remove":
            f.delete()
        else:
            return err("Недопустимое действие", 403)
    return JsonResponse({"ok": True})


@require_POST
def draw(request, code):
    uid = player(request)
    if not uid:
        return err("Сначала войдите", 401)
    action = body(request).get("action")
    with transaction.atomic():
        r = Room.objects.select_for_update().filter(pk=code).first()
        if not r or uid not in (r.white, r.black):
            return err("Нет доступа", 404)
        b = board(r)
        now = timezone.now()
        tick(r, b, now)
        if r.result or not r.black or r.mode not in ("friend", "match"):
            return err("Ничья по соглашению доступна в активной онлайн-партии", 409)
        if action == "offer" and not r.draw_by:
            r.draw_by = uid
        elif action in ("accept", "decline") and r.draw_by and r.draw_by != uid:
            if action == "accept":
                r.white_ms, r.black_ms = clock(r, b, now)
                results.finish(r, "1/2-1/2", "agreement", now)
            r.draw_by = ""
        elif action == "cancel" and r.draw_by == uid:
            r.draw_by = ""
        else:
            return err("Предложение изменилось", 409)
        r.save()
        notify(r.pk)
        return JsonResponse(payload(r, uid))


@require_POST
def rematch(request, code):
    uid = player(request)
    if not uid:
        return err("Сначала войдите", 401)
    action = body(request).get("action")
    with transaction.atomic():
        r = Room.objects.select_for_update().filter(pk=code).first()
        if not r or uid not in (r.white, r.black):
            return err("Нет доступа", 404)
        if r.mode == "demo":
            return err("Private demo only", 403)
        if r.result not in ("1-0", "0-1", "1/2-1/2") or not r.black:
            return err("Сначала завершите партию", 409)
        if r.rematch_room:
            return JsonResponse(payload(r, uid))
        if action == "offer" and r.mode in ("local", "bot"):
            create = True
        elif action == "offer" and not r.rematch_by:
            r.rematch_by = uid
            create = False
        elif action == "accept" and r.rematch_by and r.rematch_by != uid:
            create = True
        elif action == "decline" and r.rematch_by and r.rematch_by != uid:
            r.rematch_by = ""
            create = False
        elif action == "cancel" and r.rematch_by == uid:
            r.rematch_by = ""
            create = False
        else:
            return err("Предложение изменилось", 409)
        if create:
            if r.mode == "bot" and results.playing_rated(uid):
                return err("Заверши активную рейтинговую партию", 409)
            if not switch_enabled(r.mode):
                return err("New games disabled for this mode", 503)
            if blocked(r.white) or blocked(r.black):
                return err("Account restricted", 403)
            swap = r.mode in ("friend", "match")
            white_name, black_name = r.white_name, r.black_name
            if swap:
                white_name, black_name = black_name, white_name
            elif r.mode == "bot":
                if r.white == "engine":
                    white_name = bot_name(r.level)
                else:
                    black_name = bot_name(r.level)
            new = Room.objects.create(
                white=r.black if swap else r.white,
                black=r.white if swap else r.black,
                white_name=white_name,
                black_name=black_name,
                mode=r.mode,
                level=r.level,
                seconds=r.seconds,
                increment=r.increment,
                rated=False,
                white_ms=r.seconds * 1000,
                black_ms=r.seconds * 1000,
                began_at=timezone.now(),
                started=timezone.now(),
            )
            if new.mode == "bot" and new.white == "engine":
                from .views import bot_opening
                import chess.engine

                try:
                    bot_opening(new)
                except (OSError, chess.engine.EngineError, TimeoutError):
                    transaction.set_rollback(True)
                    return err("Vektor недоступен", 503)
            r.rematch_room = new.id
            r.rematch_by = ""
        r.save(update_fields=["rematch_by", "rematch_room"])
        notify(r.pk)
        return JsonResponse(payload(r, uid))


@require_GET
def dashboard(request):
    from .play_modes import TIERS, week_for

    p = me(request)
    if not p:
        return err("Сначала войдите", 401)
    games = Room.objects.filter(Q(white=p.pk) | Q(black=p.pk)).exclude(mode="demo")
    active = None
    for r in games.filter(result="").order_by("-rated", "-created")[:10]:
        if (
            r.started
            and r.seconds
            and (timezone.now() - r.started).total_seconds() * 1000
            >= (r.black_ms if len(r.moves) % 2 else r.white_ms)
        ):
            with transaction.atomic():
                r = Room.objects.select_for_update().get(pk=r.pk)
                tick(r, board(r), timezone.now())
            if r.result:
                continue
        active = {
            "id": str(r.pk),
            "fen": board(r).fen(),
            "last": r.moves[-1] if r.moves else "",
            "mode": r.mode,
            "waiting": not bool(r.black),
        }
        break
    tier = None
    if p.pk.startswith("tg:"):
        with transaction.atomic():
            tier = TIERS[
                week_for(Profile.objects.select_for_update().get(pk=p.pk)).tier
            ]
    from django.db.models import F

    recent = (
        games.exclude(mode="local")
        .filter(assisted=False)
        .filter(result__in=("1-0", "0-1", "1/2-1/2"))
        .exclude(moves=[])
        .order_by(F("finished_at").desc(nulls_last=True), "-created")
        .values_list("white", "result")[:5]
    )
    return JsonResponse(
        {
            "active": active,
            "news": (
                list(Bulletin.objects.filter(campaign__status__in=["queued", "done"])
                     .order_by("-updated", "-pk").values("body", "updated")[:8])
                if p.pk.startswith("tg:") else []
            ),
            "rating": competition.rating_value(p.pk, "blitz"),
            "tier": tier,
            "recent": [
                "draw"
                if result == "1/2-1/2"
                else "win"
                if (white == p.pk) == (result == "1-0")
                else "loss"
                for white, result in recent
            ],
        }
    )
