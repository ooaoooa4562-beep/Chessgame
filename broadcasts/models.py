import uuid
from django.db import models
from django.utils import timezone


class Subscriber(models.Model):
    chat_id = models.BigIntegerField(primary_key=True)
    enabled = models.BooleanField(default=True)
    created = models.DateTimeField(auto_now_add=True)


    name = models.CharField(max_length=160, blank=True, db_default="")
    username = models.CharField(max_length=64, blank=True, db_default="")
    bot_seen = models.BooleanField(default=False, db_default=False)
    blocked = models.BooleanField(default=False, db_default=False)
    membership_at = models.DateTimeField(null=True)
    unsubscribed_at = models.DateTimeField(null=True)
    preference_at = models.DateTimeField(null=True)
    preference_id = models.BigIntegerField(null=True)
    last_sent = models.DateTimeField(null=True)
    last_status = models.CharField(max_length=16, blank=True, db_default="")
    last_error = models.CharField(max_length=32, blank=True, db_default="")


class SubscriptionEvent(models.Model):
    subscriber = models.ForeignKey(Subscriber, on_delete=models.CASCADE, related_name="events")
    kind = models.CharField(max_length=24)
    at = models.DateTimeField(default=timezone.now)
    update_id = models.BigIntegerField(null=True)

    class Meta:
        indexes = [models.Index(fields=["subscriber", "-at"], name="subscription_timeline")]
        constraints = [models.UniqueConstraint(fields=["subscriber", "update_id"], name="subscription_update_once")]


class Campaign(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.BigIntegerField()
    status = models.CharField(max_length=16, default="awaiting", db_index=True)
    payload = models.JSONField(default=dict)
    created = models.DateTimeField(auto_now_add=True)
    source_key = models.CharField(max_length=80, unique=True)
    content_key = models.CharField(max_length=80, null=True, unique=True)
    report_pending = models.BooleanField(default=False)
    kind = models.CharField(max_length=12, default="publish")
    target = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="revisions")


class Bulletin(models.Model):
    """Text available in the app only after the creator confirms a new post."""

    campaign = models.OneToOneField(Campaign, primary_key=True, on_delete=models.CASCADE)
    body = models.TextField()
    updated = models.DateTimeField(default=timezone.now, db_index=True)


class Delivery(models.Model):
    campaign = models.ForeignKey(Campaign, on_delete=models.CASCADE)
    subscriber = models.ForeignKey(Subscriber, on_delete=models.CASCADE)
    status = models.CharField(max_length=16, default="pending")
    updated = models.DateTimeField(default=timezone.now)
    attempts = models.PositiveIntegerField(default=0, db_default=0)
    failure = models.CharField(max_length=32, blank=True, default="")
    message_id = models.BigIntegerField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["campaign", "subscriber"], name="broadcast_once")]
        indexes = [models.Index(fields=["status", "id"], name="broadcast_queue_idx")]


class WorkerState(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1)
    next_at = models.DateTimeField(default=timezone.now)
