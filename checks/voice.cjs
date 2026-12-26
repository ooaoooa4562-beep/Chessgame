"use strict";
const { test } = require("node:test");
const assert = require("node:assert/strict");
const L = require("../game/static/nex/voice-lines.js");
const Q = require("../game/static/nex/voice-queue.js");
const { LEX, RU } = require("../game/static/nex/languages.js");

for (const lang of L.languages)
  test(lang + " offline vocabulary, legal move forms and style rotation", () => {
    const words = L.catalog(lang, LEX, RU),
      pick = Q.rotation();
    for (const [group, options] of Object.entries(L.variants)) {
      const lines = Array.from({ length: 10 }, () => L.local(lang, pick(group, 3, options)));
      assert.equal(new Set(lines).size, 10);
      assert.equal(lines[0], L.local(lang, options[6]));
    }
    for (const [uci, mover, taken, ep] of [
      ["e1g1", "k"],
      ["e8c8", "k"],
      ["e5d6", "p", "p", true],
      ["f1c4", "b"],
      ["a7b8q", "p", "r"],
      ["b2b1n", "p"],
      ["e2e4", "p"],
      ["g8f6", "n"],
      ["a7a8b", "p"],
      ["a2a1r", "p"],
      ["e1e2", "k", "q"],
    ]) {
      for (const ply of [1, 2]) {
        const parts = L.move(lang, { uci, mover, taken, en_passant: ep, ply });
        assert.ok(
          parts.every((x) => words[x] && !x.includes("undefined")),
          parts.join(" "),
        );
        if (ep) assert.ok(parts.includes(L.t(lang, "ep")));
        if (uci === "e8c8") assert.equal(parts[0], L.t(lang, "long"));
      }
    }
    assert.equal(L.outcome(lang, { result: "1/2-1/2", ending: "stalemate" })[0], L.t(lang, "stalemate"));
    assert.equal(L.outcome(lang, { result: "0-1", ending: "timeout" })[0], L.t(lang, "timeout"));
  });
test("material only, never live competitive suggestions", () => {
  const before = "4k2r/8/8/8/8/8/8/R3K3",
    fen = "4k2R/8/8/8/8/8/8/4K3";
  const f = { taken: "r" };
  for (const mode of ["match", "friend"]) assert.equal(L.observation(before, { mode, fen }, f), "");
  assert.equal(L.observation(before, { mode: "bot", rated: true, fen }, f), "");
  assert.equal(L.observation(before, { mode: "local", fen }, f), "leadW");
});
test("summary uses all SAN moves and only analyzed plies", () => {
  const s = { moves: ["f3", "e5", "g4", "Qh4#"], result: "0-1", ending: "checkmate", duration_ms: 12676 };
  const lines = L.report("en", s);
  assert.deepEqual(lines, [
    "Checkmate",
    "Black wins",
    "Total half moves",
    "4",
    "Captures",
    "0",
    "Checks",
    "1",
    "Duration in seconds",
    "12",
  ]);
  const extra = L.report("en", s, [{ ply: 3, classification: "Blunder", accuracy: 16 }]);
  assert.deepEqual(extra.slice(-6), [
    "Mistakes",
    "0",
    "Blunders",
    "1",
    "Mean move accuracy in percent",
    "16",
  ]);
});
test("time alerts are single-shot per player and room", () => {
  const tick = Q.clock(),
    s = { seconds: 90, id: "a", turn: "white" };
  assert.deepEqual(
    [61000, 60000, 59800, 60100, 59900, 30000, 10000, 5000, 4100, 4000, 3000, 2000, 1000, 0]
      .map((ms) => tick(s, ms, true))
      .filter(Boolean),
    [60, 30, 10, 5, 4, 3, 2, 1],
  );
  assert.equal(tick({ ...s, turn: "black" }, 29900, false), 30);
  assert.equal(tick({ ...s, id: "b" }, 4900, false), 5);
});
test("urgent events cancel playback and discard stale jobs", async () => {
  const events = [],
    drain = () => new Promise((r) => setImmediate(r));
  const q = Q.create(
    ({ group }, signal) =>
      new Promise((resolve) => {
        events.push(group);
        signal.addEventListener("abort", () => {
          events.push("stop");
          resolve();
        });
      }),
    () => {},
    assert.fail,
  );
  q.push(["a"], 40, "move");
  await drain();
  q.push(["b"], 20, "menu");
  q.push(["c"], 80, "check");
  await drain();
  q.push(["d"], 100, "mate");
  await drain();
  q.push(["e"], 70, "timer");
  q.stop();
  await drain();
  assert.deepEqual(events, ["move", "stop", "check", "stop", "mate", "stop"]);
});
