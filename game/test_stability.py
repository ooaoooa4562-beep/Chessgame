from datetime import timedelta
from unittest.mock import patch

import chess
from django.test import TestCase
from django.utils import timezone

from game.models import Profile, Rating, Room
from game.test_professional import post, telegram


class Stability(TestCase):
    def test_bot_move_is_durable_and_retry_is_idempotent(self):
        post(self.client, "auth")
        data = post(self.client, "new", mode="bot", seconds=0).json()
        path = "room/" + data["id"]
        with patch("game.views.engine_reply", side_effect=TimeoutError):
            self.assertEqual(
                post(self.client, path + "/move", ply=0, move="e2e4").status_code, 503
            )
        self.assertEqual(Room.objects.get().moves, ["e2e4"])
        with patch("game.views.engine_reply", return_value=chess.Move.from_uci("e7e5")):
            self.assertEqual(
                post(self.client, path + "/bot-reply", ply=1).json()["moves"],
                ["e4", "e5"],
            )
            self.assertEqual(
                post(self.client, path + "/bot-reply", ply=1).status_code, 409
            )

    def test_unfinished_claim(self):
        post(self.client, "auth")
        data = post(self.client, "new", mode="local", seconds=0).json()
        path = "room/" + data["id"]
        for ply, move in enumerate(("g1f3 g8f6 f3g1 f6g8 " * 2).split()[:-1]):
            data = post(self.client, path + "/move", ply=ply, move=move).json()
        self.assertEqual(data["claim_move"], "f6g8")
        self.assertEqual(
            post(self.client, path + "/claim-draw", move="e7e5").status_code, 409
        )
        self.assertEqual(
            post(self.client, path + "/claim-draw", move="f6g8").json()["ending"],
            "threefold_repetition",
        )

    def test_matching_beyond_first_thirty(self):
        telegram(self.client, 900)
        for i in range(31):
            p = Profile.objects.create(player=f"tg:{i + 1}", name="Player")
            Rating.objects.create(
                profile=p, category="blitz", value=2100 if i < 30 else 800
            )
            r = Room.objects.create(mode="match", white=p.pk, rated=True)
        data = post(self.client, "new", mode="match", rated=True, seconds=300).json()
        self.assertEqual(data["id"], str(r.pk))

    def test_expired_rated_room_does_not_lock_queue(self):
        telegram(self.client, 901)
        r = Room.objects.create(
            mode="match",
            white="tg:901",
            black="tg:1234",
            rated=True,
            started=timezone.now() - timedelta(hours=1),
        )
        data = post(self.client, "new", mode="match", rated=True, seconds=300).json()
        r.refresh_from_db()
        self.assertEqual(r.ending, "timeout")
        self.assertNotEqual(data["id"], str(r.pk))

    def test_clock_sweep_uses_side_to_move_and_preserves_results(self):
        from .deadlines import expire_rooms

        now = timezone.now()
        expired = Room.objects.create(
            white="a",
            black="b",
            moves=["e2e4"],
            started=now - timedelta(seconds=2),
            black_ms=500,
        )
        running = Room.objects.create(
            white="c", black="d", started=expired.started, black_ms=500
        )
        expire_rooms()
        expire_rooms()
        expired.refresh_from_db()
        running.refresh_from_db()
        self.assertEqual(expired.result, "1-0")
        self.assertEqual(
            expired.finished_at, expired.started + timedelta(milliseconds=500)
        )
        self.assertFalse(running.result)
