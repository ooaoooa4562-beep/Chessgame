from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from game.admin_access import OWNER
from game.telegram_bot import TelegramError, process
from game.test_professional import telegram

from .models import Campaign, Delivery, Subscriber, WorkerState
from .service import step
from .tests import msg

ROOT = "/api/admin/notifications"


class Notifications(TestCase):
    def setUp(self):
        self.bot = patch(
            "game.telegram_bot.bot", return_value={"message_id": 7}
        ).start()
        self.addCleanup(patch.stopall)
        self.c = Campaign.objects.create(
            owner=int(OWNER[3:]),
            source_key="test",
            status="queued",
            payload={"method": "sendMessage", "text": "News"},
        )

    def member(self, status, key):
        process(
            {
                "update_id": key,
                "my_chat_member": {
                    "chat": {
                        "type": "private",
                        "id": 42,
                        "username": "test42",
                        "first_name": "Ali",
                    },
                    "new_chat_member": {"status": status},
                    "date": 1700000000 + key,
                },
            }
        )

    def send(self, error=None):
        Subscriber.objects.get_or_create(pk=42)
        Delivery.objects.create(subscriber_id=42, campaign=self.c)
        self.bot.side_effect = error
        self.assertTrue(step())
        return Subscriber.objects.get(pk=42)

    def test_owner_only(self):
        for uid in [None, 12, int(OWNER[3:])]:
            if uid:
                telegram(self.client, uid)
            for path in ["", "/users/12", "/campaigns", "/campaigns/" + str(self.c.pk)]:
                response = self.client.get(ROOT + path)
                self.assertEqual(
                    response.status_code, 200 if uid == int(OWNER[3:]) else 403
                )
                if response.status_code == 200:
                    self.assertIn("no-store", response["Cache-Control"])

    def test_membership_never_overrides_choice(self):
        msg(42, "/unsubscribe", 1)
        self.member("kicked", 2)
        self.member("member", 3)
        self.member("member", 3)
        msg(42, "/start", 4)
        row = self.send()
        self.assertFalse(row.enabled or row.blocked)
        self.assertEqual(row.events.count(), 3)
        self.assertEqual(self.c.delivery_set.get().status, "skipped")
        msg(42, "/subscribe", 5)
        msg(42, "/unsubscribe", 1)
        row.refresh_from_db()
        self.assertTrue(row.enabled)
        self.assertIsNotNone(row.unsubscribed_at)
        telegram(self.client, int(OWNER[3:]))
        report = self.client.get(
            ROOT, {"q": "@test42", "filter": "command", "sort": "status"}
        ).json()
        self.assertEqual(report["items"][0]["name"], "Ali")
        self.assertEqual(report["counts"]["command"], 1)
        self.assertEqual(report["counts"]["off"], 0)
        self.assertEqual(self.client.get(ROOT + "/users/42").json()["total"], 4)

    def test_confirmation(self):
        row = self.send()
        self.assertIsNotNone(row.last_sent)
        telegram(self.client, int(OWNER[3:]))
        self.assertEqual(
            self.client.get(ROOT + "/campaigns").json()["items"][0]["sent"], 1
        )
        data = self.client.get(ROOT + "/campaigns/" + str(self.c.pk)).json()
        self.assertEqual(
            data["groups"], [{"status": "sent", "failure": "", "n": 1, "attempts": 1}]
        )
        self.assertEqual(data["items"][0]["message_id"], 7)

    def test_only_specific_block_is_block(self):
        row = self.send(TelegramError("rejected", 403, reason="blocked"))
        self.assertTrue(row.enabled and row.blocked)
        self.assertEqual(row.events.get().kind, "blocked")

    def test_not_a_block(self):
        row = self.send(TelegramError("rejected", 403))
        self.assertTrue(row.enabled)
        self.assertFalse(row.blocked)
        self.assertEqual(row.last_error, "forbidden")

    def test_retry_then_ambiguous(self):
        row = self.send(TelegramError("too many", 429, 3))
        self.assertEqual(row.last_status, "pending")
        WorkerState.objects.update(next_at=timezone.now() - timedelta(seconds=1))
        self.bot.side_effect = TelegramError("timeout")
        self.assertTrue(step())
        row.refresh_from_db()
        self.assertFalse(row.blocked)
        self.assertEqual(row.last_status, "unknown")
        self.assertEqual(self.c.delivery_set.get().attempts, 2)

    def test_generic_forbidden_is_not_proof_of_blocking(self):
        from game.telegram_bot import api_error

        for text, reason in [
            ("Forbidden: bot was blocked by the user", "blocked"),
            ("Forbidden: user is deactivated", "inactive"),
            ("Forbidden: bot can't initiate conversation with a user", "no_chat"),
            ("Forbidden", ""),
        ]:
            error = api_error("sendMessage", {"error_code": 403, "description": text})
            self.assertEqual(error.reason, reason)

    def test_backfill_preserves_unknown_legacy_opt_out(self):
        from importlib import import_module

        from django.apps import apps

        from game.models import Profile

        Profile.objects.create(player="tg:123", name="Aziz")
        Subscriber.objects.create(pk=123, enabled=False)
        event = Delivery.objects.create(
            subscriber_id=123, campaign=self.c, status="sent"
        )
        import_module("broadcasts.migrations.0006_history").restore(apps, None)
        row = Subscriber.objects.get(pk=123)
        self.assertFalse(row.enabled)
        self.assertEqual(row.name, "Aziz")
        self.assertEqual(row.last_sent, event.updated)
        self.assertIsNone(row.unsubscribed_at)
        self.assertFalse(row.events.exists())
