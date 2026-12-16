from unittest.mock import patch
import chess
from django.core.cache import cache
from django.test import TestCase, Client
from .test_professional import telegram, post
from .models import Room, PremiumOrder
from .admin_access import OWNER


class CreatorTests(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = Client()
        telegram(self.owner, int(OWNER[3:]))
        self.friend = Client()
        post(self.friend, "auth")

    def test_no_paid_accounts(self):
        self.assertFalse(PremiumOrder.objects.filter(player=OWNER).exists())
        self.assertEqual(self.friend.get("/api/premium").status_code, 404)
        self.assertNotIn("premium", self.owner.get("/api/profile").json())

    def test_bot_win_is_demo(self):
        r = post(self.owner, "new", mode="bot", seconds=0).json()
        path = "admin/room/" + r["id"] + "/win-test"
        self.assertEqual(post(self.friend, path, confirm=True).status_code, 403)
        self.assertEqual(post(self.owner, path, confirm=False).status_code, 400)
        result = post(self.owner, path, confirm=True).json()
        self.assertEqual(result["result"], "1-0")
        self.assertEqual(result["mode"], "demo")
        self.assertEqual(result["ending"], "creator_test")
        self.assertFalse(result["rated"])
        self.assertEqual(Room.objects.get(pk=r["id"]).mode, "demo")

    def test_friend_hint_requires_consent(self):
        r = post(self.owner, "new", mode="friend", seconds=0).json()
        self.assertEqual(post(self.friend, "join", id=r["id"]).status_code, 200)
        path = "admin/room/" + r["id"] + "/hint"
        consent = "room/" + r["id"] + "/coach/consent"
        self.assertEqual(post(self.owner, consent, allowed=True).status_code, 403)
        self.assertEqual(post(self.owner, path, ply=0).status_code, 403)
        cache.clear()
        self.assertEqual(post(self.friend, consent, allowed=True).status_code, 200)
        with patch(
            "game.creator.engine_reply", return_value=chess.Move.from_uci("e2e4")
        ):
            self.assertEqual(post(self.owner, path, ply=0).json()["move"], "e2e4")
        self.assertEqual(post(self.friend, consent, allowed=False).status_code, 200)
        cache.clear()
        self.assertEqual(post(self.owner, path, ply=0).status_code, 403)

    def test_webhook_reconnect_owner_only(self):
        self.assertEqual(post(self.friend, "admin/bot/reconnect").status_code, 403)
        with patch(
            "game.telegram_bot.register",
            return_value={"ok": True, "message": "Webhook registered"},
        ):
            self.assertEqual(post(self.owner, "admin/bot/reconnect").status_code, 200)

    def test_admin_cannot_grant_hint_to_rated_game(self):
        r = Room.objects.create(
            white=OWNER,
            black="tg:123",
            white_name="A",
            black_name="B",
            rated=True,
            mode="match",
        )
        self.assertEqual(
            post(self.owner, "admin/room/" + str(r.pk) + "/hint", ply=0).status_code,
            403,
        )

    def test_retired_mode_cannot_be_created_or_joined(self):
        self.assertEqual(
            post(self.owner, "new", mode="friend", grandmaster=True).status_code, 403
        )
        room = Room.objects.create(
            white=OWNER,
            white_name="Owner",
            mode="friend",
            grandmaster=True,
            assisted=True,
        )
        self.assertEqual(
            post(
                self.friend, "join", id=str(room.pk), accept_grandmaster=True
            ).status_code,
            409,
        )

    def test_removed_autoplay_routes(self):
        room = post(self.owner, "new", mode="friend", seconds=0).json()
        post(self.friend, "join", id=room["id"])
        self.assertEqual(
            post(
                self.owner, "admin/room/" + room["id"] + "/friend-step", ply=0
            ).status_code,
            404,
        )
        self.assertEqual(
            post(
                self.friend, "room/" + room["id"] + "/coach/auto-consent", allowed=True
            ).status_code,
            404,
        )

    def test_stronger_hint_requires_consent(self):
        r = post(self.owner, "new", mode="friend", seconds=0).json()
        post(self.friend, "join", id=r["id"])
        post(self.friend, "room/" + r["id"] + "/coach/consent", allowed=True)
        with patch(
            "game.creator.engine_reply", return_value=chess.Move.from_uci("e2e4")
        ) as engine:
            res = post(self.owner, "admin/room/" + r["id"] + "/hint", ply=0)
            self.assertEqual(res.status_code, 200)
            self.assertEqual(engine.call_args.kwargs["max_budget"], 2.0)
            self.assertIn("goal", res.json())
        self.assertTrue(Room.objects.get(pk=r["id"]).assisted)
