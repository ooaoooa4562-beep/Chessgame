import logging
import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from game import arena, matchmaking

log = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Settle expired clocks and widen matchmaking bands even when clients disconnect."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true")

    def handle(self, *args, **options):
        last_search = -10
        while True:
            try:
                due = arena.sweep()
                if time.monotonic() - last_search >= 3:
                    matchmaking.expand_queue()
                    last_search = time.monotonic()
            except Exception:
                if options["once"]:
                    raise
                log.exception("Clock worker iteration failed")
                due = 0
            finally:
                close_old_connections()
            if options["once"]:
                return
            time.sleep(0.05 if due >= 64 else 1.0)
