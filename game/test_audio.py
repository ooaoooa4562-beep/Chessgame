"""Server-owned event metadata. No audio selection changes game results."""

from pathlib import Path

import chess
from django.contrib.staticfiles import finders
from django.test import TestCase

from .competition import medals
from .models import Profile
from .play_modes import catalog
from .views import check_type, replay_info


class AudioTests(TestCase):
    def test_static_pack(self):
        for n in range(1, 101):
            with self.subTest(n=n):
                file = finders.find(f"nex/audio/{n:03}.mp3")
                self.assertTrue(file)
                self.assertGreater(Path(file).stat().st_size, 900)

    def test_check_types(self):
        # The bishop vacates the e-file. On b5 it also gives check directly.
        for fen, uci, expected in [
            ("4k3/8/8/8/8/8/4B3/K3R3 w - - 0 1", "e2b5", "double"),
            ("4k3/8/8/8/8/8/4B3/K3R3 w - - 0 1", "e2c4", "discovered"),
            ("4k3/8/8/8/8/8/4B3/K7 w - - 0 1", "e2b5", "direct"),
            ("4k3/8/8/8/8/8/4B3/K7 w - - 0 1", "e2c4", ""),
            ("5k2/8/8/8/8/8/8/4K2R w K - 0 1", "e1g1", "direct"),
        ]:
            with self.subTest(uci=uci, expected=expected):
                b = chess.Board(fen)
                self.assertTrue(b.is_valid())
                move = b.push_uci(uci)
                self.assertEqual(check_type(b, move), expected)

    def test_special_move_metadata(self):
        for line, mover, taken, ep, check in [
            ("e2e4 a7a6 e4e5 d7d5 e5d6", "p", "p", True, ""),
            ("e2e4 e7e5 g1f3 b8c6 f1c4 f8c5 e1g1", "k", "", False, ""),
            ("e2e4 d7d5 e4d5 d8d5", "q", "p", False, ""),
            ("f2f3 e7e5 g2g4 d8h4", "q", "", False, "direct"),
        ]:
            data = replay_info(tuple(line.split()))
            frame = data[1][-1]
            self.assertEqual(
                (
                    frame["mover"],
                    frame["taken"],
                    frame["en_passant"],
                    frame["check_type"],
                ),
                (mover, taken, ep, check),
            )
            self.assertEqual(frame["uci"], line.split()[-1])

    def test_medal_only_new_once(self):
        p = Profile.objects.create(player="guest:audio", name="Guest")
        counts = dict(games=1, wins=1, draws=0, friends=0, puzzles=0, rating=800)
        self.assertTrue(any(x["newly_earned"] for x in medals(p, counts)))
        self.assertFalse(any(x["newly_earned"] for x in medals(p, counts)))

    def test_record_compares_same_challenge(self):
        def post(path, **data):
            return self.client.post(
                "/api/" + path, data, content_type="application/json"
            ).json()

        post("auth")
        for expected in (True, False):
            run = post("challenges/start", mode="survival")
            path = "challenges/" + run["id"]
            move = catalog()[run["item"]["id"]][1]
            j = post(path + "/move", move=move, cursor=0)
            self.assertTrue(j["correct"])
            self.assertEqual(j["record"], expected)
            post(path + "/stop")
