"""Server-validated puzzle attempts. Never include a solution in the list or initial position."""

import hashlib
import json
from functools import lru_cache
from pathlib import Path

from django.db import transaction
from django.utils import timezone

from . import rewards, rules
from .api import endpoint, need, number
from .models import Profile, PuzzleProgress


@lru_cache(maxsize=1)
def catalog():
    items = json.loads((Path(__file__).parent / "data" / "puzzles.json").read_text())
    return {
        "p" + hashlib.sha256(p["fen"].encode()).hexdigest()[:16]: {**p, "index": i}
        for i, p in enumerate(items, 1)
    }


def daily_key():
    return list(catalog())[timezone.localdate().toordinal() % len(catalog())]


def entry(key):
    if key == "daily":
        key = daily_key()
    p = catalog().get(key)
    need(p, "Задача не найдена", 404)
    return key, p


@endpoint()
def listing(request, uid, data):
    progress = {row.key: row for row in PuzzleProgress.objects.filter(profile_id=uid)}
    items = []
    for key, p in catalog().items():
        row = progress.get(key)
        items.append(
            {
                "id": key,
                "mate": p["mate"],
                "number": p["index"],
                "solved": bool(row and row.solved),
                "attempts": row.attempts if row else 0,
                "in_progress": bool(row and row.line and len(row.line) < len(p["line"])),
            }
        )
    return {"daily": daily_key(), "items": items}


def state(key, p, row):
    b = rules.position(p["fen"])
    frames = []
    for uci in row.line if row else []:
        frames.append(rules.advance(b, rules.legal(b, uci)))
    done = b.is_checkmate()
    return {
        "id": key,
        "number": p["index"],
        "mate": p["mate"],
        "fen": b.fen(),
        "first": p["fen"],
        "done": done,
        "solved": bool(row and row.solved),
        "turn": rules.turn(b),
        "color": "white" if p["fen"].split()[1] == "w" else "black",
        "check": b.is_check(),
        "ply": len(frames),
        "last": frames[-1]["uci"] if frames else "",
        "frames": frames[-2:],
        "attempts": row.attempts if row else 0,
        **rules.options(b),
    }


@endpoint()
def puzzle(request, uid, data, key):
    key, p = entry(key)
    return state(key, p, PuzzleProgress.objects.filter(profile_id=uid, key=key).first())


@endpoint("POST")
@transaction.atomic
def solve(request, uid, data, key):
    key, p = entry(key)
    player = Profile.objects.select_for_update().get(pk=uid)
    row, _ = PuzzleProgress.objects.get_or_create(profile=player, key=key)
    action = data.get("action", "move")
    if action == "reset":
        row.line = []
        row.save(update_fields=["line"])
        return state(key, p, row)
    ply = len(row.line)
    need(number(data, "ply", None, 0, 5) == ply and ply < len(p["line"]), "Позиция изменилась", 409)
    b = rules.position(p["fen"])
    for uci in row.line:
        b.push_uci(uci)
    if action == "hint":
        return {"square": p["line"][ply][:2]}
    need(action == "move", "Неизвестное действие")
    move = rules.legal(b, data.get("move"))
    notation = b.san(move)
    b.push(move)
    row.attempts += 1
    if move.uci() != p["line"][ply] and not b.is_checkmate():
        if b.is_stalemate():
            msg = "Получился пат. Оставшийся без ходов король должен быть под шахом."
        elif b.is_insufficient_material():
            msg = "Мат теперь невозможен из-за нехватки материала."
        else:
            reply = b.san(next(iter(b.legal_moves)))
            msg = f"После {notation} есть ответ {reply}. " + (
                "Для мата закройте все поля отхода и проверьте защиту фигуры."
                if ply == len(p["line"]) - 1
                else "Ищите форсированный мат за отведённое число ходов. Проверьте шахи и взятия."
            )
        row.save(update_fields=["attempts"])
        return {**state(key, p, row), "correct": False, "message": msg}
    row.line.append(move.uci())
    if not b.is_checkmate():
        reply = p["line"][ply + 1]
        b.push(rules.legal(b, reply))
        row.line.append(reply)
        message = "Верно. Найдите продолжение после ответа соперника."
    else:
        message = "Мат. Задача решена!"
        if not row.solved:
            row.solved = timezone.now()
            rewards.bump(player.stats, "solved")
            if p["mate"] == 3:
                rewards.bump(player.stats, "mate3")
            rewards.save_progress(player)
    row.save()
    return {**state(key, p, row), "correct": True, "message": message}
