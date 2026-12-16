// Pure transition tests complement the real audio graph in audio_browser.py.
const { test } = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");

function setup(locale = "ru") {
  const events = [];
  const record = (id) => events.push(id);
  const env = {
    locale,
    tab: "game",
    pref: () => "on",
    clearTimeout,
    setTimeout,
    document: {
      addEventListener() {},
      querySelectorAll: () => [],
      getElementById: () => ({ addEventListener() {} }),
    },
    NexAudio: { play: record, music: record, resetScene() {} },
    navigator: { userActivation: { hasBeenActive: true } },
  };
  const code = ["soundbank", "audio-events"]
    .map((name) => readFileSync(join(__dirname, "../game/static/nex", name + ".js"), "utf8"))
    .join("\n");
  const [bank, game] = vm.runInNewContext(code + "\n[NEX_BANK.cues,GameAudio]", env);
  return {
    bank,
    game,
    expect(...ids) {
      assert.deepEqual(events.splice(0), ids);
    },
  };
}

const s = {
  id: "a",
  mode: "friend",
  seconds: 60,
  moves: [],
  fen: "4k3/8/8/8/8/8/8/4K3 w - - 0 1",
  white_ms: 50000,
  black_ms: 50000,
  turn: "white",
  color: "white",
  result: "",
};

test("100 distinct, labelled URLs in all three languages", () => {
  for (const lang of ["ru", "en", "uz"]) {
    const { bank } = setup(lang);
    assert.equal(bank.length, 100);
    assert.equal(new Set(bank.map((x) => x.url)).size, 100);
    bank.forEach((x, i) => {
      assert.equal(x.id, i + 1);
      assert.ok(x.name?.trim() && x.priority >= 1 && x.priority <= 5);
      assert.ok(x.url.includes(String(i + 1).padStart(3, "0") + ".mp3"));
    });
  }
});
test("move, victim, en passant, castling, promotion and check", () => {
  const { game, expect } = setup();
  for (const [i, mover] of [..."pnbrqk"].entries()) {
    assert.equal(game.frameId({ uci: "e2e3", mover }), i + 1);
    if (mover !== "k") assert.equal(game.frameId({ uci: "e2d3", mover: "p", taken: mover }), 11 + i);
  }
  for (const [uci, mover, id] of [
    ["e1g1", "k", 17],
    ["e8c8", "k", 18],
    ["a7a8n", "p", 19],
  ]) {
    assert.equal(game.frameId({ uci, mover }), id);
  }
  game.predict(s, "e5d6", { e5: "P" });
  expect(16);
  for (const [check_type, id] of [
    ["direct", 21],
    ["double", 22],
    ["discovered", 23],
  ]) {
    const next = {
      ...s,
      turn: "black",
      increment: 5,
      check: true,
      moves: ["e2b5"],
      frames: [{ uci: "e2b5", mover: "b", ply: 1, check_type }],
    };
    game.transition(s, next);
    expect(3, id, 42, 49, 94);
    game.transition(next, { ...next });
    expect();
  }
});
test("results, rating delta, agreement, rematch and timeout", () => {
  const { game, expect } = setup();
  for (const [ending, result, fx, music] of [
    ["checkmate", "1-0", 24, 96],
    ["checkmate", "0-1", 24, 98],
    ["stalemate", "1/2-1/2", 25, 99],
    ["threefold_repetition", "1/2-1/2", 26, 99],
    ["resign", "1-0", 27, 97],
    ["resign", "0-1", 28, 98],
    ["timeout", "1-0", 29, 97],
    ["timeout", "0-1", 30, 98],
  ]) {
    const delta = result === "1-0" ? 7 : result === "0-1" ? -7 : 0;
    game.result({ ...s, result, ending, people: { white: { delta } } });
    expect(fx, ...(delta ? [delta > 0 ? 83 : 84] : []), music);
  }
  game.transition(s, { ...s, ending: "timeout", result: "1-0" });
  expect(48, 65, 0);
  game.transition(s, { ...s, draw_offer: "mine" });
  expect(31);
  game.transition(s, { ...s, ending: "agreement", result: "1/2-1/2" });
  expect(50, 32, 65, 0);
  game.transition({ ...s, draw_offer: "mine" }, s);
  expect(33);
  game.transition({ ...s, draw_offer: "mine" }, s, "cancel");
  expect();
  game.transition(s, { ...s, rematch_offer: "incoming" });
  expect(34);
  game.transition(s, { ...s, rematch_room: "b" });
  expect(35);
  game.transition({ ...s, rematch_offer: "mine" }, s);
  expect(36);
  game.tournamentWin();
  expect(100);
});
test("only urgent clock crossings, search, invites and connection edges", () => {
  const { game, expect } = setup();
  game.begin({ ...s, waiting: true });
  expect(51);
  game.begin(s, true);
  expect(52, 41, 55);
  game.begin({ ...s, waiting: true, mode: "match" });
  expect(53);
  game.begin({ ...s, mode: "match" }, true);
  expect(54, 41, 55);
  game.clock(s, 62000, true);
  game.clock(s, 4700, true);
  expect(46, 95);
  game.clock({ ...s, turn: "black" }, 500, true);
  expect();
  game.connection(false);
  game.connection(false);
  game.connection(true);
  expect(58, 59);
  game.invite();
  expect(60);
});
test("server responses and progress changes", () => {
  const { game, expect } = setup();
  const send = (path, data) => game.response(path, {}, data);
  send("auth", { audio_scope: "test", earned: [] });
  send("friends", { items: [{ id: 1, status: "incoming" }] });
  expect(74);
  send("friends", { items: [{ id: 1, status: "accepted" }] });
  expect(62);
  send("puzzles/1/hint", {});
  send("room/a/analysis/deep", {});
  expect(39, 40);
  const profile = {
    achievements: [
      { id: "wins_10", unlocked: true },
      { id: "first_win", unlocked: true },
    ],
    streak: 3,
    recent: [{ id: "a" }],
  };
  send("profile", profile);
  expect(81, 82, 90);
  send("profile", profile);
  expect();
  send("leagues", { eligible: true, tier: 2 });
  send("leagues", { eligible: true, tier: 3 });
  expect(85);
  send("puzzles/day/move", { correct:true, daily:"2026-12-16" });
  send("puzzles/day/move", { correct:true, daily:"2026-12-16" });
  expect(86);
  send("puzzles/1/move", { correct: true });
  send("challenges/a/move", { correct: false });
  send("challenges/a/move", { correct: true, record: true });
  expect(87, 88, 87, 89);
});
