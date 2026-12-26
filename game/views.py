import os, json, hmac, hashlib, time, uuid, threading, atexit, secrets
from functools import lru_cache
from urllib.parse import parse_qsl, urlsplit
from . import results
import chess
import chess.engine
from django.db import transaction, connection
from django.db.models import Q, OuterRef, Subquery, Value
from django.db.models.functions import Coalesce
from django.core.cache import cache
from django.http import JsonResponse
from django.shortcuts import render
from django.middleware.csrf import get_token
from django.utils import timezone
from django.views.decorators.http import require_POST, require_GET
from .models import Room, Profile
from . import competition, bot_strategy, difficulty, enormous
from .realtime import notify
from .admin_access import is_owner, blocked, switch_enabled

BOT_LEVELS = {
    1: ("Новичок", 1, 0.08, None),
    3: ("Любитель", 3, 0.12, None),
    5: ("Средний", 5, 0.18, None),
    8: ("Опытный", 8, 0.25, None),
    12: ("Эксперт", 12, 0.40, None),
    18: ("Мастер", 18, 0.65, None),
    19: ("Кошмар", 19, 1.1, 18),
    20: ("Непредсказуемый", 20, 1.8, 22),
    21: ("Невозможный", 20, 3.0, None),
    22: ("GrandMaster", 20, 5.0, None),
}

_bot_lock = threading.RLock()
_bot_idle = None
_bot_engine = None


def close_bot():
    global _bot_engine, _bot_idle
    with _bot_lock:
        if _bot_idle:
            _bot_idle.cancel()
            _bot_idle = None
        if _bot_engine is not None:
            _bot_engine.close()
            _bot_engine = None


atexit.register(close_bot)


def requested_level(data, *, allow_unreal=False):
    level = difficulty.resolve(data, BOT_LEVELS)
    if not allow_unreal and level == difficulty.OFFSET + enormous.LEVEL:
        return None
    return level


def bot_profile(level):
    n = difficulty.number(level)
    return difficulty.PROFILES[n] if n else BOT_LEVELS[level]


def _open_engine():
    engine = chess.engine.SimpleEngine.popen_uci(
        os.getenv("STOCKFISH_PATH", "/usr/games/stockfish"), timeout=5
    )
    try:
        difficulty.configure_engine(engine)
        return engine
    except Exception:
        engine.close()
        raise


def _enormous_reply(engine, room, board, budget):
    if room.seconds:
        left = clock(room, board, timezone.now())[0 if board.turn else 1]
        if left <= 0:
            return None
        budget = difficulty.budget_for(budget, left, room.increment, board)
    return enormous.search(engine, board, budget, str(room.pk))


def search_reply(engine, room, position, level, budget):
    _, skill, _, depth = bot_profile(level)
    if room.seconds:
        remaining = clock(room, position, timezone.now())[0 if position.turn else 1]
        if remaining <= 0:
            return None
        if difficulty.number(level):
            budget = difficulty.budget_for(budget, remaining, room.increment, position)
        else:
            budget = min(budget, max(0.02, remaining / 1000 - 0.08))
    return bot_strategy.select_move(engine, position, level, skill, budget, depth, str(room.pk))


def engine_reply(r, b, level=None, max_budget=None):
    global _bot_engine, _bot_idle
    level = r.level if level is None else level
    strength = difficulty.number(level)
    budget = bot_profile(level)[2]
    if strength and strength >= 50:
        if r.seconds and clock(r, b, timezone.now())[0 if b.turn else 1] <= 0:
            return None
        move = enormous.shortcut(b) if strength == enormous.LEVEL else difficulty.opening(b)
        if move:
            return move
    if max_budget is not None:
        budget = min(budget, max_budget)
    # A long NEXUS search should not stall a blitz game. Borrow the existing
    # analysis slot only on contention, never running a third engine.
    acquired = _bot_lock.acquire(blocking=False)
    if not acquired:
        from .analysis import ENGINE_SLOT

        # If both are busy, check both slots again instead of joining the
        # long search queue after missing a short analysis by a few ms.
        for _ in range(3):
            if ENGINE_SLOT.acquire(timeout=0.1):
                try:
                    with _open_engine() as spare:
                        if strength == enormous.LEVEL:
                            return _enormous_reply(spare, r, b, budget)
                        return search_reply(spare, r, b, level, budget)
                finally:
                    ENGINE_SLOT.release()
            acquired = _bot_lock.acquire(timeout=0.1)
            if acquired:
                break
    # Keep time for the HTTP response even when another game owns the engine.
    deadline = time.monotonic() + 23
    if not acquired and not _bot_lock.acquire(timeout=3):
        raise TimeoutError("Engine busy")
    try:
        try:
            if _bot_engine is None:
                _bot_engine = _open_engine()
            if strength == enormous.LEVEL:
                return _enormous_reply(_bot_engine, r, b, budget)
            budget = min(budget, max(0.02, deadline - time.monotonic()))
            return search_reply(_bot_engine, r, b, level, budget)
        except (OSError, chess.engine.EngineError, TimeoutError):
            close_bot()
            raise
        finally:
            # python-chess runs a non-daemon thread. Release it on idle, even
            # when no further requests arrive after the last move.
            if _bot_engine is not None:
                if _bot_idle:
                    _bot_idle.cancel()

                def release():
                    with _bot_lock:
                        if _bot_idle is threading.current_thread():
                            close_bot()

                _bot_idle = threading.Timer(10, release)
                _bot_idle.daemon = True
                _bot_idle.start()
    finally:
        _bot_lock.release()


def err(message, status=400):
    return JsonResponse({"error": message}, status=status)


def body(request):
    try:
        data = json.loads(request.body)
        return data if isinstance(data, dict) else {}
    except (ValueError, UnicodeError):
        return {}


def home(request):
    response = render(
        request,
        "index.html",
        {
            "csrf": get_token(request),
            "bot_levels": difficulty.MILESTONES,
            "bot_username": os.getenv("BOT_USERNAME", "").lstrip("@"),
        },
    )
    response["Cache-Control"] = "no-store"
    return response


def health(request):
    return JsonResponse(
        {
            "ok": True,
            "version": "3.0.0",
            "commit": os.getenv("RENDER_GIT_COMMIT", "")[:12],
        }
    )


@require_POST
def auth(request):
    raw = body(request).get("initData", "")
    if not isinstance(raw, str) or len(raw) > 16384:
        return err("Некорректные данные")
    avatar = ""
    if raw:
        token = os.getenv("BOT_TOKEN", "")
        if not token:
            return err("BOT_TOKEN не настроен", 503)
        try:
            pairs = parse_qsl(raw, strict_parsing=True)
            fields = dict(pairs)
            if len(pairs) != len(fields):
                raise ValueError()
            supplied = fields.pop("hash")
            canonical = "\n".join(k + "=" + v for k, v in sorted(fields.items()))
            secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
            expected = hmac.new(secret, canonical.encode(), hashlib.sha256).hexdigest()
            if not hmac.compare_digest(supplied, expected):
                raise ValueError()
            if not -60 <= time.time() - int(fields["auth_date"]) <= 86400:
                raise ValueError()
            user = json.loads(fields["user"])
            uid = user["id"]
            if type(uid) is not int or not 0 < uid < 2**63:
                raise ValueError()
            photo = str(user.get("photo_url", ""))
            url = urlsplit(photo)
            if (
                len(photo) <= 512
                and url.scheme == "https"
                and (
                    url.hostname in ("t.me", "telegram.org")
                    or (url.hostname or "").endswith((".telegram.org", ".telesco.pe"))
                )
            ):
                avatar = photo
            if blocked("tg:" + str(uid)):
                return err("Account restricted", 403)
            request.session["player"] = "tg:" + str(uid)
            request.session["verified_telegram_at"] = int(fields["auth_date"])
            request.session["name"] = (
                " ".join(str(user.get("first_name") or "Игрок").split())[:100]
                or "Игрок"
            )
        except (
            KeyError,
            ValueError,
            TypeError,
            OverflowError,
            AttributeError,
            RecursionError,
        ):
            return err("Telegram: проверка подписи не пройдена", 403)
    elif not request.session.get("player"):
        if not switch_enabled("guest-signup"):
            return err("New guest accounts disabled", 503)
        request.session["player"] = "guest:" + uuid.uuid4().hex
        request.session["name"] = "Гость"
    if blocked(request.session.get("player", "")):
        return err("Account restricted", 403)
    profile, _ = Profile.objects.get_or_create(
        player=request.session["player"],
        defaults={"name": request.session["name"], "avatar": avatar},
    )
    if raw:
        from broadcasts.subscriptions import remember
        remember(uid, user)
    if raw and (profile.name != request.session["name"] or profile.avatar != avatar):
        profile.name = request.session["name"]
        profile.avatar = avatar
        profile.save(update_fields=["name", "avatar"])
    from django.utils.crypto import salted_hmac
    from .models import Medal

    return JsonResponse(
        {
            "earned": list(
                Medal.objects.filter(profile=profile).values_list("key", flat=True)
            ),
            "audio_scope": salted_hmac("nex.audio", profile.pk).hexdigest()[:20],
            "name": request.session["name"],
            "admin": is_owner(request),
            "avatar": profile.avatar,
            "telegram": profile.pk.startswith("tg:"),
            "opening": {"fen": chess.STARTING_FEN, "legal": position_info(())[2]},
        }
    )


def player(request):
    return request.session.get("player", "")


@lru_cache(maxsize=128)
def cached_board(moves):
    b = chess.Board()
    for uci in moves:
        b.push_uci(uci)
    return b


def board(r):
    return cached_board(tuple(r.moves)).copy(stack=True)


def parse_move(value):
    if not isinstance(value, str) or len(value) not in (4, 5):
        raise ValueError("Invalid move")
    return chess.Move.from_uci(value)


def clock(r, b, now):
    w, k = r.white_ms, r.black_ms
    if r.started and not r.result and r.seconds:
        elapsed = max(0, int((now - r.started).total_seconds() * 1000))
        if b.turn:
            w = max(0, w - elapsed)
        else:
            k = max(0, k - elapsed)
    return w, k


def tick(r, b, now):
    w, k = clock(r, b, now)
    if r.started and r.seconds and not r.result and (w == 0 or k == 0):
        winner = chess.BLACK if w == 0 else chess.WHITE
        results.timeout(
            r,
            b,
            "1/2-1/2"
            if b.has_insufficient_material(winner)
            else ("0-1" if w == 0 else "1-0"),
        )
        r.white_ms, r.black_ms = w, k
        r.save(
            update_fields=[
                "white_ms",
                "black_ms",
                "result",
                "ending",
                "finished_at",
                "draw_by",
            ]
        )
        competition.settle(r)
        notify(r.pk)


def check_type(position, move):
    checkers = position.checkers()
    if len(checkers) > 1:
        return "double"
    if not checkers:
        return ""
    # A rook delivered by castling is itself a moved piece.
    if move.to_square in checkers or (
        position.piece_type_at(move.to_square) == chess.KING
        and abs(move.to_square - move.from_square) == 2
    ):
        return "direct"
    return "discovered"


@lru_cache(maxsize=128)
def replay_info(moves):
    replay = chess.Board()
    san = []
    frames = []
    captured = {"white": [], "black": []}
    for i, uci in enumerate(moves):
        m = chess.Move.from_uci(uci)
        san.append(replay.san(m))
        victim = None
        ep = replay.is_en_passant(m)
        mover = replay.piece_at(m.from_square)
        if replay.is_capture(m):
            victim = (
                replay.piece_at(m.to_square)
                if not ep
                else chess.Piece(chess.PAWN, not replay.turn)
            )
            if victim:
                captured["white" if replay.turn else "black"].append(victim.symbol())
        paths = [uci[:4]]
        if replay.is_castling(m):
            rank = chess.square_rank(m.from_square)
            kingside = replay.is_kingside_castling(m)
            paths.append(
                chess.square_name(chess.square(7 if kingside else 0, rank))
                + chess.square_name(chess.square(5 if kingside else 3, rank))
            )
        replay.push(m)
        if i >= len(moves) - 2:
            frames.append(
                {
                    "ply": i + 1,
                    "fen": replay.fen(),
                    "uci": uci,
                    "paths": paths,
                    "mover": mover.symbol().lower(),
                    "taken": victim.symbol().lower() if victim else "",
                    "en_passant": ep,
                    "check_type": check_type(replay, m),
                }
            )
    return san, frames, captured


@lru_cache(maxsize=128)
def position_info(moves):
    b = cached_board(moves).copy(stack=True)
    legal = list(b.legal_moves)
    return (
        b.fen(),
        b.is_check(),
        [m.uci() for m in legal],
        [m.uci() for m in legal if b.is_capture(m)],
        b.can_claim_draw(),
    )


@lru_cache(maxsize=128)
def draw_basis(moves):
    b = cached_board(moves).copy(stack=True)
    if b.is_repetition(3):
        return "threefold_repetition", ""
    if b.is_fifty_moves():
        return "fifty_moves", ""
    if b.can_claim_draw():
        for move in list(b.legal_moves):
            b.push(move)
            if b.is_repetition(3):
                return "threefold_repetition", move.uci()
            if b.is_fifty_moves():
                return "fifty_moves", move.uci()
            b.pop()
    return "", ""


def display_player(room, side):
    name = room.white_name if side == "white" else room.black_name
    return name.replace("NEX Auto · ", "Chess Auto · ") if room.mode == "demo" else name


def bot_opening(room):
    """The bot plays first only when the human chose Black."""
    b = chess.Board()
    reply = engine_reply(room, b)
    now = timezone.now()
    tick(room, b, now)
    if room.result:
        return
    if reply is None or reply not in b.legal_moves:
        raise chess.engine.EngineError("Invalid engine move")
    finish_move(room, b, reply, now)
    room.save(update_fields=["moves", "started", "white_ms", "black_ms"])


@lru_cache(maxsize=128)
def bot_goal(moves):
    return bot_strategy.last_move_goal(cached_board(moves))


def payload(r, uid):
    if r.result:
        competition.settle(r)
    moves = tuple(r.moves)
    b = board(r)
    w, k = clock(r, b, timezone.now())
    san, frames, captured = replay_info(moves)
    fen, check, all_legal, all_captures, claim = position_info(moves)
    color = "white" if uid == r.white else "black" if uid == r.black else ""
    can_move = (
        r.mode != "demo"
        and not r.result
        and bool(r.black)
        and (r.mode == "local" or color == ("white" if b.turn else "black"))
    )
    return {
        **results.facts(r, competition.category(r.seconds, r.increment), b),
        "id": str(r.id),
        "fen": fen,
        "turn": "white" if b.turn else "black",
        "color": color,
        "white": display_player(r, "white"),
        "black": display_player(r, "black"),
        "waiting": not bool(r.black),
        "mode": r.mode,
        "level": difficulty.number(r.level) or r.level,
        "difficulty": difficulty.number(r.level),
        "unreal": r.mode == "bot" and difficulty.number(r.level) == enormous.LEVEL,
        "bot_goal": bot_goal(moves) if r.mode == "bot" and moves and can_move else "",
        "legal": all_legal if can_move else [],
        "captures": all_captures if can_move else [],
        "frames": frames,
        "can_move": can_move,
        "claim_draw": bool(can_move and claim),
        "claim_move": draw_basis(moves)[1] if can_move and claim else "",
        "moves": san,
        "captured": captured,
        "last": r.moves[-1] if r.moves else "",
        "check": check,
        "result": r.result,
        "coach_allowed": r.coach_allowed,
        "assisted": r.assisted,
        "grandmaster": r.grandmaster,
        "coach_invite": r.mode == "friend"
        and not r.grandmaster
        and not r.rated
        and bool(r.black)
        and "tg:8261666607" in (r.white, r.black)
        and uid != "tg:8261666607"
        and uid in (r.white, r.black),
        "watch_allowed": r.watch_white if uid == r.white else r.watch_black,
        "watch_public": r.watch_white and r.watch_black and not r.rated,
        "white_ms": w,
        "black_ms": k,
        "seconds": r.seconds,
        "increment": r.increment,
        "rated": r.rated,
        "draw_offer": ("mine" if r.draw_by == uid else "incoming")
        if r.draw_by and not r.result
        else "",
        "rematch_offer": ("mine" if r.rematch_by == uid else "incoming")
        if r.rematch_by and not r.rematch_room
        else "",
        "rematch_room": str(r.rematch_room) if r.rematch_room else "",
    }


@require_POST
def new(request):
    uid = player(request)
    if not uid:
        return err("Сначала войдите", 401)
    data = body(request)
    mode = data.get("mode")
    if mode not in ("friend", "local", "bot", "match"):
        return err("Неизвестный режим")
    if data.get("grandmaster", False) is not False:
        return err("Grandmaster mode retired", 403)
    color = data.get("color", "white")
    if color not in ("white", "black", "random"):
        return err("Неверные настройки")
    seconds = data.get("seconds", 300)
    if "difficulty" in data and mode != "bot":
        return err("Неверные настройки")
    level = requested_level(data, allow_unreal=mode == "bot")
    increment = data.get("increment", 0)
    if any(type(x) is not int for x in (seconds, level, increment)):
        return err("Неверные настройки")
    if not 0 <= seconds <= 10800 or not 0 <= increment <= 60:
        return err("Неверные настройки")
    unreal = difficulty.number(level) == enormous.LEVEL
    if unreal:
        seconds = seconds or enormous.DEFAULT_SECONDS
        increment = enormous.INCREMENT
    elif not seconds and increment:
        return err("Неверные настройки")
    if (
        mode == "match"
        and data.get("rated") is True
        and (not uid.startswith("tg:") or not seconds)
    ):
        return err("Рейтинг доступен подтверждённым аккаунтам Telegram с часами", 403)
    rated = (
        data.get("rated") is True
        and mode == "match"
        and uid.startswith("tg:")
        and seconds > 0
    )
    if mode == "bot" and results.playing_rated(uid):
        return err("Заверши активную рейтинговую партию", 409)
    if not switch_enabled(mode) or (rated and not switch_enabled("rated")):
        return err("New games disabled for this mode", 503)
    name = request.session["name"]
    with transaction.atomic():
        if mode == "match":
            if rated:
                with connection.cursor() as cursor:
                    if connection.vendor == "postgresql":
                        cursor.execute(
                            "SELECT pg_advisory_xact_lock(%s,%s)", [7319, -1]
                        )
                existing = Room.objects.select_for_update().filter(
                    Q(white=uid) | Q(black=uid), rated=True, result=""
                ).first()
                if existing:
                    tick(existing, board(existing), timezone.now())
                    if not existing.result:
                        return JsonResponse(payload(existing, uid))
            # Serialize matching in a pool across PostgreSQL workers. Without this,
            # simultaneous arrivals can both create an empty room or join twice.
            if connection.vendor == "postgresql":
                pool = seconds * 128 + increment * 2 + int(rated)
                with connection.cursor() as cur:
                    cur.execute("SELECT pg_advisory_xact_lock(%s,%s)", [7319, pool])
            from .models import Moderation

            candidates = (
                Room.objects.select_for_update()
                .filter(
                    mode="match",
                    black="",
                    seconds=seconds,
                    increment=increment,
                    rated=rated,
                    result="",
                )
                .exclude(white=uid)
                .exclude(
                    white__in=Moderation.objects.filter(blocked=True).values(
                        "profile_id"
                    )
                )
                .order_by("created")
            )
            if rated:
                cat = competition.category(seconds, increment)
                own = competition.rating_value(uid, cat)
                candidates = candidates.filter(white__startswith="tg:")
                from .models import Rating

                rating = Rating.objects.filter(profile_id=OuterRef("white"), category=cat).values("value")[:1]
                r = candidates.alias(
                    matchmaking_rating=Coalesce(Subquery(rating), Value(800))
                ).filter(matchmaking_rating__range=(own - 200, own + 200)).first()
            else:
                r = candidates.first()
            if r:
                r.black = uid
                r.black_name = name
                # Existing API clients keep the original first-come assignment.
                if color == "random" and secrets.randbelow(2):
                    r.white, r.black = r.black, r.white
                    r.white_name, r.black_name = r.black_name, r.white_name
                r.started = r.began_at = timezone.now()
                r.save()
                notify(r.pk)
                return JsonResponse(payload(r, uid))
            existing = Room.objects.filter(
                mode="match",
                white=uid,
                black="",
                seconds=seconds,
                increment=increment,
                rated=rated,
                result="",
            ).first()
            if existing:
                return JsonResponse(payload(existing, uid))
        r = Room.objects.create(
            white=uid,
            white_name=name,
            black="engine" if mode == "bot" else uid if mode == "local" else "",
            black_name=("Enormous" if unreal else "Stockfish · " + bot_profile(level)[0])
            if mode == "bot"
            else "Чёрные"
            if mode == "local"
            else "",
            mode=mode,
            level=level,
            seconds=seconds,
            increment=increment,
            rated=rated,
            white_ms=seconds * 1000,
            black_ms=seconds * 1000,
            began_at=timezone.now() if mode in ("local", "bot") else None,
            started=timezone.now() if mode in ("local", "bot") else None,
        )
        if mode == "bot" and (
            color == "black" or (color == "random" and secrets.randbelow(2))
        ):
            r.white, r.black = r.black, r.white
            r.white_name, r.black_name = r.black_name, r.white_name
            r.save(update_fields=["white", "black", "white_name", "black_name"])
            try:
                bot_opening(r)
            except (OSError, chess.engine.EngineError, TimeoutError):
                transaction.set_rollback(True)
                return err("Stockfish недоступен", 503)
        return JsonResponse(payload(r, uid))


@require_POST
def join(request):
    uid = player(request)
    if not uid:
        return err("Сначала войдите", 401)
    data = body(request)
    try:
        code = uuid.UUID(str(data.get("id", "")))
    except ValueError:
        return err("Неверный код комнаты")
    with transaction.atomic():
        r = Room.objects.select_for_update().filter(pk=code).first()
        if not r:
            return err("Комната не найдена", 404)
        if uid in (r.white, r.black):
            return JsonResponse(payload(r, uid))
        if not switch_enabled("friend-joins"):
            return err("New friend joins disabled", 503)
        if blocked(r.white):
            return err("Account restricted", 403)
        if r.black or r.result or r.rated:
            return err("Комната уже занята или рейтинговая", 409)
        if r.grandmaster:
            return err("Grandmaster mode retired", 409)
        r.black = uid
        r.black_name = request.session["name"]
        r.started = r.began_at = timezone.now()
        r.save()
        notify(r.pk)
        return JsonResponse(payload(r, uid))


@require_GET
def room(request, code):
    uid = player(request)
    if not uid:
        return err("Сначала войдите", 401)
    r = Room.objects.filter(Q(white=uid) | Q(black=uid), pk=code).first()
    if not r:
        return err("Нет доступа", 404)
    if r.started and r.seconds and not r.result and min(clock(r, board(r), timezone.now())) <= 0:
        with transaction.atomic():
            r = Room.objects.select_for_update().get(pk=code)
            tick(r, board(r), timezone.now())
    return JsonResponse(payload(r, uid))


def finish_move(r, b, m, now):
    r.white_ms, r.black_ms = clock(r, b, now)
    if r.seconds:
        if b.turn:
            r.white_ms += r.increment * 1000
        else:
            r.black_ms += r.increment * 1000
    b.push(m)
    r.moves = [*r.moves, m.uci()]
    outcome = b.outcome(claim_draw=False)
    if outcome:
        results.finish(r, outcome.result(), outcome.termination.name.lower(), now)
    r.started = now


@require_POST
def move(request, code):
    uid = player(request)
    data = body(request)
    if not uid:
        return err("Сначала войдите", 401)
    with transaction.atomic():
        r = Room.objects.select_for_update().filter(pk=code).first()
        if not r or uid not in (r.white, r.black):
            return err("Нет доступа", 404)
        b = board(r)
        now = timezone.now()
        tick(r, b, now)
        if r.result or not r.black:
            return err("Партия не активна", 409)
        if r.mode == "demo":
            return err("Private demo only", 403)
        if r.mode == "bot" and results.playing_rated(uid):
            return err("Заверши активную рейтинговую партию", 409)
        if type(data.get("ply")) is not int or data["ply"] != len(r.moves):
            return err("Позиция изменилась", 409)
        if r.mode != "local" and uid != (r.white if b.turn else r.black):
            return err("Не ваш ход", 403)
        try:
            m = parse_move(data.get("move", ""))
        except (ValueError, TypeError):
            return err("Некорректный ход")
        if m not in b.legal_moves:
            return err("Недопустимый ход")
        if r.draw_by and r.draw_by != uid:
            r.draw_by = ""
        finish_move(r, b, m, now)
        r.save()
        if r.mode != "bot" or r.result:
            notify(r.pk)
            return JsonResponse(payload(r, uid))
    # Persist the player's move before waiting for Stockfish, outside the row lock.
    return answer_bot(r, uid)


@require_POST
def resume_bot(request, code):
    uid = player(request)
    if not uid:
        return err("Сначала войдите", 401)
    r = Room.objects.filter(Q(white=uid) | Q(black=uid), pk=code, mode="bot").first()
    if not r:
        return err("Нет доступа", 404)
    ply = body(request).get("ply")
    if (r.result or type(ply) is not int or ply != len(r.moves)
            or (r.white if ply % 2 == 0 else r.black) != "engine"):
        return err("Позиция изменилась", 409)
    if results.playing_rated(uid):
        return err("Заверши активную рейтинговую партию", 409)
    return answer_bot(r, uid)


def answer_bot(snapshot, uid):
    key = f"bot-reply:{snapshot.pk}:{len(snapshot.moves)}"
    if not cache.add(key, True, 40):
        return err("Движок занят, повтори запрос", 429)
    try:
        b = board(snapshot)
        try:
            reply = engine_reply(snapshot, b)
        except (OSError, chess.engine.EngineError, TimeoutError):
            reply = None
        with transaction.atomic():
            r = Room.objects.select_for_update().get(pk=snapshot.pk)
            if r.result or r.moves != snapshot.moves:
                return JsonResponse(payload(r, uid))
            now = timezone.now()
            tick(r, b, now)
            if not r.result:
                if reply is None or reply not in b.legal_moves:
                    return err("Stockfish недоступен", 503)
                finish_move(r, b, reply, now)
                r.save()
                notify(r.pk)
            return JsonResponse(payload(r, uid))
    finally:
        cache.delete(key)


@require_POST
def resign(request, code):
    uid = player(request)
    if not uid:
        return err("Сначала войдите", 401)
    with transaction.atomic():
        r = Room.objects.select_for_update().filter(pk=code).first()
        if not r or uid not in (r.white, r.black):
            return err("Нет доступа", 404)
        b = board(r)
        tick(r, b, timezone.now())
        if not r.result:
            now = timezone.now()
            r.white_ms, r.black_ms = clock(r, b, now)
            winner = not b.turn if r.mode == "local" else uid != r.white
            outcome = (
                "1/2-1/2"
                if b.has_insufficient_material(winner)
                else ("1-0" if winner else "0-1")
            )
            results.finish(
                r,
                outcome if r.black else "aborted",
                "resign" if r.black else "cancelled",
                now,
            )
            r.save()
            notify(r.pk)
        return JsonResponse(payload(r, uid))


@require_GET
def history(request):
    uid = player(request)
    if not uid:
        return err("Сначала войдите", 401)
    items = (
        Room.objects.filter(Q(white=uid) | Q(black=uid))
        .only(
            "id",
            "white_name",
            "black_name",
            "mode",
            "result",
            "moves",
            "assisted",
            "grandmaster",
        )
        .order_by("-created")[:200]
    )
    return JsonResponse(
        {
            "games": [
                {
                    "id": str(r.id),
                    "white": display_player(r, "white"),
                    "black": display_player(r, "black"),
                    "mode": r.mode,
                    "result": r.result,
                    "plies": len(r.moves),
                    "assisted": r.assisted,
                    "grandmaster": r.grandmaster,
                }
                for r in items
            ]
        }
    )


@require_POST
def claim_draw(request, code):
    uid = player(request)
    if not uid:
        return err("Сначала войдите", 401)
    with transaction.atomic():
        r = Room.objects.select_for_update().filter(pk=code).first()
        if not r or uid not in (r.white, r.black):
            return err("Нет доступа", 404)
        b = board(r)
        now = timezone.now()
        tick(r, b, now)
        if r.result or not r.black:
            return err("Партия не активна", 409)
        if r.mode != "local" and uid != (r.white if b.turn else r.black):
            return err("Не ваш ход", 403)
        # Clients must name a legal intended move when the position itself is not claimable.
        data = body(request)
        if "ply" in data and data["ply"] != len(r.moves):
            return err("Позиция изменилась", 409)
        reason, intended = draw_basis(tuple(r.moves))
        if not reason or (intended and data.get("move") != intended):
            return err("Нет основания требовать ничью", 409)
        r.white_ms, r.black_ms = clock(r, b, now)
        results.finish(
            r,
            "1/2-1/2",
            reason,
            now,
        )
        r.save()
        notify(r.pk)
        return JsonResponse(payload(r, uid))


def worker(request):
    from pathlib import Path
    from django.http import HttpResponse

    source = Path(__file__).with_name("worker.js").read_bytes()
    response = HttpResponse(source, content_type="text/javascript")
    response["Cache-Control"] = "no-cache"
    return response


def offline(request):
    return render(request, "index.html", {"offline": True, "bot_levels": difficulty.MILESTONES})
