from datetime import timedelta
from unittest.mock import patch
from django.test import TestCase, Client
from django.utils import timezone
from game.admin_access import OWNER
from game.models import Profile
from game.telegram_bot import process, TelegramError, webhook_secret
from .models import Bulletin, Campaign, Subscriber, Delivery, WorkerState
from .service import step, send_report

OWNER_ID = int(OWNER[3:])


def msg(uid, text=None, number=1, **extra):
    data = {"from": {"id": uid}, "chat": {"id": uid, "type": "private"}, "message_id": number, **extra}
    if text is not None:
        data["text"] = text
    process({"update_id": number, "message": data})


def click(uid, data):
    process({"callback_query": {"id": "test", "from": {"id": uid}, "message": {"chat": {"id": uid, "type": "private"}}, "data": data}})


class BroadcastTests(TestCase):
    def setUp(self):
        self.mock = patch("game.telegram_bot.bot").start()
        self.addCleanup(patch.stopall)
        self.mock.return_value = {"message_id": 99}

    def draft(self, content="Update 3.1"):
        msg(OWNER_ID, "/broadcast " + content)
        return Campaign.objects.get()

    def confirm(self, c, uid=OWNER_ID):
        click(uid, "bc:yes:" + c.id.hex)

    def due(self):
        WorkerState.objects.filter(pk=1).update(next_at=timezone.now() - timedelta(seconds=1))

    def test_only_confirmed_posts_enter_player_news(self):
        from game.test_professional import telegram

        telegram(self.client, 4242)
        guest = Client()
        guest.post("/api/auth", {}, content_type="application/json")
        msg(4242, "/unsubscribe")
        c = self.draft("<b>First</b>")
        self.assertIn("новостях игры", self.mock.call_args.kwargs["text"])
        self.assertEqual(self.client.get("/api/dashboard").json()["news"], [])
        self.confirm(c)
        self.confirm(c)
        self.assertEqual(Bulletin.objects.count(), 1)
        self.assertFalse(Delivery.objects.filter(subscriber_id=4242).exists())
        self.assertEqual(guest.get("/api/dashboard").json()["news"], [])
        item = self.client.get("/api/dashboard").json()["news"][0]
        self.assertEqual(set(item), {"body", "updated"})
        self.assertEqual(item["body"], "<b>First</b>")
        msg(OWNER_ID, "/cancelbroadcast", number=4)
        self.assertFalse(Bulletin.objects.exists())

    def test_news_edits_and_deletes_work_even_without_telegram_ids(self):
        self.mock.return_value = {}
        c = self.draft()
        self.confirm(c)
        step()
        self.assertIsNone(c.delivery_set.get().message_id)
        msg(OWNER_ID, "/broadcastedit", number=2)
        msg(OWNER_ID, "New text", number=3)
        self.assertEqual(Bulletin.objects.get().body, "Update 3.1")
        self.confirm(Campaign.objects.get(kind="edit"))
        self.assertEqual(Bulletin.objects.get().body, "New text")
        msg(OWNER_ID, "/broadcastdelete", number=4)
        self.confirm(Campaign.objects.get(kind="delete"))
        self.assertFalse(Bulletin.objects.exists())

    def test_retry_only_when_request_was_not_delivered(self):
        c = self.draft()
        self.confirm(c)
        for exc in (TelegramError("DNS", reason="connect"), TelegramError("HTTP 401", 401)):
            self.mock.side_effect = exc
            self.assertTrue(step())
            self.assertFalse(step())
            self.assertEqual(c.delivery_set.get().status, "pending")
            self.due()
        self.mock.side_effect = None
        self.mock.reset_mock()
        self.assertTrue(step())
        self.mock.assert_called_once_with("sendMessage", chat_id=OWNER_ID, text="Update 3.1")
        self.assertEqual(c.delivery_set.get().failure, "")
        self.due()
        self.mock.side_effect = TelegramError("DNS", reason="connect")
        self.assertTrue(send_report())
        self.due()
        self.mock.side_effect = None
        self.mock.reset_mock()
        self.assertTrue(send_report())
        self.assertEqual(self.mock.call_count, 1)
        self.assertIn(str(c.pk), self.mock.call_args.kwargs["text"])

    def test_owner_and_confirmation(self):
        msg(42, "/broadcast illegal")
        self.assertFalse(Campaign.objects.exists())
        Subscriber.objects.create(chat_id=42)
        c = self.draft()
        self.assertFalse(step())
        self.confirm(c, 42)
        self.assertFalse(Delivery.objects.exists())
        self.confirm(c)
        self.confirm(c)
        self.assertEqual(Delivery.objects.count(), 2)
        self.mock.reset_mock()
        self.assertTrue(step())
        self.mock.assert_called_once_with("sendMessage", chat_id=OWNER_ID, text="Update 3.1")
        self.due()
        self.mock.reset_mock()
        self.assertTrue(step())
        self.mock.assert_called_once_with("sendMessage", chat_id=42, text="Update 3.1")
        self.assertEqual(Delivery.objects.get(subscriber_id=42).status, "sent")
        c.refresh_from_db()
        self.assertEqual(c.status, "done")

    def test_photo_video_formatting_and_cancel(self):
        msg(OWNER_ID, "/broadcast")
        msg(OWNER_ID, number=2, photo=[{"file_id": "small"}, {"file_id": "large"}], caption="Фото")
        c = Campaign.objects.get()
        self.assertEqual(c.payload["photo"], "large")
        click(OWNER_ID, "bc:no:" + c.id.hex)
        self.confirm(c)
        self.assertFalse(Delivery.objects.exists())
        msg(OWNER_ID, "/broadcast", number=3)
        msg(OWNER_ID, number=4, video={"file_id": "video"}, caption="Video", caption_entities=[{"type":"bold","offset":0,"length":5}])
        c = Campaign.objects.get(status="preview")
        self.assertEqual(c.payload["method"], "sendVideo")
        self.assertEqual(c.payload["caption_entities"][0]["type"], "bold")
        Subscriber.objects.create(chat_id=23)
        self.confirm(c)
        self.mock.reset_mock()
        step()
        self.assertEqual(self.mock.call_args.args[0], "sendVideo")
        self.assertNotIn("reply_markup", self.mock.call_args.kwargs)

    def test_opt_out_before_delivery(self):
        msg(42, "/start")
        c = self.draft()
        self.confirm(c)
        step()
        self.due()
        click(42, "bc:off")
        msg(42, "/start", number=4)
        self.assertFalse(Subscriber.objects.get(pk=42).enabled)
        self.mock.reset_mock()
        step()
        self.mock.assert_not_called()
        self.assertEqual(Delivery.objects.get(subscriber_id=42).status, "skipped")
        msg(42, "/subscribe", number=5)
        self.assertTrue(Subscriber.objects.get(pk=42).enabled)

    def test_429_retry_and_unknown_no_retry(self):
        c = self.draft()
        self.confirm(c)
        self.mock.side_effect = TelegramError("HTTP 429", 429, 5)
        step()
        self.assertEqual(Delivery.objects.get().status, "pending")
        self.assertGreater(WorkerState.objects.get(pk=1).next_at, timezone.now())
        self.assertFalse(step())
        self.due()
        self.mock.side_effect = TelegramError("timeout")
        step()
        self.assertEqual(Delivery.objects.get().status, "unknown")
        self.due()
        self.assertFalse(step())

    def test_duplicate_draft_message_and_group_rejected(self):
        msg(OWNER_ID, "/broadcast")
        msg(OWNER_ID, "Text", number=2)
        msg(OWNER_ID, "/broadcast", number=3)
        msg(OWNER_ID, "Text", number=2)
        self.assertEqual(Campaign.objects.filter(status="awaiting").count(), 1)
        process({"message": {"from": {"id": OWNER_ID}, "chat": {"id": -100, "type": "group"}, "text": "/broadcast bad"}})
        self.assertEqual(Campaign.objects.count(), 2)

    def test_webhook_rejects_unverified(self):
        import os
        with patch.dict(os.environ, {"BOT_TOKEN": "123:dummy"}):
            resp = Client().post("/telegram/nex-premium", data={"message": {}}, content_type="application/json")
            self.assertEqual(resp.status_code, 403)
            resp = Client().post("/telegram/nex-premium", data={"message": {"from":{"id":OWNER_ID},"chat":{"type":"private","id":OWNER_ID},"message_id":8,"text":"/broadcast Test"}}, content_type="application/json", HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN=webhook_secret())
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(Campaign.objects.get().status, "preview")

    def test_all_registered_telegram_players_without_subscribe(self):
        for player in ["tg:101", "tg:102", "tg:103", "guest:demo", "tg:bad", "tg:0", "tg:9223372036854775808"]:
            Profile.objects.create(player=player, name="Player")
        Subscriber.objects.create(chat_id=102, enabled=False)
        c = self.draft()
        self.assertEqual(set(Subscriber.objects.filter(enabled=True).values_list("pk", flat=True)), {101, 103})
        Profile.objects.create(player="tg:104", name="New player")
        self.confirm(c)
        self.assertEqual(set(Delivery.objects.values_list("subscriber_id", flat=True)), {101, 103, 104, OWNER_ID})
        self.assertFalse(Subscriber.objects.get(pk=102).enabled)

    def test_unreachable_is_not_an_explicit_opt_out(self):
        Profile.objects.create(player="tg:42", name="Player")
        c = self.draft()
        self.confirm(c)
        step()
        self.due()
        self.mock.side_effect = TelegramError("HTTP 403", 403)
        step()
        self.assertEqual(Delivery.objects.get(subscriber_id=42).status, "failed")
        self.assertTrue(Subscriber.objects.get(pk=42).enabled)

    def completed(self):
        c = self.draft()
        self.confirm(c)
        self.assertTrue(step())
        self.assertEqual(c.delivery_set.get().message_id, 99)
        return c

    def test_delete_requires_owner_and_confirmation(self):
        original = self.completed()
        msg(42, "/broadcastdelete " + str(original.id), number=2)
        self.assertEqual(Campaign.objects.count(), 1)
        msg(OWNER_ID, "/broadcastdelete " + str(original.id), number=3)
        revision = Campaign.objects.get(kind="delete")
        self.due()
        self.confirm(revision, 42)
        self.assertFalse(step())
        self.confirm(revision)
        self.confirm(revision)
        self.mock.reset_mock()
        self.assertTrue(step())
        self.mock.assert_called_once_with("deleteMessage", chat_id=OWNER_ID, message_id=99)
        self.assertEqual(original.delivery_set.get().status, "deleted")
        self.assertEqual(revision.delivery_set.get().status, "sent")
        msg(OWNER_ID, "/broadcastdelete", number=4)
        self.assertEqual(Campaign.objects.count(), 2)

    def test_edit_existing_message_without_sending_again(self):
        original = self.completed()
        msg(OWNER_ID, "/broadcastedit", number=2)
        msg(OWNER_ID, "Corrected", number=3)
        revision = Campaign.objects.get(kind="edit")
        self.assertEqual(revision.target, original)
        self.assertFalse(revision.delivery_set.exists())
        self.confirm(revision)
        Subscriber.objects.filter(pk=OWNER_ID).update(enabled=False)
        self.due()
        self.mock.reset_mock()
        self.assertTrue(step())
        self.mock.assert_called_once_with("editMessageText", chat_id=OWNER_ID, message_id=99, text="Corrected")
        self.assertEqual(revision.delivery_set.get().status, "sent")
        self.assertEqual(original.delivery_set.get().status, "sent")

    def test_edit_media_caption_and_retry(self):
        msg(OWNER_ID, "/broadcast")
        msg(OWNER_ID, number=2, photo=[{"file_id": "photo"}], caption="Old")
        original = Campaign.objects.get()
        self.confirm(original)
        step()
        msg(OWNER_ID, "/broadcastedit", number=3)
        msg(OWNER_ID, "New caption", number=4)
        revision = Campaign.objects.get(kind="edit")
        self.confirm(revision)
        self.due()
        self.mock.side_effect = TelegramError("HTTP 429", 429, 5)
        step()
        self.assertEqual(revision.delivery_set.get().status, "pending")
        self.assertFalse(step())
        self.due()
        self.mock.side_effect = None
        self.mock.reset_mock()
        step()
        self.mock.assert_called_once_with("editMessageCaption", chat_id=OWNER_ID, message_id=99, caption="New caption")

    def test_old_message_without_id_and_cancel(self):
        original = self.completed()
        # A pre-feed post has neither a stored Telegram ID nor an in-app entry.
        Bulletin.objects.filter(campaign=original).delete()
        original.delivery_set.update(message_id=None)
        msg(OWNER_ID, "/broadcastdelete", number=2)
        self.assertEqual(Campaign.objects.count(), 1)
        original.delivery_set.update(message_id=99)
        msg(OWNER_ID, "/broadcastdelete", number=3)
        revision = Campaign.objects.get(kind="delete")
        click(OWNER_ID, "bc:no:" + revision.id.hex)
        self.confirm(revision)
        self.assertFalse(revision.delivery_set.exists())
        self.due()
        self.mock.reset_mock()
        self.assertFalse(step())
        self.mock.assert_not_called()

    def test_owner_copy_and_report_without_buttons(self):
        Subscriber.objects.create(chat_id=OWNER_ID, enabled=False)
        Subscriber.objects.create(chat_id=44, enabled=False)
        Subscriber.objects.create(chat_id=45)
        c = self.draft()
        command = "/confirm_" + c.id.hex[:16]
        self.assertIn(command, self.mock.call_args.kwargs["text"])
        msg(45, command)
        msg(OWNER_ID, "/confirm_invalid", number=2)
        self.assertFalse(Delivery.objects.exists())
        msg(OWNER_ID, command, number=3)
        msg(OWNER_ID, command, number=3)
        self.assertCountEqual(c.delivery_set.values_list("subscriber_id", flat=True), [OWNER_ID, 45])
        step()
        self.assertEqual(self.mock.call_args.kwargs["chat_id"], OWNER_ID)
        self.due()
        self.mock.side_effect = TelegramError("HTTP 403", 403, reason="blocked")
        step()
        self.mock.side_effect = None
        self.due()
        self.assertTrue(send_report())
        self.assertEqual(self.mock.call_args.kwargs["chat_id"], OWNER_ID)
        self.assertIn("Бот заблокирован: 1", self.mock.call_args.kwargs["text"])
        self.assertIn("Принято Telegram: 1", self.mock.call_args.kwargs["text"])
        self.due()
        self.assertFalse(send_report())
        self.assertTrue(all("reply_markup" not in call.kwargs for call in self.mock.call_args_list))

    def test_cancel_token_and_stale_confirmation(self):
        first = self.draft()
        msg(OWNER_ID, "/broadcast Second", number=2)
        second = Campaign.objects.get(status="preview")
        msg(OWNER_ID, "/confirm_" + first.id.hex[:16], number=3)
        self.assertFalse(Delivery.objects.exists())
        msg(OWNER_ID, "/cancel_" + second.id.hex[:16], number=4)
        msg(OWNER_ID, "/confirm_" + second.id.hex[:16], number=5)
        self.assertFalse(Delivery.objects.exists())

    def test_report_throttled_does_not_repeat_post(self):
        c = self.completed()
        self.due()
        self.mock.side_effect = TelegramError("HTTP 429", 429, 10)
        self.assertTrue(send_report())
        self.assertFalse(send_report())
        self.mock.side_effect = None
        self.mock.reset_mock()
        self.due()
        self.assertFalse(step())
        self.assertTrue(send_report())
        self.assertEqual(self.mock.call_count, 1)
        self.assertIn(str(c.id), self.mock.call_args.kwargs["text"])

    def test_media_without_markup_in_preview_and_delivery(self):
        msg(OWNER_ID, "/broadcast")
        msg(OWNER_ID, number=2, photo=[{"file_id": "pic"}], caption="Update")
        c = Campaign.objects.get()
        msg(OWNER_ID, "/confirm_" + c.id.hex[:16], number=3)
        self.assertTrue(step())
        self.assertEqual(self.mock.call_args.args[0], "sendPhoto")
        self.assertTrue(all("reply_markup" not in call.kwargs for call in self.mock.call_args_list))
