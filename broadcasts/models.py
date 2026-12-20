import uuid
from django.db import models
from django.utils import timezone


class Subscriber(models.Model):
    chat_id = models.BigIntegerField(primary_key=True)
    enabled = models.BooleanField(default=True)
    created = models.DateTimeField(auto_now_add=True)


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
    failure = models.CharField(max_length=32, blank=True, default="")
    message_id = models.BigIntegerField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["campaign", "subscriber"], name="broadcast_once")]
        indexes = [models.Index(fields=["status", "id"], name="broadcast_queue_idx")]


class WorkerState(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1)
    next_at = models.DateTimeField(default=timezone.now)
