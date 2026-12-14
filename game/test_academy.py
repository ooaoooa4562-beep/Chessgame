from collections import Counter

import chess
from django.test import SimpleTestCase, TestCase

from . import academy, puzzles, rewards
from .models import Medal, Profile
from .testing import Clients, post


class CourseTest(SimpleTestCase):
    def test_complete_catalog(self):
        all_tasks = puzzles.catalog()
        self.assertGreaterEqual(len(all_tasks), 100)
        self.assertEqual(len(all_tasks), len({t["fen"] for t in all_tasks.values()}))
        counts = Counter()
        for key, p in all_tasks.items():
            b = chess.Board(p["fen"])
            self.assertTrue(b.is_valid(), key)
            self.assertEqual(len(p["line"]), p["mate"] * 2 - 1)
            counts[p["mate"]] += 1
            for uci in p["line"]:
                b.push_uci(uci)
            self.assertTrue(b.is_checkmate(), key)
        self.assertEqual(set(counts), {1, 2, 3})
        self.assertEqual(len(academy.CATEGORIES), len(academy.LESSONS))
        self.assertGreaterEqual(len(rewards.TITLES), 40)
        self.assertEqual(len(rewards.TITLES), len(rewards.AWARDS))


class AcademyTest(Clients, TestCase):
    def test_daily_does_not_leak_solution(self):
        today = self.a.get("/api/puzzles/daily").json()
        self.assertEqual(today["id"], self.b.get("/api/puzzles").json()["daily"])
        self.assertNotIn("line", today)
        self.assertNotIn("solution", today)
        self.assertEqual(self.a.get("/api/puzzles/missing").status_code, 404)

    def test_puzzle_wrong_move_resume_and_permanent_credit(self):
        key, p = next((k, t) for k, t in puzzles.catalog().items() if t["mate"] == 3)
        path = "puzzles/" + key
        url = path + "/move"
        page = self.a.get("/api/" + path).json()
        wrong = next(m for m in page["legal"] if m != p["line"][0])
        hint = post(self.a, url, action="hint", ply=0).json()
        self.assertEqual(hint["square"], p["line"][0][:2])
        self.assertEqual(post(self.a, url, move="0000", ply=0).status_code, 400)
        miss = post(self.a, url, move=wrong, ply=0).json()
        self.assertFalse(miss["correct"])
        self.assertEqual(miss["fen"], p["fen"])
        self.assertTrue(miss["message"])
        for _ in range(2):
            for ply in (0, 2, 4):
                r = post(self.a, url, move=p["line"][ply], ply=ply).json()
                self.assertTrue(r["correct"])
                self.assertEqual(self.a.get("/api/" + path).json()["fen"], r["fen"])
                self.assertEqual(post(self.a, url, move=p["line"][ply], ply=ply).status_code, 409)
            self.assertTrue(r["done"])
            self.assertTrue(r["solved"])
            self.assertTrue(post(self.a, url, action="reset").json()["solved"])
        self.assertEqual(Profile.objects.get(pk=self.u).stats["solved"], 1)
        self.assertFalse(self.b.get("/api/" + path).json()["solved"])
        self.assertEqual(Medal.objects.filter(profile_id=self.u).count(), 2)

    def test_all_lessons(self):
        items = self.a.get("/api/lessons").json()["items"]
        self.assertEqual(len(items), len(academy.LESSONS))
        self.assertFalse(post(self.a, "lessons/pawn/move", move="e2e3").json()["correct"])
        for row in academy.LESSONS:
            self.assertTrue(
                post(self.a, "lessons/" + row[0] + "/move", move=row[4][0]).json()["correct"]
            )
        self.assertTrue(Medal.objects.filter(profile_id=self.u, key="graduate").exists())
