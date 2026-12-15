from datetime import timedelta
from pathlib import Path
from unittest import skipUnless
from unittest.mock import patch

import chess
from django.conf import settings
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from . import evaluation, notation, rules, studies
from .api import Problem
from .models import RatingChange, Report, Room, Study
from .testing import Clients, post

PGN = '[White "Аня"]\n[Black "Никита"]\n\n1. f3 {Ослабление} e5 2. g4 Qh4# 0-1'


class Classification(SimpleTestCase):
    def test_thresholds_and_perspective(self):
        b = chess.Board()
        m = rules.legal(b, "e2e4")

        def tag(pre, post, best=False, gap=0):
            before = {"cp": pre, "lines": [{"move": "e2e4" if best else "d2d4"}, {"cp": pre - gap}]}
            return evaluation.classify(b, m, before, {"cp": post})["class"]

        self.assertEqual(tag(0, -15), "Excellent")
        self.assertEqual(tag(0, -30), "Good")
        self.assertEqual(tag(0, -60), "Inaccuracy")
        self.assertEqual(tag(0, -140), "Mistake")
        self.assertEqual(tag(0, -300), "Blunder")
        self.assertEqual(tag(400, 0), "Missed")
        self.assertEqual(tag(0, 0, True), "Best")
        self.assertEqual(tag(0, 0, True, 200), "Great")
        b = rules.position("6k1/5ppp/6p1/8/8/8/8/3Q2K1 w - - 0 1")
        m = rules.legal(b, "d1h5")
        self.assertTrue(evaluation.sacrifice(b, m))
        self.assertEqual(
            evaluation.classify(
                b, m, {"cp": 300, "lines": [{"move": "d1h5"}, {"cp": 0}]}, {"cp": 250}
            )["class"],
            "Brilliant",
        )
        b = chess.Board()
        b.push_uci("e2e4")
        m = rules.legal(b, "e7e5")
        self.assertEqual(tag(0, 300), "Blunder")

    def test_invalid_pgn(self):
        for pgn in [
            "no game",
            "1. e5",
            "1. e4 garbage",
            "1. e4 e5 2. --",
            PGN + "\n\n" + PGN,
            '[Variant "Atomic"]\n\n1. e4',
        ]:
            with self.assertRaises(Problem, msg=pgn):
                notation.from_pgn(pgn)


class StudyTests(Clients, TestCase):
    def test_pgn_export_import_and_permissions(self):
        code = self.pair()
        path = "room/" + code
        self.assertEqual(self.a.get("/api/" + path + "/pgn").status_code, 409)
        for i, m in enumerate(("f2f3", "e7e5", "g2g4", "d8h4")):
            post(self.a if i % 2 == 0 else self.b, path + "/move", move=m, ply=i)
        self.assertEqual(self.c.get("/api/" + path + "/pgn").status_code, 404)
        pgn = self.a.get("/api/" + path + "/pgn").content.decode()
        self.assertIn("Qh4#", pgn)
        imported = post(self.a, "studies", pgn=pgn)
        self.assertEqual(imported.status_code, 200, imported.content)
        self.assertEqual(imported.json()["frames"][-1]["uci"], "d8h4")
        s = post(self.a, "studies", room=code).json()
        self.assertEqual(post(self.a, "studies", room=code).json()["id"], s["id"])
        self.assertEqual(self.b.get("/api/studies/" + s["id"]).status_code, 404)
        self.assertEqual(post(self.b, "studies/" + s["id"] + "/analyse").status_code, 404)
        self.assertEqual(RatingChange.objects.count(), 2)

    def test_fen_variants_and_branch(self):
        for fen in ("9/8/8/8", "8/8/8/8/8/8/8/8 w - - 0 1"):
            self.assertEqual(post(self.a, "studies", fen=fen).status_code, 400)
        fen = "4k3/8/8/8/8/8/8/1R1K2R1 w GB - 0 1"
        study = post(self.a, "studies", fen=fen, chess960=True).json()
        path = "studies/" + study["id"]
        self.assertIn("d1g1", self.a.get("/api/" + path + "?ply=0").json()["legal"])
        self.assertEqual(post(self.a, path + "/move", move="a1a2", ply=0).status_code, 400)
        s = post(self.a, path + "/move", move="d1g1", ply=0).json()
        self.assertEqual(s["frames"][0]["san"], "O-O")
        pgn = self.a.get("/api/" + path + "/pgn").content.decode()
        self.assertIn("Chess960", pgn)
        imported = post(self.a, "studies", pgn=pgn).json()
        self.assertEqual(imported["frames"], s["frames"])
        branch = post(self.a, path + "/move", move="d1b1", ply=0).json()
        self.assertNotEqual(branch["id"], s["id"])
        self.assertEqual(len(self.a.get("/api/studies").json()["items"]), 3)
        self.assertFalse(Room.objects.exists())

    def test_imported_game_is_immutable_including_last_position(self):
        pgn = '[White "Mira"]\n[Black "Alex"]\n\n1. e4 e5 *'
        data = post(self.a, "studies", pgn=pgn).json()
        path = "studies/" + data["id"]
        branch = post(self.a, path + "/move", move="g1f3", ply=2).json()
        self.assertNotEqual(branch["id"], data["id"])
        self.assertEqual(len(branch["frames"]), 3)
        self.assertEqual(self.a.get("/api/" + path).json()["frames"], data["frames"])
        original = self.a.get("/api/" + path + "/pgn").content.decode()
        self.assertIn('[White "Mira"]', original)
        self.assertNotIn("Nf3", original)

    def test_rated_game_interlock_and_stopped_job(self):
        s = post(self.a, "studies", pgn=PGN).json()
        path = "studies/" + s["id"] + "/analyse"
        self.assertEqual(post(self.a, path).json()["status"], "queued")
        self.assertEqual(post(self.a, "new", mode="match", rated=True).status_code, 409)
        job = studies.claim()
        self.assertEqual(post(self.a, path, action="stop").json()["status"], "stopping")
        self.assertEqual(post(self.a, "new", mode="match", rated=True).status_code, 409)
        studies.checkpoint(job, "ready")
        self.assertEqual(Study.objects.get().status, "stopped")
        code = self.pair()
        self.assertEqual(post(self.a, "studies", room=code).status_code, 409)
        self.assertEqual(post(self.a, "studies", pgn=PGN).status_code, 409)
        self.assertEqual(post(self.a, path).status_code, 409)
        self.assertEqual(self.a.get("/api/studies/" + s["id"]).status_code, 409)

    def test_stale_job_can_be_reclaimed(self):
        s = post(self.a, "studies", pgn=PGN).json()
        post(self.a, "studies/" + s["id"] + "/analyse")
        old = studies.claim()
        Study.objects.update(updated=timezone.now() - timedelta(minutes=3))
        new = studies.claim()
        studies.checkpoint(old, "failed")
        self.assertEqual(Study.objects.get().status, "running")
        studies.checkpoint(new, "queued")
        self.assertEqual(Study.objects.get().status, "queued")

    def test_human_review_records_a_note_only(self):
        code = self.pair()
        post(self.a, "room/" + code + "/report", reason="other", details="Проверить")
        report = Report.objects.get()
        call_command("fairplay", id=report.pk, decision="escalated", note="Начата ручная проверка")
        report.refresh_from_db()
        self.assertEqual(report.status, "escalated")
        self.assertFalse(Room.objects.get().result)
        self.assertEqual(self.b.get("/api/profile").status_code, 200)


@skipUnless(Path(settings.STOCKFISH_PATH).is_file(), "Stockfish not installed")
@override_settings(ANALYSIS_MS=45)
class RealStockfish(Clients, TransactionTestCase):
    def test_real_multipv_mate_and_resume(self):
        s = post(self.a, "studies", pgn=PGN).json()
        path = "studies/" + s["id"]
        post(self.a, path + "/analyse")
        with patch("game.studies.BATCH", 2):
            self.assertTrue(studies.work())
        self.assertEqual(Study.objects.get().status, "queued")
        self.assertEqual(len(Study.objects.get().positions), 2)
        self.assertTrue(studies.work())
        self.assertFalse(studies.work())
        result = self.a.get("/api/" + path).json()
        self.assertEqual(result["status"], "ready")
        self.assertEqual(len(result["positions"]), 5)
        self.assertEqual(len(result["tags"]), 4)
        self.assertEqual(result["positions"][-1]["cp"], -10000)
        self.assertEqual(result["positions"][-2]["lines"][0]["move"], "d8h4")
        self.assertEqual(len(result["positions"][0]["lines"]), 3)
        self.assertGreater(result["positions"][0]["depth"], 0)
        self.assertIn(result["tags"][-1]["class"], ["Best", "Great"])
        self.assertTrue(all(0 <= x <= 100 for x in result["accuracy"].values()))
