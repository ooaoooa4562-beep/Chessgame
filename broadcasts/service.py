"""Owner-only announcements. All sends happen after a durable confirmation."""
import uuid
from datetime import timedelta
from django.db import transaction
from django.db.models import Count
from django.utils import timezone
from game.admin_access import OWNER
from game.models import Profile
from .models import Subscriber, Campaign, Delivery, WorkerState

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


def publish_to(chat, data, keyboard=None):
    args = dict(data)
    method = args.pop("method")
    if keyboard is not None:
        args["reply_markup"] = keyboard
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


def preview(campaign):
    if campaign.kind != "publish":
        target = campaign.target
        count = tracked(target).count()
        label = "Удалить" if campaign.kind == "delete" else "Изменить"
        keyboard = {"inline_keyboard": [[
            {"text": label + " у всех", "callback_data": "bc:yes:" + campaign.id.hex},
            {"text": "Отмена", "callback_data": "bc:no:" + campaign.id.hex},
        ]]}
        send(campaign.owner, label + " рассылку " + str(target.id) + "?\nИзвестных сообщений: " + str(count) +
             "\nИзменение начнётся только после подтверждения.")
        if campaign.kind == "delete":
            send(campaign.owner, "Удалить пост. Исходный заголовок: " + title(target), reply_markup=keyboard)
        else:
            data = dict(target.payload)
            if data["method"] == "sendMessage":
                data.pop("entities", None)
            else:
                data.pop("caption_entities", None)
            data.update(campaign.payload)
            publish_to(campaign.owner, data, keyboard)
        return
    enroll_registered_players()
    keyboard = {"inline_keyboard": [[
        {"text": "✅ Опубликовать всем", "callback_data": "bc:yes:" + campaign.id.hex},
        {"text": "Отмена", "callback_data": "bc:no:" + campaign.id.hex},
    ]]}
    send(campaign.owner, "Предпросмотр · получателей сейчас: " +
         str(Subscriber.objects.filter(enabled=True).count()) +
         "\nРассылка начнётся только после подтверждения.")
    publish_to(campaign.owner, campaign.payload, keyboard)


def title(c):
    return (c.payload.get("text") or c.payload.get("caption") or "[Медиа]")[:80].replace("\n", " ")


def stats(c):
    counts = dict(c.delivery_set.values("status").annotate(n=Count("id")).values_list("status", "n"))
    action = {"edit": "Изменено", "delete": "Удалено"}.get(c.kind, "Доставлено")
    target = "\nИсходная рассылка: " + str(c.target_id) if c.target_id else ""
    return ("Рассылка " + str(c.id) + target + "\nСтатус: " + c.status +
            "\n" + action + ": " + str(counts.get("sent", 0)) +
            ("\nУдалено ранее: " + str(counts.get("deleted", 0)) if c.kind == "publish" else "") +
            ("\nЕсть ID: " + str(tracked(c).count()) if c.kind == "publish" else "") +
            "\nВ очереди: " + str(counts.get("pending", 0) + counts.get("sending", 0)) +
            "\nПропущено: " + str(counts.get("skipped", 0)) +
            "\nОшибки: " + str(counts.get("failed", 0)) +
            "\nНе подтверждено Telegram: " + str(counts.get("unknown", 0)))


def message(uid, msg, update_id):
    text = msg.get("text", "")
    parts = text.strip().split(maxsplit=1) if isinstance(text, str) else []
    cmd = parts[0].split("@")[0] if parts and parts[0].startswith("/") else ""
    if cmd == "/start":
        _, created = Subscriber.objects.get_or_create(chat_id=uid)
        if created:
            send(uid, "Вы будете получать новости Chess. Отключить: /unsubscribe")
        return False
    if cmd in ("/unsubscribe", "/subscribe"):
        Subscriber.objects.update_or_create(chat_id=uid, defaults={"enabled": cmd == "/subscribe"})
        send(uid, "Новости включены." if cmd == "/subscribe" else "Новости отключены. Включить: /subscribe")
        return True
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
                    elif not tracked(target).exists():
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


def callback(uid, event):
    value = event.get("data", "")
    if not isinstance(value, str) or not value.startswith("bc:"):
        return False
    reply = "Недоступно."
    if value == "bc:off":
        Subscriber.objects.update_or_create(chat_id=uid, defaults={"enabled": False})
        reply = "Новости отключены."
    elif is_owner(uid):
        try:
            _, action, key = value.split(":")
            with transaction.atomic():
                WorkerState.objects.get_or_create(pk=1)
                WorkerState.objects.select_for_update().get(pk=1)
                c = Campaign.objects.select_for_update().filter(id=uuid.UUID(hex=key), owner=uid).first()
                if c and c.status == "preview" and action == "yes" and c.kind != "publish":
                    target = c.target
                    if target.status not in ("done", "cancelled") or target.delivery_set.filter(status__in=["pending", "sending"]).exists() or target.revisions.filter(status="queued").exists():
                        reply = "Дождись окончания предыдущей операции."
                    else:
                        batch = []
                        for delivery in tracked(target).iterator(chunk_size=500):
                            batch.append(Delivery(campaign=c, subscriber_id=delivery.subscriber_id, message_id=delivery.message_id))
                            if len(batch) >= 500:
                                Delivery.objects.bulk_create(batch)
                                batch.clear()
                        Delivery.objects.bulk_create(batch)
                        c.status = "queued" if c.delivery_set.exists() else "done"
                        c.save(update_fields=["status"])
                        reply = "Операция поставлена в очередь."
                elif c and c.status == "preview" and action == "yes":
                    enroll_registered_players()
                    audience = Subscriber.objects.filter(enabled=True).values_list("pk", flat=True)
                    batch = []
                    for chat in audience.iterator(chunk_size=500):
                        batch.append(Delivery(campaign=c, subscriber_id=chat))
                        if len(batch) >= 500:
                            Delivery.objects.bulk_create(batch)
                            batch.clear()
                    Delivery.objects.bulk_create(batch)
                    c.status = "queued" if c.delivery_set.exists() else "done"
                    c.save(update_fields=["status"])
                    reply = "Рассылка поставлена в очередь."
                elif c and c.status == "preview" and action == "no":
                    c.status = "cancelled"
                    c.save(update_fields=["status"])
                    reply = "Отменено."
                elif c:
                    reply = "Уже обработано: " + c.status
        except (ValueError, TypeError):
            pass
    gateway("answerCallbackQuery", callback_query_id=event["id"], text=reply)
    return True


def step():
    """Claim one delivery globally. Ambiguous timeouts are not retried automatically."""
    from game.telegram_bot import TelegramError

    now = timezone.now()
    with transaction.atomic():
        WorkerState.objects.get_or_create(pk=1)
        guard = WorkerState.objects.select_for_update().get(pk=1)
        if guard.next_at > now:
            return False
        stale = Delivery.objects.filter(status="sending", updated__lt=now - timedelta(seconds=60))
        stale.update(status="unknown", updated=now)
        if Delivery.objects.filter(status="sending").exists():
            return False
        row = Delivery.objects.filter(status="pending", campaign__status="queued").select_related("campaign", "subscriber").order_by("pk").first()
        if not row:
            Campaign.objects.filter(status="queued").exclude(delivery__status__in=["pending", "sending"]).update(status="done")
            return False
        if row.campaign.kind == "publish" and not row.subscriber.enabled:
            Delivery.objects.filter(pk=row.pk).update(status="skipped", updated=now)
            return True
        if not Delivery.objects.filter(pk=row.pk, status="pending").update(status="sending", updated=now):
            return False
        guard.next_at = now + timedelta(seconds=0.3)
        guard.save(update_fields=["next_at"])
    status = "unknown"
    retry = 0
    message_id = row.message_id
    try:
        c = row.campaign
        if not Campaign.objects.filter(pk=row.campaign_id, status="queued").exists():
            status = "skipped"
        elif c.kind == "publish":
            if not Subscriber.objects.filter(pk=row.subscriber_id, enabled=True).exists():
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
        if exc.status == 429:
            status, retry = "pending", max(1, exc.retry_after or 30)
        elif exc.status in (400, 403):
            status = "failed"
            # Telegram may reject a Mini App account that has not started the
            # bot yet. Preserve its explicit preference; a later post can reach it.
        # Network timeouts and 5xx are ambiguous: never risk a duplicate.
    with transaction.atomic():
        guard = WorkerState.objects.select_for_update().get(pk=1)
        if status == "pending" and not Campaign.objects.filter(pk=row.campaign_id, status="queued").exists():
            status = "skipped"
        Delivery.objects.filter(pk=row.pk, status="sending").update(status=status, updated=timezone.now(), message_id=message_id)
        if status == "sent" and row.campaign.kind == "delete":
            Delivery.objects.filter(campaign_id=row.campaign.target_id, subscriber_id=row.subscriber_id, message_id=message_id, status="sent").update(status="deleted")
        if retry:
            guard.next_at = timezone.now() + timedelta(seconds=retry)
            guard.save(update_fields=["next_at"])
        if not Delivery.objects.filter(campaign_id=row.campaign_id, status__in=["pending", "sending"]).exists():
            Campaign.objects.filter(pk=row.campaign_id, status="queued").update(status="done")
    return True
