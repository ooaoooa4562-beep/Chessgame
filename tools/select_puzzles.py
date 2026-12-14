"""Run as python -m tools.select_puzzles candidates.jsonl output.json."""

import argparse
import json
from collections import Counter

import chess

from game.proof import verify


def select(lines, limits):
    used = set()
    counts = Counter()
    results = []
    seen = set()
    for n in (3, 2, 1):
        for offset in range(3):
            for source in lines:
                if counts[n] >= limits[n]:
                    break
                if source["fen"] in used or source["mate"] - offset != n:
                    continue
                board = chess.Board(source["fen"])
                if len(source["line"]) < 2 * offset + 1:
                    continue
                for m in source["line"][: 2 * offset]:
                    board.push_uci(m)
                line = source["line"][2 * offset :]
                if (n, line[0]) in seen:
                    continue
                puzzle = {"fen": board.fen(), "mate": n, "line": line}
                try:
                    verify(puzzle)
                except ValueError:
                    continue
                seen.add((n, line[0]))
                used.add(source["fen"])
                counts[n] += 1
                print(n, counts[n], line, flush=True)
                results.append(puzzle)
    return sorted(results, key=lambda p: p["mate"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("input", type=argparse.FileType("r"))
    parser.add_argument("output", type=argparse.FileType("w"))
    args = parser.parse_args()
    puzzles = select([json.loads(line) for line in args.input], {1: 50, 2: 50, 3: 30})
    args.output.write("[\n" + ",\n".join("  " + json.dumps(p) for p in puzzles) + "\n]\n")
