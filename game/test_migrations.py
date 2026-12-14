from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.utils import timezone


class LegacyDataTest(TransactionTestCase):
    def test_preserve_v12(self):
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        self.addCleanup(lambda: MigrationExecutor(connection).migrate(latest))
        old = [("game", "0002_social")]
        executor.migrate(old)
        apps = executor.loader.project_state(old).apps
        Player = apps.get_model("game", "Profile")
        Room = apps.get_model("game", "Room")
        p = Player.objects.create(
            player="tg:111",
            name="Саша",
            lessons=[
                "pawn",
                "knight",
                "bishop",
                "rook",
                "queen",
                "king",
                "capture",
                "castle",
                "mate",
            ],
        )
        q = Player.objects.create(player="tg:222", name="Саша")
        apps.get_model("game", "Friendship").objects.create(sender=p, receiver=q, accepted=True)
        game = {
            "white": q.pk,
            "black": p.pk,
            "white_name": q.name,
            "black_name": p.name,
            "mode": "friend",
        }
        history = Room.objects.create(**game, result="0-1", moves=["f2f3", "e7e5", "g2g4", "d8h4"])
        live = Room.objects.create(**game, moves=["d2d4"], started=timezone.now(), black_ms=42000)
        executor = MigrationExecutor(connection)
        executor.migrate(latest)
        from .models import Medal, Profile, RatingChange
        from .models import Room as CurrentRoom

        player = Profile.objects.get(pk=p.pk)
        self.assertEqual(player.code, p.code)
        self.assertEqual(player.lessons, p.lessons)
        self.assertNotEqual(player.handle, Profile.objects.get(pk=q.pk).handle)
        self.assertEqual(player.stats["mates"], 1)
        self.assertSetEqual(
            set(Medal.objects.filter(profile=player).values_list("key", flat=True)),
            {"first_game", "first_win", "first_mate", "student", "friend"},
        )
        self.assertEqual(CurrentRoom.objects.get(pk=history.pk).moves, history.moves)
        self.assertEqual(CurrentRoom.objects.get(pk=history.pk).result, "0-1")
        restored = CurrentRoom.objects.get(pk=live.pk)
        self.assertEqual((restored.deadline - live.started).total_seconds(), 42)
        self.assertEqual(restored.black_ms, 42000)
        self.assertFalse(RatingChange.objects.exists())
