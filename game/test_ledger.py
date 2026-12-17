"""Existing monetary records are receipts only, irrespective of old switches."""

import json
from unittest.mock import patch
from django.test import TestCase
from django.utils import timezone
from .models import PremiumOrder, AdminSwitch, Room, MoveAnalysis
from .telegram_bot import (
    record_payment,
    record_refund,
    webhook_secret,
    process,
    register,
)
from .test_professional import post, telegram
from .admin_access import OWNER


class LedgerTests(TestCase):
    def setUp(self):
        AdminSwitch.objects.create(pk="premium-sales", enabled=True)
        self.order = PremiumOrder.objects.create(player="tg:123", days=30, stars=100)
        self.data = {
            "from": {"id": 123},
            "id": "checkout",
            "invoice_payload": "nex:" + str(self.order.pk),
            "currency": "XTR",
            "total_amount": 100,
        }

    @patch("game.telegram_bot.bot")
    def test_never_approve(self, bot):
        process({"pre_checkout_query": self.data})
        self.assertFalse(bot.call_args.kwargs["ok"])
        self.order.refresh_from_db()
        self.assertFalse(self.order.checkout_id)
        self.assertFalse(self.order.paid_at)
        telegram(self.client, int(OWNER[3:]))
        for key in ["premium-sales-on", "premium-grant", "premium-grant-90"]:
            self.assertEqual(
                post(
                    self.client, "admin/action/" + key, confirm=key, reason="test"
                ).status_code,
                404,
            )
        self.assertNotIn(
            "premium", str(self.client.get("/api/admin/catalog").json()).lower()
        )

    def test_late_receipt_and_refund(self):
        self.order.checkout_id = "accepted-before-upgrade"
        self.order.save()
        self.data["telegram_payment_charge_id"] = "paid"
        self.assertTrue(record_payment(123, self.data)[1])
        self.assertFalse(record_payment(123, self.data)[1])
        record_refund(123, self.data)
        self.order.refresh_from_db()
        stamp = self.order.refunded_at
        self.assertIsNotNone(stamp)
        record_refund(123, self.data)
        self.order.refresh_from_db()
        self.assertEqual(self.order.refunded_at, stamp)
        self.assertEqual(self.order.charge, "paid")
        self.assertLessEqual(self.order.paid_at, timezone.now())

    @patch.dict("os.environ", {"BOT_TOKEN": "test:token"})
    @patch("game.telegram_bot.bot")
    def test_old_buttons_and_secret(self, bot):
        payload = {
            "callback_query": {
                "id": "cb",
                "from": {"id": 123},
                "message": {"chat": {"id": 123, "type": "private"}},
                "data": "nex-premium:30",
            }
        }
        path = "/telegram/nex-premium"
        self.assertEqual(
            self.client.post(
                path, json.dumps(payload), content_type="application/json"
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                path,
                json.dumps(payload),
                content_type="application/json",
                HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN=webhook_secret(),
            ).status_code,
            200,
        )
        self.assertEqual(bot.call_args.args[0], "answerCallbackQuery")
        self.assertEqual(PremiumOrder.objects.count(), 1)

    @patch.dict(
        "os.environ",
        {
            "BOT_TOKEN": "123:abc",
            "BOT_USERNAME": "chessbot",
            "RENDER_EXTERNAL_HOSTNAME": "chess.example",
        },
    )
    @patch("game.telegram_bot.bot")
    def test_bot_registration(self, bot):
        def call(method, **kwargs):
            return {
                "getMe": {"username": "chessbot"},
                "getWebhookInfo": {"url": "https://chess.example/telegram/nex-premium"},
                "getMyCommands": [{"command": "premium"}, {"command": "start"}],
            }.get(method, True)

        bot.side_effect = call
        self.assertTrue(register()["ok"])
        cmds = next(
            c.kwargs["commands"]
            for c in bot.call_args_list
            if c.args[0] == "setMyCommands"
        )
        self.assertEqual([x["command"] for x in cmds], ["start", "paysupport", "subscribe", "unsubscribe"])

    @patch("game.telegram_bot.bot")
    def test_bot_languages_and_archived_commands(self, bot):
        for language, caption in [
            ("en-US", "Play"),
            ("uz", "O‘ynash"),
            ("ru", "Играть"),
        ]:
            msg = {
                "from": {"id": 123, "language_code": language},
                "chat": {"type": "private", "id": 123},
            }
            with patch.dict(
                "os.environ", {"RENDER_EXTERNAL_HOSTNAME": "chess.example"}
            ):
                process({"message": dict(msg, text="/start")})
                self.assertEqual(
                    bot.call_args.kwargs["reply_markup"]["inline_keyboard"][0][0][
                        "text"
                    ],
                    caption,
                )
            bot.reset_mock()
            for text in ["/buy", "/premium", "/plans"]:
                process({"message": dict(msg, text=text)})
            bot.assert_not_called()

    def test_no_live_deep_analysis_or_spectator_access(self):
        from django.test import Client

        telegram(self.client, 91234)
        uid = self.client.session["player"]
        r = Room.objects.create(mode="bot", white=uid, black="engine", moves=["e2e4"])
        path = f"room/{r.pk}/analysis/deep"
        self.assertEqual(post(self.client, path, ply=1).status_code, 404)
        r.result = "1-0"
        r.save()
        visitor = Client()
        post(visitor, "auth")
        self.assertEqual(post(visitor, path, ply=1).status_code, 404)
        Room.objects.create(white=uid, black="tg:91235", rated=True, mode="match")
        self.assertEqual(post(self.client, path, ply=1).status_code, 409)

    @patch("game.analysis.analyze", return_value={"accuracy": 96, "best_uci": "e2e4"})
    def test_free_deep_analysis(self, engine):
        post(self.client, "auth")
        me = self.client.session["player"]
        r = Room.objects.create(
            mode="bot", white=me, black="engine", moves=["e2e4", "e7e5"], result="1-0"
        )
        MoveAnalysis.objects.create(room=r, ply=2, data={"accuracy": 21})
        for _ in range(2):
            self.assertTrue(
                post(self.client, f"room/{r.id}/analysis/deep", ply=1).json()["deep"]
            )
        engine.assert_called_once()
        profile = self.client.get("/api/profile").json()
        self.assertEqual(profile["accuracy"], 96)
        self.assertEqual(profile["analyzed"], 1)

    @patch("game.views.engine_reply")
    def test_random_color_bot(self, reply):
        import chess

        reply.return_value = chess.Move.from_uci("e2e4")
        post(self.client, "auth")
        with patch("game.views.secrets.randbelow", return_value=1):
            r = post(self.client, "new", mode="bot", color="random", seconds=0).json()
        self.assertTrue(r["can_move"])
        self.assertEqual(r["color"], "black")
        self.assertEqual(r["moves"], ["e4"])
        self.assertIn("black", r["people"])
        path = "room/" + r["id"]
        self.assertEqual(post(self.client, path + "/resign").json()["result"], "1-0")
        rematch = post(self.client, path + "/rematch", action="offer").json()
        self.assertTrue(
            self.client.get("/api/room/" + rematch["rematch_room"]).json()["can_move"]
        )
