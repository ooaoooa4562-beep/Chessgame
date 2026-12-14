import collections

from django.core.management.base import BaseCommand, CommandError

from game import academy, proof, puzzles, rules


class Command(BaseCommand):
    help = "Verify legal diagrams, solutions and exhaustive mate trees in the published course."

    def handle(self, *args, **kwargs):
        for key, _, _, fen, moves, _ in academy.LESSONS:
            b = rules.position(fen)
            for uci in moves:
                rules.legal(b, uci)
        counts = collections.Counter()
        for key, task in puzzles.catalog().items():
            try:
                proof.verify(task)
            except ValueError as exc:
                raise CommandError(f"Invalid puzzle {key}: {exc}") from exc
            counts[task["mate"]] += 1
        self.stdout.write(
            self.style.SUCCESS(
                f"{len(academy.LESSONS)} lessons, "
                f"{sum(counts.values())} unique puzzles. Mates by length: {dict(counts)}"
            )
        )
