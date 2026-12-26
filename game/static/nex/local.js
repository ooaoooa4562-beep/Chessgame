"use strict";

// The local board never posts positions, scores or artificial ratings to Django.
// Only move notation, clocks and terminal facts are persisted on the device.
const DeviceGame = (() => {
  const key = "chess.device.v3";
  let memory,
    ChessRules,
    live,
    volatile = false;
  const saved = () => {
    if (volatile) return memory;
    try {
      const rows = JSON.parse(localStorage.getItem(key));
      return Array.isArray(rows)
        ? rows.filter((r) => r && typeof r.id === "string" && Array.isArray(r.line))
        : memory || [];
    } catch {
      return memory || [];
    }
  };
  const read = (id) => saved().find((row) => row.id === id);
  function store(row) {
    memory = [row, ...saved().filter((r) => r.id !== row.id)].slice(0, 30);
    try {
      localStorage.setItem(key, JSON.stringify(memory));
      volatile = false;
    } catch {
      if (!volatile) success(tr("Хранение на устройстве недоступно"));
      volatile = true;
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
        m.color === "w" ? m.captured : m.captured.toUpperCase(),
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
  // Match python-chess has_insufficient_material for timeout and resignation.
  function insufficient(b, side) {
    const pieces = b.board().flat().filter(Boolean),
      own = pieces.filter((p) => p.color === side);
    if (own.some((p) => "pqr".includes(p.type))) return false;
    if (own.some((p) => p.type === "n"))
      return own.length <= 2 && !pieces.some((p) => p.color !== side && !"kq".includes(p.type));
    if (!own.some((p) => p.type === "b")) return true;
    const colors = new Set(pieces.filter((p) => p.type === "b").map((p) => b.squareColor(p.square)));
    return colors.size === 1 && !pieces.some((p) => "pn".includes(p.type));
  }
  function drawClaim(game) {
    const b = game.board;
    if (b.isThreefoldRepetition()) return ["threefold_repetition", ""];
    if (b.isDrawByFiftyMoves()) return ["fifty_moves", ""];
    const seen = new Map();
    for (const frame of game.frames) {
      const key = frame.fen.split(" ").slice(0, 4).join(" ");
      seen.set(key, (seen.get(key) || 0) + 1);
    }
    if (+b.fen().split(" ")[4] < 99 && ![...seen.values()].some((n) => n >= 2)) return null;
    for (const m of b.moves({ verbose: true })) {
      const parts = m.after.split(" ");
      if (seen.get(parts.slice(0, 4).join(" ")) >= 2) return ["threefold_repetition", m.lan];
      if (+parts[4] >= 100 && !m.san.endsWith("#")) return ["fifty_moves", m.lan];
    }
    return null;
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
          finish(insufficient(b, opponent) ? "1/2-1/2" : opponent === "w" ? "1-0" : "0-1", "timeout");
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
            (f) => f.fen.split(" ").slice(0, 4).join(" ") === b.fen().split(" ").slice(0, 4).join(" "),
          ).length >= 5
        )
          finish("1/2-1/2", "fivefold_repetition");
      } else if (!r.result && verb === "resign")
        finish(
          insufficient(b, b.turn() === "w" ? "b" : "w") ? "1/2-1/2" : b.turn() === "w" ? "0-1" : "1-0",
          "resign",
        );
      else if (!r.result && verb === "claim-draw") {
        const claim = drawClaim(game);
        if (!claim || claim[1] !== (data?.move || "")) throw Error(tr("Нет основания требовать ничью"));
        finish("1/2-1/2", claim[0]);
      }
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
        r.seconds ? r.seconds + "+" + r.increment : "-",
      );
      return { pgn: b.pgn(), frames: game.frames };
    }
    if (verb === "analysis") return { items: [] };
    const moves = r.result ? [] : b.moves({ verbose: true });
    const claim = !r.result && drawClaim(game);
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
      claim_draw: !!claim,
      claim_move: claim?.[1] || "",
      duration_ms: (r.end || lastTime) - r.started,
      rematch_room: r.rematch_room || "",
      rated: false,
    };
  }
  async function handle(path, data) {
    if (!ChessRules) {
      try {
        ChessRules = (await import("./chess.js?v=4")).Chess;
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
    try {
      GameAudio.response(path, data, j);
    } catch (e) {
      console.warn("Audio event", e.name);
    }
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
