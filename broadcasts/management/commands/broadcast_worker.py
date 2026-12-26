import logging
import time
from django.core.management.base import BaseCommand
from django.db import close_old_connections
from django.db.models import Q
from broadcasts.models import Campaign, Delivery
from broadcasts.service import step, send_report
from game.deadlines import expire_rooms

log = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Process confirmed Telegram announcements from the persistent database queue."

    def handle(self, *args, **options):
        self.stdout.write("Chess broadcast worker ready")
        sweep_at = 0
        while True:
            try:
                close_old_connections()
                if time.monotonic() >= sweep_at:
                    sweep_at = time.monotonic() + 15
                    try:
                        expire_rooms()
                    except Exception:
                        log.exception("Clock sweep failed")
                # Avoid writing or taking row locks when there is no queue.
                queued = Campaign.objects.filter(
                    Q(status="queued") | Q(status="done", report_pending=True)
                ).exists() or Delivery.objects.filter(status="sending").exists()
                busy = queued and (step() or send_report())
                time.sleep(0.35 if busy else 4)
            except Exception:
                log.exception("Broadcast worker iteration failed")
                time.sleep(10)
