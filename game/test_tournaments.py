from collections import Counter
from itertools import combinations

from django.test import SimpleTestCase, TestCase

from .models import Medal, RatingChange, Room, Tournament
from .testing import Clients, login, post
from .tournaments import pairings


class ScheduleTest(SimpleTestCase):
    def test_berger_pairing_and_colours(self):
        for size in range(2, 17):
            ids = list(range(size))
            rounds = list(pairings(ids))
            pairs = []
            colours = Counter()
            for games in rounds:
                self.assertEqual(len({a for pair in games for a in pair}), 2 * (size // 2))
                for a, b in games:
                    pairs.append(tuple(sorted([a, b])))
                    colours[a] += 1
                    colours[b] -= 1
            self.assertEqual(len(rounds), size if size % 2 else size - 1)
            self.assertListEqual(sorted(pairs), list(combinations(ids, 2)))
            self.assertTrue(all(abs(n) <= 1 for n in colours.values()))


class TournamentTests(Clients, TestCase):
    def create(self, **kwargs):
        event = post(
            self.a, "tournaments", name="Кубок NEX", seconds=300, increment=2, **kwargs
        ).json()
        self.assertTrue(event["owner"])
        return "tournaments/" + event["id"]

    def test_three_players_and_scoring(self):
        path = self.create(capacity=3)
        self.assertEqual(post(self.a, path, action="start").status_code, 409)
        self.assertEqual(post(self.b, path, action="join").status_code, 200)
        self.assertEqual(post(self.c, path, action="join").status_code, 200)
        self.assertEqual(post(self.c, path, action="start").status_code, 403)
        self.assertEqual(post(login(1004), path, action="join").status_code, 409)
        state = post(self.a, path, action="start").json()
        self.assertEqual(state["round"], 1)
        self.assertEqual(len(state["games"]), 1)
        self.assertTrue(Medal.objects.filter(profile_id=self.u, key="tournament").exists())
        players = {self.u: self.a, self.v: self.b, "tg:1003": self.c}
        for i in range(1, 4):
            r = Room.objects.get(result="")
            self.assertEqual((r.round, r.increment), (i, 2))
            game = f"room/{r.pk}"
            if self.u in (r.white, r.black):
                loser = players[r.white if r.black == self.u else r.black]
                post(loser, game + "/resign")
                post(loser, game + "/resign")
            else:
                post(players[r.white], game + "/draw", action="offer")
                post(players[r.black], game + "/draw", action="accept")
        final = self.a.get("/api/" + path).json()
        self.assertEqual(final["status"], "finished")
        self.assertEqual(len(final["games"]), 3)
        self.assertEqual([row["points"] for row in final["standings"]], [2, 0.5, 0.5])
        self.assertEqual([row["place"] for row in final["standings"]], [1, 2, 2])
        self.assertTrue(Medal.objects.filter(profile_id=self.u, key="champion").exists())
        self.assertFalse(RatingChange.objects.exists())
        self.assertEqual(len(self.c.get("/api/tournaments?history=1").json()["items"]), 1)
        self.assertEqual(post(self.a, path, action="cancel").status_code, 409)

    def test_four_players_wait_and_joint_winners(self):
        path = self.create(capacity=4)
        players = {self.u: self.a, self.v: self.b, "tg:1003": self.c, "tg:1004": login(1004)}
        for c in list(players.values())[1:]:
            post(c, path, action="join")
        post(self.a, path, action="start")
        for i in range(1, 4):
            games = list(Room.objects.filter(result=""))
            self.assertEqual(len(games), 2)
            for n, r in enumerate(games):
                self.assertEqual(r.round, i)
                game = f"room/{r.pk}"
                post(players[r.white], game + "/draw", action="offer")
                post(players[r.black], game + "/draw", action="accept")
                if n == 0:
                    self.assertEqual(Tournament.objects.get().round, i)
        final = self.a.get("/api/" + path).json()
        self.assertEqual({row["place"] for row in final["standings"]}, {1})
        self.assertEqual(Medal.objects.filter(key="champion").count(), 4)
        self.assertEqual(Medal.objects.filter(key="podium").count(), 4)
        self.assertEqual(Room.objects.count(), 6)

    def test_registration_friends_only_and_cancellation(self):
        self.assertEqual(post(self.a, "tournaments", name="Кубок", seconds=0).status_code, 400)
        path = self.create(friends_only=True)
        self.assertEqual(self.b.get("/api/tournaments").json()["items"], [])
        self.assertEqual(post(self.b, path, action="join").status_code, 404)
        self.make_friends()
        self.assertEqual(post(self.b, path, action="join").status_code, 200)
        self.assertEqual(post(self.b, path, action="leave").json(), {"left": True})
        self.assertEqual(post(self.a, path, action="cancel").json()["status"], "cancelled")
        self.assertEqual(self.c.get("/api/" + path).status_code, 404)
