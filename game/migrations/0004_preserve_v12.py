"""Materialise the eight 1.2 awards before changing any of their thresholds."""
from collections import Counter, defaultdict
from datetime import timedelta

import chess
from django.db import migrations
from django.utils import timezone


def backfill(apps, schema_editor):
    Profile = apps.get_model("game", "Profile")
    Friendship = apps.get_model("game", "Friendship")
    Room = apps.get_model("game", "Room")
    Medal = apps.get_model("game", "Medal")
    db = schema_editor.connection.alias
    profiles = Profile.objects.using(db)
    stats = defaultdict(Counter)
    now = timezone.now()
    rooms = Room.objects.using(db)
    # Never re-rate a legacy game. Retain its exact result, moves and clock.
    for room in rooms.order_by("created").iterator(chunk_size=500):
        base = room.seconds
        pool = ("unlimited" if not base else "bullet" if base < 180 else
                "blitz" if base < 600 else "rapid" if base < 1800 else "classical")
        values = dict(pool=pool, revision=len(room.moves))
        if room.result:
            values["finished"] = room.started or room.created
        elif room.started and base:
            ms = room.black_ms if len(room.moves) % 2 else room.white_ms
            values["deadline"] = room.started + timedelta(milliseconds=ms)
        elif not room.black and room.mode == "match":
            values["deadline"] = now + timedelta(minutes=2)
        if room.result and room.moves and room.mode != "local":
            board = chess.Board()
            try:
                for uci in room.moves:
                    board.push_uci(uci)
                mate = board.is_checkmate()
                if mate:
                    values["ending"] = "checkmate"
            except (ValueError, TypeError, AttributeError):
                # Keep even a malformed historical record intact for manual repair.
                mate = False
            for uid, win in [(room.white, "1-0"), (room.black, "0-1")]:
                if not uid or uid == "engine":
                    continue
                s = stats[uid]
                s["played"] += 1
                s[pool] += 1
                s["draws"] += int(room.result == "1/2-1/2")
                if room.result == win:
                    s["wins"] += 1
                    s["mates"] += int(mate)
                    s["streak"] += 1
                    s["best_streak"] = max(s["streak"], s["best_streak"])
                    if room.mode == "bot":
                        s["bot_level"] = max(s["bot_level"], room.level)
                else:
                    s["streak"] = 0
        rooms.filter(pk=room.pk).update(**values)
    friends = Counter()
    for a,b in Friendship.objects.using(db).filter(accepted=True).values_list(
            "sender_id","receiver_id").iterator():
        friends[a] += 1
        friends[b] += 1
    pending = []
    medals = []
    def flush():
        profiles.bulk_update(pending, ["handle", "stats"], batch_size=150)
        Medal.objects.using(db).bulk_create(medals, ignore_conflicts=True, batch_size=150)
        pending.clear()
        medals.clear()
    for p in profiles.all().iterator(chunk_size=500):
        p.handle = "nex_" + p.code.hex[:16]
        s = stats[p.pk]
        s["friends"] = friends[p.pk]
        s["learned"] = len(set(p.lessons))
        p.stats = dict(s)
        pending.append(p)
        for key, condition in (
            ("first_game", s["played"]), ("first_win", s["wins"]),
            ("five_wins", s["wins"] >= 5), ("ten_wins", s["wins"] >= 10),
            ("first_mate", s["mates"]), ("marathon", s["played"] >= 20),
            ("friend", s["friends"]), ("student", s["learned"] >= 9),
        ):
            if condition:
                medals.append(Medal(profile_id=p.pk, key=key, seen=True))
        if len(pending) >= 500:
            flush()
    if pending:
        flush()


class Migration(migrations.Migration):
    dependencies = [("game", "0003_arena")]
    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
