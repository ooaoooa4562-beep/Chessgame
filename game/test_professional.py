import hmac
import json
import os
import time
from datetime import timedelta
from pathlib import Path
from unittest import skipUnless
from unittest.mock import patch
from urllib.parse import urlencode

import chess
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase, Client
from django.utils import timezone

from .models import Profile, RatingChange, Room
from .views import BOT_LEVELS, close_bot, engine_reply, finish_move, payload


def post(client, path, **data):
    return client.post("/api/" + path, data, content_type="application/json")


def telegram(client, uid, photo=""):
    token = os.urandom(16).hex()
    fields = {
        "auth_date": str(int(time.time())),
        "user": json.dumps({"id": uid, "first_name": "Test", "photo_url": photo}),
    }
    check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    fields["hash"] = hmac.digest(
        hmac.digest(b"WebAppData", token.encode(), "sha256"), check.encode(), "sha256"
    ).hex()
    with patch.dict(os.environ, {"BOT_TOKEN": token}):
        return post(client, "auth", initData=urlencode(fields)).json()


class ProfessionalTests(TestCase):
    def setUp(self):
        post(self.client, "auth")

    def line(self, moves):
        result = post(self.client, "new", mode="local", seconds=0).json()
        path = "room/" + result["id"]
        for ply, move in enumerate(moves.split()):
            result = post(self.client, path + "/move", move=move, ply=ply).json()
        return path, result

    def test_checkmate_snapshot_stable(self):
        path, data = self.line("f2f3 e7e5 g2g4 d8h4")
        self.assertEqual(data["ending"], "checkmate")
        self.assertEqual(data["result"], "0-1")
        self.assertGreaterEqual(data["duration_ms"], 0)
        self.assertEqual(post(self.client, path + "/resign").json(), data)
        self.assertEqual(
            post(self.client, path + "/move", move="d8h4", ply=3).status_code, 409
        )
        self.assertEqual(self.client.get("/api/" + path).json(), data)

    def test_three_and_five_repetitions(self):
        cycle = "g1f3 g8f6 f3g1 f6g8 "
        path, data = self.line(cycle * 2)
        self.assertFalse(data["result"])
        self.assertEqual(
            post(self.client, path + "/claim-draw").json()["ending"],
            "threefold_repetition",
        )
        _, data = self.line(cycle * 4)
        self.assertEqual(data["ending"], "fivefold_repetition")

    def test_other_automatic_draws(self):
        for fen, uci, reason in [
            ("k7/2Q5/2K5/8/8/8/8/8 w - - 0 1", "c7b6", "stalemate"),
            ("k7/8/2K5/8/8/8/6b1/6R1 w - - 0 1", "g1g2", None),
            ("k7/8/8/8/8/8/6b1/6K1 w - - 0 1", "g1g2", "insufficient_material"),
            ("k7/8/2K5/8/8/8/8/6R1 w - - 149 80", "g1g2", "seventyfive_moves"),
        ]:
            b = chess.Board(fen)
            self.assertTrue(b.is_valid(), fen)
            r = Room(seconds=0, ending="")
            finish_move(r, b, b.parse_uci(uci), timezone.now())
            self.assertEqual(r.ending, reason or "")

    def test_captures_and_stale_ply(self):
        path, data = self.line("e2e4 a7a6 e4e5 d7d5 e5d6")
        self.assertEqual(data["captured"], {"white": ["p"], "black": []})
        self.assertEqual(
            post(self.client, path + "/move", move="c7d6", ply=4).status_code, 409
        )

    def test_flag_duration_excludes_delay(self):
        s = post(self.client, "new", mode="local", seconds=5).json()
        earlier = timezone.now() - timedelta(seconds=45)
        Room.objects.filter(pk=s["id"]).update(started=earlier, began_at=earlier)
        final = self.client.get("/api/room/" + s["id"]).json()
        self.assertEqual(
            (final["ending"], final["duration_ms"], final["white_ms"]),
            ("timeout", 5000, 0),
        )

    def test_signed_avatars_and_forged_owner(self):
        photo = "https://t.me/i/userpic/320/a.jpg"
        self.assertEqual(telegram(self.client, 110, photo)["avatar"], photo)
        self.assertEqual(
            telegram(self.client, 110, "https://t.me.evil.invalid/a")["avatar"], ""
        )
        self.assertFalse(post(self.client, "auth", id=8261666607).json()["admin"])
        self.assertEqual(self.client.get("/api/admin/catalog").status_code, 403)

    def test_csrf_required(self):
        c = Client(enforce_csrf_checks=True)
        self.assertEqual(post(c, "auth").status_code, 403)
        token = c.get("/").context["csrf"]
        self.assertEqual(
            c.post(
                "/api/auth", {}, content_type="application/json", HTTP_X_CSRFTOKEN=token
            ).status_code,
            200,
        )

    def test_competitive_no_hint_or_solution_probe(self):
        for mode in ("survival", "rush"):
            run = post(
                self.client,
                "challenges/start",
                mode=mode,
                duration=180 if mode == "rush" else 0,
            ).json()
            self.assertEqual(
                self.client.get("/api/challenges/records").json()["active"]["id"],
                run["id"],
            )
            key = run["item"]["id"]
            self.assertEqual(
                self.client.get(f"/api/puzzles/{key}/hint").status_code, 409
            )
            self.assertEqual(
                post(
                    self.client,
                    "puzzles/" + key + "/move",
                    move=run["item"]["legal"][0],
                ).status_code,
                409,
            )
            self.assertTrue(
                post(self.client, "challenges/" + run["id"] + "/stop").json()[
                    "finished"
                ]
            )
            self.assertEqual(
                self.client.get(f"/api/puzzles/{key}/hint").status_code, 200
            )

    def test_rated_snapshots_no_hints_and_no_double_elo(self):
        a, b = self.client, Client()
        telegram(a, 801)
        telegram(b, 802)
        previous, _ = self.line("e2e4")
        post(a, previous + "/resign")
        for c in [a, b]:
            room = post(c, "new", mode="match", rated=True, seconds=300).json()
        for suffix in ["/analysis", "/retry?ply=1"]:
            self.assertEqual(a.get("/api/" + previous + suffix).status_code, 409)
        self.assertEqual(post(a, previous + "/analysis/move", ply=1).status_code, 409)
        self.assertEqual(post(a, "new", mode="bot").status_code, 409)
        path = "room/" + room["id"]
        post(a, path + "/move", ply=0, move="e2e4")
        post(b, path + "/move", ply=1, move="e7e5")
        final = post(b, path + "/resign").json()
        self.assertEqual(final["ending"], "resign")
        self.assertEqual(final["people"]["white"]["delta"], 16)
        self.assertEqual(final["people"]["black"]["delta"], -16)
        self.assertEqual(a.get("/api/" + path).json()["people"], final["people"])
        self.assertEqual(RatingChange.objects.count(), 2)
        self.assertEqual(a.get("/api/dashboard").json()["rating"], 816)
        self.assertEqual(a.get("/api/profile").json()["streak"], 1)
        self.assertEqual(a.get("/api/" + previous + "/analysis").status_code, 200)

    @skipUnless(
        Path(os.getenv("STOCKFISH_PATH", "/usr/games/stockfish")).is_file(),
        "Stockfish unavailable",
    )
    def test_every_engine_level_in_real_position(self):
        self.addCleanup(close_bot)
        board = chess.Board()
        board.push_uci("e2e4")
        for level in BOT_LEVELS:
            with self.subTest(level=level):
                move = engine_reply(
                    Room(level=level, seconds=0), board, max_budget=0.15
                )
                self.assertIn(move, board.legal_moves)


class UpgradeTests(TransactionTestCase):
    def test_existing_rows_survive_migration(self):
        old = [("game", "0006_moderation")]
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        executor.migrate(old)
        try:
            apps = executor.loader.project_state(old).apps
            p = apps.get_model("game", "Profile").objects.create(
                player="tg:103", name="A", lessons=[1]
            )
            apps.get_model("game", "Rating").objects.create(
                profile=p, category="rapid", value=1207
            )
            apps.get_model("game", "Medal").objects.create(profile=p, key="legacy")
            r = apps.get_model("game", "Room").objects.create(
                white=p.pk, black="engine", moves=["e2e4"], result="1-0", mode="bot"
            )
        finally:
            MigrationExecutor(connection).migrate(latest)
        profile = Profile.objects.get(pk=p.pk)
        self.assertEqual(profile.code, p.code)
        self.assertEqual(profile.lessons, [1])
        self.assertEqual(profile.rating_set.get().value, 1207)
        self.assertEqual(profile.medal_set.get().key, "legacy")
        room = Room.objects.get(pk=r.pk)
        self.assertEqual(room.moves, ["e2e4"])
        self.assertIsNone(payload(room, p.pk)["duration_ms"])
