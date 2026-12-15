"use strict";

setupShell();
localizeStatic();
const $ = (id) => document.getElementById(id),
  tg = window.Telegram?.WebApp,
  csrf = document.body.dataset.csrf;
const names = {
  p: tr("пешка"),
  n: tr("конь"),
  b: tr("слон"),
  r: tr("ладья"),
  q: tr("ферзь"),
  k: tr("король"),
};
let state = null,
  selected = "",
  flipped = false,
  busy = false,
  received = 0,
  tab = "home",
  generation = 0,
  authReady = false;
const error = (e) => {
  $("error").textContent = e?.message || String(e || "");
};
async function api(path, data) {
  const opts = {
    credentials: "same-origin",
    cache: "no-store",
    headers: { Accept: "application/json" },
  };
  if (data !== undefined) {
    opts.method = "POST";
    opts.headers["Content-Type"] = "application/json";
    opts.headers["X-CSRFToken"] = csrf;
    opts.body = JSON.stringify(data);
  }
  const controller = new AbortController();
  opts.signal = controller.signal;
  const timer = setTimeout(() => controller.abort(), 30000);
  let r;
  const t0 = performance.now();
  try {
    r = await fetch("/api/" + path, opts);
    latency = Math.round(performance.now() - t0);
  } catch (e) {
    throw Error(
      e.name === "AbortError"
        ? tr("Сервер не ответил. Повтори попытку.")
        : tr("Нет соединения с сервером.")
    );
  } finally {
    clearTimeout(timer);
  }
  let j;
  try {
    j = await r.json();
  } catch (e) {
    throw Error(tr("Ошибка сервера (") + r.status + ")");
  }
  if (!r.ok) throw Error(tr(j.error) || tr("Ошибка ") + r.status);
  return localizeData(j);
}
function page(next) {
  document.body.classList.toggle("in-game", next === "game" && !!state);
  if (next !== "game") {stopAuto();stopFriendAuto();}
  if (next !== "game") document.body.classList.remove("focus-game");
  if (next === "game" && !state) next = "home";
  if (next === "home" && authReady) dashboard();
  window.scrollTo(0, 0);
  if (next !== "game") {
    cancelDrag(false);
    stopAnimation();
  }
  tab = next;
  for (const n of ["home", "game", "history", "profile", "learn", "watch"]) $(n).hidden = n !== next;
  document
    .querySelectorAll("[data-tab]")
    .forEach((x) => x.classList.toggle("active", x.dataset.tab === next));
  if (next === "history") loadHistory();
  if (next === "game") {
    render();
    tryPremove();
    refreshConnection();
  }
  syncSocket();
  if (next === "game" && state && !state.result && Date.now() - received > 1500) refreshRoom();
  if (next === "profile") {
    loadProfile();
    loadRatings();
    loadLeagues();
  }
  if (next === "learn") {
    loadLessons();
    loadRecords();
    if (run && !run.finished)
      api("challenges/" + run.id)
        .then((j) => {
          if (tab === "learn") showRun(j);
        })
        .catch(error);
  }
  if (next === "watch") loadWatch();
  else watchId = "";
}
function accept(s) {
  if (s.mode !== "demo" || s.result) stopAuto();
  const previous = state,
    same = previous?.id === s.id;
  if(!same||previous.moves.length!==s.moves.length||s.result||previous.coach_allowed!==s.coach_allowed){$("creatorFeedback").textContent="";clearHintMarks()}
  if (!same && $("resultDialog").open) $("resultDialog").close();
  if (same && (previous.moves.length > s.moves.length || (previous.result && !s.result))) return;
  const predicted = preview;
  preview = null;
  if (!same) {
    cancelDrag(false);
    stopAnimation();
    selected = "";
    premove = null;
    moveListKey = "";
    renderKey = "";
    if ($("promote").open) $("promote").close();
    flipped = s.color === "black";
  }
  document.querySelector("[data-tab=game]").hidden = false;
  state = s;
  if(!same||s.result||!s.auto_allowed||s.mode!=="friend")stopFriendAuto();
  received = Date.now();
  const delta = same ? s.moves.length - previous.moves.length : 0;
  if (!same || delta || s.result) {
    // Keep a held piece through an opponent move if the exact piece is still there.
    if (drag && same && !s.result && parse(s.fen)[drag.sq] === drag.item?.p && drag.item) {
      drag.ply = s.moves.length;
      selected = drag.sq;
    } else {
      cancelDrag(false);
      selected = "";
    }
    if ($("promote").open) $("promote").close();
  }
  if (s.result) premove = null;
  if (same && !previous.result && s.result) {
    queueResult(s);
    playSound(s);
  }
  if (delta > 0) {
    if (!s.result && (!predicted || delta > 1 || s.check)) playSound(s);
    const frames = (s.frames || []).filter((f) => f.ply > previous.moves.length + (predicted ? 1 : 0));
    if (tab === "game" && frames.length && paintedFen && placement(paintedFen) !== placement(s.fen))
      animateFrames(frames);
  }
  render();
  syncSocket();
  tryPremove();
}
function parse(fen) {
  const out = {};
  fen
    .split(" ")[0]
    .split("/")
    .forEach((row, r) => {
      let f = 0;
      for (const ch of row) {
        if (/\d/.test(ch)) f += Number(ch);
        else out["abcdefgh"[f++] + (8 - r)] = ch;
      }
    });
  return out;
}

const pieceShapes = {
  p: '<circle cx="50" cy="27" r="13"/><path d="M40 40h20c-2 15 5 23 13 31l3 8H24l3-8c8-8 15-16 13-31Z"/><path d="M23 79h54l4 9H19Z"/>',
  r: '<path d="M23 17h14v12h7V17h12v12h7V17h14v25l-9 8v21l9 8v9H23v-9l9-8V50l-9-8Z"/><path d="M32 50h36M32 71h36M24 80h52" fill="none"/>',
  n: '<path d="M26 78c0-16 5-25 20-36l-17 4-10-10 19-20 5-10 9 8c22 0 30 17 28 39l-6 25Z"/><path d="M25 78h52l5 10H20Z"/><path d="M41 29h3M54 18c11 7 16 19 14 32" fill="none"/>',
  b: '<path d="M50 9c13 10 22 20 22 32 0 11-9 18-17 20l11 12 10 7v8H24v-8l10-7 11-12c-8-2-17-9-17-20 0-12 9-22 22-32Z"/><path d="M50 23l-9 17M33 72h34M25 80h50" fill="none"/>',
  q: '<circle cx="19" cy="24" r="5"/><circle cx="39" cy="17" r="5"/><circle cx="61" cy="17" r="5"/><circle cx="81" cy="24" r="5"/><path d="M19 30l12 40h38l12-40-17 14-3-21-11 20-11-20-3 21Z"/><path d="M31 70h38l9 10v8H22v-8Z"/><path d="M32 63h36M23 80h54" fill="none"/>',
  k: '<path d="M50 8v24M39 19h22" fill="none" stroke-width="7"/><path d="M50 33c-17-17-32-9-32 6 0 13 11 23 18 28h28c7-5 18-15 18-28 0-15-15-23-32-6Z"/><path d="M36 67h28l12 13v8H24v-8Z"/><path d="M50 34v30M25 80h50" fill="none"/>',
};
const NS = "http://www.w3.org/2000/svg";
function makePiece(p) {
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", "0 0 100 100");
  svg.setAttribute("aria-hidden", "true");
  const white = p === p.toUpperCase();
  const group = document.createElementNS(NS, "g");
  group.setAttribute("fill", white ? "#fff9e9" : "#343b3c");
  group.setAttribute("stroke", white ? "#353c38" : "#101617");
  group.setAttribute("stroke-width", "3.5");
  group.setAttribute("stroke-linecap", "round");
  group.setAttribute("stroke-linejoin", "round");
  group.innerHTML = pieceShapes[p.toLowerCase()];
  if (!white)
    for (const detail of group.querySelectorAll('[fill="none"]'))
      detail.setAttribute("stroke", "#9ba3a1");
  svg.append(group);
  return svg;
}
let cells = new Map(),
  pieceLayer = null,
  orientation = null,
  paintedFen = "",
  pieceNodes = new Map(),
  preview = null,
  moveListKey = "",
  markerKey = "",
  renderKey = "",
  lastClockText = {},
  visualQueue = [],
  visualTimer = null,
  visualEpoch = 0;
function coordinates(sq) {
  const f = "abcdefgh".indexOf(sq[0]),
    r = Number(sq[1]);
  return flipped ? [7 - f, r - 1] : [f, 8 - r];
}
function ensureBoard() {
  if (orientation === flipped && cells.size === 64) return;
  cancelDrag(false);
  const b = $("board");
  b.replaceChildren();
  cells = new Map();
  pieceNodes = new Map();
  orientation = flipped;
  paintedFen = "";
  markerKey = "";
  const ranks = flipped ? [1, 2, 3, 4, 5, 6, 7, 8] : [8, 7, 6, 5, 4, 3, 2, 1],
    files = flipped ? "hgfedcba" : "abcdefgh";
  for (const [ri, r] of ranks.entries())
    for (const [fi, f] of [...files].entries()) {
      const sq = f + r,
        el = document.createElement("button");
      el.type = "button";
      el.dataset.square = sq;
      el.className = "sq " + ((r + "abcdefgh".indexOf(f)) % 2 ? "dark" : "light");
      el.onclick = (e) => {
        if (e.detail === 0) choose(sq);
      };
      el.onpointerdown = (e) => dragStart(e, sq);
      if (fi === 0) {
        const x = document.createElement("span");
        x.className = "coord";
        x.textContent = r;
        el.append(x);
      }
      if (ri === 7) {
        const x = document.createElement("span");
        x.className = "coord file";
        x.textContent = f;
        el.append(x);
      }
      cells.set(sq, el);
      b.append(el);
    }
  pieceLayer = document.createElement("div");
  pieceLayer.className = "pieces";
  pieceLayer.setAttribute("aria-hidden", "true");
  b.append(pieceLayer);
}
function markers(fen, last, interactive) {
  const key = [
    placement(fen),
    last,
    interactive,
    selected,
    premove,
    state.check,
    state.turn,
    state.legal.join(","),
    state.captures?.join(","),
  ].join("|");
  if (key === markerKey) return;
  markerKey = key;
  const pos = parse(fen),
    targets = new Set(
      interactive && selected
        ? state.legal.filter((m) => m.startsWith(selected)).map((m) => m.slice(2, 4))
        : []
    );
  const captures = new Set(
    interactive && selected
      ? (state.captures || []).filter((m) => m.startsWith(selected)).map((m) => m.slice(2, 4))
      : []
  );
  for (const [sq, el] of cells) {
    const p = pos[sq],
      capture = targets.has(sq) && (captures.has(sq) || !!p);
    el.classList.toggle("last", !!last && (last.slice(0, 2) === sq || last.slice(2, 4) === sq));
    el.classList.toggle("selected", interactive && selected === sq);
    el.classList.toggle(
      "premove",
      !!(interactive && premove && [premove.slice(0, 2), premove.slice(2, 4)].includes(sq))
    );
    el.classList.toggle("target", targets.has(sq));
    el.classList.toggle("capture", capture);
    el.classList.toggle(
      "checked",
      interactive && state.check && p === (state.turn === "white" ? "K" : "k")
    );
    el.setAttribute("aria-pressed", String(interactive && selected === sq));
    el.setAttribute(
      "aria-label",
      sq +
        (p
          ? " " + (p === p.toUpperCase() ? tr("белый") : tr("чёрный")) + " " + names[p.toLowerCase()]
          : "") +
        (capture ? tr(", можно взять") : targets.has(sq) ? tr(", доступный ход") : "")
    );
  }
}
function placement(fen) {
  return fen.split(" ")[0];
}
function reducedMotion() {
  return pref("motion", matchMedia("(prefers-reduced-motion:reduce)").matches ? "off" : "on") === "off";
}
function transform(x, y, unit = "%") {
  return "translate3d(" + x + unit + "," + y + unit + ",0)";
}
function homeTransform(item) {
  return transform(item.x * 100, item.y * 100);
}
function cancelPiece(item) {
  if (!item) return;
  if (item.anim) {
    try {
      item.anim.cancel();
    } catch (_) {}
    item.anim = null;
  }
  if (item.timer) {
    clearTimeout(item.timer);
    item.timer = null;
  }
  item.el.style.transition = "";
  item.el.classList.remove("moving");
}
function glide(item, start, duration = 220) {
  duration = Math.round(
    duration * ({ fast: 0.68, normal: 1, smooth: 1.45 }[pref("anim-speed", "normal")] || 1)
  );
  cancelPiece(item);
  const el = item.el,
    end = homeTransform(item);
  el.style.transform = end;
  el.style.zIndex = "";
  if (reducedMotion() || start === end) return;
  el.style.zIndex = "4";
  el.classList.add("moving");
  const cleanup = () => {
    el.style.transition = "";
    el.style.zIndex = "";
    el.classList.remove("moving");
  };
  if (typeof el.animate === "function") {
    try {
      const anim = el.animate([{ transform: start }, { transform: end }], {
        duration,
        easing: "cubic-bezier(.2,.65,.35,1)",
      });
      item.anim = anim;
      anim.finished
        .then(() => {
          if (item.anim === anim) {
            item.anim = null;
            cleanup();
          }
        })
        .catch(() => {});
      return;
    } catch (_) {}
  }
  // CSS transition fallback for WebViews with incomplete Web Animations support.
  el.style.transform = start;
  void el.offsetWidth;
  el.style.transition = "transform " + duration + "ms cubic-bezier(.2,.65,.35,1)";
  el.style.transform = end;
  item.timer = setTimeout(() => {
    item.timer = null;
    cleanup();
  }, duration + 35);
}
function paint(fen, paths = [], last = "", interactive = true) {
  ensureBoard();
  markers(fen, last, interactive);
  if (paintedFen && placement(paintedFen) === placement(fen)) {
    paintedFen = fen;
    return;
  }
  paintedFen = fen;
  const pos = parse(fen),
    destinations = new Map(paths.map((m) => [m.slice(2, 4), m.slice(0, 2)])),
    old = pieceNodes,
    next = new Map(),
    used = new Set(),
    origin = dropOrigin;
  dropOrigin = null;
  for (const [sq, p] of Object.entries(pos)) {
    const from = destinations.get(sq);
    let item = from ? old.get(from) : old.get(sq);
    const [x, y] = coordinates(sq);
    const existing = !!item && item.p === p && !used.has(item.el);
    let start = null;
    if (from) {
      const [fx, fy] = coordinates(from);
      start =
        origin?.from === from && origin?.to === sq
          ? transform(origin.px, origin.py, "px")
          : transform(fx * 100, fy * 100);
    }
    if (!existing) {
      item = { p, el: document.createElement("div"), anim: null, timer: null, x, y };
      item.el.className = "piece";
      item.el.append(makePiece(p));
      pieceLayer.append(item.el);
    }
    // If a moving piece is moved again before the first glide ends, continue from
    // its actual displayed transform rather than jumping back to its old square.
    if (existing && from && item.anim && !origin) {
      try {
        const current = getComputedStyle(item.el).transform;
        if (current && current !== "none") start = current;
      } catch (_) {}
    }
    used.add(item.el);
    next.set(sq, item);
    item.x = x;
    item.y = y;
    item.el.dataset.square = sq;
    if (from) glide(item, start, origin?.from === from && origin?.to === sq ? 150 : 230);
    else if (!existing) {
      item.el.style.transform = homeTransform(item);
    }
  }
  for (const item of old.values())
    if (!used.has(item.el)) {
      cancelPiece(item);
      if (paths.length && !reducedMotion() && item.el.animate) {
        const el = item.el;
        el.classList.add("removed");
        el.removeAttribute("data-square");
        el.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 115 })
          .finished.catch(() => {})
          .finally(() => el.remove());
      } else item.el.remove();
    }
  pieceNodes = next;
}
function clearVisualQueue() {
  visualEpoch++;
  visualQueue = [];
  if (visualTimer !== null) {
    clearTimeout(visualTimer);
    visualTimer = null;
  }
}
function stopAnimation() {
  clearVisualQueue();
  for (const item of pieceNodes.values()) {
    cancelPiece(item);
    item.el.style.transform = homeTransform(item);
    item.el.style.zIndex = "";
  }
}
function drawBoard() {
  if (!state) return;
  if (preview && preview.id === state.id) paint(preview.fen, preview.paths, preview.move, false);
  else if (visualQueue.length || visualTimer !== null) {
    markers(paintedFen || state.fen, state.last, false);
  } else paint(state.fen, [], state.last, true);
}
function animateFrames(frames) {
  clearVisualQueue();
  const actual = paintedFen && placement(paintedFen);
  visualQueue = frames.filter((f, i) => !(i === 0 && actual === placement(f.fen)));
  if (!visualQueue.length) {
    drawBoard();
    return;
  }
  const epoch = visualEpoch;
  function step() {
    if (epoch !== visualEpoch) return;
    const frame = visualQueue.shift();
    if (!frame) {
      visualTimer = null;
      drawBoard();
      return;
    }
    paint(frame.fen, frame.paths, frame.uci, visualQueue.length === 0);
    if (visualQueue.length) {
      visualTimer = setTimeout(
        () => {
          visualTimer = null;
          step();
        },
        reducedMotion()
          ? 0
          : Math.round(
              230 * ({ fast: 0.68, normal: 1, smooth: 1.45 }[pref("anim-speed", "normal")] || 1)
            )
      );
    } else {
      visualTimer = null;
      drawBoard();
    }
  }
  step();
}
function previewMove(s, move) {
  const pos = parse(s.fen),
    from = move.slice(0, 2),
    to = move.slice(2, 4),
    piece = pos[from],
    paths = [from + to];
  if (!piece || !s.legal.includes(move)) return null;
  const white = piece === piece.toUpperCase();
  if (piece.toLowerCase() === "p" && from[0] !== to[0] && !pos[to]) delete pos[to[0] + from[1]];
  if (
    piece.toLowerCase() === "k" &&
    Math.abs("abcdefgh".indexOf(from[0]) - "abcdefgh".indexOf(to[0])) === 2
  ) {
    const rf = (to[0] === "g" ? "h" : "a") + from[1],
      rt = (to[0] === "g" ? "f" : "d") + from[1];
    pos[rt] = pos[rf];
    delete pos[rf];
    paths.push(rf + rt);
  }
  delete pos[from];
  pos[to] = move[4] ? (white ? move[4].toUpperCase() : move[4]) : piece;
  const rows = [];
  for (let r = 8; r >= 1; r--) {
    let row = "",
      empty = 0;
    for (const file of "abcdefgh") {
      const p = pos[file + r];
      if (p) {
        if (empty) {
          row += empty;
          empty = 0;
        }
        row += p;
      } else empty++;
    }
    if (empty) row += empty;
    rows.push(row);
  }
  return { id: s.id, move, paths, fen: rows.join("/") + " " + (white ? "b" : "w") + " - - 0 1" };
}

function format(ms) {
  let s = Math.max(0, Math.ceil(ms / 1000));
  return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0");
}
function clocks() {
  if (!state) return;
  for (const [which, color] of [
    ["top", flipped ? "white" : "black"],
    ["bottom", flipped ? "black" : "white"],
  ]) {
    const active =
      !state.waiting && !state.result && (preview ? state.turn !== color : state.turn === color);
    let ms = state[color + "_ms"];
    if (active && !preview) ms -= Date.now() - received;
    const value = state.seconds ? format(ms) : "∞",
      key = value + ":" + active + ":" + pref("low-time", "on") + ":" + !!state.result;
    if (lastClockText[which] !== key) {
      lastClockText[which] = key;
      $(which + "Clock").textContent = value;
      $(which + "Clock").classList.toggle("on", active);
      $(which + "Clock").classList.toggle(
        "low",
        pref("low-time", "on") === "on" && !!state.seconds && !state.result && ms <= 10000
      );
    }
  }
}
function render() {
  if (!state) return;
  drawBoard();
  clocks();
  const uiKey = JSON.stringify([
    state.id,
    state.fen,
    state.moves.length,
    state.result,
    state.waiting,
    state.white,
    state.black,
    state.turn,
    state.check,
    state.can_move,
    state.claim_draw,
    state.draw_offer,
    state.rematch_offer,
    state.rematch_room,
    state.watch_allowed,
    state.watch_public,
    state.coach_allowed,
    state.coach_invite,
    state.auto_allowed,
    state.assisted,
    state.grandmaster,
    flipped,
    busy,
    preview?.move,
    premove,
  ]);
  if (renderKey === uiKey) return;
  renderKey = uiKey;
  playerCards();
  $("status").textContent = preview
    ? state.mode === "bot"
      ? tr("Компьютер думает…")
      : tr("Ход отправляется…")
    : state.result
      ? {
          "1-0": tr("Белые победили"),
          "0-1": tr("Чёрные победили"),
          "1/2-1/2": tr("Ничья"),
          aborted: tr("Поиск отменён"),
        }[state.result] || state.result
      : state.mode === "demo"
        ? tr("Демонстрационная партия") +
          " · " +
          (state.turn === "white" ? tr("Ход белых") : tr("Ход чёрных"))
        : state.waiting
          ? tr("Ожидаем соперника…")
          : (state.turn === "white" ? tr("Ход белых") : tr("Ход чёрных")) +
            (state.check ? tr(" · Шах") : "") +
            (state.mode !== "local" && state.color === state.turn ? tr(" · Твой ход") : "");
  $("invitePanel").hidden = !state.waiting;
  $("roomCode").value = state.id;
  $("resign").disabled = !!state.result || busy;
  $("resign").textContent = state.waiting ? tr("Отменить поиск") : tr("Сдаться / завершить");
  $("claimDraw").hidden = !state.claim_draw || !!state.result;
  $("claimDraw").disabled = busy;
  const key = state.id + ":" + state.moves.length;
  if (moveListKey !== key) {
    moveListKey = key;
    const list = $("moves");
    list.replaceChildren();
    for (let i = 0; i < state.moves.length; i += 2)
      for (const text of [String(i / 2 + 1) + ".", state.moves[i], state.moves[i + 1] || ""]) {
        const e = document.createElement("span");
        e.textContent = text;
        list.append(e);
      }
    list.scrollTop = list.scrollHeight;
  }
  renderNegotiation();
  renderExtras();
}
function promotionButton(q, white, onClick) {
  const b = btn("", onClick);
  b.setAttribute("aria-label", names[q]);
  b.append(makePiece(white ? q.toUpperCase() : q));
  return b;
}
function choose(sq) {
  if (friendAutoRunning||busy || !state || state.result || state.waiting) return;
  if (visualTimer !== null || visualQueue.length) {
    clearVisualQueue();
    drawBoard();
  }
  if (!state.can_move) {
    queuePremove(sq);
    return;
  }
  const options = state.legal.filter((m) => selected && m.slice(0, 4) === selected + sq);
  if (options.length === 1) {
    play(options[0]);
    return;
  }
  if (options.length > 1) {
    const box = $("promotionOptions");
    box.replaceChildren();
    for (const m of options) {
      const b = document.createElement("button");
      b.append(makePiece(state.turn === "white" ? m[4].toUpperCase() : m[4]));
      b.setAttribute("aria-label", names[m[4]]);
      b.onclick = () => {
        $("promote").close();
        play(m);
      };
      box.append(b);
    }
    $("promote").showModal();
    return;
  }
  const p = parse(state.fen)[sq],
    own = p && (p === p.toUpperCase()) === (state.turn === "white");
  selected = own && selected !== sq ? sq : "";
  drawBoard();
}
async function action(fn) {
  if (busy || !authReady) return;
  busy = true;
  generation++;
  error("");
  document.querySelectorAll("[data-mode],#join").forEach((b) => (b.disabled = true));
  try {
    await fn();
  } catch (e) {
    error(e);
  } finally {
    busy = false;
    generation++;
    document.querySelectorAll("[data-mode],#join").forEach((b) => (b.disabled = false));
    if (state) render();
    tryPremove();
  }
}
function play(move) {
  if (friendAutoRunning||busy || !authReady || !state?.can_move || !state.legal.includes(move)) return;
  action(async () => {
    const id = state.id,
      ply = state.moves.length;
    clearVisualQueue();
    preview = previewMove(state, move);
    selected = "";
    drawBoard();
    $("status").textContent = state.mode === "bot" ? tr("Компьютер думает…") : tr("Ход отправляется…");
    playSound(state, state.captures.includes(move));
    if (pref("haptics", "on") === "on")
      try {
        tg?.HapticFeedback?.impactOccurred("light");
      } catch (e) {}
    try {
      accept(await api("room/" + id + "/move", { move, ply }));
    } catch (e) {
      preview = null;
      if (state?.id === id) {
        drawBoard();
        try {
          accept(await api("room/" + id));
        } catch (_) {}
      }
      throw e;
    }
  });
}
function start(mode, opening = "", grandmaster=false) {
  action(async () => {
    const custom = $("customTime"),
      seconds = custom.value ? Math.round(Number(custom.value) * 60) : Number($("time").value);
    if (custom.value && (!custom.checkValidity() || !Number.isFinite(seconds)))
      throw Error(tr("Укажи время от 1 до 180 минут."));
    accept(
      await api("new", {
        mode,
        grandmaster,
        seconds,
        increment: seconds ? Number($("increment").value) : 0,
        rated: mode === "match" && $("rated").checked,
        level: Number($("level").value),
      })
    );
    page("game");
    if (opening && state.legal.includes(opening))
      accept(await api("room/" + state.id + "/move", { move: opening, ply: 0 }));
  });
}
function extract(value) {
  return (
    value.match(/[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}/i)?.[0] || value.trim()
  );
}
function join(value) {
  action(async () => {
    const id=extract(value);
    if(!/^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/i.test(id))throw Error(tr("Неверный код комнаты"));
    const info=await api("invitation/"+id);
    let accepted=false;
    if(info.grandmaster&&!info.member){
      if(!info.available)throw Error(tr("Комната уже занята или рейтинговая"));
      accepted=confirm(tr("NEX Grandmaster: создатель может использовать подсказки и автоигру Stockfish. Партия без рейтинга и статистики. Войти?"));
      if(!accepted)return;
    }
    accept(await api("join", { id, accept_grandmaster:accepted }));
    page("game");
  });
}
function invitation() {
  const bot = document.body.dataset.bot;
  return bot ? "https://t.me/" + bot + "?startapp=" + state.id : location.origin + "/?room=" + state.id;
}
$("copy").onclick = async () => {
  try {
    await navigator.clipboard.writeText(invitation());
    $("status").textContent = tr("Ссылка скопирована");
  } catch (e) {
    $("roomCode").select();
    error(tr("Скопируй код вручную"));
  }
};
$("share").onclick = () => {
  const link = invitation();
  if (tg?.initData && tg.openTelegramLink)
    tg.openTelegramLink(
      "https://t.me/share/url?url=" +
        encodeURIComponent(link) +
        "&text=" +
        encodeURIComponent(tr(state.grandmaster?"NEX Grandmaster: игра с помощью ИИ, без рейтинга.":"Сыграем в NEX Chess?"))
    );
  else if (navigator.share)
    navigator.share({ title: state.grandmaster?"NEX Grandmaster · AI":"NEX Chess", text:state.grandmaster?tr("NEX Grandmaster: игра с помощью ИИ, без рейтинга."):"", url: link }).catch((e) => {
      if (e.name !== "AbortError") $("copy").click();
    });
  else $("copy").click();
};
$("flip").onclick = () => {
  cancelDrag(false);
  stopAnimation();
  flipped = !flipped;
  render();
};
$("leave").onclick = () => page("home");
$("join").onclick = () => join($("joinCode").value);
$("cancelPromotion").onclick = () => $("promote").close();
$("resign").onclick = () => {
  if (confirm(state.waiting ? tr("Отменить поиск?") : tr("Завершить эту партию?")))
    action(async () => accept(await api("room/" + state.id + "/resign", {})));
};
$("claimDraw").onclick = () =>
  action(async () => accept(await api("room/" + state.id + "/claim-draw", {})));
document.querySelectorAll("[data-mode]").forEach((b) => (b.onclick = () => start(b.dataset.mode)));
document.querySelectorAll("[data-tab]").forEach((b) => (b.onclick = () => page(b.dataset.tab)));
async function loadHistory() {
  try {
    const j = await api("history");
    historyCache = j.games;
    renderHistory();
  } catch (e) {
    error(e);
  }
}

function node(tag, txt, cls) {
  const e = document.createElement(tag);
  if (txt !== undefined) e.textContent = txt;
  if (cls) e.className = cls;
  return e;
}
function btn(txt, fn, cls = "") {
  const b = node("button", txt, cls);
  b.type = "button";
  b.onclick = fn;
  return b;
}
async function followRematch(id) {
  if (!id || state?.id === id) return;
  accept(await api("room/" + id));
  page("game");
}
function renderNegotiation() {
  const n = $("negotiation");
  n.replaceChildren();
  n.hidden = true;
  if (!state) return;
  const send = (kind, verb) =>
    action(async () => {
      const s = await api("room/" + state.id + "/" + kind, { action: verb });
      accept(s);
      if (s.rematch_room) await followRematch(s.rematch_room);
    });
  if ($("resultDialog").open)
    $("resultRematch").replaceChildren(
      symbol("retry", 17),
      tr(
        state.rematch_offer === "incoming"
          ? "Принять реванш"
          : state.rematch_room
            ? "Открыть реванш"
            : "Реванш"
      )
    );
  const add = (text, kind, verb) => n.append(btn(text, () => send(kind, verb)));
  if (state.result && !state.waiting && state.result !== "aborted" && state.mode !== "demo") {
    n.hidden = false;
    if (state.rematch_room) {
      n.append(btn(tr("Открыть реванш"), () => action(() => followRematch(state.rematch_room))));
      return;
    }
    if (state.rematch_offer === "incoming") {
      n.append(node("strong", tr("Соперник предлагает реванш")));
      add(tr("Принять"), "rematch", "accept");
      add(tr("Отказаться"), "rematch", "decline");
    } else if (state.rematch_offer === "mine") {
      n.append(node("span", tr("Реванш предложен")));
      add(tr("Отменить"), "rematch", "cancel");
    } else add(tr("Реванш"), "rematch", "offer");
  } else if (!state.waiting && ["friend", "match"].includes(state.mode)) {
    n.hidden = false;
    if (state.draw_offer === "incoming") {
      n.append(node("strong", tr("Соперник предлагает ничью")));
      add(tr("Принять ничью"), "draw", "accept");
      add(tr("Отклонить"), "draw", "decline");
    } else if (state.draw_offer === "mine") {
      n.append(node("span", tr("Ожидаем ответа на ничью")));
      add(tr("Отменить"), "draw", "cancel");
    } else add(tr("Предложить ничью"), "draw", "offer");
  }
}
function profileView(p, own) {
  const box = node("div", undefined, "panel");
  box.append(profileDetail(p, own));
  if(p.creator){const badges=node("div",undefined,"creator-badges");badges.append(node("strong","♛ NEX Creator"),node("strong","◆ Founder"),node("strong","⭐ Lifetime Premium"));box.prepend(badges)}else if(p.premium||(own&&premiumActive()))box.prepend(node("strong","⭐ NEX Premium","premium-label"));
  const medals = node("details");
  if (own) {
    const code = node("input");
    code.value = p.code;
    code.readOnly = true;
    code.setAttribute("aria-label", tr("Приватный код для друзей"));
    box.append(
      node("h3", tr("Твой код друга")),
      code,
      btn(tr("Копировать код"), async () => {
        try {
          await navigator.clipboard.writeText(p.code);
        } catch (e) {
          code.select();
          error(tr("Скопируй код вручную"));
        }
      })
    );
  }
  medals.append(
    node(
      "summary",
      tr("Медали · ") + p.achievements.filter((a) => a.unlocked).length + "/" + p.achievements.length
    )
  );
  for (const a of p.achievements) {
    const item = node("div", undefined, "medal" + (a.unlocked ? "" : " locked")),
      info = node("div");
    info.append(
      node("strong", a.title),
      node("small", a.description + " · " + a.progress + "/" + a.target)
    );
    const progress = node("progress");
    progress.max = a.target;
    progress.value = a.progress;
    info.append(progress);
    item.append(symbol(a.unlocked ? "medal" : "lock", 22), info);
    medals.append(item);
  }
  box.append(medals);
  return box;
}
async function loadProfile() {
  if (!authReady) return;
  try {
    const [p, f] = await Promise.all([api("profile"), api("friends")]);
    $("profileBody").replaceChildren(profileView(p, true));
    const list = $("friendList");
    list.replaceChildren();
    if (!f.items.length) list.append(node("p", tr("Пока нет друзей"), "muted"));
    for (const row of f.items) {
      const card = node("div", undefined, "friendcard");
      card.append(
        node(
          "strong",
          localizedName(row.name) +
            " · " +
            { accepted: tr("Друг"), incoming: tr("Входящая заявка"), outgoing: tr("Ожидает ответа") }[
              row.status
            ]
        )
      );
      const act = (verb) =>
        action(async () => {
          await api("friends/" + row.id + "/action", { action: verb });
          await loadProfile();
        });
      if (row.status === "incoming") card.append(btn(tr("Принять"), () => act("accept"), "compact"));
      if (row.status === "accepted")
        card.append(
          btn(
            tr("Профиль"),
            () =>
              action(async () => {
                const p = await api("friends/" + row.id);
                $("friendView").replaceChildren(profileView(p, false));
                $("friendDialog").showModal();
              }),
            "compact"
          )
        );
      card.append(
        btn(
          row.status === "accepted" ? tr("Удалить") : tr("Отклонить / отменить"),
          () => act("remove"),
          "compact"
        )
      );
      list.append(card);
    }
  } catch (e) {
    error(e);
  }
}
$("addFriend").onclick = () =>
  action(async () => {
    await api("friends/request", { code: $("friendCode").value.trim() });
    $("friendCode").value = "";
    await loadProfile();
  });
$("openProfile").onclick = () => page("profile");
$("openLearn").onclick = () => page("learn");
let activeLesson = null,
  lessonSelection = "",
  lessonDone = false,
  lessonBusy = false;
function loadLessons() {
  if (authReady) $("puzzleMode").onclick();
}
function openLesson(l) {
  $("lessonHint").hidden = !!l.challenge;
  activeLesson = l;
  lessonSelection = "";
  lessonDone = false;
  $("lessonList").hidden = true;
  $("lessonArea").hidden = false;
  $("lessonTitle").textContent = l.title;
  $("lessonDescription").textContent = l.description;
  $("lessonTask").textContent = l.task;
  $("lessonMessage").textContent = "";
  drawLesson();
}
function drawLesson() {
  const l = activeLesson;
  if (!l) return;
  const b = $("lessonBoard");
  b.replaceChildren();
  const pos = parse(l.fen),
    targets = lessonDone
      ? []
      : l.legal
          .filter((m) => m.startsWith(lessonSelection) && lessonSelection)
          .map((m) => m.slice(2, 4));
  for (let r = 8; r >= 1; r--)
    for (const f of "abcdefgh") {
      const sq = f + r,
        p = pos[sq],
        el = node("button", undefined, "sq " + ((r + "abcdefgh".indexOf(f)) % 2 ? "dark" : "light"));
      el.type = "button";
      el.setAttribute("aria-label", sq + (p ? " " + names[p.toLowerCase()] : ""));
      if (sq === lessonSelection) el.classList.add("selected");
      if (targets.includes(sq)) {
        el.classList.add("target");
        if (l.captures.some((m) => m.startsWith(lessonSelection) && m.slice(2, 4) === sq))
          el.classList.add("capture");
      }
      if (p) {
        const piece = node("div", undefined, "piece");
        piece.append(makePiece(p));
        el.append(piece);
      }
      el.onclick = () => chooseLesson(sq);
      b.append(el);
    }
}
async function chooseLesson(sq) {
  if (lessonBusy || lessonDone || !activeLesson) return;
  const l = activeLesson,
    options = l.legal.filter((m) => lessonSelection && m.slice(0, 4) === lessonSelection + sq),
    move = options[0];
  if (!move) {
    lessonSelection = l.legal.some((m) => m.startsWith(sq)) && lessonSelection !== sq ? sq : "";
    drawLesson();
    return;
  }
  if (options.length > 1) {
    const box = $("promotionOptions");
    box.replaceChildren();
    for (const m of options)
      box.append(
        promotionButton(m[4], true, () => {
          $("promote").close();
          if (activeLesson === l) submitLesson(l, m);
        })
      );
    $("promote").showModal();
    return;
  }
  await submitLesson(l, move);
}
async function submitLesson(l, move) {
  if (lessonBusy || lessonDone || activeLesson !== l) return;
  if (run && !run.finished && l.challenge) {
    await submitRun(move);
    return;
  }
  lessonBusy = true;
  try {
    const j = await api("puzzles/" + l.id + "/move", { move });
    if (activeLesson !== l) return;
    $("lessonMessage").textContent = j.message;
    if (j.correct) {
      l.fen = j.fen;
      lessonDone = true;
      lessonSelection = "";
      drawLesson();
    }
  } catch (e) {
    error(e);
  } finally {
    lessonBusy = false;
  }
}
$("lessonBack").onclick = () => {
  if (run && !run.finished) {
    showRun(run);
    return;
  }
  activeLesson = null;
  loadLessons();
};

let drag = null,
  dropOrigin = null,
  premove = null,
  reviewFrames = [],
  reviewIndex = 0,
  audioContext = null;
function pref(key, def) {
  try {
    return localStorage.getItem(key) ?? def;
  } catch (e) {
    return def;
  }
}
function savePref(key, value) {
  try {
    localStorage.setItem(key, value);
  } catch (e) {}
}
let premiumState = {active:false,expires:null};
function premiumActive(){return !!premiumState.active && (premiumState.creator===true||Date.parse(premiumState.expires)>Date.now())}
const premiumThemes=["midnight","ruby","ocean","gold"];
function updatePrefs() {
  document.body.classList.toggle("light-theme", pref("theme", "dark") === "light");
  document.body.classList.toggle("no-motion", pref("motion", "on") === "off");
  $("soundToggle").textContent = tr("Звук: ") + (pref("sound", "on") === "on" ? tr("вкл") : tr("выкл"));
  $("motionToggle").textContent =
    tr("Анимация: ") + (pref("motion", "on") === "on" ? tr("вкл") : tr("выкл"));
  for (const b of document.querySelectorAll(".board")) {
    b.classList.toggle("wood", pref("board", "green") === "wood");
    b.classList.toggle("blue", pref("board", "green") === "blue");
    for(const theme of premiumThemes)b.classList.toggle(theme,premiumActive()&&pref("board","green")===theme);
  }
}
$("themeToggle").onclick = () => {
  savePref("theme", pref("theme", "dark") === "dark" ? "light" : "dark");
  updatePrefs();
};
$("soundToggle").onclick = () => {
  savePref("sound", pref("sound", "on") === "on" ? "off" : "on");
  updatePrefs();
};
$("motionToggle").onclick = () => {
  savePref("motion", pref("motion", "on") === "on" ? "off" : "on");
  updatePrefs();
};
$("boardTheme").onclick = () => {
  const themes = ["green", "wood", "blue", ...(premiumActive()?premiumThemes:[])];
  savePref("board", themes[(themes.indexOf(pref("board", "green")) + 1) % themes.length]);
  updatePrefs();
};
$("fullScreen").onclick = () => {
  try {
    if (tg?.isFullscreen && tg.exitFullscreen) tg.exitFullscreen();
    else if (tg?.requestFullscreen) tg.requestFullscreen();
    else if (document.fullscreenElement) document.exitFullscreen();
    else if (document.documentElement.requestFullscreen)
      document.documentElement
        .requestFullscreen()
        .catch(() => error(tr("Полноэкранный режим недоступен")));
    else if (tg?.expand) tg.expand();
    else error(tr("Полноэкранный режим недоступен"));
  } catch (e) {
    error(tr("Полноэкранный режим недоступен"));
  }
};
function playSound(s, capture = false) {
  if (pref("sound", "on") === "off" || !audioContext || audioContext.state !== "running") return;
  try {
    const o = audioContext.createOscillator(),
      g = audioContext.createGain(),
      t = audioContext.currentTime;
    o.type = "sine";
    o.frequency.setValueAtTime(
      s.result
        ? 660
        : s.check
          ? 520
          : capture || (!preview && s.moves.at(-1)?.includes("x"))
            ? 170
            : 310,
      t
    );
    g.gain.setValueAtTime(0.065, t);
    g.gain.exponentialRampToValueAtTime(0.001, t + 0.11);
    o.connect(g);
    g.connect(audioContext.destination);
    o.start(t);
    o.stop(t + 0.12);
  } catch (e) {}
}
document.addEventListener(
  "pointerdown",
  () => {
    try {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!audioContext && AC) audioContext = new AC();
      if (audioContext?.state === "suspended") audioContext.resume().catch(() => {});
    } catch (e) {}
  },
  { passive: true }
);
function dragTarget(d, x, y) {
  const col = Math.floor((x - d.rect.left) / d.w),
    row = Math.floor((y - d.rect.top) / d.h);
  if (col < 0 || col > 7 || row < 0 || row > 7) return null;
  const sq = (flipped ? "hgfedcba" : "abcdefgh")[col] + (flipped ? row + 1 : 8 - row);
  return cells.get(sq) || null;
}
function dragStart(e, sq) {
  if (
    !state ||
    busy ||
    state.result ||
    state.waiting ||
    drag ||
    e.isPrimary === false ||
    (e.button !== undefined && e.button !== 0)
  )
    return;
  if (visualTimer !== null || visualQueue.length) {
    clearVisualQueue();
    drawBoard();
  }
  const rect = $("board").getBoundingClientRect(),
    item = pieceNodes.get(sq),
    p = parse(state.fen)[sq],
    w = rect.width / 8,
    h = rect.height / 8;
  if (!w || !h) return;
  const movable =
    !!item &&
    (state.can_move
      ? state.legal.some((m) => m.startsWith(sq))
      : ["friend", "match"].includes(state.mode) &&
        p &&
        (p === p.toUpperCase()) === (state.color === "white"));
  const d = {
    sq,
    x: e.clientX,
    y: e.clientY,
    cx: e.clientX,
    cy: e.clientY,
    id: e.pointerId,
    room: state.id,
    ply: state.moves.length,
    item: movable ? item : null,
    active: false,
    hover: null,
    rect,
    w,
    h,
    px: 0,
    py: 0,
    ox: 0,
    oy: 0,
    wasSelected: selected === sq,
  };
  drag = d;
  if (d.item) {
    // Measure only at press; preserve the user's grab offset, including a piece
    // that is still in flight. No geometry queries during pointer movement.
    const actual = item.el.getBoundingClientRect();
    const sx = item.x * w,
      sy = item.y * h;
    d.ox = actual.width ? actual.left - rect.left : sx;
    d.oy = actual.height ? actual.top - rect.top : sy;
    selected = sq;
    drawBoard();
  }
  try {
    e.currentTarget?.setPointerCapture?.(e.pointerId);
  } catch (_) {}
}
function drawDrag(d, x, y) {
  d.cx = x;
  d.cy = y;
  d.px = Math.max(0, Math.min(7 * d.w, d.ox + x - d.x));
  d.py = Math.max(0, Math.min(7 * d.h, d.oy + y - d.y));
  d.item.el.style.transform = transform(d.px, d.py, "px");
  const target = dragTarget(d, x, y);
  if (d.hover !== target) {
    d.hover?.classList.remove("drag-hover");
    d.hover = target;
    target?.classList.add("drag-hover");
  }
}
document.addEventListener(
  "pointermove",
  (e) => {
    const d = drag;
    if (!d || d.id !== e.pointerId || !d.item) return;
    if (!d.active) {
      if (Math.hypot(e.clientX - d.x, e.clientY - d.y) < 2) return;
      d.active = true;
      cancelPiece(d.item);
      d.item.el.classList.add("dragging");
      d.item.el.style.zIndex = "12";
    }
    // A pointer event already contains the newest sample. Direct compositor
    // transform avoids an additional RAF wait, hit-test, layout and full render.
    const samples = e.getCoalescedEvents?.(),
      last = samples?.length ? samples[samples.length - 1] : e;
    drawDrag(d, last.clientX, last.clientY);
    if (e.cancelable) e.preventDefault();
  },
  { passive: false }
);
function finishDrag(d, returnSmooth) {
  d.hover?.classList.remove("drag-hover");
  if (d.active && d.item) {
    const el = d.item.el;
    el.classList.remove("dragging");
    if (returnSmooth) glide(d.item, transform(d.px, d.py, "px"), 170);
    else {
      el.style.transform = homeTransform(d.item);
      el.style.zIndex = "";
    }
  }
  if (drag === d) drag = null;
}
function cancelDrag(smooth = true) {
  if (drag) finishDrag(drag, smooth);
  dropOrigin = null;
}
document.addEventListener("pointercancel", (e) => {
  if (drag?.id === e.pointerId) cancelDrag(true);
});
window.addEventListener("blur", () => cancelDrag(true));
window.addEventListener("resize", () => cancelDrag(true));
document.addEventListener("pointerup", (e) => {
  const d = drag;
  if (!d || d.id !== e.pointerId) return;
  if (state?.id !== d.room || state.moves.length !== d.ply || busy) {
    cancelDrag(true);
    return;
  }
  const target = dragTarget(d, e.clientX, e.clientY),
    sq = target?.dataset.square;
  if (!d.active) {
    finishDrag(d, false);
    if (sq === d.sq) {
      if (d.item) {
        if (d.wasSelected) selected = "";
        drawBoard();
      } else choose(d.sq);
    }
    return;
  }
  drawDrag(d, e.clientX, e.clientY);
  if (!sq || sq === d.sq) {
    finishDrag(d, true);
    selected = d.sq;
    drawBoard();
    return;
  }
  const options = state.can_move ? state.legal.filter((m) => m.slice(0, 4) === d.sq + sq) : [];
  if (options.length === 1) {
    const origin = { from: d.sq, to: sq, px: d.px, py: d.py };
    finishDrag(d, false);
    dropOrigin = origin;
    selected = d.sq;
    play(options[0]);
    if (!preview) {
      dropOrigin = null;
      glide(d.item, transform(d.px, d.py, "px"), 170);
    }
    return;
  }
  finishDrag(d, true);
  selected = d.sq;
  if (options.length > 1) {
    choose(sq);
    return;
  }
  if (!state.can_move && ["friend", "match"].includes(state.mode)) {
    queuePremove(sq);
    return;
  }
  drawBoard();
});

function renderExtras() {
  if (!state) return;
  updateAutoControls();
  updateCreatorControls();
  const goal = $("botGoal"),
    labels = {
      forks: "Вилка",
      pins: "Связка",
      material: "Материальное преимущество",
      open_files: "Открытая линия",
      center: "Контроль центра",
      development: "Развитие фигур",
      king_safety: "Безопасность короля",
      pawns: "Продвижение пешек",
      pressure: "Давление на фигуры",
      defense: "Защита фигур",
      mobility: "Улучшение подвижности",
      king_activity: "Активизация короля",
      capture_queen: "Взятие ферзя",
      capture_pawn: "Взятие пешки",
      capture: "Взятие",
      promotion: "Превращение пешки",
      mate: "Мат",
      position: "Улучшение позиции",
    };
  goal.hidden = state.mode !== "bot" || !state.bot_goal;
  goal.textContent = goal.hidden
    ? ""
    : tr("Последний ход бота: ") + tr(labels[state.bot_goal] || "Улучшение позиции");
  const pieces = Object.values(parse(preview?.fen || state.fen)),
    value = { p: 1, n: 3, b: 3, r: 5, q: 9, k: 0 };
  const totals = [0, 0];
  for (const p of pieces) {
    totals[p === p.toUpperCase() ? 0 : 1] += value[p.toLowerCase()];
  }
  $("material").textContent =
    tr("Материал: ") +
    (totals[0] === totals[1]
      ? tr("равно")
      : totals[0] > totals[1]
        ? tr("белые +") + (totals[0] - totals[1])
        : tr("чёрные +") + (totals[1] - totals[0])) +
    " · " +
    (state.rated ? "Elo" : tr("Тренировка")) +
    " · " +
    (state.seconds ? state.seconds / 60 + "+" + state.increment : tr("Без времени"));
  renderMaterial();
  if (premove) $("material").append(tr("Предход") + " · " + premove.slice(0, 4));
  $("reviewControls").hidden = !state.result || state.result === "aborted";
  const consent = $("watchConsent");
  consent.hidden = state.rated || !["friend", "match"].includes(state.mode) || !!state.result;
  $("allowWatch").checked = !!state.watch_allowed;
  $("watchInfo").textContent = state.watch_public
    ? tr("Трансляция открыта")
    : tr("Оба игрока должны согласиться");
}
async function loadRatings() {
  try {
    const [r, l] = await Promise.all([
      api("ratings"),
      api(
        "leaders?category=" +
          encodeURIComponent($("ratingCat").value) +
          "&friends=" +
          ($("friendsOnly").checked ? "1" : "0")
      ),
    ]);
    const b = $("ratingBody");
    b.replaceChildren();
    for (const [c, val] of Object.entries(r.ratings))
      b.append(node("div", tr(c) + " · " + val, "rankrow"));
    const cat = $("ratingCat").value;
    const changes = r.history.filter((x) => x.category === cat).reverse(),
      values = changes.map((x) => x.after);
    if (changes.length && changes[0].before != null) values.unshift(changes[0].before);
    if (values.length) {
      const svg = document.createElementNS(NS, "svg");
      svg.setAttribute("viewBox", "0 0 300 80");
      svg.setAttribute("width", "100%");
      const line = document.createElementNS(NS, "polyline"),
        min = Math.min(...values) - 5,
        max = Math.max(...values) + 5;
      line.setAttribute(
        "points",
        values
          .map(
            (v, i) =>
              10 +
              (280 * i) / Math.max(1, values.length - 1) +
              "," +
              (70 - (60 * (v - min)) / (max - min))
          )
          .join(" ")
      );
      line.setAttribute("stroke", "#91bc58");
      svg.setAttribute("role", "img");
      svg.setAttribute("aria-label", tr(cat) + " · " + values.join(" → "));
      line.setAttribute("stroke-width", "3");
      line.setAttribute("fill", "none");
      svg.append(line);
      b.append(svg);
    }
    const list = $("leaderBody");
    list.replaceChildren();
    if (!l.items.length) list.append(node("p", tr("Пока нет рейтинговых партий")));
    l.items.forEach((x, i) =>
      list.append(node("div", i + 1 + ". " + localizedName(x.name) + " — " + x.rating, "rankrow"))
    );
  } catch (e) {
    error(e);
  }
}
$("ratingCat").onchange = loadRatings;
$("friendsOnly").onchange = loadRatings;
$("puzzleMode").onclick = async () => {
  if (run && !run.finished) {
    showRun(run);
    return;
  }
  try {
    const j = await api("puzzles");
    if (run && !run.finished) return;
    $("lessonArea").hidden = true;
    const list = $("lessonList");
    list.hidden = false;
    list.replaceChildren();
    $("puzzleProgress").textContent =
      tr("Решено") + " · " + j.items.filter((t) => t.done).length + " / " + j.items.length;
    const daily = j.items.find((x) => x.id === j.daily);
    if (daily) list.append(btn(tr("Задача дня"), () => openLesson({ ...daily }), "primary"));
    for (const p of j.items)
      list.append(btn((p.done ? "✓ " : "") + p.title, () => openLesson({ ...p }), "lessonpick"));
  } catch (e) {
    error(e);
  }
};
let reviewRoom = "",
  analyses = new Map(),
  analysisBusy = false;
function showAnalysis() {
  $("retryArea").hidden = true;
  retryData = null;
  const a = analyses.get(reviewIndex),
    box = $("analysisStatus");
  $("retryError").hidden =
    !a || !["Inaccuracy", "Mistake", "Missed", "Blunder"].includes(a.classification);
  $("analyzeMove").disabled = analysisBusy || reviewIndex === 0 || !!a;
  $("deepAnalyze").disabled=analysisBusy||reviewIndex===0;
  $("deepAnalyze").textContent=premiumActive()?"⭐ "+premiumText("deep"):"⭐ Premium";
  if (a)
    box.textContent =
      tr(a.classification) +
      tr(" · лучший: ") +
      a.best +
      tr(" · оценка белых ") +
      (a.white_cp / 100).toFixed(2) +
      tr(" · точность хода ") +
      a.accuracy +
      tr("% · глубина ") +
      a.depth;
  else box.textContent = reviewIndex === 0 ? tr("Выбери ход.") : tr("Оценка ещё не рассчитана.");
  const items = [...analyses.values()].sort((x, y) => x.ply - y.ply),
    chart = $("analysisChart");
  chart.replaceChildren();
  if (!items.length) return;
  const accuracy = [];
  for (const [side, parity] of [
    ["Белые", 1],
    ["Чёрные", 0],
  ]) {
    const group = items.filter((x) => x.ply % 2 === parity);
    if (group.length)
      accuracy.push(
        tr(side) + " " + (group.reduce((s, x) => s + x.accuracy, 0) / group.length).toFixed(1) + "%"
      );
  }
  chart.append(
    node(
      "p",
      tr("Приблизительная точность проанализированных ходов: ") +
        accuracy.join(" · ") +
        " · " +
        items.length +
        "/" +
        (reviewFrames.length - 1),
      "muted"
    )
  );
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", "0 0 300 84");
  svg.setAttribute("width", "100%");
  svg.setAttribute("role", "img");
  svg.setAttribute(
    "aria-label",
    tr("Оценка позиции") +
      " · " +
      items.map((x) => x.ply + " → " + (x.white_cp / 100).toFixed(2)).join(", ")
  );
  const axis = document.createElementNS(NS, "line");
  for (const [k, v] of Object.entries({ x1: 5, y1: 42, x2: 295, y2: 42, stroke: "#888" }))
    axis.setAttribute(k, v);
  const line = document.createElementNS(NS, "path");
  svg.append(axis, line);
  let d = "",
    last = -1;
  for (const item of items) {
    const x = 5 + (290 * item.ply) / Math.max(1, reviewFrames.length - 1),
      y = 42 - 36 * Math.max(-1, Math.min(1, item.white_cp / 700));
    d += (last === item.ply - 1 ? "L" : "M") + x + "," + y;
    last = item.ply;
    const point = document.createElementNS(NS, "circle");
    point.setAttribute("cx", x);
    point.setAttribute("cy", y);
    point.setAttribute("r", item.ply === reviewIndex ? 3.5 : 2);
    svg.append(point);
  }
  line.setAttribute("d", d);
  chart.append(svg);
}
$("analyzeMove").onclick = async () => {
  if (analysisBusy || !reviewIndex || !reviewRoom) return;
  const id = reviewRoom,
    i = reviewIndex;
  analysisBusy = true;
  showAnalysis();
  let failure = "";
  try {
    const a = await api("room/" + id + "/analysis/move", { ply: i });
    if (reviewRoom === id) analyses.set(i, a);
  } catch (e) {
    failure = e.message;
  } finally {
    analysisBusy = false;
    showAnalysis();
    if (reviewRoom === id && reviewIndex === i && failure) $("analysisStatus").textContent = failure;
  }
};
function paintReview() {
  const frame = reviewFrames[reviewIndex];
  if (!frame) return;
  const b = $("reviewBoard");
  b.replaceChildren();
  const pos = parse(frame.fen);
  for (let r = 8; r >= 1; r--)
    for (const f of "abcdefgh") {
      const sq = f + r,
        el = node("div", undefined, "sq " + ((r + "abcdefgh".indexOf(f)) % 2 ? "dark" : "light"));
      const p = pos[sq];
      if (p) {
        const d = node("div", undefined, "piece");
        d.append(makePiece(p));
        el.append(d);
      }
      b.append(el);
    }
  $("reviewLabel").textContent = reviewIndex + " / " + (reviewFrames.length - 1) + " · " + frame.san;
  $("reviewPrev").disabled = reviewIndex === 0;
  $("reviewNext").disabled = reviewIndex === reviewFrames.length - 1;
  updatePrefs();
  showAnalysis();
}
$("reviewGame").onclick = async () => {
  try {
    const id = state.id,
      r = await api("room/" + id + "/replay"),
      a = await api("room/" + id + "/analysis");
    reviewRoom = id;
    analyses = new Map(a.items.map((x) => [x.ply, x]));
    reviewFrames = r.frames;
    reviewIndex = 0;
    $("pgnText").value = r.pgn;
    $("reviewDialog").showModal();
    paintReview();
  } catch (e) {
    error(e);
  }
};
$("reviewPrev").onclick = () => {
  if (reviewIndex > 0) {
    reviewIndex--;
    paintReview();
  }
};
$("reviewNext").onclick = () => {
  if (reviewIndex < reviewFrames.length - 1) {
    reviewIndex++;
    paintReview();
  }
};
$("copyPgn").onclick = async () => {
  try {
    await navigator.clipboard.writeText($("pgnText").value);
  } catch (e) {
    $("pgnText").select();
  }
};
$("closeReview").onclick = () => {
  stopReplay();
  $("reviewDialog").close();
};
updatePrefs();

function queuePremove(sq) {
  if (!state || !["friend", "match"].includes(state.mode) || !state.color) return;
  const p = parse(state.fen)[sq],
    own = p && (p === p.toUpperCase()) === (state.color === "white");
  if (own) {
    premove = null;
    selected = selected === sq ? "" : sq;
  } else if (selected) {
    const from = selected,
      roomId = state.id,
      source = parse(state.fen)[from],
      promotion = source?.toLowerCase() === "p" && ["1", "8"].includes(sq[1]);
    if (promotion) {
      const box = $("promotionOptions");
      box.replaceChildren();
      for (const q of ["q", "r", "b", "n"]) {
        const b = promotionButton(q, state.color === "white", () => {
          $("promote").close();
          if (state?.id !== roomId || state.result) return;
          premove = from + sq + q;
          selected = "";
          render();
          tryPremove();
        });
        box.append(b);
      }
      $("promote").showModal();
      return;
    }
    premove = selected + sq;
    selected = "";
  } else premove = null;
  render();
}
function tryPremove() {
  if (friendAutoRunning) {premove=null;return;}
  if (!premove || !state || busy || drag?.active || tab !== "game" || !state.can_move || state.result)
    return;
  const m = premove;
  premove = null;
  if (state.legal.includes(m)) play(m);
  else render();
}

let run = null,
  runDeadline = 0,
  runBusy = false,
  watchId = "",
  watchBusy = false,
  retryData = null,
  retrySelected = "",
  retryBusy = false;
async function loadRecords() {
  try {
    const j = await api("challenges/records");
    if (j.active && tab === "learn" && (!run || run.id !== j.active.id) && !runBusy) showRun(j.active);
    $("runRecords").textContent = j.records
      .map(
        (x) =>
          (x.mode === "survival" ? "Survival" : "Rush " + x.duration / 60 + tr(" мин")) + ": " + x.best
      )
      .join(" · ");
  } catch (e) {
    error(e);
  }
}
function showRun(j) {
  $("lessonHint").hidden = true;
  run = j;
  runDeadline = j.remaining === null ? 0 : Date.now() + j.remaining * 1000;
  $("runStatus").hidden = false;
  $("endRun").hidden = j.finished;
  $("lessonBack").hidden = !j.finished;
  if (j.finished) {
    activeLesson = null;
    $("lessonArea").hidden = true;
    $("lessonList").hidden = false;
    $("runFeedback").textContent = tr("Испытание завершено · ") + j.score + tr(" решено");
    loadRecords();
  } else if (j.item) {
    openLesson({ ...j.item, challenge: true });
    $("lessonBack").hidden = true;
  }
  updateRunClock();
}
function updateRunClock() {
  if (!run || tab !== "learn") return;
  const seconds = runDeadline ? Math.max(0, Math.ceil((runDeadline - Date.now()) / 1000)) : null;
  $("runScore").textContent =
    tr("Решено: ") +
    run.score +
    tr(" · Ошибки: ") +
    run.mistakes +
    "/3" +
    (seconds === null
      ? ""
      : " · " + Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0"));
  if (!run.finished && seconds === 0 && !runBusy && tab === "learn") {
    runBusy = true;
    api("challenges/" + run.id)
      .then(showRun)
      .catch(error)
      .finally(() => (runBusy = false));
  }
}
async function beginRun(mode, duration) {
  if (runBusy) return;
  runBusy = true;
  try {
    $("runFeedback").textContent = "";
    showRun(await api("challenges/start", { mode, duration }));
  } catch (e) {
    error(e);
  } finally {
    runBusy = false;
  }
}
async function submitRun(move) {
  if (runBusy || !run || run.finished) return;
  runBusy = true;
  lessonBusy = true;
  try {
    const j = await api("challenges/" + run.id + "/move", { cursor: run.cursor, move });
    showRun(j);
    if (!j.finished)
      $("runFeedback").textContent = j.correct ? tr("Верно!") : tr("Ошибка. Следующая задача.");
  } catch (e) {
    error(e);
  } finally {
    lessonBusy = false;
    runBusy = false;
  }
}
$("rush3").onclick = () => beginRun("rush", 180);
$("rush5").onclick = () => beginRun("rush", 300);
$("survival").onclick = () => beginRun("survival", 0);
$("endRun").onclick = async () => {
  if (!run || runBusy) return;
  runBusy = true;
  try {
    showRun(await api("challenges/" + run.id + "/stop", {}));
    $("lessonBack").hidden = false;
  } catch (e) {
    error(e);
  } finally {
    runBusy = false;
  }
};
setInterval(updateRunClock, 500);
async function loadLeagues() {
  try {
    const j = await api("leagues"),
      b = $("leagueBody");
    b.replaceChildren();
    if (!j.eligible) {
      b.append(node("p", tr("Лиги доступны подтверждённым аккаунтам Telegram.")));
      return;
    }
    b.append(
      node("h3", j.tiers[j.tier] + tr(" лига")),
      node(
        "p",
        tr("Очки: ") +
          j.points +
          (j.target ? " / " + j.target : tr(" · Высшая лига")) +
          (j.rank ? tr(" · Место ") + j.rank : "")
      ),
      node(
        "small",
        tr("Новая неделя: ") +
          j.ends +
          tr(" (UTC). Победа +3, ничья +1. Для повышения набери цель за неделю.")
      )
    );
    if (j.target) {
      const bar = node("progress");
      bar.max = j.target;
      bar.value = Math.min(j.points, j.target);
      b.append(bar);
    }
    for (const [i, x] of j.leaders.entries())
      b.append(
        node(
          "div",
          i + 1 + ". " + localizedName(x.name) + " — " + x.points + (x.mine ? tr(" (ты)") : ""),
          "rankrow"
        )
      );
    if (!j.leaders.length) b.append(node("p", tr("Пока никто не набрал очков.")));
    b.append(node("small", j.tiers.join(" → ")));
  } catch (e) {
    error(e);
  }
}
function staticBoard(id, fen, last = "", handler = null, selection = "", legal = []) {
  const b = $(id),
    pos = parse(fen);
  b.replaceChildren();
  const targets = legal.filter((m) => selection && m.startsWith(selection)).map((m) => m.slice(2, 4));
  for (let r = 8; r >= 1; r--)
    for (const file of "abcdefgh") {
      const sq = file + r,
        p = pos[sq],
        el = node(
          handler ? "button" : "div",
          undefined,
          "sq " + ((r + "abcdefgh".indexOf(file)) % 2 ? "dark" : "light")
        );
      if (handler) {
        el.type = "button";
        el.onclick = () => handler(sq);
        el.setAttribute("aria-label", sq);
      }
      if (last && (last.slice(0, 2) === sq || last.slice(2, 4) === sq)) el.classList.add("last");
      if (selection === sq) el.classList.add("selected");
      if (targets.includes(sq)) {
        el.classList.add("target");
        if (p) el.classList.add("capture");
      }
      if (p) {
        const d = node("div", undefined, "piece");
        d.append(makePiece(p));
        el.append(d);
      }
      b.append(el);
    }
  updatePrefs();
}
async function loadWatch() {
  if (!authReady) return;
  watchId = "";
  $("watchArea").hidden = true;
  $("watchList").hidden = false;
  try {
    const j = await api("watch"),
      list = $("watchList");
    list.replaceChildren();
    if (!j.items.length) list.append(node("p", tr("Сейчас нет открытых партий.")));
    for (const x of j.items)
      list.append(
        btn(
          localizedName(x.white) + " — " + localizedName(x.black) + " · " + x.plies + tr(" ходов"),
          () => {
            watchId = x.id;
            $("watchList").hidden = true;
            $("watchArea").hidden = false;
            pullWatch();
          },
          "lessonpick"
        )
      );
  } catch (e) {
    error(e);
  }
}
async function pullWatch() {
  if (!watchId || watchBusy || tab !== "watch" || document.hidden || !navigator.onLine) return;
  const id = watchId;
  watchBusy = true;
  try {
    const j = await api("watch/" + id);
    if (id !== watchId) return;
    $("watchNames").textContent = localizedName(j.white) + " — " + localizedName(j.black);
    if ($("watchBoard").dataset.fen !== j.fen) {
      staticBoard("watchBoard", j.fen, j.last);
      $("watchBoard").dataset.fen = j.fen;
    }
    const fmt = (t) => Math.floor(t / 60000) + ":" + String(Math.floor(t / 1000) % 60).padStart(2, "0");
    $("watchClocks").textContent =
      (j.seconds ? fmt(j.white_ms) + " / " + fmt(j.black_ms) + " · " : "") +
      (j.result || tr("Ход: ") + (j.turn === "white" ? tr("белые") : tr("чёрные")));
    if (j.result) watchId = "";
  } catch (e) {
    error(e);
    loadWatch();
  } finally {
    watchBusy = false;
  }
}
$("refreshWatch").onclick = loadWatch;
$("closeWatch").onclick = loadWatch;
setInterval(pullWatch, 2000);
$("allowWatch").onchange = () =>
  action(async () => {
    await api("room/" + state.id + "/watch", { allow: $("allowWatch").checked });
    accept(await api("room/" + state.id));
  });
$("retryError").onclick = async () => {
  try {
    const id = reviewRoom,
      ply = reviewIndex,
      j = await api("room/" + id + "/retry?ply=" + ply);
    if (reviewRoom !== id || reviewIndex !== ply) return;
    retryData = { ...j, id, ply };
    retrySelected = "";
    $("retryArea").hidden = false;
    $("analysisStatus").textContent = tr("Найди лучший ход вместо ошибки.");
    $("retryMessage").textContent = tr("Выбери фигуру и ход.");
    renderRetry();
  } catch (e) {
    error(e);
  }
};
function renderRetry() {
  if (retryData)
    staticBoard("retryBoard", retryData.fen, "", chooseRetry, retrySelected, retryData.legal);
}
async function chooseRetry(sq) {
  if (!retryData || retryBusy) return;
  const d = retryData,
    options = d.legal.filter((m) => retrySelected && m.slice(0, 4) === retrySelected + sq);
  if (!options.length) {
    retrySelected = d.legal.some((m) => m.startsWith(sq)) && retrySelected !== sq ? sq : "";
    renderRetry();
    return;
  }
  if (options.length > 1) {
    const box = $("retryMessage");
    box.replaceChildren(node("span", tr("Выбери превращение:")));
    for (const m of options)
      box.append(promotionButton(m[4], d.fen.split(" ")[1] === "w", () => sendRetry(d, m)));
    return;
  }
  await sendRetry(d, options[0]);
}
async function sendRetry(d, move) {
  if (retryBusy || retryData !== d) return;
  retryBusy = true;
  try {
    const j = await api("room/" + d.id + "/retry/move", { ply: d.ply, move });
    if (retryData !== d) return;
    $("retryMessage").textContent = j.message;
    if (j.correct) {
      d.fen = j.fen;
      d.legal = [];
      retrySelected = "";
      renderRetry();
    }
  } catch (e) {
    error(e);
  } finally {
    retryBusy = false;
  }
}
$("closeRetry").onclick = () => showAnalysis();

let historyCache = [],
  replayTimer = null;
const preferenceRows = [
  ["coords", "Координаты", "no-coords", "on"],
  ["hints", "Подсказки ходов", "no-hints", "on"],
  ["last", "Последний ход", "no-last", "on"],
  ["check", "Подсветка шаха", "no-check", "on"],
  ["material", "Взятые фигуры и материал", "no-material", "on"],
  ["moves", "Список ходов", "no-moves", "on"],
  ["haptics", "Вибрация", null, "on"],
  ["contrast", "Контрастная доска", "contrast-board", "off"],
  ["low-time", "Предупреждение о времени", null, "on"],
];
function applyNewPrefs() {
  for (const [key, label, cls, def] of preferenceRows)
    if (cls)
      document.body.classList.toggle(
        cls,
        cls === "contrast-board" ? pref(key, def) === "on" : pref(key, def) === "off"
      );
  lastClockText = {};
  if (state) clocks();
}
function openSettings() {
  const box = $("settingsOptions");
  box.replaceChildren();
  for (const [key, label, cls, def] of preferenceRows) {
    const row = node("label", undefined, "pref-row"),
      input = node("input");
    input.type = "checkbox";
    input.checked = pref(key, def) === "on";
    input.onchange = () => {
      savePref(key, input.checked ? "on" : "off");
      applyNewPrefs();
    };
    row.append(input, node("span", tr(label)));
    box.append(row);
  }
  $("animationSpeed").value = pref("anim-speed", "normal");
  $("settingsDialog").showModal();
}
$("settingsOpen").onclick = openSettings;
$("settingsClose").onclick = () => $("settingsDialog").close();
$("animationSpeed").onchange = () => savePref("anim-speed", $("animationSpeed").value);
$("languageSelect").value = locale;
$("languageSelect").onchange = () => {
  const lang = $("languageSelect").value;
  if (!["ru", "en", "uz"].includes(lang) || lang === locale) return;
  try {
    localStorage.setItem("nex-language", lang);
    sessionStorage.setItem("nex-resume", JSON.stringify({ tab, id: state?.id || "" }));
  } catch (_) {}
  location.reload();
};
$("focusGame").onclick = () => {
  document.body.classList.toggle("focus-game");
  cancelDrag(false);
  if (state) drawBoard();
};
function refreshConnection() {
  if (tab !== "game") return;
  const label =
    navigator.onLine === false
      ? tr("Нет сети")
      : !socketRoom
        ? tr("Сервер")
        : socket?.readyState === 1
          ? tr("Онлайн · WebSocket")
          : tr("Резервное соединение");
  const text = label + (latency === null || !navigator.onLine ? "" : " · " + latency + " " + tr("мс"));
  if ($("connectionLabel").textContent !== text) $("connectionLabel").textContent = text;
}
function favoriteIds() {
  try {
    const x = JSON.parse(pref("favorite-games", "[]"));
    return new Set(Array.isArray(x) ? x.filter((s) => typeof s === "string") : []);
  } catch (_) {
    return new Set();
  }
}
function filterHistory(games, query, mode, result, onlyFavorites, favs) {
  const q = query.trim().toLocaleLowerCase();
  return games.filter(
    (g) =>
      (!mode || g.mode === mode) &&
      (!q || (g.white + " " + g.black).toLocaleLowerCase().includes(q)) &&
      (!onlyFavorites || favs.has(g.id)) &&
      (!result ||
        (result === "active"
          ? !g.result
          : result === "done"
            ? ["1-0", "0-1", "1/2-1/2"].includes(g.result)
            : g.result === result))
  );
}
function renderHistory() {
  const list = $("historyList"),
    favs = favoriteIds(),
    games = filterHistory(
      historyCache,
      $("historySearch").value,
      $("historyMode").value,
      $("historyResult").value,
      $("historyFavorites").checked,
      favs
    );
  list.replaceChildren();
  if (!games.length) {
    list.textContent = tr("Нет подходящих партий");
    return;
  }
  for (const g of games) {
    const row = node("div", undefined, "historyrow"),
      button = node(
        "button",
        localizedName(g.white) + " — " + (localizedName(g.black) || tr("Ожидание")),
        "historyitem"
      );
    button.append(
      node("small", (tr(g.result) || tr("В процессе")) + " · " + g.plies + tr(" полуходов"))
    );
    button.onclick = () =>
      action(async () => {
        accept(await api("room/" + g.id));
        page("game");
      });
    const favorite = btn(
      "",
      () => {
        const ids = favoriteIds();
        if (ids.has(g.id)) ids.delete(g.id);
        else ids.add(g.id);
        savePref("favorite-games", JSON.stringify([...ids].slice(-200)));
        renderHistory();
      },
      "fav"
    );
    favorite.append(symbol("star", 20));
    favorite.setAttribute(
      "aria-label",
      tr(favs.has(g.id) ? "Убрать из избранного" : "Добавить в избранное")
    );
    favorite.setAttribute("aria-pressed", String(favs.has(g.id)));
    if(g.grandmaster||g.assisted)button.append(node("small",g.grandmaster?"♛ NEX Grandmaster · AI":tr("Тренировочная партия с помощью ИИ · вне статистики")));
    row.append(button, favorite);
    list.append(row);
  }
}
$("historySearch").oninput = renderHistory;
$("historyMode").onchange = renderHistory;
$("historyResult").onchange = renderHistory;
$("historyFavorites").onchange = renderHistory;
function stopReplay() {
  if (replayTimer !== null) {
    clearInterval(replayTimer);
    replayTimer = null;
  }
  $("reviewAuto").textContent = tr("Воспроизвести");
}
$("reviewAuto").onclick = () => {
  if (replayTimer !== null) {
    stopReplay();
    return;
  }
  if (reviewFrames.length < 2) return;
  if (reviewIndex >= reviewFrames.length - 1) {
    reviewIndex = 0;
    paintReview();
  }
  $("reviewAuto").textContent = tr("Пауза");
  replayTimer = setInterval(() => {
    if (!$("reviewDialog").open || reviewIndex >= reviewFrames.length - 1) {
      stopReplay();
      return;
    }
    reviewIndex++;
    paintReview();
  }, 900);
};
$("reviewDialog").addEventListener("close", stopReplay);
$("downloadPgn").onclick = () => {
  if (!reviewRoom || !$("pgnText").value) return;
  const url = URL.createObjectURL(
      new Blob([$("pgnText").value], { type: "application/x-chess-pgn;charset=utf-8" })
    ),
    a = document.createElement("a");
  a.href = url;
  a.download = "nex-chess-" + reviewRoom + ".pgn";
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
};
$("copyFen").onclick = async () => {
  const fen = reviewFrames[reviewIndex]?.fen;
  if (!fen) return;
  try {
    await navigator.clipboard.writeText(fen);
    $("analysisStatus").textContent = tr("FEN скопирован");
  } catch (_) {
    window.prompt("FEN", fen);
  }
};
$("lessonHint").onclick = async () => {
  const l = activeLesson;
  if (!l || lessonDone || lessonBusy) return;
  if (l.challenge || (run && !run.finished)) {
    $("lessonMessage").textContent = tr("Подсказки недоступны в испытаниях");
    return;
  }
  try {
    const result = await api("puzzles/" + l.id + "/hint");
    if (activeLesson === l) {
      lessonSelection = result.square;
      drawLesson();
      $("lessonMessage").textContent = tr("Начни с клетки ") + result.square;
    }
  } catch (e) {
    error(e);
  }
};
applyNewPrefs();
setInterval(refreshConnection, 1000);

let ownerReady = false,
  autoRunning = false,
  autoTimer = null,
  autoInFlight = false,
  autoEpoch = 0;
function updateAutoControls() {
  const visible = ownerReady && state?.mode === "demo" && !state.result;
  $("autoControls").hidden = !visible;
  $("autoPause").textContent = tr(autoRunning ? "Пауза" : "Продолжить");
}
function stopAuto() {
  autoRunning = false;
  autoEpoch++;
  if (autoTimer !== null) {
    clearTimeout(autoTimer);
    autoTimer = null;
  }
  if (state) updateAutoControls();
}
function scheduleAuto() {
  if (
    !autoRunning ||
    autoTimer !== null ||
    autoInFlight ||
    document.hidden ||
    tab !== "game" ||
    state?.mode !== "demo" ||
    state.result
  )
    return;
  autoTimer = setTimeout(() => {
    autoTimer = null;
    stepAuto();
  }, 550);
}
async function stepAuto() {
  if (
    !ownerReady ||
    !autoRunning ||
    autoInFlight ||
    busy ||
    document.hidden ||
    tab !== "game" ||
    state?.mode !== "demo" ||
    state.result
  ) {
    scheduleAuto();
    return;
  }
  const id = state.id,
    ply = state.moves.length,
    epoch = autoEpoch;
  autoInFlight = true;
  busy = true;
  generation++;
  try {
    const next = await api("admin/auto/" + id + "/step", { ply, level: Number($("autoLevel").value) });
    if (state?.id === id) accept(next);
  } catch (e) {
    stopAuto();
    error(e);
  } finally {
    busy = false;
    generation++;
    autoInFlight = false;
    if (state?.id === id) render();
    if (epoch === autoEpoch && autoRunning) scheduleAuto();
    else if (autoRunning) scheduleAuto();
  }
}
$("autoStart").onclick = async () => {
  if (!ownerReady || busy || autoInFlight) return;
  stopAuto();
  await action(async () => {
    accept(await api("admin/auto/start", { level: Number($("autoLevel").value) }));
    $("adminDialog").close();
    page("game");
    autoRunning = true;
    updateAutoControls();
    scheduleAuto();
  });
};
$("autoPause").onclick = () => {
  if (!ownerReady || state?.mode !== "demo" || state.result) return;
  if (autoRunning) {
    stopAuto();
    return;
  }
  autoRunning = true;
  updateAutoControls();
  scheduleAuto();
};
document.addEventListener("visibilitychange", () => {
  if (document.hidden) stopAuto();
});

let adminData = null,
  adminOffset = 0,
  adminTotal = 0,
  adminBusy = false,
  adminReportSeq = 0;
function adminStatus(message) {
  $("adminStatus").textContent = String(message || "");
}
function fillAdminSelect(id, items) {
  const el = $(id),
    old = el.value;
  el.replaceChildren();
  for (const item of items) {
    const opt = node("option", item.title);
    opt.value = item.id;
    el.append(opt);
  }
  if (items.some((x) => x.id === old)) el.value = old;
}
async function adminRefresh() {
  try {
    const data = await api("admin/catalog");
    adminData = data;
    fillAdminSelect(
      "adminGroup",
      ["all", "people", "play", "rating", "study", "audit"].map((id, i) => ({
        id: i ? id : "",
        title: tr(
          ["Все разделы", "Игроки", "Партии", "Рейтинг", "Задачи и анализ", "Журнал действий"][i]
        ),
      }))
    );
    filterReports();
    $("systemStatus").textContent =
      "NEX " +
      data.system.version +
      " · " +
      data.system.database +
      " · " +
      data.system.channel +
      " · Stockfish " +
      tr(data.system.engine ? "доступен" : "недоступен");
    fillAdminSelect("adminAction", data.actions);
    const metrics = $("adminMetrics");
    metrics.replaceChildren();
    for (const [key, value] of Object.entries({
      ...data.counts,
      functions: data.reports.length * 2 + data.actions.length,
      database: data.database,
    })) {
      const metric = node("div");
      metric.append(node("small", tr(key)), node("strong", String(value)));
      metrics.append(metric);
    }
    $("adminSwitches").textContent = Object.entries(data.switches)
      .map(([k, v]) => tr(k) + " · " + tr(v ? "вкл" : "выкл"))
      .join(" · ");
    adminActionChanged();
    adminStatus(tr("Владелец подтверждён") + " · " + data.owner);
  } catch (e) {
    adminStatus(e.message);
  }
}
async function adminLoad(reset = false) {
  if (!adminData) return;
  if (reset) adminOffset = 0;
  const key = $("adminReport").value,
    seq = ++adminReportSeq,
    q = $("adminSearch").value;
  try {
    const data = await api(
      "admin/report/" + key + "?offset=" + adminOffset + "&q=" + encodeURIComponent(q)
    );
    if (seq !== adminReportSeq) return;
    adminTotal = data.total;
    adminOffset = data.offset;
    $("adminPage").textContent =
      (data.total ? data.offset + 1 : 0) +
      "–" +
      Math.min(data.offset + data.items.length, data.total) +
      " / " +
      data.total;
    $("adminPrev").disabled = adminOffset === 0;
    $("adminNext").disabled = adminOffset + 50 >= adminTotal;
    const table = node("table"),
      head = node("tr");
    for (const field of data.fields) head.append(node("th", tr(field)));
    table.append(head);
    for (const row of data.items) {
      const trEl = node("tr");
      for (const field of data.fields) {
        const val = row[field] ?? "";
        const td = node(
          "td",
          ["mode", "category", "result"].includes(field)
            ? tr(String(val))
            : ["name", "white_name", "black_name"].includes(field)
              ? localizedName(String(val))
              : String(val)
        );
        td.title = String(val);
        trEl.append(td);
      }
      trEl.onclick = () => {
        $("adminTarget").value = String(row.player ?? row.profile_id ?? row.id ?? "");
      };
      table.append(trEl);
    }
    $("adminTable").replaceChildren(table);
  } catch (e) {
    adminStatus(e.message);
  }
}
function adminActionChanged() {
  const spec = adminData?.actions.find((a) => a.id === $("adminAction").value);
  $("adminTarget").hidden = spec?.target === "none";
  $("adminTarget").placeholder =
    spec?.target === "player"
      ? "tg:123… / guest:…"
      : spec?.target === "integer"
        ? tr("Номер заявки")
        : "UUID";
  if (spec?.target === "none") $("adminTarget").value = "";
}
$("adminOpen").onclick = async () => {
  $("adminDialog").showModal();
  await adminRefresh();
  await adminLoad(true);
};
$("adminClose").onclick = () => $("adminDialog").close();
$("adminRefresh").onclick = async () => {
  await adminRefresh();
  await adminLoad(true);
};
$("adminLoad").onclick = () => adminLoad(true);
$("adminReport").onchange = () => adminLoad(true);
$("adminPrev").onclick = () => {
  adminOffset = Math.max(0, adminOffset - 50);
  adminLoad();
};
$("adminNext").onclick = () => {
  if (adminOffset + 50 < adminTotal) {
    adminOffset += 50;
    adminLoad();
  }
};
$("adminExport").onclick = async () => {
  try {
    const key = $("adminReport").value,
      r = await fetch(
        "/api/admin/export/" +
          key +
          "?offset=" +
          adminOffset +
          "&q=" +
          encodeURIComponent($("adminSearch").value),
        { credentials: "same-origin", cache: "no-store" }
      );
    if (!r.ok) throw Error(tr("Экспорт") + " · " + r.status);
    const url = URL.createObjectURL(await r.blob()),
      a = node("a");
    a.href = url;
    a.download = "nex-" + key + ".csv";
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (e) {
    adminStatus(e.message);
  }
};
$("adminAction").onchange = adminActionChanged;
$("adminExecute").onclick = async () => {
  if (adminBusy || !adminData) return;
  const key = $("adminAction").value,
    spec = adminData.actions.find((a) => a.id === key);
  if (!spec) return;
  let target = spec.target === "none" ? "" : $("adminTarget").value.trim();
  if (spec.target === "player" && /^\d+$/.test(target)) target = "tg:" + target;
  const reason = $("adminReason").value.trim();
  if (reason.length < 3) {
    adminStatus(tr("Укажи причину (минимум 3 символа)."));
    return;
  }
  if (!confirm(spec.title + "\n" + target + "\n" + reason)) return;
  adminBusy = true;
  $("adminExecute").disabled = true;
  try {
    const result = await api("admin/action/" + key, { target, reason, confirm: key });
    $("adminReason").value = "";
    await adminRefresh();
    await adminLoad();
    adminStatus(tr("Изменения сохранены"));
  } catch (e) {
    adminStatus(e.message);
  } finally {
    adminBusy = false;
    $("adminExecute").disabled = false;
  }
};

let socket = null,
  socketRoom = "",
  socketRetry = 0,
  polling = false,
  dirty = false,
  lastPull = 0;
function syncSocket() {
  const id =
    tab === "game" &&
    state &&
    ["match", "friend"].includes(state.mode) &&
    (!state.result || (state.result !== "aborted" && !state.rematch_room))
      ? state.id
      : "";
  if (socketRoom !== id) {
    if (socket) {
      socket.onclose = null;
      socket.close();
    }
    socket = null;
    socketRoom = id;
    socketRetry = 0;
  }
  if (!navigator.onLine || !id || socket || Date.now() < socketRetry || !window.WebSocket) return;
  try {
    const ws = new WebSocket(
      (location.protocol === "https:" ? "wss:" : "ws:") + "//" + location.host + "/ws/room/" + id
    );
    socket = ws;
    ws.onmessage = () => {
      if (socket === ws) {
        dirty = true;
        refreshRoom();
      }
    };
    ws.onclose = () => {
      if (socket === ws) {
        socket = null;
        socketRetry = Date.now() + 3000;
      }
    };
    ws.onerror = () => {
      try {
        ws.close();
      } catch (e) {}
    };
  } catch (e) {
    socketRetry = Date.now() + 3000;
  }
}
async function refreshRoom() {
  if (!state || busy || polling || tab !== "game" || document.hidden || !navigator.onLine) return;
  polling = true;
  dirty = false;
  lastPull = Date.now();
  const id = state.id,
    version = generation;
  try {
    const s = await api("room/" + id);
    if (tab === "game" && !busy && generation === version && state.id === id) {
      accept(s);
      if (s.rematch_room) await followRematch(s.rematch_room);
    }
  } catch (e) {
    error(e);
  } finally {
    polling = false;
  }
}
setInterval(() => {
  if (!state || document.hidden || tab !== "game" || !navigator.onLine) return;
  syncSocket();
  const remaining = state[state.turn + "_ms"] - (Date.now() - received);
  if (
    (socketRoom && (dirty || Date.now() - lastPull >= (socket?.readyState === 1 ? 18000 : 1450))) ||
    (!state.result && !state.waiting && state.seconds && remaining <= 0 && Date.now() - lastPull > 500)
  )
    refreshRoom();
}, 300);
setInterval(() => {
  if (tab === "game" && !document.hidden && !state?.result) clocks();
}, 200);
window.addEventListener("offline", () => {
  socket?.close();
  refreshConnection();
});
window.addEventListener("online", () => {
  socketRetry = 0;
  syncSocket();
  refreshRoom();
});
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && tab === "game") refreshRoom();
});

(async () => {
  try {
    tg?.ready();
    tg?.expand();
    try {
      tg?.disableVerticalSwipes?.();
    } catch (_) {}
    if (/tgWebAppData=/i.test(location.hash) && !tg?.initData) {
      throw Error(tr("Не удалось подключиться к Telegram."));
    }
    const j = await api("auth", { initData: tg?.initData || "" });
    authReady = true;
    account = j;
    premiumState=j.premium||premiumState;
    updatePrefs();
    $("rated").disabled = !j.telegram;
    document.querySelectorAll("[data-mode],#join").forEach((el) => (el.disabled = false));
    ownerReady = !!j.admin;
    $("grandmasterStart").hidden=!ownerReady;
    $("adminOpen").hidden = !j.admin;
    const code = tg?.initDataUnsafe?.start_param || new URLSearchParams(location.search).get("room");
    let resume = null;
    try {
      resume = JSON.parse(sessionStorage.getItem("nex-resume") || "null");
      sessionStorage.removeItem("nex-resume");
    } catch (_) {}
    if (resume) {
      if (resume.id) {
        try {
          accept(await api("room/" + resume.id));
        } catch (_) {}
      }
      page(
        resume.tab === "game" && !state
          ? "home"
          : ["home", "game", "history", "profile", "learn", "watch"].includes(resume.tab)
            ? resume.tab
            : "home"
      );
    } else if (code) join(code);
    else {
      const a = await api("active");
      if (a.id) {
        accept(await api("room/" + a.id));
        page("game");
      } else dashboard();
    }
  } catch (e) {
    error(e);
    $("error").append(btn(tr("Повторить"), () => location.reload()));
  }
})();

const premiumCopy={
 ru:{closed:"Продажи пока закрыты",deep:"Глубокий анализ",features:"История до 200 партий, глубокий анализ, 4 темы доски, значок в профиле. Разовая покупка, без автопродления.",active:"Активен до",inactive:"Premium не активен",days:"дн.",bot:"Откройте этого бота в Telegram и отправьте /premium."},
 en:{closed:"Sales not open yet",deep:"Deep analysis",features:"Up to 200 games in history, deep analysis, 4 board themes, profile badge. One-time purchase, no auto-renewal.",active:"Active until",inactive:"Premium inactive",days:"days",bot:"Open this bot in Telegram and send /premium."},
 uz:{closed:"Savdo hali ochilmagan",deep:"Chuqur tahlil",features:"200 tagacha o‘yin tarixi, chuqur tahlil, 4 taxta mavzusi, profil belgisi. Bir martalik to‘lov, avtomatik uzaytirilmaydi.",active:"Amal qilish muddati",inactive:"Premium faol emas",days:"kun",bot:"Telegramda shu botni oching va /premium yuboring."}
};
function premiumText(key){return (premiumCopy[document.documentElement.lang]||premiumCopy.ru)[key]}
let premiumBot="";
async function refreshPremium(){
 if(!authReady)return;
 try{
  const data=await api("premium");premiumState=data;premiumBot=data.bot;
  $("premiumOpen").textContent=premiumActive()?"⭐ NEX Premium":"Premium ⭐";
  $("premiumStatus").textContent=(data.creator?"♛ NEX Creator · Lifetime Premium":premiumActive()?premiumText("active")+" "+data.expires.slice(0,10)+" UTC":premiumText("inactive"))+(data.sales?"":" · "+premiumText("closed"));
  updatePrefs();
 }catch(e){$("premiumStatus").textContent=e.message}
}
$("premiumOpen").onclick=async()=>{
 $("premiumFeatures").textContent=premiumText("features");
 $("premiumPlans").replaceChildren(...[[7,30],[30,100],[90,250],[365,800]].map(([days,stars])=>node("p",days+" "+premiumText("days")+" · "+stars+" ⭐")));
 $("premiumDialog").showModal();await refreshPremium();
};
$("premiumClose").onclick=()=>$("premiumDialog").close();
$("premiumBuy").onclick=()=>{
 if(!/^[a-zA-Z0-9_]{5,32}$/.test(premiumBot)){ $("premiumStatus").textContent=premiumText("bot");return }
 const url="https://t.me/"+premiumBot;
 if(tg?.openTelegramLink)tg.openTelegramLink(url);else window.open(url,"_blank","noopener");
 $("premiumStatus").textContent=premiumText("bot");
};
$("deepAnalyze").onclick=async()=>{
 if(!premiumActive()){$("premiumOpen").onclick();return}
 if(analysisBusy||!reviewIndex||!reviewRoom)return;
 const id=reviewRoom,i=reviewIndex;analysisBusy=true;showAnalysis();let failure="";
 let result=null;
 try{result=await api("room/"+id+"/analysis/deep",{ply:i})}
 catch(e){failure=e.message}
 finally{analysisBusy=false;showAnalysis();if(reviewRoom===id&&reviewIndex===i){if(failure)$("analysisStatus").textContent=failure;else if(result)$("analysisStatus").textContent=premiumText("deep")+" · "+tr(result.classification)+tr(" · лучший: ")+result.best+tr(" · точность хода ")+result.accuracy+tr("% · глубина ")+result.depth+" · PV: "+(result.pv||[]).join(" ")}}
};
document.addEventListener("visibilitychange",()=>{if(!document.hidden&&authReady)refreshPremium()});

let creatorBusy=false,creatorHintSquares=[];
function clearHintMarks(){creatorHintSquares=[];document.querySelectorAll(".creator-hint-square").forEach(el=>el.classList.remove("creator-hint-square"))}
function updateCreatorControls(){
 const valid=!!state&&!state.result&&!state.waiting&&!state.rated;
 const bot=valid&&state.mode==="bot"&&state.color==="white";
 const friend=valid&&state.mode==="friend";
 $("grandmasterNotice").hidden=!state?.grandmaster;
 $("creatorControls").hidden=!(ownerReady&&(bot||friend));
 $("creatorWin").hidden=!bot;
 $("creatorWin").disabled=busy||creatorBusy;
 $("creatorHint").disabled=busy||creatorBusy||!state?.can_move||(!bot&&!state?.coach_allowed);
 $("coachConsent").hidden=!(valid&&state.coach_invite);
 $("coachAllow").checked=!!state?.coach_allowed;
 $("friendAutoAllow").checked=!!state?.auto_allowed;
 $("friendAuto").hidden=!(ownerReady&&friend);
 $("friendAutoLevel").hidden=!(ownerReady&&friend);
 $("friendAuto").disabled=!friend||!state?.auto_allowed||creatorBusy;
 $("friendAuto").textContent=tr(friendAutoRunning?"Остановить автоигру":"Автоигра");
 $("creatorHint").disabled=$("creatorHint").disabled||friendAutoRunning;
 const notice=$("assistanceNotice");
 notice.hidden=!(state?.mode==="friend"&&(state.assisted||state.auto_allowed||state.coach_allowed));
 notice.textContent=tr(state?.assisted?"Тренировочная партия с помощью ИИ · вне статистики":state?.auto_allowed?"Автоигра Stockfish разрешена":"Подсказки Stockfish разрешены");
 scheduleFriendAuto();
 if(ownerReady&&friend&&!state.coach_allowed&&!state.auto_allowed)$("creatorFeedback").textContent=tr("Нужно согласие соперника");
}
$("creatorHint").onclick=async()=>{
 if(!ownerReady||creatorBusy||busy||!state?.can_move)return;
 const id=state.id,ply=state.moves.length;
 creatorBusy=true;updateCreatorControls();
 try{
  const j=await api("admin/room/"+id+"/hint",{ply});
  if(state?.id!==id||state.moves.length!==ply||!state.can_move)return;
  clearHintMarks();selected=j.move.slice(0,2);drawBoard();
  for(const sq of [j.move.slice(0,2),j.move.slice(2,4)])cells.get(sq)?.classList.add("creator-hint-square");
  const goals={mate:"Мат",promotion:"Превращение пешки",king_safety:"Безопасность короля",defense:"Защита фигур",capture_queen:"Взятие ферзя",capture_pawn:"Взятие пешки",capture:"Взятие",center:"Контроль центра",development:"Развитие фигур",pawns:"Продвижение пешек",pressure:"Давление на фигуры",mobility:"Улучшение подвижности",king_activity:"Активизация короля",position:"Улучшение позиции",forks:"Вилка",pins:"Связка",material:"Материальное преимущество",open_files:"Открытая линия"};
 $("creatorFeedback").textContent=tr("Подсказка")+" · "+j.san+" ("+j.move+")"+(j.goal?" · "+tr(goals[j.goal]||"Улучшение позиции"):"")+(j.check&&!j.mate?" · "+tr("Шах"):"");
 }catch(e){$("creatorFeedback").textContent=e.message}
 finally{creatorBusy=false;if(state)updateCreatorControls()}
};
$("creatorWin").onclick=()=>{
 if(!ownerReady||creatorBusy||busy||state?.mode!=="bot"||state.result)return;
 if(!confirm(tr("Завершить как тестовую победу? Она не учитывается в статистике.")))return;
 const id=state.id;action(async()=>{const j=await api("admin/room/"+id+"/win-test",{confirm:true});if(state?.id===id)accept(j)});
};
$("coachAllow").onchange=async()=>{
 if(!state?.coach_invite||state.result)return;
 const id=state.id;
 try{await api("room/"+id+"/coach/consent",{allowed:$("coachAllow").checked});if(state?.id===id)accept(await api("room/"+id))}
 catch(e){error(e);$("coachAllow").checked=!!state?.coach_allowed}
};
$("botReconnect").onclick=async()=>{
 if(!ownerReady)return;
 $("botReconnect").disabled=true;
 try{const j=await api("admin/bot/reconnect",{});$("botDiagnostics").textContent=j.message+" · @"+(j.bot||"")+" · pending "+(j.pending??0)}
 catch(e){$("botDiagnostics").textContent=e.message}
 finally{$("botReconnect").disabled=false}
};

let friendAutoRunning=false,friendAutoTimer=null,friendAutoPending=false;
function stopFriendAuto(){
 friendAutoRunning=false;
 if(friendAutoTimer!==null){clearTimeout(friendAutoTimer);friendAutoTimer=null}
 if(state&&state.mode==="friend")$("friendAuto").textContent=tr("Автоигра");
}
function friendAutoReady(){
 return ownerReady&&friendAutoRunning&&tab==="game"&&!document.hidden&&navigator.onLine&&state?.mode==="friend"&&!state.rated&&!state.result&&state.auto_allowed&&state.can_move;
}
function scheduleFriendAuto(){
 if(!friendAutoReady()||friendAutoTimer!==null||friendAutoPending)return;
 friendAutoTimer=setTimeout(()=>{friendAutoTimer=null;stepFriendAuto()},650);
}
async function stepFriendAuto(){
 if(!friendAutoReady())return;
 if(busy||creatorBusy||friendAutoPending){scheduleFriendAuto();return}
 const id=state.id,ply=state.moves.length;
 friendAutoPending=true;
 try{
  await action(async()=>{
   try{
    const next=await api("admin/room/"+id+"/friend-step",{ply,level:Number($("friendAutoLevel").value)});
    if(state?.id===id)accept(next);
   }catch(e){stopFriendAuto();if(state?.id===id){try{accept(await api("room/"+id))}catch(_){}}throw e}
  });
 }finally{friendAutoPending=false;if(state?.id===id)updateCreatorControls()}
}
$("friendAuto").onclick=()=>{
 if(friendAutoRunning){stopFriendAuto();updateCreatorControls();return}
 if(!ownerReady||state?.mode!=="friend"||!state.auto_allowed||state.rated||state.result)return;
 friendAutoRunning=true;premove=null;selected="";clearHintMarks();drawBoard();updateCreatorControls();
};
$("friendAutoAllow").onchange=async()=>{
 if(!state?.coach_invite||state.result)return;
 const id=state.id;
 $("friendAutoAllow").disabled=true;
 try{
  await api("room/"+id+"/coach/auto-consent",{allowed:$("friendAutoAllow").checked});
  if(state?.id===id)accept(await api("room/"+id));
 }catch(e){error(e);$("friendAutoAllow").checked=!!state?.auto_allowed}
 finally{$("friendAutoAllow").disabled=false}
};
document.addEventListener("visibilitychange",()=>{if(document.hidden){stopFriendAuto();if(state)updateCreatorControls()}});
window.addEventListener("offline",()=>{stopFriendAuto();if(state)updateCreatorControls()});

$("grandmasterStart").onclick=()=>{if(ownerReady&&!busy)start("friend","",true)};
