"""PGN main lines for standard chess and Chess960. Imported results never enter Room."""

import io
import re

import chess
import chess.pgn
from django.http import HttpResponse

from . import rules
from .api import Problem, need

MAX_PLIES = 600


class Reader(chess.pgn.GameBuilder):
    def handle_error(self, error):
        raise error  # do not log raw user input, and never accept a partial line


def from_pgn(text):
    try:
        stream = io.StringIO(text)
        game = chess.pgn.read_game(stream, Visitor=Reader)
        need(game and not stream.read().strip(), "Загрузите одну партию PGN")
        variant = game.headers.get("Variant", "Standard").lower()
        need(
            variant in ("standard", "chess", "chess960", "fischerandom", "fischerrandom"),
            "Поддерживаются обычные шахматы и Chess960",
        )
        b = game.board()
        need(type(b) is chess.Board and b.is_valid(), "Проверьте начальную позицию")
        start = b.shredder_fen() if b.chess960 else b.fen()
        rules.position(start, b.chess960)
        moves = []
        for m in game.mainline_moves():
            need(len(moves) < MAX_PLIES, "В файле слишком много ходов")
            need(not b.is_game_over(), "В PGN есть ходы после завершения партии")
            m = rules.legal(b, m.uci())
            moves.append(m.uci())
            b.push(m)
        need(moves or "FEN" in game.headers, "В PGN нет ходов или позиции FEN")
        # python-chess intentionally skips some malformed tokens. In this importer
        # reject leftover words instead of silently returning a truncated game.
        body = re.sub(r"(?m)^\s*\[[^\n]*\]\s*$", " ", text)
        body = re.sub(r"\{[^}]*\}|;[^\n]*|(?m:^%[^\n]*)", " ", body)
        body = re.sub(r"\d+\.+|\$\d+|[()!?+#]|\.{2,3}", " ", body)
        tokens = re.compile(
            r"(?:[KQRBN]?[a-h]?[1-8]?[-x]?[a-h][1-8](?:=?[QRBN])?|[O0]-[O0](?:-[O0])?|1-0|0-1|1/2-1/2|\*)"
        )
        need(
            all(tokens.fullmatch(token) for token in body.split()),
            "Не распознана запись хода в PGN",
        )
        names = " — ".join(str(game.headers.get(k, "?"))[:48] for k in ("White", "Black"))
        return {
            "start_fen": start,
            "chess960": b.chess960,
            "moves": moves,
            # Metadata is private to this study, never used for a result or Elo.
            "pgn_headers": {
                key: escaped(str(game.headers[key])[:160])
                for key in ("Event", "Site", "Date", "Round", "White", "Black",
                            "Result", "WhiteElo", "BlackElo", "TimeControl", "ECO", "Opening")
                if key in game.headers and (key != "Result" or game.headers[key] in
                                            ("*", "1-0", "0-1", "1/2-1/2"))
            },
            "title": names if names != "? — ?" else "Импорт PGN",
        }
    except (
        ValueError,
        TypeError,
        IndexError,
        KeyError,
        RecursionError,
        OverflowError,
        AssertionError,
    ):
        raise Problem("Проверьте формат PGN и легальность ходов") from None


def escaped(text):
    return re.sub(r'[\x00-\x1f"\\]', " ", text).strip() or "?"


def export(source, *, room=False):
    board, _ = rules.replay(source)
    game = chess.pgn.Game.from_board(board)
    game.headers["Event"] = "NEX Chess" if room else escaped(source.title)
    game.headers["Date"] = source.created.strftime("%Y.%m.%d")
    if room:
        game.headers.update(
            White=escaped(source.white_name),
            Black=escaped(source.black_name),
            Result=source.result or "*",
            TimeControl=f"{source.seconds}+{source.increment}" if source.seconds else "-",
            Round=str(source.round or "-"),
        )
        if source.rated:
            game.headers.update(
                WhiteElo=str(source.white_rating), BlackElo=str(source.black_rating)
            )
    elif source.pgn_headers is not None:
        game.headers.update(source.pgn_headers)
    if source.chess960:
        game.headers["Variant"] = "Chess960"
        game.headers["SetUp"] = "1"
        game.headers["FEN"] = board.root().shredder_fen()
    return HttpResponse(
        str(game) + "\n",
        content_type="application/x-chess-pgn; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="nex-{source.pk}.pgn"'},
    )
