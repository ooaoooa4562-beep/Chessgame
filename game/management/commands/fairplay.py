from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from game.models import Report


class Command(BaseCommand):
    help = (
        "List pending player reports or record a human assessment. Never changes rating or access."
    )

    def add_arguments(self, parser):
        parser.add_argument("--id", type=int)
        parser.add_argument("--decision", choices=("dismissed", "escalated"))
        parser.add_argument("--note", default="")

    def handle(self, *args, **options):
        query = Report.objects.filter(status="pending")
        if options["id"]:
            query = query.filter(pk=options["id"])
        if options["decision"]:
            note = options["note"].strip()
            if not options["id"] or not 1 <= len(note) <= 600:
                raise CommandError("Specify one --id and a review --note (1 to 600 characters).")
            if not query.update(status=options["decision"], reviewed=timezone.now(), note=note):
                raise CommandError("No open case with this id.")
            self.stdout.write("Assessment recorded.")
            return
        for r in query.select_related("target", "room").order_by("created")[:100]:
            self.stdout.write(
                f"{r.pk} | {r.created} | {r.room_id} | @{r.target.handle} | "
                f"{r.reason} | {r.evidence!r} | {r.details!r}"
            )
            if options["id"]:
                self.stdout.write(f"Moves: {r.room.moves!r}\nTiming in ms: {r.room.durations!r}")
