import logging
import time
from concurrent.futures import ThreadPoolExecutor

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import close_old_connections
from django.utils import timezone

from game import arena, matchmaking, studies
from game.models import Room
from game.security import cached

log = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Settle clocks, pair queued players and advance bounded batches of Stockfish analysis."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true")

    def handle(self, *args, **options):
        if options["once"]:
            arena.sweep()
            matchmaking.expand_queue()
            studies.work()
            return
        # A separate thread keeps slow UCI processes off the clock scheduler.
        with ThreadPoolExecutor(max_workers=1) as pool:
            self.loop(pool)

    def loop(self, pool):
        next_clock = next_search = next_analysis = 0
        future = None
        previous = {}
        while True:
            delay = 0.5
            try:
                now = time.monotonic()
                wake = cached("get_many", ["wake:queue", "wake:analysis", "wake:clocks"])
                if wake.get("wake:queue") != previous.get("wake:queue"):
                    next_search = next_clock = 0
                if wake.get("wake:analysis") != previous.get("wake:analysis"):
                    next_analysis = 0
                if wake.get("wake:clocks") != previous.get("wake:clocks"):
                    next_clock = 0
                previous = wake
                # No idle queries every second on serverless PostgreSQL. Periodic
                # recovery also works when Redis or this process restarts.
                recovery = 180 if settings.REDIS_URL else 2
                if now >= next_clock:
                    due = arena.sweep()
                    nearest = (
                        Room.objects.filter(result="", deadline__isnull=False)
                        .order_by("deadline")
                        .values_list("deadline", flat=True)
                        .first()
                    )
                    remaining = (nearest - timezone.now()).total_seconds() if nearest else recovery
                    next_clock = now + max(0, min(remaining, recovery))
                    if due >= 64:
                        delay = 0.05
                if now >= next_search:
                    paired = matchmaking.expand_queue()
                    queued = Room.objects.filter(mode="match", result="", black="").exists()
                    next_search = now + (1 if paired else 3 if queued else recovery)
                if future and future.done():
                    done, future = future, None
                    if done.result():
                        next_analysis = 0
                if not future and now >= next_analysis:
                    next_analysis = now + recovery
                    future = pool.submit(studies.work)
            except Exception:
                log.exception("Worker iteration failed")
                delay = 2
            finally:
                close_old_connections()
            time.sleep(delay)
