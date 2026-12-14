"""Persistent awards and per-category Elo. Call under sorted profile row locks."""

import statistics

from .events import tell
from .models import Medal, Profile, Rating, RatingChange, Report
from .rules import POOLS

# id, title, instruction, monotone achievement or high-water counter, target
AWARDS = [
    ("first_game", "Первый ход", "Завершить партию", "played", 1),
    ("first_win", "Первая победа", "Победить в партии", "wins", 1),
    ("five_wins", "Победитель", "Выиграть 5 партий", "wins", 5),
    ("ten_wins", "Мастер побед", "Выиграть 10 партий", "wins", 10),
    ("first_mate", "Шах и мат", "Поставить мат", "mates", 1),
    ("marathon", "Марафонец", "Сыграть 20 партий", "played", 20),
    ("friend", "Командный игрок", "Добавить друга", "friends", 1),
    ("student", "Ученик", "Завершить 9 уроков", "learned", 9),
    ("win50", "Тактик", "Победить 50 раз", "wins", 50),
    ("win100", "Стратег", "Победить 100 раз", "wins", 100),
    ("win500", "Легенда", "Победить 500 раз", "wins", 500),
    ("hundred", "Сотая партия", "Сыграть 100 партий", "played", 100),
    ("thousand", "Долгий путь", "Сыграть 1000 партий", "played", 1000),
    ("mate10", "Матовая сеть", "Поставить 10 матов", "mates", 10),
    ("mate50", "Финишёр", "Поставить 50 матов", "mates", 50),
    ("black", "Второй ход", "Победить чёрными", "black_wins", 1),
    ("black25", "Контратака", "Победить чёрными 25 раз", "black_wins", 25),
    ("white25", "Инициатива", "Победить белыми 25 раз", "white_wins", 25),
    ("draw", "Равновесие", "Сыграть вничью", "draws", 1),
    ("streak3", "На подъёме", "Победить трижды подряд", "best_streak", 3),
    ("streak5", "На волне", "Выиграть 5 раз подряд", "best_streak", 5),
    ("streak10", "Неудержимый", "Выиграть 10 раз подряд", "best_streak", 10),
    ("bot1", "Человек и машина", "Победить Stockfish", "bot_level", 1),
    ("bot8", "Испытание", "Победить Stockfish уровня 8 или выше", "bot_level", 8),
    ("bot18", "Против машины", "Победить Stockfish уровня 18 или выше", "bot_level", 18),
    ("elo1000", "Четыре цифры", "Набрать 1000 Elo", "peak", 1000),
    ("elo1250", "Новая высота", "Набрать 1250 Elo", "peak", 1250),
    ("elo1500", "Претендент", "Набрать 1500 Elo", "peak", 1500),
    ("elo1750", "Восхождение", "Набрать 1750 Elo", "peak", 1750),
    ("elo2000", "Две тысячи", "Набрать 2000 Elo", "peak", 2000),
    ("ranked", "В зачёт", "Сыграть рейтинговую партию", "rated", 1),
    ("upset", "Сюрприз", "Победить соперника с Elo выше на 200", "upsets", 1),
    ("bullet", "Молния", "Сыграть 5 партий Bullet", "bullet", 5),
    ("blitz", "Спринт", "Сыграть 5 партий Blitz", "blitz", 5),
    ("rapid", "Верный ритм", "Сыграть 5 партий Rapid", "rapid", 5),
    ("classical", "Классик", "Сыграть 5 классических партий", "classical", 5),
    ("chess960", "Шахматы Фишера", "Завершить партию Chess960", "chess960", 1),
    ("castle", "За стеной", "Сделать рокировку", "castles", 1),
    ("ep", "На проходе", "Взять пешку на проходе", "en_passant", 1),
    ("promotion", "Превращение", "Довести пешку до превращения", "promotions", 1),
    ("under", "Тонкий выбор", "Превратить пешку в коня, слона или ладью", "under", 1),
    ("friends5", "Клуб", "Добавить 5 друзей", "friends", 5),
    ("begin", "Первый урок", "Пройти один урок", "learned", 1),
    ("graduate", "Выпускник", "Пройти все уроки академии", "graduated", 1),
    ("puzzle", "Разгадка", "Решить первую задачу", "solved", 1),
    ("puzzle10", "Вижу цель", "Решить 10 разных задач", "solved", 10),
    ("puzzle50", "Комбинатор", "Решить 50 разных задач", "solved", 50),
    ("puzzle100", "Сотня решений", "Решить 100 разных задач", "solved", 100),
    ("mate3", "Расчёт", "Решить задачу на мат в три хода", "mate3", 1),
    ("tournament", "Участник", "Начать турнир", "events", 1),
    ("champion", "Чемпион", "Занять первое место в турнире", "champion", 1),
    ("podium", "На пьедестале", "Войти в тройку турнира из 4 игроков или более", "podium", 1),
]

TITLES = {a[0]: a[1] for a in AWARDS}


def bump(stats, key, count=1):
    stats[key] = stats.get(key, 0) + count


def save_progress(p):
    p.save(update_fields=["stats"])
    possible = {key for key, _, _, field, target in AWARDS if p.stats.get(field, 0) >= target}
    if possible:
        missing = possible.difference(p.medals.values_list("key", flat=True))
        if missing:
            Medal.objects.bulk_create(
                [Medal(profile=p, key=k) for k in sorted(missing)], ignore_conflicts=True
            )
            tell(p.pk, "medals")


def awards(p):
    earned = dict(p.medals.values_list("key", "created"))
    return [
        {
            "id": key,
            "title": title,
            "description": desc,
            "target": n,
            "progress": n if key in earned else min(n, p.stats.get(field, 0)),
            "unlocked": key in earned,
            "date": earned.get(key),
        }
        for key, title, desc, field, n in AWARDS
    ]


def ratings(p):
    values = {pool: 800 for pool in POOLS}
    values.update(p.ratings.values_list("pool", "value"))
    return values


def elo(white, black, result):
    expected = 1 / (1 + 10 ** ((black - white) / 400))
    score = {"1-0": 1, "0-1": 0, "1/2-1/2": 0.5}[result]
    delta = round(32 * (score - expected))
    return white + delta, black - delta


def rate(r, players):
    if not r.rated or r.mode != "match" or r.chess960 or r.pool not in POOLS or len(players) != 2:
        return
    if not all(uid.startswith("tg:") for uid in players) or r.changes.exists():
        return
    current = [
        Rating.objects.get_or_create(profile_id=uid, pool=r.pool)[0] for uid in (r.white, r.black)
    ]
    values = elo(current[0].value, current[1].value, r.result)
    for entry, value in zip(current, values):
        RatingChange.objects.create(
            profile_id=entry.profile_id, room=r, pool=r.pool, before=entry.value, after=value
        )
        stats = players[entry.profile_id].stats
        bump(stats, "rated")
        stats["peak"] = max(value, stats.get("peak", 800))
        if (
            r.result == ("1-0" if entry.profile_id == r.white else "0-1")
            and (
                r.black_rating - r.white_rating
                if entry.profile_id == r.white
                else r.white_rating - r.black_rating
            )
            >= 200
        ):
            bump(stats, "upsets")
        entry.value = value
        entry.games += 1
        entry.save(update_fields=["value", "games"])


def timing_report(r, uid):
    times = r.durations[0 if uid == r.white else 1 :: 2]
    if len(times) >= 18 and min(times) >= 600 and statistics.pstdev(times) < 80:
        Report.objects.get_or_create(
            room=r,
            reporter=None,
            target_id=uid,
            reason="timing",
            defaults={
                "evidence": {
                    "moves": len(times),
                    "sd_ms": round(statistics.pstdev(times)),
                    "mean_ms": round(statistics.mean(times)),
                }
            },
        )


def locked_players(uids):
    return {p.pk: p for p in Profile.objects.select_for_update().filter(pk__in=uids).order_by("pk")}


def record(r, board):
    """Called exactly once when a locked game becomes terminal in the same transaction."""
    if r.mode == "local" or r.result == "*" or not r.black:
        return
    players = locked_players([r.white, r.black])
    rate(r, players)
    # Old practice stats excluded empty games. A rated timeout still changes Elo.
    if not r.moves and not r.rated and not r.event_id:
        return
    played = board.root()
    for m in board.move_stack:
        p = players.get(r.white if played.turn else r.black)
        if p:
            if played.is_castling(m):
                bump(p.stats, "castles")
            if played.is_en_passant(m):
                bump(p.stats, "en_passant")
            if m.promotion:
                bump(p.stats, "promotions")
                if m.promotion != 5:
                    bump(p.stats, "under")
        played.push(m)
    for uid, p in players.items():
        s = p.stats
        white = uid == r.white
        bump(s, "played")
        bump(s, r.pool)
        if r.chess960:
            bump(s, "chess960")
        if r.result == ("1-0" if white else "0-1"):
            bump(s, "wins")
            bump(s, "white_wins" if white else "black_wins")
            bump(s, "streak")
            s["best_streak"] = max(s.get("best_streak", 0), s["streak"])
            if r.ending == "checkmate":
                bump(s, "mates")
            if r.mode == "bot":
                s["bot_level"] = max(r.level, s.get("bot_level", 0))
        else:
            s["streak"] = 0
            if r.result == "1/2-1/2":
                bump(s, "draws")
        if r.rated:
            timing_report(r, uid)
        save_progress(p)
