"""Finalize unattended timed matches, even after both clients disconnect."""

from datetime import timedelta

from django.db import connection, transaction
from django.db.models import F, Func, IntegerField
from django.utils import timezone

from .models import Room
from .views import board, tick


def expire_rooms(limit=60):
    length = (
        "jsonb_array_length"
        if connection.vendor == "postgresql"
        else "json_array_length"
    )
    active = Room.objects.filter(result="", seconds__gt=0, started__isnull=False)
    # Read just clock data and the side to move. Recheck the selected rows under
    # lock so that racing moves, resignations and other workers remain safe.
    candidates = active.annotate(
        plies=Func(F("moves"), function=length, output_field=IntegerField())
    )
    now = timezone.now()
    expired = []
    for pk, started, white, black, plies in candidates.values_list(
        "pk", "started", "white_ms", "black_ms", "plies"
    ).iterator(chunk_size=500):
        if started + timedelta(milliseconds=black if plies % 2 else white) <= now:
            expired.append(pk)
            if len(expired) >= limit:
                break
    for pk in expired:
        with transaction.atomic():
            room = (
                active.select_for_update(
                    skip_locked=connection.features.has_select_for_update_skip_locked
                )
                .filter(pk=pk)
                .first()
            )
            if room:
                tick(room, board(room), timezone.now())
