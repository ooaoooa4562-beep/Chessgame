"""Owner-only announcements. All sends happen after a durable confirmation."""
import uuid
from datetime import timedelta
from django.db import transaction
from django.db.models import Count
from django.utils import timezone
from game.admin_access import OWNER
from game.models import Profile
from .subscriptions import record, delivery_result, remember
from .models import Bulletin, Subscriber, Campaign, Delivery, WorkerState

def is_owner(uid):
    return "tg:" + str(uid) == OWNER


def gateway(method, **kwargs):
    from game.telegram_bot import bot
    return bot(method, **kwargs)


def send(uid, text, **kwargs):
    return gateway("sendMessage", chat_id=uid, text=text, **kwargs)


def payload(msg):
    if msg.get("media_group_id"):
        return None
    if msg.get("photo") and isinstance(msg["photo"], list):
        file_id = msg["photo"][-1].get("file_id")
        result = {"method": "sendPhoto", "photo": file_id}
    elif isinstance(msg.get("video"), dict):
        file_id = msg["video"].get("file_id")
        result = {"method": "sendVideo", "video": file_id}
    elif isinstance(msg.get("text"), str) and msg["text"].strip():
        result = {"method": "sendMessage", "text": msg["text"][:4096]}
        if isinstance(msg.get("entities"), list):
            result["entities"] = msg["entities"]
        return result
    else:
        return None
    if not isinstance(file_id, str) or not file_id:
        return None
    if isinstance(msg.get("caption"), str):
        result["caption"] = msg["caption"][:1024]
        if isinstance(msg.get("caption_entities"), list):
            result["caption_entities"] = msg["caption_entities"]
    return result


def publish_to(chat, data):
    args = dict(data)
    method = args.pop("method")
    args.pop("reply_markup", None)
    return gateway(method, chat_id=chat, **args)


def enroll_registered_players():
    """Include verified Mini App accounts, preserving existing opt-out rows."""
    batch = []
    players = Profile.objects.filter(player__startswith="tg:").values_list("player", flat=True)
    for player in players.iterator(chunk_size=500):
        raw = player[3:]
        if not raw.isascii() or not raw.isdecimal() or len(raw) > 19:
            continue
        uid = int(raw)
        if not 0 < uid < 2**63 or str(uid) != raw:
            continue
        batch.append(Subscriber(chat_id=uid))
        if len(batch) >= 500:
            Subscriber.objects.bulk_create(batch, ignore_conflicts=True)
            batch.clear()
    Subscriber.objects.bulk_create(batch, ignore_conflicts=True)


def tracked(c):
    return Delivery.objects.filter(campaign=c, status="sent", message_id__isnull=False)


def post_text(data):
    return data.get("text") or data.get("caption") or ""


def update_news(c):
    # Keep the feed and the confirmed operation in the same transaction.
    # Never expose Telegram file IDs, entities, chat IDs or draft payloads.
    if c.kind == "publish":
        if post_text(c.payload).strip():
            Bulletin.objects.create(campaign=c, body=post_text(c.payload))
    else:
        original = Bulletin.objects.filter(campaign_id=c.target_id)
        if c.kind == "delete":
            original.delete()
        elif c.kind == "edit":
            original.update(body=post_text(c.payload), updated=timezone.now())


def preview(campaign):
    owner = campaign.owner
    if campaign.kind == "publish":
        enroll_registered_players()
        audience = Subscriber.objects.filter(enabled=True, blocked=False).exclude(pk=owner).count() + 1
        disabled = Subscriber.objects.filter(enabled=False).exclude(pk=owner).count()
        publish_to(owner, campaign.payload)
        news = ("Текст также появится в новостях игры для всех Telegram-игроков."
                if post_text(campaign.payload).strip() else "Медиа без подписи останется только в чате.")
        prompt = (f"Предпросмотр · получателей {audience}, включая тебя. "
                  f"Отключили новости: {disabled}.\n{news}\nОпубликовать")
    else:
        target = campaign.target
        count = tracked(target).count()
        if campaign.kind == "delete":
            prompt = f"Удалить «{title(target)}» у {count} получателей?"
        else:
            data = dict(target.payload)
            data.pop("entities", None)
            data.pop("caption_entities", None)
            data.update(campaign.payload)
            publish_to(owner, data)
            prompt = f"Изменить пост у {count} получателей?"
        if Bulletin.objects.filter(campaign=target).exists():
            prompt += "\nЭто также изменит ленту новостей игры."
        prompt += f"\nИсходная рассылка {target.id}\nПодтвердить"
    code = campaign.id.hex[:16]
    send(owner, f"{prompt} → /confirm_{code}\nОтменить → /cancel_{code}")


def title(c):
    return (c.payload.get("text") or c.payload.get("caption") or "[Медиа]")[:80].replace("\n", " ")


def stats(c):
    counts = dict(c.delivery_set.values("status").annotate(n=Count("id")).values_list("status", "n"))
    action = {"edit": "Изменено", "delete": "Удалено"}.get(c.kind, "Принято Telegram")
    target = "\nИсходная рассылка: " + str(c.target_id) if c.target_id else ""
    labels = {"blocked": "Бот заблокирован", "no_chat": "Нет доступа к чату",
              "inactive": "Аккаунт недоступен", "forbidden": "Нет разрешения",
              "bad_request": "Запрос отклонён"}
    reasons = c.delivery_set.filter(status="failed").values("failure").annotate(n=Count("id"))
    detail = "".join(f"\n{labels.get(item['failure'], 'Причина не записана')}: {item['n']}"
                     for item in reasons)
    if c.status == "queued":
        waiting = c.delivery_set.filter(status="pending").exclude(failure="").first()
        if waiting:
            reason = {"connect": "нет соединения", "configuration": "проверь BOT_TOKEN",
                      "rate_limit": "лимит Telegram"}.get(waiting.failure, "пауза")
            detail += f"\nПовтор автоматически · {reason}"
    if c.kind == "publish" and Bulletin.objects.filter(campaign=c).exists():
        detail += "\nТекст доступен в новостях Chess."
    return ("Рассылка " + str(c.id) + target + "\nСтатус: " + c.status +
            "\n" + action + ": " + str(counts.get("sent", 0)) +
            ("\nУдалено ранее: " + str(counts.get("deleted", 0)) if c.kind == "publish" else "") +
            ("\nЕсть ID: " + str(tracked(c).count()) if c.kind == "publish" else "") +
            "\nВ очереди: " + str(counts.get("pending", 0) + counts.get("sending", 0)) +
            "\nПропущено: " + str(counts.get("skipped", 0)) +
            "\nОшибки: " + str(counts.get("failed", 0)) + detail +
            "\nНе подтверждено Telegram: " + str(counts.get("unknown", 0)))


def message(uid, msg, update_id):
    text = msg.get("text", "")
    parts = text.strip().split(maxsplit=1) if isinstance(text, str) else []
    cmd = parts[0].split("@")[0] if parts and parts[0].startswith("/") else ""
    if cmd.startswith(("/confirm_", "/cancel_")):
        if not is_owner(uid):
            send(uid, "Команда доступна только владельцу.")
            return True
        action, code = cmd.split("_", 1)
        draft = Campaign.objects.filter(owner=uid, status="preview").order_by("-created").first()
        if not draft or draft.id.hex[:16] != code:
            send(uid, "Подтверждение устарело или уже обработано. /broadcaststatus")
        else:
            send(uid, decide(uid, draft.id, "yes" if action == "/confirm" else "no"))
        return True
    lang = str(msg.get("from", {}).get("language_code") or "").split("-")[0]
    if cmd == "/start":
        created = record(uid, "start", msg.get("from"), update_id, msg.get("date"))
        if created:
            send(uid, {"en": "Chess news enabled. Opt out: /unsubscribe",
                       "uz": "Chess yangiliklari yoqildi. O‘chirish: /unsubscribe"}.get(
                           lang, "Вы будете получать новости Chess. Отключить: /unsubscribe"))
        return False
    if cmd in ("/unsubscribe", "/subscribe"):
        record(uid, cmd[1:], msg.get("from"), update_id, msg.get("date"))
        messages = {"en": ("News enabled.", "News disabled. Enable: /subscribe"),
                    "uz": ("Yangiliklar yoqildi.", "Yangiliklar o‘chirildi. Yoqish: /subscribe")}
        send(uid, messages.get(lang, ("Новости включены.", "Новости отключены. Включить: /subscribe"))[cmd == "/unsubscribe"])
        return True
    if msg.get("from", {}).get("first_name"):
        remember(uid, msg.get("from", {}), chat=True)
    if cmd.startswith("/broadcast") or cmd == "/cancelbroadcast":
        if not is_owner(uid):
            send(uid, "Команда доступна только владельцу.")
            return True
        if cmd == "/broadcast":
            key = str(uid) + ":" + str(msg.get("message_id", update_id))
            with transaction.atomic():
                # Serialize concurrent drafts for the verified owner.
                WorkerState.objects.get_or_create(pk=1)
                WorkerState.objects.select_for_update().get(pk=1)
                c = Campaign.objects.filter(source_key=key).first()
                if not c:
                    Campaign.objects.filter(owner=uid, status__in=["awaiting", "preview"]).update(status="cancelled")
                    data = payload({"text": parts[1]}) if len(parts) > 1 else None
                    c = Campaign.objects.create(owner=uid, source_key=key,
                        payload=data or {}, status="preview" if data else "awaiting")
            if c.status == "preview":
                preview(c)
            elif c.status == "awaiting":
                send(uid, "Отправь текст, одну фотографию или одно видео с подписью. /cancelbroadcast — отмена.")
            else:
                send(uid, stats(c))
        elif cmd == "/broadcastlist":
            campaigns = Campaign.objects.filter(owner=uid, kind="publish").order_by("-created")[:10]
            lines = [f"{c.id} · {c.status} · {title(c)} · ID сообщений: {tracked(c).count()}" for c in campaigns]
            send(uid, "\n\n".join(lines) if lines else "Рассылок пока нет.")
        elif cmd in ("/broadcastedit", "/broadcastdelete"):
            kind = "edit" if cmd == "/broadcastedit" else "delete"
            key = str(uid) + ":" + str(msg.get("message_id", update_id))
            failure = ""
            with transaction.atomic():
                WorkerState.objects.get_or_create(pk=1)
                WorkerState.objects.select_for_update().get(pk=1)
                c = Campaign.objects.filter(owner=uid, source_key=key).first()
                if not c:
                    qs = Campaign.objects.filter(owner=uid, kind="publish").order_by("-created")
                    if len(parts) > 1:
                        try:
                            qs = qs.filter(pk=uuid.UUID(parts[1]))
                        except ValueError:
                            qs = qs.none()
                    target = qs.first()
                    if not target:
                        failure = "Рассылка не найдена. /broadcastlist — список."
                    elif target.status not in ("done", "cancelled") or target.delivery_set.filter(status__in=["pending", "sending"]).exists():
                        failure = "Дождись завершения исходной рассылки."
                    elif target.revisions.filter(status="queued").exists():
                        failure = "Дождись завершения предыдущего изменения."
                    elif not tracked(target).exists() and not Bulletin.objects.filter(campaign=target).exists():
                        failure = "Нет сохранённых ID сообщений для этой рассылки. Старые посты удалить или изменить нельзя."
                    else:
                        Campaign.objects.filter(owner=uid, status__in=["awaiting", "preview"]).update(status="cancelled")
                        c = Campaign.objects.create(owner=uid, source_key=key, kind=kind,
                            target=target, status="awaiting" if kind == "edit" else "preview")
            if failure:
                send(uid, failure)
            elif c.status == "preview":
                preview(c)
            elif c.status == "awaiting":
                send(uid, "Отправь новый текст или подпись к медиа (до 1024 символов для подписи). Само фото или видео останется прежним. /cancelbroadcast — отмена.")
            else:
                send(uid, stats(c))
        elif cmd == "/broadcaststatus":
            qs = Campaign.objects.filter(owner=uid).order_by("-created")
            if len(parts) > 1:
                try:
                    qs = qs.filter(pk=uuid.UUID(parts[1]))
                except ValueError:
                    send(uid, "Укажи полный UUID рассылки.")
                    return True
            c = qs.first()
            send(uid, stats(c) + "\nID: " + str(c.id) if c else "Рассылок пока нет.")
        elif cmd == "/cancelbroadcast":
            with transaction.atomic():
                WorkerState.objects.get_or_create(pk=1)
                WorkerState.objects.select_for_update().get(pk=1)
                Bulletin.objects.filter(campaign__owner=uid, campaign__status="queued").delete()
                Campaign.objects.filter(owner=uid, status__in=["awaiting", "preview", "queued"]).update(status="cancelled")
                Delivery.objects.filter(campaign__owner=uid, campaign__status="cancelled", status="pending").update(status="skipped")
            send(uid, "Черновики и оставшаяся очередь отменены. Уже отправленные сообщения остаются.")
        else:
            send(uid, "/broadcast · /broadcastlist · /broadcaststatus · /broadcastedit · /broadcastdelete · /cancelbroadcast")
        return True
    if not cmd and is_owner(uid):
        key = str(uid) + ":" + str(msg.get("message_id", update_id))
        with transaction.atomic():
            WorkerState.objects.get_or_create(pk=1)
            WorkerState.objects.select_for_update().get(pk=1)
            c = Campaign.objects.filter(content_key=key, owner=uid).first()
            if not c:
                c = Campaign.objects.filter(owner=uid, status="awaiting").order_by("-created").first()
                if not c:
                    return False
                if c.kind == "edit":
                    value = msg.get("text")
                    data = None
                    if isinstance(value, str) and value.strip():
                        field = "text" if c.target.payload["method"] == "sendMessage" else "caption"
                        limit = 4096 if field == "text" else 1024
                        if len(value.encode("utf-16-le")) // 2 <= limit:
                            data = {field: value}
                            if isinstance(msg.get("entities"), list):
                                data["entities" if field == "text" else "caption_entities"] = msg["entities"]
                else:
                    data = payload(msg)
                if data:
                    c.payload = data
                    c.content_key = key
                    c.status = "preview"
                    c.save(update_fields=["payload", "content_key", "status"])
        if c.status == "awaiting":
            send(uid, "Отправь новый текст допустимой длины." if c.kind == "edit" else "Поддерживается текст, одно фото или одно видео. Альбом отправь отдельно.")
        elif c.status == "preview":
            preview(c)
        return True
    return False


def decide(uid, campaign_id, action):
    if not is_owner(uid):
        return "Недоступно."
    with transaction.atomic():
        WorkerState.objects.get_or_create(pk=1)
        WorkerState.objects.select_for_update().get(pk=1)
        c = Campaign.objects.select_for_update().filter(id=campaign_id, owner=uid).first()
        if not c or c.status != "preview":
            return "Подтверждение устарело или уже обработано."
        if action == "no":
            c.status = "cancelled"
            c.save(update_fields=["status"])
            return "Отменено."
        if action != "yes":
            return "Недоступно."
        if c.kind == "publish":
            enroll_registered_players()
            # The creator explicitly requests a copy of each post they confirm.
            Subscriber.objects.get_or_create(chat_id=uid)
            recipients = Subscriber.objects.filter(enabled=True, blocked=False).exclude(pk=uid)
            Delivery.objects.create(campaign=c, subscriber_id=uid)
            rows = (Delivery(campaign=c, subscriber_id=chat)
                    for chat in recipients.values_list("pk", flat=True).iterator(chunk_size=500))
        else:
            target = c.target
            if (target.status not in ("done", "cancelled") or
                    target.delivery_set.filter(status__in=["pending", "sending"]).exists() or
                    target.revisions.filter(status="queued").exists()):
                return "Дождись окончания предыдущей операции."
            rows = (Delivery(campaign=c, subscriber_id=d.subscriber_id, message_id=d.message_id)
                    for d in tracked(target).iterator(chunk_size=500))
        batch = []
        for row in rows:
            batch.append(row)
            if len(batch) >= 500:
                Delivery.objects.bulk_create(batch)
                batch.clear()
        Delivery.objects.bulk_create(batch)
        update_news(c)
        count = c.delivery_set.count()
        c.status = "queued" if count else "done"
        c.report_pending = True
        c.save(update_fields=["status", "report_pending"])
        return f"В очереди: {count}. По завершении придёт отчёт."


def callback(uid, event, update_id=None):
    # Compatibility for buttons on old messages only.
    value = event.get("data", "")
    if not isinstance(value, str) or not value.startswith("bc:"):
        return False
    reply = "Недоступно."
    if value == "bc:off":
        record(uid, "button_off", event.get("from"), update_id)
        reply = "Новости отключены."
    elif is_owner(uid):
        try:
            _, action, key = value.split(":")
            campaign_id = uuid.UUID(hex=key)
        except ValueError:
            pass
        else:
            reply = decide(uid, campaign_id, action)
    gateway("answerCallbackQuery", callback_query_id=event["id"], text=reply)
    return True


def retry_policy(exc):
    """Only explicit rejections or failures before transmission are safe to repeat."""
    if exc.status == 429:
        return "rate_limit", max(1, exc.retry_after or 30)
    if exc.reason == "connect":
        return "connect", 15
    if exc.status == 401 or exc.reason == "configuration":
        return "configuration", 120
    return "", 0


def send_report():
    """Claim one completed report. Never replay a publication to deliver a report."""
    from game.telegram_bot import TelegramError

    with transaction.atomic():
        guard = WorkerState.objects.select_for_update().get(pk=1)
        if guard.next_at > timezone.now() or Delivery.objects.filter(status="sending").exists():
            return False
        c = Campaign.objects.select_for_update().filter(
            report_pending=True, status="done", owner=int(OWNER[3:])
        ).order_by("created").first()
        if not c:
            return False
        body = stats(c)
        c.report_pending = False
        c.save(update_fields=["report_pending"])
        guard.next_at = timezone.now() + timedelta(seconds=1)
        guard.save(update_fields=["next_at"])
    try:
        send(c.owner, body)
    except TelegramError as exc:
        _, retry = retry_policy(exc)
        if retry:
            with transaction.atomic():
                guard = WorkerState.objects.select_for_update().get(pk=1)
                guard.next_at = max(guard.next_at, timezone.now() + timedelta(seconds=retry))
                guard.save(update_fields=["next_at"])
                Campaign.objects.filter(pk=c.pk).update(report_pending=True)
        # Uncertain delivery is not retried. /broadcaststatus remains available.
    return True


def step():
    """Claim one delivery globally. Ambiguous timeouts are not retried automatically."""
    from game.telegram_bot import TelegramError

    now = timezone.now()
    with transaction.atomic():
        WorkerState.objects.get_or_create(pk=1, defaults={"next_at": now})
        guard = WorkerState.objects.select_for_update().get(pk=1)
        if guard.next_at > now:
            return False
        stale = Delivery.objects.filter(status="sending", updated__lt=now - timedelta(seconds=60))
        for abandoned in stale.select_related("campaign"):
            if abandoned.campaign.kind == "publish":
                delivery_result(abandoned.subscriber_id, "unknown", "interrupted", abandoned.updated)
        stale.update(status="unknown", failure="interrupted", updated=now)
        if Delivery.objects.filter(status="sending").exists():
            return False
        row = Delivery.objects.filter(status="pending", campaign__status="queued").select_related("campaign").order_by("pk").first()
        if not row:
            Campaign.objects.filter(status="queued").exclude(delivery__status__in=["pending", "sending"]).update(status="done")
            return False
        if not Delivery.objects.filter(pk=row.pk, status="pending").update(status="sending", updated=now, attempts=row.attempts + 1):
            return False
        guard.next_at = now + timedelta(seconds=1 if row.subscriber_id == row.campaign.owner else 0.3)
        guard.save(update_fields=["next_at"])
    status = "unknown"
    failure = ""
    retry = 0
    message_id = row.message_id
    try:
        c = row.campaign
        if not Campaign.objects.filter(pk=row.campaign_id, status="queued").exists():
            status = "skipped"
        elif c.kind == "publish":
            if row.subscriber_id != c.owner and not Subscriber.objects.filter(pk=row.subscriber_id, enabled=True, blocked=False).exists():
                status = "skipped"
            else:
                result = publish_to(row.subscriber_id, c.payload)
                mid = result.get("message_id") if isinstance(result, dict) else None
                if type(mid) is int and mid > 0:
                    message_id = mid
                status = "sent"
        elif not message_id or not tracked(c.target).filter(subscriber_id=row.subscriber_id, message_id=message_id).exists():
            status = "skipped"
        else:
            if c.kind == "delete":
                gateway("deleteMessage", chat_id=row.subscriber_id, message_id=message_id)
            elif c.kind == "edit":
                method = "editMessageText" if "text" in c.payload else "editMessageCaption"
                gateway(method, chat_id=row.subscriber_id, message_id=message_id, **c.payload)
            else:
                raise RuntimeError("Invalid broadcast action")
            status = "sent"
    except TelegramError as exc:
        failure, retry = retry_policy(exc)
        if retry:
            status = "pending"
        elif exc.status in (400, 403):
            status = "failed"
            failure = exc.reason or ("forbidden" if exc.status == 403 else "bad_request")
            # Telegram may reject a Mini App account that has not started the
            # bot yet. Preserve its explicit preference; a later post can reach it.
        else:
            failure = "unconfirmed"
        # Network timeouts and 5xx are ambiguous: never risk a duplicate.
    with transaction.atomic():
        guard = WorkerState.objects.select_for_update().get(pk=1)
        if status == "pending" and not Campaign.objects.filter(pk=row.campaign_id, status="queued").exists():
            status = "skipped"
        if not Delivery.objects.filter(pk=row.pk, status="sending").update(
            status=status, updated=timezone.now(), message_id=message_id, failure=failure,
            attempts=row.attempts + int(status != "skipped" or bool(retry)),
        ):
            return False
        if row.campaign.kind == "publish" and status != "skipped":
            delivery_result(row.subscriber_id, status, failure, now)
        if status == "sent" and row.campaign.kind == "delete":
            Delivery.objects.filter(campaign_id=row.campaign.target_id, subscriber_id=row.subscriber_id, message_id=message_id, status="sent").update(status="deleted")
        if retry:
            guard.next_at = timezone.now() + timedelta(seconds=retry)
            guard.save(update_fields=["next_at"])
        if not Delivery.objects.filter(campaign_id=row.campaign_id, status__in=["pending", "sending"]).exists():
            Campaign.objects.filter(pk=row.campaign_id, status="queued").update(status="done")
    return True
