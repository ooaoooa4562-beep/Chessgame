"""Chess bot. Historical receipts and refunds only. The webhook identity stays stable."""

import hashlib
import hmac
import json
import logging
import os
import uuid
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
import re
import socket

from django.conf import settings
from django.db import transaction, IntegrityError
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from .models import PremiumOrder, AdminAudit
from .admin_access import OWNER
from broadcasts import service as broadcasts

log = logging.getLogger(__name__)
WEBHOOK_PATH = "/telegram/nex-premium"


def webhook_secret():
    return hmac.new(
        settings.SECRET_KEY.encode(), b"nex-premium-webhook-v1", hashlib.sha256
    ).hexdigest()


class TelegramError(Exception):
    def __init__(self, message, status=None, retry_after=None, reason=""):
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after
        self.reason = reason


def api_error(method, data, status=None):
    """Map only known Telegram responses. Never store a token, URL or raw response."""
    if not isinstance(data, dict):
        data = {}
    code = status or data.get("error_code")
    retry = None
    if code == 429 and isinstance(data.get("parameters"), dict):
        seconds = data["parameters"].get("retry_after")
        if type(seconds) is int and seconds > 0:
            retry = seconds
    description = str(data.get("description", "")).lower()
    reason = ""
    if code == 403 and "bot was blocked by the user" in description:
        reason = "blocked"
    elif "chat not found" in description or "can't initiate conversation" in description:
        reason = "no_chat"
    elif "user is deactivated" in description:
        reason = "inactive"
    return TelegramError(method + ": Telegram API error", code, retry, reason)


def bot(method, **data):
    token = os.getenv("BOT_TOKEN", "").strip()
    if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", token):
        raise TelegramError("BOT_TOKEN missing or malformed", reason="configuration")
    try:
        req = Request(
            "https://api.telegram.org/bot" + token + "/" + method,
            data=json.dumps(data).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urlopen(
            req,
            timeout=8
            if method
            in (
                "getWebhookInfo",
                "setWebhook",
                "getMe",
                "getMyCommands",
                "setMyCommands",
            )
            else 4,
        ) as response:
            result = json.loads(response.read())
        if isinstance(result, dict) and result.get("ok"):
            return result.get("result")
        raise api_error(method, result)
    except HTTPError as exc:
        try:
            data = json.loads(exc.read(8192))
        except (ValueError, OSError):
            data = {}
        raise api_error(method, data, exc.code) from None
    except (socket.timeout, TimeoutError):
        raise TelegramError(method + ": network timeout") from None
    except URLError as exc:
        kind = type(exc.reason).__name__
        # These failures happen before the request reaches Telegram. Read
        # timeouts and connection resets may instead follow a successful post.
        reason = "connect" if isinstance(exc.reason, (socket.gaierror, ConnectionRefusedError)) else ""
        raise TelegramError(method + ": network " + kind, reason=reason) from None
    except (ValueError, OSError):
        raise TelegramError(method + ": transport error") from None


def register():
    if not os.getenv("BOT_TOKEN"):
        return {"ok": False, "message": "BOT_TOKEN missing"}
    host = os.getenv("RENDER_EXTERNAL_HOSTNAME", "").strip()
    if not re.fullmatch(r"[A-Za-z0-9.-]+", host):
        return {"ok": False, "message": "Render hostname missing"}
    url = "https://" + host + WEBHOOK_PATH
    try:
        identity = bot("getMe")
        username = str(identity.get("username", ""))
        configured = os.getenv("BOT_USERNAME", "").strip().lstrip("@")
        if configured and configured.lower() != username.lower():
            raise TelegramError("BOT_USERNAME does not match BOT_TOKEN")
        current = bot("getWebhookInfo")
        if current.get("url") and current["url"] != url:
            raise TelegramError("Another webhook configured; not overwritten")
        bot(
            "setWebhook",
            url=url,
            secret_token=webhook_secret(),
            allowed_updates=["my_chat_member", "message", "callback_query", "pre_checkout_query"],
            max_connections=4,
            drop_pending_updates=False,
        )
        final = bot("getWebhookInfo")
        if final.get("url") != url:
            raise TelegramError("Webhook URL not confirmed")
        result = {
            "ok": True,
            "message": "Webhook registered",
            "pending": final.get("pending_update_count", 0),
            "bot": username,
        }
        try:
            commands = {
                item["command"]: item
                for item in bot("getMyCommands") or []
                if item["command"] not in ("premium", "buy", "subscribe", "plans")
            }
            commands["start"] = {"command": "start", "description": "Играть в Chess"}
            commands["paysupport"] = {
                "command": "paysupport",
                "description": "Поддержка по платежам",
            }
            commands["subscribe"] = {"command": "subscribe", "description": "Включить новости Chess"}
            commands["unsubscribe"] = {"command": "unsubscribe", "description": "Отключить новости Chess"}
            bot("setMyCommands", commands=list(commands.values())[:100])
            if identity.get("first_name") != "Chess":
                bot("setMyName", name="Chess")
            bot(
                "setMyShortDescription",
                short_description="Chess · Шахматы с друзьями, задачи и анализ партий",
            )
            bot(
                "setMyDescription",
                description="Chess · Играй с друзьями или компьютером, решай задачи дня и разбирай партии со Stockfish.",
            )
            bot(
                "setChatMenuButton",
                menu_button={
                    "type": "web_app",
                    "text": "Chess",
                    "web_app": {"url": "https://" + host + "/"},
                },
            )
        except TelegramError as exc:
            result["message"] += "; bot menu: " + str(exc)
        log.warning("Chess bot: %s", result["message"])
        return result
    except TelegramError as exc:
        log.warning("Chess bot registration: %s", str(exc))
        return {"ok": False, "message": str(exc)}


def send(chat, text, **kwargs):
    return bot("sendMessage", chat_id=chat, text=text, **kwargs)


def valid_user(user):
    uid = user.get("id") if isinstance(user, dict) else None
    return uid if type(uid) is int and 0 < uid < 2**63 else None


def order_id(payload):
    if not isinstance(payload, str) or not payload.startswith("nex:"):
        raise ValueError("Invalid payload")
    return uuid.UUID(payload[4:])


def record_payment(uid, data):
    # Telegram may retry the same success update; unique charge + locked order prevent double credit.
    key = order_id(data.get("invoice_payload"))
    charge = data.get("telegram_payment_charge_id")
    if not isinstance(charge, str) or not charge or len(charge) > 255:
        raise ValueError("Invalid charge")
    with transaction.atomic():
        row = PremiumOrder.objects.select_for_update().get(pk=key)
        if (
            row.player != "tg:" + str(uid)
            or data.get("currency") != "XTR"
            or row.stars != data.get("total_amount")
            or not row.stars
        ):
            raise ValueError("Invalid payment")
        if row.paid_at:
            if row.charge != charge:
                raise ValueError("Unexpected second charge")
            return row, False
        if not row.checkout_id:
            raise ValueError("No checkout")
        row.charge = charge
        row.paid_at = timezone.now()
        row.save(update_fields=["charge", "paid_at"])
        return row, True


def record_refund(uid, data):
    charge = data.get("telegram_payment_charge_id")
    if not charge or data.get("currency") != "XTR":
        return
    with transaction.atomic():
        row = (
            PremiumOrder.objects.select_for_update()
            .filter(player="tg:" + str(uid), charge=charge, paid_at__isnull=False)
            .first()
        )
        if row and row.stars == data.get("total_amount") and not row.refunded_at:
            row.refunded_at = timezone.now()
            row.save(update_fields=["refunded_at"])


def refund(owner_chat, order_key):
    # Only the bot owner can invoke this, with an explicit CONFIRM.
    row = PremiumOrder.objects.filter(
        pk=uuid.UUID(order_key),
        stars__gt=0,
        paid_at__isnull=False,
        refunded_at__isnull=True,
    ).first()
    if not row or not row.charge:
        send(owner_chat, "Оплаченный заказ не найден.")
        return
    bot(
        "refundStarPayment",
        user_id=int(row.player[3:]),
        telegram_payment_charge_id=row.charge,
    )
    with transaction.atomic():
        row = PremiumOrder.objects.select_for_update().get(pk=row.pk)
        if not row.refunded_at:
            row.refunded_at = timezone.now()
            row.save(update_fields=["refunded_at"])
        AdminAudit.objects.create(
            actor=OWNER,
            action="premium-refund",
            target=str(row.pk),
            reason="Confirmed in private bot chat",
            details={"stars": row.stars},
        )
    send(owner_chat, "Возврат выполнен: " + str(row.stars) + " ⭐")


def language(user):
    value = (user or {}).get("language_code") or "ru"
    return value.split("-")[0].lower() if isinstance(value, str) else "ru"


def process(update):
    membership = update.get("my_chat_member")
    if isinstance(membership, dict):
        chat = membership.get("chat") or {}
        uid = chat.get("id")
        status = (membership.get("new_chat_member") or {}).get("status")
        if chat.get("type") == "private" and type(uid) is int and 0 < uid < 2**63 and status in ("kicked", "member"):
            broadcasts.record(uid, "blocked" if status == "kicked" else "unblocked",
                              chat, update.get("update_id"), membership.get("date"))
        return
    q = update.get("pre_checkout_query")
    if isinstance(q, dict):
        bot(
            "answerPreCheckoutQuery",
            pre_checkout_query_id=q["id"],
            ok=False,
            error_message={
                "en": "Chess is free. Payments are closed.",
                "uz": "Chess bepul. To‘lovlar yopilgan.",
            }.get(language(q.get("from")), "Chess бесплатен. Оплата недоступна."),
        )
        return
    callback = update.get("callback_query")
    if isinstance(callback, dict):
        uid = valid_user(callback.get("from"))
        msg = callback.get("message") or {}
        chat = msg.get("chat") or {}
        value = callback.get("data", "")
        if uid and chat.get("type") == "private" and chat.get("id") == uid:
            if broadcasts.callback(uid, callback, update.get("update_id")):
                return
        if (
            uid
            and chat.get("type") == "private"
            and chat.get("id") == uid
            and isinstance(value, str)
            and value.startswith("nex-premium:")
        ):
            bot(
                "answerCallbackQuery",
                callback_query_id=callback["id"],
                text={
                    "en": "All Chess features are free.",
                    "uz": "Chess imkoniyatlarining barchasi bepul.",
                }.get(language(callback.get("from")), "Все функции Chess бесплатны."),
            )
        return
    msg = update.get("message")
    if not isinstance(msg, dict):
        return
    uid = valid_user(msg.get("from"))
    chat = msg.get("chat") or {}
    if not uid or chat.get("type") != "private" or chat.get("id") != uid:
        return
    if isinstance(msg.get("successful_payment"), dict):
        # An approval from before the upgrade may still be in flight.
        record_payment(uid, msg["successful_payment"])
        return
    if isinstance(msg.get("refunded_payment"), dict):
        record_refund(uid, msg["refunded_payment"])
        return
    if broadcasts.message(uid, msg, update.get("update_id")):
        return
    text = msg.get("text", "")
    if not isinstance(text, str):
        return
    parts = text.strip().split(maxsplit=1)
    if not parts:
        return
    command = parts[0].split("@")[0]
    lang = language(msg["from"])
    if command == "/start":
        host = os.getenv("RENDER_EXTERNAL_HOSTNAME", "")
        title, play = {
            "en": ("Chess · Ready for a game?", "Play"),
            "uz": ("Chess · O‘ynaymizmi?", "O‘ynash"),
        }.get(lang, ("Chess · Сыграем партию?", "Играть"))
        if re.fullmatch(r"[A-Za-z0-9.-]+", host):
            send(
                uid,
                title,
                reply_markup={
                    "inline_keyboard": [
                        [{"text": play, "web_app": {"url": "https://" + host + "/"}}]
                    ]
                },
            )
        else:
            send(uid, "Chess")
    elif command == "/paysupport":
        send(
            uid,
            {
                "en": "Use /support followed by a description and order ID if available. Do not share passwords or payment details.",
                "uz": "Muammo tavsifi va mavjud bo‘lsa buyurtma raqamini /support orqali yuboring. Parol yoki to‘lov ma’lumotlarini yubormang.",
            }.get(
                lang,
                "Отправьте /support и описание проблемы. Укажите номер заказа, если он есть. Не отправляйте пароли или платёжные данные.",
            ),
        )
    elif command == "/support" and len(parts) > 1:
        try:
            send(
                int(OWNER[3:]),
                "Chess support · TG " + str(uid) + "\n" + parts[1][:1500],
            )
            send(
                uid,
                {
                    "en": "Request sent to the owner.",
                    "uz": "So‘rov egasiga yuborildi.",
                }.get(lang, "Запрос отправлен владельцу."),
            )
        except TelegramError:
            send(
                uid,
                {
                    "en": "Could not send the request. Try again later.",
                    "uz": "So‘rov yuborilmadi. Keyinroq qayta urining.",
                }.get(lang, "Не удалось передать запрос. Попробуйте позже."),
            )
    elif command == "/refund" and "tg:" + str(uid) == OWNER and len(parts) > 1:
        args = parts[1].split()
        if len(args) == 2 and args[1] == "CONFIRM":
            refund(uid, args[0])
        else:
            send(uid, "Для возврата: /refund UUID CONFIRM")
    elif command == "/reply" and "tg:" + str(uid) == OWNER and len(parts) > 1:
        args = parts[1].split(maxsplit=1)
        if len(args) == 2 and args[0].isdigit() and 0 < int(args[0]) < 2**63:
            send(int(args[0]), "Chess: " + args[1][:1500])


@csrf_exempt
@require_POST
def webhook(request):
    supplied = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
    if not os.getenv("BOT_TOKEN") or not hmac.compare_digest(
        supplied.encode("utf-8"), webhook_secret().encode("ascii")
    ):
        return JsonResponse({"error": "Forbidden"}, status=403)
    if len(request.body) > 512000:
        return JsonResponse({"error": "Too large"}, status=413)
    try:
        update = json.loads(request.body)
        if not isinstance(update, dict):
            raise ValueError()
        process(update)
        return JsonResponse({"ok": True})
    except (ValueError, TypeError, KeyError, PremiumOrder.DoesNotExist, IntegrityError):
        log.warning("Invalid or conflicting billing update")
        return JsonResponse({"ok": False}, status=400)
    except TelegramError:
        return JsonResponse({"ok": False}, status=503)

