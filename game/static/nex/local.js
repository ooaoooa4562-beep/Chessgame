"use strict";

// The local board never posts positions, scores or artificial ratings to Django.
// Only move notation, clocks and terminal facts are persisted on the device.
const DeviceGame = (() => {
  const key = "chess.device.v3";
  let memory, ChessRules, live;
  const saved = () => {
    try {
      return JSON.parse(localStorage.getItem(key)) || memory || [];
    } catch {
      return memory || [];
    }
  };
  const read = (id) => saved().find((row) => row.id === id);
  function store(row) {
    memory = [row, ...saved().filter((r) => r.id !== row.id)].slice(0, 30);
    try {
      localStorage.setItem(key, JSON.stringify(memory));
    } catch {
      success("Хранение на устройстве недоступно");
    }
  }
  const isDevice = (id) => !!id?.startsWith("device-");
  function history() {
    return saved().map((r) => ({
      id: r.id,
      white: tr("Белые"),
      black: tr("Чёрные"),
      mode: "local",
      result: r.result,
      plies: r.line.length,
    }));
  }
  function make({ seconds, increment }) {
    const r = {
      id: "device-" + Date.now().toString(36),
      line: [],
      seconds,
      increment,
      white_ms: seconds * 1000,
      black_ms: seconds * 1000,
      started: Date.now(),
      stamp: Date.now(),
      result: "",
      ending: "",
    };
    store(r);
    return r;
  }
  function restore(r) {
    if (live?.id === r.id && live.line === r.line.join(" ")) return live;
    const board = new ChessRules(),
      frames = [{ fen: board.fen(), san: tr("Старт") }],
      taken = { white: [], black: [] };
    const game = { board, frames, taken, san: [], id: r.id, line: "" };
    for (const uci of r.line) push(game, uci);
    live = game;
    return game;
  }
  function push(g, uci) {
    const m = g.board.move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] });
    if (m.captured)
      g.taken[m.color === "w" ? "white" : "black"].push(
        m.color === "w" ? m.captured : m.captured.toUpperCase()
      );
    g.san.push(m.san);
    const paths = [uci.slice(0, 4)];
    if (m.flags.includes("k")) paths.push(m.color === "w" ? "h1f1" : "h8f8");
    if (m.flags.includes("q")) paths.push(m.color === "w" ? "a1d1" : "a8d8");
    g.frames.push({
      uci,
      paths,
      san: m.san,
      fen: g.board.fen(),
      ply: g.san.length,
      mover: m.piece,
      taken: m.captured || "",
      en_passant: m.flags.includes("e"),
    });
    g.line += (g.line ? " " : "") + uci;
  }
  function snapshot(r, verb, data) {
    const game = restore(r),
      b = game.board;
    const clock = () => (b.turn() === "w" ? "white_ms" : "black_ms");
    const lastTime = Math.max(Date.now(), r.stamp);
    const finish = (result, ending) => {
      r.result = result;
      r.ending = ending;
      r.end = lastTime;
    };
    if (!r.result) {
      if (r.seconds) {
        r[clock()] = Math.max(0, r[clock()] - (lastTime - r.stamp));
        if (!r[clock()]) {
          const opponent = b.turn() === "w" ? "b" : "w";
          const bareKing = b
            .board()
            .flat()
            .every((p) => !p || p.color !== opponent || p.type === "k");
          finish(bareKing ? "1/2-1/2" : opponent === "w" ? "1-0" : "0-1", "timeout");
        }
      }
      r.stamp = lastTime;
      if (!r.result && verb === "move") {
        if (data.ply !== r.line.length) throw Error(tr("Позиция изменилась"));
        const moving = clock();
        push(game, data.move);
        r.line.push(data.move);
        if (r.seconds) r[moving] += r.increment * 1000;
        if (b.isCheckmate()) finish(b.turn() === "w" ? "0-1" : "1-0", "checkmate");
        else if (b.isStalemate()) finish("1/2-1/2", "stalemate");
        else if (b.isInsufficientMaterial()) finish("1/2-1/2", "insufficient_material");
        else if (Number(b.fen().split(" ")[4]) >= 150) finish("1/2-1/2", "seventyfive_moves");
        else if (
          b.isThreefoldRepetition() &&
          game.frames.filter(
            (f) => f.fen.split(" ").slice(0, 4).join(" ") === b.fen().split(" ").slice(0, 4).join(" ")
          ).length >= 5
        )
          finish("1/2-1/2", "fivefold_repetition");
      } else if (!r.result && verb === "resign") finish(b.turn() === "w" ? "0-1" : "1-0", "resign");
      else if (!r.result && verb === "claim-draw" && (b.isThreefoldRepetition() || b.isDrawByFiftyMoves()))
        finish("1/2-1/2", b.isThreefoldRepetition() ? "threefold_repetition" : "fifty_moves");
      store(r);
    }
    if (verb === "replay") {
      b.header(
        "Event",
        "Chess",
        "Site",
        "Local",
        "Date",
        new Date(r.started).toISOString().slice(0, 10).replaceAll("-", "."),
        "Result",
        r.result || "*",
        "White",
        "White",
        "Black",
        "Black",
        "TimeControl",
        r.seconds ? r.seconds + "+" + r.increment : "-"
      );
      return { pgn: b.pgn(), frames: game.frames };
    }
    if (verb === "analysis") return { items: [] };
    const moves = r.result ? [] : b.moves({ verbose: true });
    return {
      ...r,
      device: true,
      mode: "local",
      white: tr("Белые"),
      black: tr("Чёрные"),
      color: "white",
      turn: b.turn() === "w" ? "white" : "black",
      waiting: false,
      check: b.inCheck(),
      can_move: !r.result,
      legal: moves.map((m) => m.lan),
      captures: moves.filter((m) => m.captured).map((m) => m.lan),
      captured: game.taken,
      fen: b.fen(),
      moves: game.san.slice(),
      last: r.line.at(-1) || "",
      frames: game.frames.slice(-2),
      claim_draw: !r.result && (b.isThreefoldRepetition() || b.isDrawByFiftyMoves()),
      duration_ms: (r.end || lastTime) - r.started,
      rematch_room: r.rematch_room || "",
      rated: false,
    };
  }
  async function handle(path, data) {
    if (!ChessRules) {
      try {
        ChessRules = (await import("./chess.js?v=3")).Chess;
      } catch {
        throw Error(tr("Загрузи игру один раз с интернетом"));
      }
    }
    const [, id, verb] = path.split("/");
    const r = path === "new" ? make(data) : read(id);
    if (!r) throw Error(tr("Партия не найдена"));
    if (verb === "rematch" && r.result && !r.rematch_room) {
      r.rematch_room = make(r).id;
      store(r);
    }
    const j = snapshot(r, verb, data);
    GameAudio.response(path, data, j);
    return j;
  }
  function refresh() {
    const active = saved().find((g) => !g.result);
    $("resumeDevice").hidden = !active;
    if (active)
      $("resumeDevice").onclick = () =>
        action(async () => {
          accept(await handle("room/" + active.id));
          page("game");
        });
  }
  return { handle, history, isDevice, refresh };
})();
