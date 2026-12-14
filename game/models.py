import uuid
from django.db import models

class Room(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    white = models.CharField(max_length=80)
    black = models.CharField(max_length=80, blank=True)
    white_name = models.CharField(max_length=100)
    black_name = models.CharField(max_length=100, blank=True)
    mode = models.CharField(max_length=12, default="friend")
    level = models.PositiveSmallIntegerField(default=3)
    moves = models.JSONField(default=list)
    seconds = models.PositiveIntegerField(default=300)
    white_ms = models.BigIntegerField(default=300000)
    black_ms = models.BigIntegerField(default=300000)
    started = models.DateTimeField(null=True)
    result = models.CharField(max_length=40, blank=True)
    created = models.DateTimeField(auto_now_add=True)

    draw_by = models.CharField(max_length=80, blank=True)
    rematch_by = models.CharField(max_length=80, blank=True)
    rematch_room = models.UUIDField(null=True, blank=True)

class Profile(models.Model):
    player = models.CharField(max_length=80, primary_key=True)
    code = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    name = models.CharField(max_length=100)
    lessons = models.JSONField(default=list)
    created = models.DateTimeField(auto_now_add=True)

class Friendship(models.Model):
    sender = models.ForeignKey(Profile, on_delete=models.CASCADE, related_name="sent_requests")
    receiver = models.ForeignKey(Profile, on_delete=models.CASCADE, related_name="received_requests")
    accepted = models.BooleanField(default=False)
    created = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["sender","receiver"],name="unique_friend_request")]
