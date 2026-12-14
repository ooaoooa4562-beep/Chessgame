"""Bound the number of Stockfish processes across ASGI and the analysis worker."""

import threading
from contextlib import contextmanager
from functools import lru_cache

import chess.engine
from django.conf import settings
from redis import Redis
from redis.exceptions import RedisError

from .api import Problem, need

_slots = threading.BoundedSemaphore(settings.ENGINE_SLOTS)


@lru_cache(maxsize=1)
def _redis():
    return Redis.from_url(settings.REDIS_URL, socket_timeout=2, socket_connect_timeout=1)


@contextmanager
def engine(skill=20):
    lock = None
    need(_slots.acquire(blocking=False), "Движок занят. Повторите через несколько секунд.", 429)
    try:
        if settings.REDIS_URL:
            for i in range(settings.ENGINE_SLOTS):
                candidate = _redis().lock(f"nex:stockfish:{i}", timeout=45, blocking=False)
                if candidate.acquire():
                    lock = candidate
                    break
            need(lock, "Движок занят. Повторите через несколько секунд.", 429)
        with chess.engine.SimpleEngine.popen_uci(settings.STOCKFISH_PATH, timeout=6) as uci:
            uci.configure({"Skill Level": skill, "Threads": 1, "Hash": settings.ENGINE_HASH_MB})
            yield uci
    except (OSError, TimeoutError, chess.engine.EngineError, RedisError) as exc:
        raise Problem("Stockfish временно недоступен", 503) from exc
    finally:
        if lock:
            try:
                lock.release()
            except RedisError:
                pass  # leased keys expire after a crash
        _slots.release()


def reply(board, level):
    with engine(level) as uci:
        move = uci.play(board, chess.engine.Limit(time=0.10 + level * 0.022, depth=5 + level)).move
        need(move and move in board.legal_moves, "Движок не вернул допустимый ход", 503)
        return move.uci()
