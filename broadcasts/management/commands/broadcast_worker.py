import logging
import time
from django.core.management.base import BaseCommand
from django.db import close_old_connections
from broadcasts.service import step, send_report

log = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Process confirmed Telegram announcements from the persistent database queue."

    def handle(self, *args, **options):
        self.stdout.write("Chess broadcast worker ready")
        while True:
            try:
                close_old_connections()
                busy = step() or send_report()
                time.sleep(0.35 if busy else 4)
            except Exception:
                log.exception("Broadcast worker iteration failed")
                time.sleep(10)
