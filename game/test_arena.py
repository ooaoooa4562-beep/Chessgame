import os
from datetime import timedelta
from pathlib import Path
from unittest import skipUnless
from unittest.mock import patch

import chess
from django.conf import settings
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from . import arena, matchmaking, rewards, rules
from .api import Problem
from .models import Medal, Profile, Rating, RatingChange, Report, Room
from .testing import TEST_TOKEN, Clients, login, post, signed


class RuleTests(SimpleTestCase):
    def test_pool_boundaries(self):
        self.assertEqual(
            [rules.pool(n) for n in (0, 60, 180, 600, 1800)], ["unlimited", *rules.POOLS]
        )
        self.assertEqual(rules.pool(120, 2), "blitz")
        self.assertEqual(rules.pool(900, 30), "classical")

    def test_castle_paths_960(self):
        for fen, uci, paths in [
            ("4k3/8/8/8/8/8/8/1R1K2R1 w GB - 0 1", "d1g1", ["d1g1", "g1f1"]),
            ("4k3/8/8/8/8/8/8/1R1K2R1 w GB - 0 1", "d1b1", ["d1c1", "b1d1"]),
            ("4k3/8/8/8/8/8/8/6KR w H - 0 1", "g1h1", ["g1g1", "h1f1"]),
        ]:
            b = rules.position(fen, True)
            frame = rules.advance(b, rules.legal(b, uci))
            self.assertEqual(frame["paths"], paths)
            self.assertEqual(frame["taken"], "")
            self.assertTrue(b.is_valid())

    def test_pinned_en_passant_and_check_castle(self):
        b = rules.position("4r1k1/8/8/3pP3/8/8/8/4K3 w - d6 0 2")
        with self.assertRaises(Problem):
            rules.legal(b, "e5d6")
        b = rules.position("4kr2/8/8/8/8/8/8/4K2R w K - 0 1")
        with self.assertRaises(Problem):
            rules.legal(b, "e1g1")
        for move in ("0000", "N@e4", None, 12, [], "a9a2"):
            with self.assertRaises(Problem):
                rules.legal(b, move)

    def test_draw_outcomes(self):
        self.assertEqual(
            rules.outcome(rules.position("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1"))[1], "stalemate"
        )
        self.assertEqual(
            rules.outcome(rules.position("4k3/8/8/8/8/8/8/4K3 w - - 0 1"))[1],
            "insufficient_material",
        )
        for count in (99, 100, 150):
            b = rules.position(f"4k3/8/8/8/8/8/8/R3K3 w - - {count} 51")
            if count == 99:
                self.assertIn("a1a2", rules.claims(b, [])[1])
            if count == 100:
                self.assertTrue(rules.claims(b, [])[0])
                self.assertIsNone(rules.outcome(b))
            if count == 150:
                self.assertEqual(rules.outcome(b)[1], "seventyfive_moves")

    def test_all_chess960_positions(self):
        for i in range(960):
            b = chess.Board.from_chess960_pos(i)
            self.assertEqual(rules.position(b.shredder_fen(), True).chess960_pos(), i)

    def test_elo_is_paired_and_balanced(self):
        self.assertEqual(rewards.elo(800, 800, "1-0"), (816, 784))
        self.assertEqual(rewards.elo(1200, 800, "1/2-1/2"), (1187, 813))
        self.assertEqual(sum(rewards.elo(2034, 1567, "0-1")), 3601)


class Games(Clients, TestCase):
    def local(self, fen=""):
        r = matchmaking.create_room("local", self.u, self.u, 0, 0)
        if fen:
            r.start_fen = fen
            r.save()
        return "room/" + str(r.id)

    def test_legal_ep_capture_material_review(self):
        path = self.local()
        for i, m in enumerate(("e2e4", "a7a6", "e4e5", "d7d5", "e5d6")):
            s = post(self.a, path + "/move", move=m, ply=i).json()
            if i == 3:
                self.assertIn("e5d6", s["captures"])
        self.assertEqual(s["taken"], "p")
        self.assertEqual(s["material"], 1)
        self.assertEqual(len(s["frames"]), 2)
        review = self.a.get("/api/" + path + "?history=1").json()
        self.assertEqual(len(review["frames"]), 5)
        self.assertTrue(review["moves"][-1].startswith("exd6"))

    def test_promotion_and_check(self):
        path = self.local("7k/P7/8/8/8/8/8/4K3 w - - 0 1")
        self.assertEqual(post(self.a, path + "/move", move="a7a8", ply=0).status_code, 400)
        s = post(self.a, path + "/move", move="a7a8r", ply=0).json()
        self.assertTrue(s["check"])
        self.assertEqual(s["material"], 5)

    def test_repetition_is_claimed_or_automatic_at_five(self):
        for stop in (7, 8, 16):
            path = self.local()
            for i, m in enumerate((["g1f3", "g8f6", "f3g1", "f6g8"] * 4)[:stop]):
                s = post(self.a, path + "/move", move=m, ply=i).json()
            if stop < 16:
                self.assertFalse(s["result"])
                if stop == 7:
                    self.assertIn("f6g8", s["claim_moves"])
                    self.assertEqual(
                        post(self.a, path + "/draw", action="claim", move="a7a5").status_code, 409
                    )
                s = post(self.a, path + "/draw", action="claim", move="f6g8").json()
                self.assertEqual(s["ending"], "threefold_repetition")
                self.assertEqual(len(s["moves"]), stop)
            else:
                self.assertEqual(s["ending"], "fivefold_repetition")
            self.assertEqual(s["result"], arena.DRAW)

    def test_increment_authoritative_clock_and_timeout(self):
        code = self.pair(seconds=180, increment=2)
        path = "room/" + code
        r = Room.objects.get(pk=code)
        with patch(
            "game.arena.timezone.now", return_value=r.started + timedelta(milliseconds=1250)
        ):
            s = post(
                self.a, path + "/move", move="d2d4", ply=0, white_ms=99999999, result="1-0"
            ).json()
            self.assertEqual(s["white_ms"], 180750)
            self.assertEqual(s["black_ms"], 180000)
            self.assertEqual(s["result"], "")
        with patch("game.arena.timezone.now", return_value=r.started + timedelta(seconds=182)):
            self.assertEqual(arena.sweep(), 1)
            self.assertEqual(arena.sweep(), 0)
        result = post(self.b, path + "/resign").json()
        self.assertEqual((result["result"], result["ending"]), ("1-0", "timeout"))
        self.assertEqual(result["black_ms"], 0)
        self.assertEqual(result["changes"]["black"]["after"], 784)
        self.assertEqual(RatingChange.objects.count(), 2)

    def test_insufficient_opponent_timeout_and_resign(self):
        r = matchmaking.create_room("local", self.u, self.u, 60, 0)
        r.start_fen = "7k/8/8/8/8/8/8/R3K3 w - - 0 1"
        r.started = timezone.now() - timedelta(seconds=90)
        r.save()
        arena.expire(r.pk)
        r.refresh_from_db()
        self.assertEqual(r.result, arena.DRAW)
        path = self.local(r.start_fen)
        self.assertEqual(post(self.a, path + "/resign").json()["result"], arena.DRAW)

    def test_rated_mate_changes_medals_history_and_rematch(self):
        path = "room/" + self.pair()
        for i, m in enumerate(["f2f3", "e7e5", "g2g4", "d8h4"]):
            s = post(self.b if i % 2 else self.a, path + "/move", move=m, ply=i).json()
        self.assertEqual(s["ending"], "checkmate")
        self.assertEqual(s["changes"]["white"]["after"], 784)
        for _ in range(3):
            post(self.a, path + "/resign")
            self.b.get("/api/" + path)
        self.assertEqual(RatingChange.objects.count(), 2)
        profile = self.b.get("/api/profile").json()
        self.assertEqual(
            profile["ratings"], {"blitz": 816, "bullet": 800, "rapid": 800, "classical": 800}
        )
        self.assertEqual((profile["wins"], profile["win_rate"]), (1, 100))
        self.assertEqual(len(profile["changes"]), 1)
        self.assertEqual(self.c.get("/api/leaders").json()["items"][0]["value"], 816)
        self.assertEqual(self.c.get("/api/leaders?friends=1").json()["items"], [])
        self.assertTrue(Medal.objects.filter(profile_id=self.v, key="first_mate").exists())
        post(self.a, path + "/rematch", action="offer")
        dest = post(self.b, path + "/rematch", action="accept").json()["rematch_room"]
        game = self.b.get("/api/room/" + dest).json()
        self.assertFalse(game["rated"])
        self.assertEqual(game["color"], "white")
        post(self.b, "room/" + dest + "/resign")
        self.assertEqual(RatingChange.objects.count(), 2)

    def test_practice_and_guest_safety(self):
        guest = login()
        for opts in (
            {"mode": "local"},
            {"mode": "friend"},
            {"mode": "match", "seconds": 0},
            {"mode": "match", "chess960": True},
            {"mode": "match", "seconds": 91},
        ):
            self.assertEqual(post(self.a, "new", rated=True, **opts).status_code, 400)
        self.assertEqual(post(guest, "new", mode="match", rated=True).status_code, 403)
        code = self.pair(False, seconds=91, increment=7, chess960=True)
        s = self.a.get("/api/room/" + code).json()
        self.assertTrue(rules.position(s["start_fen"], True).is_valid())
        post(self.a, "room/" + code + "/resign")
        self.assertFalse(RatingChange.objects.exists())

    def test_automatic_widening_and_no_queue_hijack(self):
        Rating.objects.create(profile_id=self.v, pool="blitz", value=1100)
        a = post(self.a, "new", mode="match", rated=True).json()
        b = post(self.b, "new", mode="match", rated=True).json()
        self.assertNotEqual(a["id"], b["id"])
        self.assertEqual(post(self.c, "join", id=a["id"]).status_code, 403)
        self.assertFalse(matchmaking.expand_queue())
        Room.objects.update(created=timezone.now() - timedelta(seconds=20))
        self.assertTrue(matchmaking.expand_queue())
        self.assertEqual(Room.objects.filter(result="").count(), 1)
        self.assertEqual(Room.objects.get(result="*").rematch_room, Room.objects.get(result="").id)

    @skipUnless(Path(settings.STOCKFISH_PATH).is_file(), "Stockfish not installed")
    def test_stockfish_real_legal_reply(self):
        s = post(self.a, "new", mode="bot", seconds=0, level=3).json()
        r = post(self.a, "room/" + s["id"] + "/move", move="e2e4", ply=0)
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(len(r.json()["moves"]), 2)
        self.assertTrue(rules.position(r.json()["fen"]).is_valid())


class Security(Clients, TestCase):
    def test_telegram_checks_identity_and_age(self):
        with patch.dict(os.environ, {"BOT_TOKEN": TEST_TOKEN}):
            for raw in (
                signed(1, 86490),
                signed(2, -90),
                signed(1) + "&auth_date=0",
                signed(2) + "broken",
            ):
                self.assertEqual(post(Client(), "auth", initData=raw).status_code, 403)
            profile = login(1001).get("/api/profile").json()
            self.assertTrue(profile["telegram"])
            self.assertTrue(profile["avatar"].startswith("https://t.me/"))
            self.assertEqual(profile["handle"], self.a.get("/api/profile").json()["handle"])
        self.assertEqual(
            post(Client(enforce_csrf_checks=True), "auth", initData="").status_code, 403
        )

    def test_spectators_and_blocks(self):
        code = self.pair()
        path = "room/" + code
        self.assertEqual(self.c.get("/api/" + path).status_code, 404)
        post(self.a, "profile", visibility="public")
        self.assertEqual(self.c.get("/api/" + path).status_code, 404)
        post(self.b, "profile", visibility="public")
        self.assertEqual(len(self.c.get("/api/live").json()["games"]), 1)
        view = self.c.get("/api/" + path).json()
        self.assertEqual(view["color"], "spectator")
        self.assertFalse(view["legal"])
        self.assertFalse(view["premoves"])
        for kind in ("move", "resign", "draw", "cancel", "report"):
            self.assertEqual(post(self.c, path + "/" + kind).status_code, 403)
        post(self.b, "block", action="block", handle=self.c.get("/api/profile").json()["handle"])
        self.assertEqual(self.c.get("/api/" + path).status_code, 404)
        self.assertEqual(self.c.get("/api/live").json()["games"], [])

    def test_social_invitations_permanent_medals_and_handles(self):
        self.assertEqual(post(self.a, "profile", handle="Sasha").status_code, 200)
        self.assertEqual(post(self.b, "profile", handle="SASHA").status_code, 409)
        self.assertEqual(post(self.a, "profile", handle="<bad>").status_code, 400)
        key = self.make_friends()
        room = post(self.b, "new", mode="friend", invite="sasha").json()
        self.assertEqual(self.a.get("/api/friends").json()["invites"][0]["id"], room["id"])
        self.assertEqual(post(self.c, "join", id=room["id"]).status_code, 403)
        self.assertEqual(post(self.a, "join", id=room["id"]).status_code, 200)
        self.assertEqual(self.a.get(f"/api/friends/{key}").status_code, 200)
        post(self.b, "block", action="block", handle="sasha")
        self.assertEqual(self.a.get(f"/api/friends/{key}").status_code, 404)
        self.assertEqual(post(self.b, "friends/request", handle="sasha").status_code, 403)
        self.assertTrue(Medal.objects.filter(profile_id=self.u, key="friend").exists())
        self.assertEqual(len(self.a.get("/api/notifications").json()["items"]), 1)
        self.assertFalse(post(self.a, "notifications", keys=["friend"]).json()["items"])
        post(self.b, "block", action="unblock", handle="sasha")
        self.assertEqual(post(self.b, "friends/request", handle="sasha").status_code, 200)

    def test_review_only_flags(self):
        code = self.pair()
        path = "room/" + code
        for i in range(2):
            response = post(
                self.a, path + "/report", reason="fair_play", details="Проверить партию"
            )
            self.assertEqual(response.json()["created"], i == 0)
        room = Room.objects.get(pk=code)
        room.durations = [1000, 2000] * 22
        rewards.timing_report(room, self.v)
        self.assertEqual(Report.objects.filter(status="pending").count(), 2)
        self.assertTrue(Profile.objects.get(pk=self.v))
        self.assertFalse(Room.objects.get(pk=code).result)

    @override_settings(API_LIMIT=3)
    def test_rate_limit_and_bad_json(self):
        self.assertEqual(
            self.a.post("/api/new", "!?", content_type="application/json").status_code, 400
        )
        for _ in range(2):
            self.assertEqual(self.a.get("/api/history").status_code, 200)
        self.assertEqual(self.a.get("/api/history").status_code, 429)
