"""Preferences and Telegram reachability are independent, including after unblocking."""

from datetime import UTC, datetime

from django.db import transaction
from django.utils import timezone

from .models import Subscriber, SubscriptionEvent


def identity(user):
    name = " ".join(str(user.get(k) or "") for k in ("first_name", "last_name")).strip()
    return {"name": name[:160], "username": str(user.get("username") or "")[:64]}


def remember(uid, user, *, chat=False):
    values = identity(user)
    if not values["name"] and not chat:
        return
    row, created = Subscriber.objects.get_or_create(pk=uid, defaults=values)
    if chat and not row.bot_seen:
        Subscriber.objects.filter(pk=uid).update(bot_seen=True)
    if (
        not created
        and values["name"]
        and (row.name, row.username) != (values["name"], values["username"])
    ):
        Subscriber.objects.filter(pk=uid).update(**values)


@transaction.atomic
def record(uid, kind, user=None, update_id=None, date=None):
    row, created = Subscriber.objects.select_for_update().get_or_create(pk=uid)
    if type(update_id) is not int:
        update_id = None
    if update_id is not None and row.events.filter(update_id=update_id).exists():
        return False
    at = (
        datetime.fromtimestamp(date, UTC)
        if type(date) is int and 0 < date < 2**34
        else timezone.now()
    )
    first_chat = not row.bot_seen
    row.bot_seen = True
    if user and user.get("first_name"):
        for field, value in identity(user).items():
            setattr(row, field, value)
    if kind in ("blocked", "unblocked"):
        if row.membership_at and (
            at < row.membership_at.replace(microsecond=0)
            or (
                at == row.membership_at
                and update_id is not None
                and row.events.filter(
                    kind__in=["blocked", "unblocked"], at=at, update_id__gt=update_id
                ).exists()
            )
        ):
            return False
        row.membership_at = at
        row.blocked = kind == "blocked"
    elif kind in ("subscribe", "unsubscribe", "button_off"):
        if row.preference_at and (
            at < row.preference_at
            or (
                at == row.preference_at
                and update_id is not None
                and row.preference_id is not None
                and update_id <= row.preference_id
            )
        ):
            return False
        row.preference_at, row.preference_id = at, update_id
        row.enabled = kind == "subscribe"
        if not row.enabled:
            row.unsubscribed_at = at
    elif kind == "start" and not (first_chat and row.enabled):
        row.save()
        return False
    row.save()
    SubscriptionEvent.objects.create(
        subscriber=row, kind=kind, at=at, update_id=update_id
    )
    return created or (kind == "start" and first_chat and row.enabled)


@transaction.atomic
def delivery_result(uid, status, failure, started):
    row = Subscriber.objects.select_for_update().get(pk=uid)
    now = timezone.now()
    row.last_status, row.last_error = status, failure
    if status == "sent":
        row.bot_seen = True
        row.last_sent = now
    if (
        failure == "blocked"
        and not row.blocked
        and (not row.membership_at or row.membership_at < started)
    ):
        row.bot_seen = True
        row.blocked = True
        row.membership_at = now
        row.events.create(kind="blocked", at=now)
    row.save()
