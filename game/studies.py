"""Personal PGN/FEN studies and resumable server-side analysis of completed games."""

import logging
from datetime import timedelta

import chess
from django.db import close_old_connections, transaction
from django.db.models import Q
from django.utils import timezone

from . import arena, engine, evaluation, events, notation, rules
from .access import participants
from .api import Problem, endpoint, identifier, need, number, text_field
from .models import Profile, Report, Room, Study
from .security import throttle

logger = logging.getLogger(__name__)
BATCH = 8


def eligible(uid):
    # Waiting in the rated queue also reserves the player's analysis lock.
    need(
        not Room.objects.filter(participants(uid), result="", rated=True).exists(),
        "Анализ недоступен во время рейтинговой партии или поиска",
        409,
    )


def own(uid, code, lock=False):
    query = Study.objects.select_for_update() if lock else Study.objects
    item = query.filter(owner_id=uid, pk=code).first()
    need(item, "Разбор не найден", 404)
    return item


def state(item):
    _, frames = rules.replay(item)
    tags, accuracy = evaluation.summary(item)
    return {
        "id": str(item.pk),
        "title": item.title,
        "start_fen": item.start_fen,
        "chess960": item.chess960,
        "room": str(item.room_id) if item.room_id else None,
        "frames": frames,
        "positions": item.positions,
        "status": item.status,
        "tags": tags,
        "accuracy": accuracy,
        "total": len(item.moves) + 1,
    }


@endpoint()
def export_room(request, uid, data, code):
    room, _ = arena.readable(code, uid)
    need(room.result and room.result != "*", "Экспорт доступен после завершения партии", 409)
    return notation.export(room, room=True)


@endpoint()
def export_study(request, uid, data, code):
    return notation.export(own(uid, code))


@endpoint("GET POST")
def studies(request, uid, data):
    if request.method == "GET":
        page = number(data, "page", 1, 1, 100000)
        items = list(
            Study.objects.filter(owner_id=uid)
            .order_by("-created")
            .values("id", "title", "created", "status")[(page - 1) * 20 : page * 20 + 1]
        )
        return {"items": items[:20], "more": len(items) > 20}
    eligible(uid)
    throttle("study:" + uid, 45, 3600)
    sources = [k for k in ("room", "pgn", "fen") if k in data]
    need(len(sources) == 1, "Укажите партию, PGN или FEN")
    if "room" in data:
        r, _ = arena.readable(identifier(data["room"]), uid)
        need(r.result and r.result != "*", "Сначала завершите партию", 409)
        item, _ = Study.objects.get_or_create(
            owner_id=uid,
            room=r,
            defaults={
                "title": (r.white_name + " — " + r.black_name)[:128],
                "start_fen": r.start_fen or chess.STARTING_FEN,
                "moves": r.moves,
                "chess960": r.chess960,
            },
        )
    else:
        if "pgn" in data:
            fields = notation.from_pgn(text_field(data, "pgn", 48000))
        else:
            variant = data.get("chess960", False)
            need(type(variant) is bool, "Проверьте вариант")
            b = rules.position(text_field(data, "fen", 128), variant)
            fields = {
                "title": "Позиция FEN",
                "chess960": variant,
                "start_fen": b.shredder_fen() if variant else b.fen(),
            }
        item = Study.objects.create(owner_id=uid, **fields)
    return state(item)


@endpoint()
def study(request, uid, data, code):
    eligible(uid)
    item = own(uid, code)
    if "ply" in data:
        ply = number(data, "ply", 0, 0, len(item.moves))
        b = rules.position(item.start_fen, item.chess960)
        for move in item.moves[:ply]:
            b.push_uci(move)
        return {
            **rules.options(b),
            "fen": b.fen() if ply else item.start_fen,
            "check": b.is_check(),
            "turn": rules.turn(b),
            "over": bool(b.outcome()),
        }
    return state(item)


@endpoint("POST")
@transaction.atomic
def branch(request, uid, data, code):
    Profile.objects.select_for_update().get(pk=uid)
    eligible(uid)
    throttle("variation:" + uid, 100, 3600)
    item = own(uid, code, True)
    ply = number(data, "ply", None, 0, min(len(item.moves), notation.MAX_PLIES - 1))
    b = rules.position(item.start_fen, item.chess960)
    for move in item.moves[:ply]:
        b.push_uci(move)
    need(not b.outcome(), "Позиция завершена")
    move = rules.legal(b, data.get("move"))
    # Never rewrite the imported PGN, the source game or a previously evaluated line.
    if item.room_id or item.pgn_headers is not None or ply != len(item.moves) or item.status != "idle":
        item = Study.objects.create(
            owner_id=uid,
            start_fen=item.start_fen,
            chess960=item.chess960,
            moves=item.moves[:ply],
            title=("Вариант · " + b.san(move))[:128],
        )
    item.moves.append(move.uci())
    item.save(update_fields=["moves", "updated"])
    return state(item)


@endpoint("POST")
@transaction.atomic
def analyse(request, uid, data, code):
    Profile.objects.select_for_update().get(pk=uid)
    item = own(uid, code, True)
    if data.get("action") == "stop":
        if item.status in ("queued", "running"):
            item.status = "stopping" if item.status == "running" else "stopped"
            item.save(update_fields=["status", "updated"])
        return state(item)
    need(data.get("action", "start") == "start", "Неизвестное действие")
    eligible(uid)
    if item.status not in ("ready", "running", "queued"):
        throttle("analyse:" + uid, 15, 3600)
        need(
            not Study.objects.filter(
                owner_id=uid, status__in=["queued", "running", "stopping"]
            ).exists(),
            "Уже выполняется другой анализ",
            409,
        )
        item.status = "queued"
        item.save(update_fields=["status", "updated"])
        events.wake("analysis")
    return state(item)


def review_flags(item):
    if not item.room_id or not item.room.rated:
        return
    moves, accuracy = evaluation.summary(item)
    for side in ("white", "black"):
        decisions = [
            m
            for i, m in enumerate(moves)
            if i >= 10
            and m["color"] == side
            and len(item.positions[i]["lines"]) >= 2
            and item.positions[i]["depth"] >= 8
        ]
        matches = sum(m["best"] for m in decisions)
        if len(decisions) >= 24 and matches / len(decisions) >= 0.95 and accuracy[side] >= 96:
            Report.objects.get_or_create(
                room=item.room,
                reporter=None,
                target_id=getattr(item.room, side),
                reason="engine",
                defaults={
                    "evidence": {
                        "decisions": len(decisions),
                        "matches": matches,
                        "accuracy": accuracy[side],
                        "study": str(item.pk),
                    }
                },
            )


@transaction.atomic
def claim():
    stale = timezone.now() - timedelta(minutes=2)
    Study.objects.filter(status="stopping", updated__lt=stale).update(status="stopped")
    item = (
        Study.objects.select_for_update(skip_locked=True)
        .filter(Q(status="queued") | Q(status="running", updated__lt=stale))
        .order_by("updated")
        .first()
    )
    if item:
        item.status = "running"
        item.save(update_fields=["status", "updated"])
    return item


@transaction.atomic
def checkpoint(item, status):
    # A stopped or re-queued job must never be overwritten by an old worker.
    changed = Study.objects.filter(pk=item.pk, status="running", updated=item.updated).update(
        positions=item.positions, status=status, updated=timezone.now()
    )
    if not changed and Study.objects.filter(pk=item.pk, status="stopping").update(status="stopped"):
        events.tell(item.owner_id, "analysis", study=str(item.pk), status="stopped")
    if changed:
        if status == "ready":
            review_flags(item)
        events.tell(item.owner_id, "analysis", study=str(item.pk), status=status)


def work():
    """One short batch per job for fair access, restart safety and bounded memory."""
    try:
        item = claim()
        if not item:
            return False
        try:
            eligible(item.owner_id)
            b = rules.position(item.start_fen, item.chess960)
            for move in item.moves[: len(item.positions)]:
                b.push_uci(move)
            # Release the database connection while searching.
            close_old_connections()
            with engine.engine() as uci:
                for _ in range(BATCH):
                    index = len(item.positions)
                    item.positions.append(evaluation.evaluate(uci, b))
                    if index >= len(item.moves):
                        break
                    b.push_uci(item.moves[index])
            status = "ready" if len(item.positions) > len(item.moves) else "queued"
        except Problem as exc:
            status = {429: "queued", 409: "stopped"}.get(exc.status, "failed")
            if status == "failed":
                logger.warning("Failed Stockfish job %s", item.pk, exc_info=True)
        except Exception:
            logger.exception("Analysis of study %s failed", item.pk)
            status = "failed"
        checkpoint(item, status)
        return True
    finally:
        close_old_connections()
