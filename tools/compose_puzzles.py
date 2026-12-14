"""Optional offline source of original tactical positions from legal, simulated games.

No engine is used when someone plays a puzzle. Pipe these *candidates* through
the independent exhaustive verifier before adding anything to the course.
"""

import argparse
import collections
import json
import os
import random

import chess
import chess.engine

OPENINGS = [
    "e4 e5 Nf3 Nc6 Bc4 Bc5",
    "e4 e5 Nf3 Nc6 Bb5 a6 Ba4 Nf6 O-O",
    "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 a6",
    "e4 e6 d4 d5 Nc3 Bb4",
    "e4 c6 d4 d5 Nc3 dxe4 Nxe4",
    "d4 Nf6 c4 g6 Nc3 Bg7 e4 d6",
    "d4 d5 c4 e6 Nc3 Nf6 Bg5",
    "e4 e5 f4 exf4 Nf3 g5",
    "e4 d5 exd5 Qxd5 Nc3 Qa5",
    "d4 Nf6 c4 e6 Nc3 Bb4 e3",
    "Nf3 d5 g3 Nf6 Bg2 c6 O-O",
    "d4 d5 Bf4 c5 e3 Nc6",
    "c4 e5 Nc3 Nf6 g3 d5 cxd5 Nxd5",
    "e4 c5 Nc3 Nc6 f4",
    "e4 e5 Nf3 Nc6 d4 exd4 Nxd4",
    "e4 e5 Nc3 Nf6 f4",
    "d4 f5 g3 Nf6 Bg2 g6",
    "e4 d6 d4 Nf6 Nc3 g6",
    "e4 c5 Nf3 Nc6 d4 cxd4 Nxd4 g6",
    "d4 Nf6 c4 g6 Nc3 d5",
    "e4 e5 Nf3 Nf6 Nxe5 d6 Nf3 Nxe4",
    "e4 c5 c3 d5 exd5 Qxd5",
]


def generate(destination, count):
    rng = random.Random(80125)
    found = collections.Counter()
    seen = set()
    with chess.engine.SimpleEngine.popen_uci(
        os.getenv("STOCKFISH_PATH", "/usr/games/stockfish")
    ) as engine:
        engine.configure({"Threads": 1, "Hash": 12})
        for game in range(count):
            b = chess.Board()
            for san in rng.choice(OPENINGS).split():
                b.push_san(san)
            strong = bool(game % 2)
            best = None
            for _ in range(76):
                if b.is_game_over():
                    break
                result = engine.analyse(
                    b, chess.engine.Limit(nodes=4400 if b.turn == strong else 660)
                )
                score = result["score"].relative
                best = result["pv"][0]
                mate = score.mate()
                if mate in (1, 2, 3):
                    line = [m.uci() for m in result["pv"]]
                    if (line[0], mate) not in seen and len(line) >= mate * 2 - 1:
                        seen.add((line[0], mate))
                        found[mate] += 1
                        destination.write(
                            json.dumps({"fen": b.fen(), "mate": mate, "line": line[: 2 * mate - 1]})
                            + "\n"
                        )
                        destination.flush()
                    break
                # Weaken the defender occasionally to introduce tactical opportunities.
                if rng.random() < (0.08 if b.turn == strong else 0.36):
                    moves = list(b.legal_moves)
                    best = rng.choices(
                        moves,
                        weights=[
                            1 + 3 * b.is_capture(m) + 2 * b.gives_check(m) + 4 * b.is_castling(m)
                            for m in moves
                        ],
                    )[0]
                b.push(best)
            if game % 20 == 0:
                print(game, dict(found), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=argparse.FileType("w"))
    parser.add_argument("--count", type=int, default=500)
    args = parser.parse_args()
    generate(args.output, args.count)
