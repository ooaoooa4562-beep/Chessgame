"""Bounded, owner-only administration. Never expose credentials, cookies or friend codes."""

import csv
import json
import uuid
from functools import wraps
from django.core.cache import cache
from django.db import transaction
from django.db.models import Q, CharField
from django.db.models.functions import Cast
from django.http import JsonResponse, HttpResponse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST
from .admin_access import OWNER, is_owner, SWITCHES
from .models import (
    Profile,
    Room,
    Rating,
    RatingChange,
    Friendship,
    Medal,
    PuzzleResult,
    PuzzleRun,
    LeagueWeek,
    MoveAnalysis,
    Moderation,
    AdminAudit,
    AdminSwitch,
)
from .realtime import notify


def owner_only(fn):
    @wraps(fn)
    def inner(request, *args, **kwargs):
        if not is_owner(request):
            return JsonResponse({"error": "Forbidden"}, status=403)
        response = fn(request, *args, **kwargs)
        response["Cache-Control"] = "no-store, private"
        return response

    return inner


def report_spec(label, model, fields, filters=None, order="-pk", search=()):
    return (label, model, tuple(fields.split()), filters or {}, order, search)


U = "player name created"
G = "id white_name black_name mode rated result seconds created"
R = "id profile_id category value games"
F = "id sender_id receiver_id accepted created"
P = "id profile_id mode score mistakes cursor duration started finished"
L = "id profile_id week tier points"
from .models import PremiumOrder

REPORTS = {

    "creator-demos": report_spec("Демонстрации создателя",Room,G,{"mode":"demo"},"-created",("white_name","black_name")),
    "creator-training": report_spec("Партии с разрешением тренера",Room,G,{"coach_allowed":True},"-created",("white_name","black_name")),
    "creator-win-tests": report_spec("Тесты победы",Room,G,{"ending":"creator_test"},"-created"),
    "checkmates": report_spec("Мат",Room,G,{"ending":"checkmate"},"-created",("white_name","black_name")),
    "timeouts": report_spec("Истечение времени",Room,G,{"ending":"timeout"},"-created",("white_name","black_name")),
    "resignations": report_spec("Сдача",Room,G,{"ending":"resign"},"-created",("white_name","black_name")),
    "white-wins": report_spec("Победы белых",Room,G,{"result":"1-0"},"-created",("white_name","black_name")),
    "black-wins": report_spec("Победы чёрных",Room,G,{"result":"0-1"},"-created",("white_name","black_name")),
    "premium-pending": report_spec("Неоплаченные счета",PremiumOrder,"id player days stars created",{"paid_at__isnull":True},"-created",("player",)),
    "premium-refunds": report_spec("Возвраты Stars",PremiumOrder,"id player days stars paid_at refunded_at",{"stars__gt":0,"refunded_at__isnull":False},"-refunded_at",("player",)),
    **{"premium-"+str(d)+"d":report_spec("Оплаченные "+str(d)+" дней",PremiumOrder,"id player days stars paid_at",{"days":d,"stars__gt":0,"paid_at__isnull":False,"refunded_at__isnull":True},"-paid_at",("player",)) for d in (7,30,90,365)},
    "creator-hint-log": report_spec("Использование подсказок",AdminAudit,"id actor target created",{"action":"coach-hint"},"-created",("target",)),
    "coach-consents": report_spec("Согласия на тренировку",AdminAudit,"id actor target created details",{"action":"coach-consent"},"-created",("actor","target")),
    "premium-refund-log": report_spec("Журнал возвратов",AdminAudit,"id actor target reason created",{"action":"premium-refund"},"-created",("target",)),
    "bot-reconnect-log": report_spec("Переподключения бота",AdminAudit,"id actor target created details",{"action":"bot-reconnect"},"-created"),

    "premium-payments": report_spec("Premium: платежи", PremiumOrder, "id player days stars created paid_at refunded_at", {"stars__gt": 0, "paid_at__isnull": False}, "-paid_at", ("player",)),
    "premium-grants": report_spec("Premium: выдачи", PremiumOrder, "id player days created paid_at refunded_at", {"stars": 0}, "-created", ("player",)),
    "users": report_spec(
        "Все пользователи", Profile, U, order="-created", search=("player", "name")
    ),
    "telegram": report_spec(
        "Пользователи Telegram",
        Profile,
        U,
        {"player__startswith": "tg:"},
        "-created",
        ("player", "name"),
    ),
    "guests": report_spec(
        "Гости",
        Profile,
        U,
        {"player__startswith": "guest:"},
        "-created",
        ("player", "name"),
    ),
    "blocked": report_spec(
        "Заблокированные аккаунты",
        Moderation,
        "profile_id blocked updated",
        {"blocked": True},
        "-updated",
        ("profile_id", "profile__name"),
    ),
    "games": report_spec(
        "Все партии", Room, G, order="-created", search=("white_name", "black_name")
    ),
    "active": report_spec(
        "Активные партии",
        Room,
        G,
        {"result": "", "started__isnull": False},
        "-created",
        ("white_name", "black_name"),
    ),
    "waiting": report_spec(
        "Ожидающие комнаты",
        Room,
        G,
        {"result": "", "black": ""},
        "-created",
        ("white_name",),
    ),
    "rated": report_spec(
        "Рейтинговые партии",
        Room,
        G,
        {"rated": True},
        "-created",
        ("white_name", "black_name"),
    ),
    "bot-games": report_spec(
        "Партии с ботом",
        Room,
        G,
        {"mode": "bot"},
        "-created",
        ("white_name", "black_name"),
    ),
    "local-games": report_spec(
        "Локальные партии",
        Room,
        G,
        {"mode": "local"},
        "-created",
        ("white_name", "black_name"),
    ),
    "friend-games": report_spec(
        "Партии с друзьями",
        Room,
        G,
        {"mode": "friend"},
        "-created",
        ("white_name", "black_name"),
    ),
    "match-games": report_spec(
        "Случайные онлайн-партии",
        Room,
        G,
        {"mode": "match"},
        "-created",
        ("white_name", "black_name"),
    ),
    "finished": report_spec(
        "Завершённые партии",
        Room,
        G,
        {"result__in": ["1-0", "0-1", "1/2-1/2"]},
        "-created",
        ("white_name", "black_name"),
    ),
    "aborted": report_spec(
        "Отменённые партии",
        Room,
        G,
        {"result": "aborted"},
        "-created",
        ("white_name", "black_name"),
    ),
    "draws": report_spec(
        "Ничьи",
        Room,
        G,
        {"result": "1/2-1/2"},
        "-created",
        ("white_name", "black_name"),
    ),
    "spectating": report_spec(
        "Открытые трансляции",
        Room,
        G,
        {"watch_white": True, "watch_black": True, "rated": False, "result": ""},
        "-created",
        ("white_name", "black_name"),
    ),
    "ratings": report_spec(
        "Все рейтинги",
        Rating,
        R,
        order="-value",
        search=("profile_id", "profile__name"),
    ),
    **{
        c: report_spec(
            "Рейтинг " + c,
            Rating,
            R,
            {"category": c},
            "-value",
            ("profile_id", "profile__name"),
        )
        for c in ("bullet", "blitz", "rapid", "classical")
    },
    "rating-history": report_spec(
        "История Elo",
        RatingChange,
        "id rating_id room_id before after created",
        order="-created",
        search=("rating__profile_id",),
    ),
    "friends": report_spec(
        "Подтверждённые друзья",
        Friendship,
        F,
        {"accepted": True},
        "-created",
        ("sender_id", "receiver_id"),
    ),
    "requests": report_spec(
        "Заявки в друзья",
        Friendship,
        F,
        {"accepted": False},
        "-created",
        ("sender_id", "receiver_id"),
    ),
    "medals": report_spec(
        "Награды",
        Medal,
        "id profile_id key earned",
        order="-earned",
        search=("profile_id", "key"),
    ),
    "solved": report_spec(
        "Решённые задачи",
        PuzzleResult,
        "id profile_id puzzle solved",
        order="-solved",
        search=("profile_id", "puzzle"),
    ),
    "rush": report_spec(
        "Puzzle Rush", PuzzleRun, P, {"mode": "rush"}, "-score", ("profile_id",)
    ),
    "survival": report_spec(
        "Puzzle Survival", PuzzleRun, P, {"mode": "survival"}, "-score", ("profile_id",)
    ),
    "runs-active": report_spec(
        "Незавершённые испытания",
        PuzzleRun,
        P,
        {"finished__isnull": True},
        "-started",
        ("profile_id",),
    ),
    "leagues": report_spec(
        "Лиги и очки", LeagueWeek, L, order="-week", search=("profile_id",)
    ),
    "analysis": report_spec(
        "Сохранённый анализ", MoveAnalysis, "id room_id ply created", order="-created"
    ),
    "audit": report_spec(
        "Журнал действий",
        AdminAudit,
        "id actor action target reason created",
        order="-created",
        search=("action", "target", "reason"),
    ),
}
EXTRA_SWITCHES=("friend-requests","friend-joins","guest-signup","owner-coach")
ACTIONS = {
    **{"premium-grant-"+str(d):("Выдать Premium на "+str(d)+" дней","player") for d in (7,90,365)},
    "premium-revoke-grant":("Отменить бесплатную выдачу Premium","room"),
    **{verb+"-"+k:(("Включить " if verb=="enable" else "Отключить ")+k,"none") for k in EXTRA_SWITCHES for verb in ("enable","disable")},
    "premium-grant": ("Выдать Premium на 30 дней", "player"),
    "premium-sales-on": ("Разрешить продажи Premium", "none"),
    "premium-sales-off": ("Остановить продажи Premium", "none"),
    "block": ("Заблокировать аккаунт", "player"),
    "unblock": ("Разблокировать аккаунт", "player"),
    "rotate-code": ("Сменить приватный код друга", "player"),
    "cancel-waiting": ("Отменить ожидающую комнату", "room"),
    "abort-game": ("Прервать активную нерейтинговую партию", "room"),
    "close-watch": ("Закрыть трансляцию", "room"),
    "clear-draw": ("Отменить предложение ничьей", "room"),
    "clear-rematch": ("Отменить предложение реванша", "room"),
    "stop-run": ("Остановить испытание", "run"),
    "remove-request": ("Удалить неподтверждённую заявку", "integer"),
    "clear-analysis": ("Удалить кэш анализа завершённой партии", "room"),
    **{
        verb + "-" + k: (
            ("Включить " if verb == "enable" else "Отключить ") + k,
            "none",
        )
        for k in SWITCHES
        for verb in ("enable", "disable")
    },
}


@require_GET
@owner_only
def catalog(request):
    from django.db import connection

    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
        cursor.fetchone()
    status = {key: True for key in (*SWITCHES,*EXTRA_SWITCHES)}
    status["premium-sales"]=False
    status.update(dict(AdminSwitch.objects.values_list("key", "enabled")))
    import os
    from django.conf import settings
    from django.db.models import Sum
    premium_orders=PremiumOrder.objects.filter(stars__gt=0,paid_at__isnull=False,refunded_at__isnull=True)
    net_stars=premium_orders.aggregate(total=Sum("stars"))["total"] or 0

    return JsonResponse(
        {
            "system": {
                "version": "2.5.1",
                "database": connection.vendor,
                "engine": os.access(
                    os.getenv("STOCKFISH_PATH", "/usr/games/stockfish"), os.X_OK
                ),
                "channel": "Redis"
                if "redis" in settings.CHANNEL_LAYERS["default"]["BACKEND"]
                else "ASGI",
            },
            "owner": OWNER,
            "reports": [
                {"id": k, "title": v[0], "search": bool(v[5])}
                for k, v in REPORTS.items()
            ],
            "actions": [
                {"id": k, "title": v[0], "target": v[1]} for k, v in ACTIONS.items()
            ],
            "switches": status,
            "database": "ok",
            "counts": {
                "users": Profile.objects.count(),
                "telegram": Profile.objects.filter(player__startswith="tg:").count(),
                "games": Room.objects.count(),
                "active": Room.objects.filter(result="", started__isnull=False).count(),
                "waiting": Room.objects.filter(result="", black="").count(),
                "blocked": Moderation.objects.filter(blocked=True).count(),
                "puzzles": PuzzleResult.objects.count(),
                "ratings": Rating.objects.count(),
                "audit": AdminAudit.objects.count(),
                "premium_payments": premium_orders.count(),
                "premium_stars_net": net_stars,
            },
        }
    )


def get_report(request, key):
    spec = REPORTS.get(key)
    if not spec:
        return None
    label, model, fields, filters, order, search = spec
    qs = model.objects.filter(**filters).order_by(order, "pk")
    term = request.GET.get("q", "").strip()[:100]
    if term and search:
        clause = Q()
        for i, field in enumerate(search):
            alias = "admin_search_" + str(i)
            qs = qs.annotate(**{alias: Cast(field, CharField())})
            clause |= Q(**{alias + "__icontains": term})
        qs = qs.filter(clause)
    return label, fields, qs


def safe_int(value, default, maximum):
    try:
        return max(0, min(maximum, int(value)))
    except (ValueError, TypeError):
        return default


@require_GET
@owner_only
def report(request, key):
    spec = get_report(request, key)
    if not spec:
        return JsonResponse({"error": "Unknown report"}, status=404)
    label, fields, qs = spec
    offset = safe_int(request.GET.get("offset"), 0, 1000000)
    count = qs.count()
    return JsonResponse(
        {
            "title": label,
            "fields": fields,
            "total": count,
            "offset": offset,
            "items": list(qs.values(*fields)[offset : offset + 50]),
        }
    )


def csv_cell(value):
    if value is None:
        return ""
    s = str(value)
    # Guard against spreadsheet formula injection from user-controlled names.
    return (
        "'" + s
        if s.lstrip().startswith(("=", "+", "-", "@"))
        or s.startswith(("\t", "\r", "\n"))
        else s
    )


@require_GET
@owner_only
def export_csv(request, key):
    spec = get_report(request, key)
    if not spec:
        return JsonResponse({"error": "Unknown report"}, status=404)
    label, fields, qs = spec
    offset = safe_int(request.GET.get("offset"), 0, 1000000)
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = (
        'attachment; filename="nex-' + key + "-" + str(offset) + '.csv"'
    )
    response.write("\ufeff")
    writer = csv.writer(response)
    writer.writerow(fields)
    for row in qs.values_list(*fields)[offset : offset + 1000]:
        writer.writerow([csv_cell(v) for v in row])
    return response


class Refusal(Exception):
    pass


def check(condition, message):
    if not condition:
        raise Refusal(message)


def execute(key, target):
    if key in ("premium-sales-on","premium-sales-off"):
        enabled=key.endswith("-on")
        AdminSwitch.objects.update_or_create(pk="premium-sales",defaults={"enabled":enabled})
        return {"enabled":enabled}
    if key == "premium-revoke-grant":
        row=PremiumOrder.objects.select_for_update().filter(pk=uuid.UUID(target),stars=0,paid_at__isnull=False,refunded_at__isnull=True).first()
        check(row is not None,"Free grant not found")
        row.refunded_at=timezone.now();row.save(update_fields=["refunded_at"])
        return {"revoked":True}
    if key in ("premium-grant","premium-grant-7","premium-grant-90","premium-grant-365"):
        days=30 if key=="premium-grant" else int(key.rsplit("-",1)[1])
        p=Profile.objects.select_for_update().filter(pk=target).first()
        check(p is not None and target.startswith("tg:"), "Telegram user not found")
        row=PremiumOrder.objects.create(player=target,days=days,stars=0,paid_at=timezone.now())
        return {"order":str(row.pk),"days":days,"stars":0}
    if key.startswith(("enable-", "disable-")):
        verb, mode = key.split("-", 1)
        check(mode in (*SWITCHES,*EXTRA_SWITCHES), "Unknown switch")
        row, _ = AdminSwitch.objects.select_for_update().get_or_create(pk=mode)
        old = row.enabled
        row.enabled = verb == "enable"
        row.save(update_fields=["enabled"])
        transaction.on_commit(lambda: cache.delete("nex-switch:" + mode))
        return {"previous": old, "enabled": row.enabled}
    if key in ("block", "unblock", "rotate-code"):
        p = Profile.objects.select_for_update().filter(pk=target).first()
        check(p is not None, "User not found")
        check(target != OWNER, "Owner account cannot be modified")
        if key == "rotate-code":
            p.code = uuid.uuid4()
            p.save(update_fields=["code"])
            return {"rotated": True}
        row, _ = Moderation.objects.select_for_update().get_or_create(profile=p)
        old = row.blocked
        row.blocked = key == "block"
        row.save()
        transaction.on_commit(lambda: cache.delete("nex-block:" + target))
        return {"previous": old, "blocked": row.blocked}
    if key == "stop-run":
        row = PuzzleRun.objects.select_for_update().filter(pk=uuid.UUID(target)).first()
        check(row is not None and row.finished is None, "Active challenge not found")
        row.finished = timezone.now()
        row.save(update_fields=["finished"])
        return {"stopped": True, "score": row.score}
    if key == "remove-request":
        row = (
            Friendship.objects.select_for_update()
            .filter(pk=int(target), accepted=False)
            .first()
        )
        check(row is not None, "Pending request not found")
        row.delete()
        return {"removed": True}
    row = Room.objects.select_for_update().filter(pk=uuid.UUID(target)).first()
    check(row is not None, "Game not found")
    if key == "cancel-waiting":
        check(not row.result and not row.black, "Room is not waiting")
        row.result = "aborted"
        row.rating_done = True
        row.save(update_fields=["result", "rating_done"])
    elif key == "abort-game":
        check(
            not row.result and bool(row.black) and not row.rated,
            "Only active unrated games may be aborted",
        )
        from .views import board, clock

        row.white_ms, row.black_ms = clock(row, board(row), timezone.now())
        row.result = "aborted"
        row.rating_done = True
        row.draw_by = ""
        row.save(
            update_fields=["white_ms", "black_ms", "result", "rating_done", "draw_by"]
        )
    elif key == "close-watch":
        row.watch_white = row.watch_black = False
        row.save(update_fields=["watch_white", "watch_black"])
    elif key == "clear-draw":
        check(not row.result and bool(row.draw_by), "No active draw offer")
        row.draw_by = ""
        row.save(update_fields=["draw_by"])
    elif key == "clear-rematch":
        check(
            bool(row.result) and bool(row.rematch_by) and row.rematch_room is None,
            "No pending rematch",
        )
        row.rematch_by = ""
        row.save(update_fields=["rematch_by"])
    elif key == "clear-analysis":
        check(bool(row.result), "Game must be finished")
        count, _ = MoveAnalysis.objects.filter(room=row).delete()
        return {"removed": count}
    else:
        raise Refusal("Unknown action")
    notify(row.pk)
    return {"result": row.result, "updated": True}


@require_POST
@owner_only
def action(request, key):
    if key not in ACTIONS:
        return JsonResponse({"error": "Unknown action"}, status=404)
    try:
        data = json.loads(request.body)
        check(isinstance(data, dict), "Invalid body")
        target = data.get("target", "")
        reason = data.get("reason", "")
        check(isinstance(target, str) and len(target) <= 100, "Invalid target")
        check(
            isinstance(reason, str) and 3 <= len(reason.strip()) <= 300,
            "Reason required (3–300 characters)",
        )
        check(data.get("confirm") == key, "Confirmation required")
        kind = ACTIONS[key][1]
        target = target.strip()
        check(bool(target) if kind != "none" else not target, "Invalid target")
        with transaction.atomic():
            details = execute(key, target)
            AdminAudit.objects.create(
                actor=OWNER,
                action=key,
                target=target,
                reason=reason.strip(),
                details=details,
            )
        return JsonResponse({"ok": True, "details": details})
    except (ValueError, TypeError, Refusal) as exc:
        return JsonResponse(
            {"error": str(exc) if isinstance(exc, Refusal) else "Invalid input"},
            status=400,
        )


@require_POST
@owner_only
def auto_start(request):
    from .results import playing_rated

    if playing_rated(OWNER):
        return JsonResponse(
            {"error": "Заверши активную рейтинговую партию"}, status=409
        )
    from .views import BOT_LEVELS, payload, body
    from .admin_access import switch_enabled

    data = body(request)
    level = data.get("level", 3)
    if type(level) is not int or level not in BOT_LEVELS:
        return JsonResponse({"error": "Invalid level"}, status=400)
    if not switch_enabled("bot"):
        return JsonResponse({"error": "New games disabled for this mode"}, status=503)
    with transaction.atomic():
        Profile.objects.select_for_update().get(pk=OWNER)
        r = (
            Room.objects.filter(
                white=OWNER, black="engine", mode="demo", rated=False, result=""
            )
            .order_by("-created")
            .first()
        )
        if not r:
            r = Room.objects.create(
                white=OWNER,
                black="engine",
                white_name="NEX Auto · White",
                black_name="NEX Auto · Black",
                mode="demo",
                level=level,
                seconds=0,
                white_ms=0,
                black_ms=0,
                began_at=timezone.now(),
                started=timezone.now(),
            )
            AdminAudit.objects.create(
                actor=OWNER,
                action="auto-start",
                target=str(r.pk),
                reason="Private engine demonstration",
                details={"level": level},
            )
        return JsonResponse(payload(r, OWNER))


@require_POST
@owner_only
def auto_step(request, code):
    import chess.engine
    from .views import BOT_LEVELS, body, board, engine_reply, finish_move, payload
    from .admin_access import switch_enabled

    data = body(request)
    level = data.get("level", 3)
    ply = data.get("ply")
    if type(level) is not int or level not in BOT_LEVELS or type(ply) is not int:
        return JsonResponse({"error": "Invalid input"}, status=400)
    if not switch_enabled("bot"):
        return JsonResponse({"error": "New games disabled for this mode"}, status=503)
    with transaction.atomic():
        from .results import playing_rated

        if playing_rated(OWNER):
            return JsonResponse(
                {"error": "Заверши активную рейтинговую партию"}, status=409
            )
        # Cannot automate any room involving a human opponent, even unrated.
        r = (
            Room.objects.select_for_update()
            .filter(
                pk=code,
                mode="demo",
                white=OWNER,
                black="engine",
                rated=False,
                seconds=0,
            )
            .first()
        )
        if not r:
            return JsonResponse({"error": "Private demo only"}, status=403)
        if r.result:
            return JsonResponse(payload(r, OWNER))
        if len(r.moves) != ply:
            return JsonResponse({"error": "Position changed"}, status=409)
        b = board(r)
        if ply >= 240:
            r.result = "aborted"
            r.rating_done = True
            r.save(update_fields=["result", "rating_done"])
            return JsonResponse(payload(r, OWNER))
        try:
            move = engine_reply(
                r, b, level=level if b.turn else r.level, max_budget=0.65
            )
        except (OSError, chess.engine.EngineError, TimeoutError):
            return JsonResponse({"error": "Stockfish unavailable"}, status=503)
        if move is None or move not in b.legal_moves:
            return JsonResponse({"error": "Stockfish unavailable"}, status=503)
        finish_move(r, b, move, timezone.now())
        r.save()
        notify(r.pk)
        return JsonResponse(payload(r, OWNER))
