import uuid

from django.db import models
from django.db.models import Q


def new_handle():
    return "nex_" + uuid.uuid4().hex[:12]


class Profile(models.Model):
    player = models.CharField(max_length=80, primary_key=True)
    code = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    name = models.CharField(max_length=100)
    handle = models.CharField(max_length=24, unique=True, default=new_handle)
    avatar = models.URLField(max_length=512, blank=True)
    visibility = models.CharField(max_length=10, default="friends")
    show_online = models.BooleanField(default=True)
    allow_requests = models.BooleanField(default=True)
    lessons = models.JSONField(default=list)
    stats = models.JSONField(default=dict)
    created = models.DateTimeField(auto_now_add=True)


class Friendship(models.Model):
    sender = models.ForeignKey(Profile, on_delete=models.CASCADE, related_name="sent_requests")
    receiver = models.ForeignKey(
        Profile, on_delete=models.CASCADE, related_name="received_requests"
    )
    accepted = models.BooleanField(default=False)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["sender", "receiver"], name="unique_friend_request")
        ]


class Block(models.Model):
    owner = models.ForeignKey(Profile, on_delete=models.CASCADE, related_name="blocks")
    target = models.ForeignKey(Profile, on_delete=models.CASCADE, related_name="blocked_by")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["owner", "target"], name="one_block"),
            models.CheckConstraint(condition=~Q(owner=models.F("target")), name="no_self_block"),
        ]


class Tournament(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=64)
    owner = models.ForeignKey(Profile, on_delete=models.PROTECT)
    friends_only = models.BooleanField(default=False)
    capacity = models.PositiveSmallIntegerField(default=8)
    seconds = models.PositiveIntegerField()
    increment = models.PositiveSmallIntegerField(default=0)
    status = models.CharField(max_length=12, default="open", db_index=True)
    round = models.PositiveSmallIntegerField(default=0)
    created = models.DateTimeField(auto_now_add=True)
    finished = models.DateTimeField(null=True)


class Entry(models.Model):
    event = models.ForeignKey(Tournament, related_name="entries", on_delete=models.CASCADE)
    profile = models.ForeignKey(Profile, on_delete=models.PROTECT)
    created = models.DateTimeField(auto_now_add=True)
    place = models.PositiveSmallIntegerField(null=True)
    half_points = models.PositiveSmallIntegerField(default=0)
    wins = models.PositiveSmallIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["event", "profile"], name="one_event_entry")]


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

    increment = models.PositiveSmallIntegerField(default=0)
    chess960 = models.BooleanField(default=False)
    start_fen = models.CharField(max_length=128, blank=True)
    rated = models.BooleanField(default=False)
    pool = models.CharField(max_length=10, default="blitz")
    white_rating = models.IntegerField(default=800)
    black_rating = models.IntegerField(default=800)
    invited = models.CharField(max_length=80, blank=True)
    revision = models.PositiveIntegerField(default=0)
    durations = models.JSONField(default=list)
    ending = models.CharField(max_length=32, blank=True)
    deadline = models.DateTimeField(null=True, db_index=True)
    finished = models.DateTimeField(null=True)
    event = models.ForeignKey(Tournament, null=True, related_name="games", on_delete=models.PROTECT)
    round = models.PositiveSmallIntegerField(default=0)

    class Meta:
        indexes = [
            models.Index(fields=["white", "-created"], name="room_white_history"),
            models.Index(fields=["black", "-created"], name="room_black_history"),
            models.Index(
                fields=["mode", "seconds", "increment", "rated", "chess960", "white_rating"],
                condition=Q(black="", result=""),
                name="room_match_queue",
            ),
            models.Index(fields=["invited"], condition=Q(black="", result=""), name="room_invites"),
            models.Index(fields=["event", "round"], name="room_event_round"),
        ]
        constraints = [
            models.UniqueConstraint(fields=["event", "round", "white"], name="event_white_once"),
            models.UniqueConstraint(fields=["event", "round", "black"], name="event_black_once"),
        ]


class Rating(models.Model):
    profile = models.ForeignKey(Profile, related_name="ratings", on_delete=models.PROTECT)
    pool = models.CharField(max_length=10)
    value = models.IntegerField(default=800)
    games = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["profile", "pool"], name="one_rating_per_pool")
        ]
        indexes = [models.Index(fields=["pool", "-value"], name="elo_leaders")]


class RatingChange(models.Model):
    profile = models.ForeignKey(Profile, related_name="changes", on_delete=models.PROTECT)
    room = models.ForeignKey(Room, related_name="changes", on_delete=models.PROTECT)
    pool = models.CharField(max_length=10)
    before = models.IntegerField()
    after = models.IntegerField()
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["profile", "room"], name="one_rating_per_game")
        ]
        indexes = [models.Index(fields=["profile", "pool", "-created"], name="elo_history")]


class Medal(models.Model):
    profile = models.ForeignKey(Profile, related_name="medals", on_delete=models.PROTECT)
    key = models.CharField(max_length=32)
    created = models.DateTimeField(auto_now_add=True)
    seen = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["profile", "key"], name="permanent_medal")]


class PuzzleProgress(models.Model):
    profile = models.ForeignKey(Profile, related_name="puzzles", on_delete=models.CASCADE)
    key = models.CharField(max_length=32)
    line = models.JSONField(default=list)
    attempts = models.PositiveIntegerField(default=0)
    solved = models.DateTimeField(null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["profile", "key"], name="one_puzzle_progress")
        ]


class Study(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(Profile, on_delete=models.CASCADE)
    room = models.ForeignKey(Room, null=True, on_delete=models.CASCADE)
    title = models.CharField(max_length=128)
    pgn_headers = models.JSONField(null=True)
    start_fen = models.CharField(max_length=128)
    chess960 = models.BooleanField(default=False)
    moves = models.JSONField(default=list)
    positions = models.JSONField(default=list)
    status = models.CharField(max_length=12, default="idle")
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["status", "updated"], name="study_work_queue"),
            models.Index(fields=["owner", "-created"], name="study_library"),
        ]
        constraints = [
            models.UniqueConstraint(fields=["room", "owner"], name="one_review_per_player"),
            models.UniqueConstraint(
                fields=["owner"],
                condition=Q(status__in=["queued", "running"]),
                name="one_analysis_at_a_time",
            ),
        ]


class Report(models.Model):
    room = models.ForeignKey(Room, on_delete=models.PROTECT)
    reporter = models.ForeignKey(
        Profile, null=True, on_delete=models.PROTECT, related_name="reports"
    )
    target = models.ForeignKey(Profile, on_delete=models.PROTECT, related_name="reported")
    reason = models.CharField(max_length=32)
    details = models.CharField(max_length=600, blank=True)
    evidence = models.JSONField(default=dict)
    status = models.CharField(max_length=12, default="pending", db_index=True)
    created = models.DateTimeField(auto_now_add=True)
    reviewed = models.DateTimeField(null=True)
    note = models.CharField(max_length=600, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["room", "reporter", "target"], name="one_player_report"
            ),
            models.UniqueConstraint(
                fields=["room", "target", "reason"],
                condition=Q(reporter=None),
                name="one_system_report",
            ),
        ]
