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
    began_at = models.DateTimeField(null=True)
    finished_at = models.DateTimeField(null=True)
    ending = models.CharField(max_length=40, blank=True, default="", db_default="")
    result = models.CharField(max_length=40, blank=True)
    created = models.DateTimeField(auto_now_add=True)

    coach_allowed = models.BooleanField(default=False, db_default=False)
    auto_allowed = models.BooleanField(default=False, db_default=False)
    assisted = models.BooleanField(default=False, db_default=False)
    grandmaster = models.BooleanField(default=False, db_default=False)
    watch_white = models.BooleanField(default=False)
    watch_black = models.BooleanField(default=False)
    rated = models.BooleanField(default=False)
    rating_done = models.BooleanField(default=False)
    increment = models.PositiveSmallIntegerField(default=0)
    draw_by = models.CharField(max_length=80, blank=True)
    rematch_by = models.CharField(max_length=80, blank=True)
    rematch_room = models.UUIDField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["white", "-created"], name="room_white_recent"),
            models.Index(fields=["black", "-created"], name="room_black_recent"),
        ]


class Profile(models.Model):
    player = models.CharField(max_length=80, primary_key=True)
    code = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    name = models.CharField(max_length=100)
    avatar = models.URLField(max_length=512, blank=True, default="", db_default="")
    lessons = models.JSONField(default=list)
    created = models.DateTimeField(auto_now_add=True)


class Friendship(models.Model):
    sender = models.ForeignKey(
        Profile, on_delete=models.CASCADE, related_name="sent_requests"
    )
    receiver = models.ForeignKey(
        Profile, on_delete=models.CASCADE, related_name="received_requests"
    )
    accepted = models.BooleanField(default=False)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["sender", "receiver"], name="unique_friend_request"
            )
        ]


class Rating(models.Model):
    profile = models.ForeignKey(Profile, on_delete=models.CASCADE)
    category = models.CharField(max_length=12)
    value = models.IntegerField(default=800)
    games = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["profile", "category"], name="unique_rating_category"
            )
        ]
        indexes = [models.Index(fields=["category", "-value"], name="rating_rank_idx")]


class RatingChange(models.Model):
    rating = models.ForeignKey(Rating, on_delete=models.CASCADE)
    room = models.ForeignKey(Room, on_delete=models.CASCADE)
    before = models.IntegerField()
    after = models.IntegerField()
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["rating", "room"], name="unique_rating_change"
            )
        ]


class Medal(models.Model):
    profile = models.ForeignKey(Profile, on_delete=models.CASCADE)
    key = models.CharField(max_length=40)
    earned = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["profile", "key"], name="unique_medal")
        ]


class PuzzleResult(models.Model):
    profile = models.ForeignKey(Profile, on_delete=models.CASCADE)
    puzzle = models.CharField(max_length=30)
    solved = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["profile", "puzzle"], name="unique_puzzle_result"
            )
        ]


class MoveAnalysis(models.Model):
    room = models.ForeignKey(Room, on_delete=models.CASCADE)
    ply = models.PositiveIntegerField()
    data = models.JSONField(default=dict)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["room", "ply"], name="unique_move_analysis")
        ]


class PuzzleRun(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    profile = models.ForeignKey(Profile, on_delete=models.CASCADE)
    mode = models.CharField(max_length=12)
    order = models.JSONField(default=list)
    cursor = models.PositiveIntegerField(default=0)
    score = models.PositiveIntegerField(default=0)
    mistakes = models.PositiveSmallIntegerField(default=0)
    started = models.DateTimeField(auto_now_add=True)
    deadline = models.DateTimeField(null=True)
    finished = models.DateTimeField(null=True)
    duration = models.PositiveSmallIntegerField(default=0)


class LeagueWeek(models.Model):
    profile = models.ForeignKey(Profile, on_delete=models.CASCADE)
    week = models.DateField()
    tier = models.PositiveSmallIntegerField(default=0)
    points = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["profile", "week"], name="unique_league_week"
            )
        ]
        indexes = [
            models.Index(
                fields=["week", "tier", "-points"], name="league_standings_idx"
            )
        ]


class Moderation(models.Model):
    profile = models.OneToOneField(Profile, on_delete=models.CASCADE, primary_key=True)
    blocked = models.BooleanField(default=False)
    updated = models.DateTimeField(auto_now=True)


class AdminAudit(models.Model):
    actor = models.CharField(max_length=80)
    action = models.CharField(max_length=80)
    target = models.CharField(max_length=100)
    reason = models.CharField(max_length=300)
    details = models.JSONField(default=dict)
    created = models.DateTimeField(auto_now_add=True)


class AdminSwitch(models.Model):
    key = models.CharField(max_length=40, primary_key=True)
    enabled = models.BooleanField(default=True)


class PremiumOrder(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    player = models.CharField(max_length=80, db_index=True)
    days = models.PositiveSmallIntegerField()
    stars = models.PositiveIntegerField()
    created = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    charge = models.CharField(max_length=255, null=True, blank=True, unique=True)
    refunded_at = models.DateTimeField(null=True, blank=True)
    checkout_id = models.CharField(max_length=255, blank=True, default="")
