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
let offlineShell = !!document.body.dataset.offline,
  lastError = "";
const error = (e) => {
  const raw = e?.message || String(e || "");
  const message = /https?:\/\//i.test(raw) ? tr("Нет соединения с сервером.") : raw;
  $("error").textContent = message;
  if (!message) {
    lastError = "";
    return;
  }
  if (message !== lastError && !$("question").open) {
    lastError = message;
    NexAudio.play(75);
    ask(message, "Закрыть", null).then(() => {
      if (lastError === message) {
        $("error").textContent = "";
        lastError = "";
      }
    });
  }
};
async function api(path, data) {
  if (
    (path === "new" &&
      data?.mode === "local" &&
      (data.device || offlineShell || $("deviceOnly").checked || !navigator.onLine)) ||
    path.startsWith("room/device-")
  )
    return DeviceGame.handle(path, data);
  if (offlineShell) {
    if (path === "history") return { games: [] };
    throw Error(tr("Нет соединения с сервером."));
  }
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
  const loading = ["profile", "puzzles", "history", "leagues", "admin/catalog"].includes(path)
    ? setTimeout(() => NexAudio.play(78), 650)
    : null;
  const t0 = performance.now();
  try {
    r = await fetch("/api/" + path, opts);
    latency = Math.round(performance.now() - t0);
  } catch (e) {
    throw Error(
      e.name === "AbortError" ? tr("Сервер не ответил. Повтори попытку.") : tr("Нет соединения с сервером.")
    );
  } finally {
    clearTimeout(timer);
    clearTimeout(loading);
  }
  let j;
  try {
    j = await r.json();
  } catch (e) {
    throw Error(tr("Ошибка сервера (") + r.status + ")");
  }
  if (!r.ok) throw Error(tr(j.error || j.message) || tr("Ошибка ") + r.status);
  try {
    GameAudio.response(path, data, j);
  } catch (error) {
    // Audio must never turn a committed move into a failed request.
    console.warn("Audio event", error.name);
  }
  return path.startsWith("admin/notifications") ? j : localizeData(j);
}
function page(next) {
  if (offlineShell && !["home", "game", "history"].includes(next)) {
    error(tr("Нет соединения с сервером."));
    return;
  }
  document.body.classList.toggle("in-game", next === "game" && !!state);
  if (next !== "game") stopAuto();
  if (next !== "game") {
    document.body.classList.remove("focus-game");
    $("focusGame").setAttribute("aria-pressed", "false");
  }
  if (next === "game" && !state) next = "home";
  if (next === "home" && authReady) {
    DeviceGame.refresh();
    if (!offlineShell && navigator.onLine) dashboard();
    else if (offlineShell && navigator.onLine && document.body.dataset.backOnline) {
      location.reload();
      return;
    }
  }
  window.scrollTo(0, 0);
  if (next !== "game") {
    cancelDrag(false);
    stopAnimation();
    closeTimeline();
  }
  GameAudio.navigate(tab, next, state);
  tab = next;
  syncHost();
  for (const n of ["home", "game", "history", "profile", "learn", "watch"]) $(n).hidden = n !== next;
  document.querySelectorAll("[data-tab]").forEach((x) => {
    const on = x.dataset.tab === (next === "game" ? "home" : next);
    x.classList.toggle("active", on);
    if (on) x.setAttribute("aria-current", "page");
    else x.removeAttribute("aria-current");
  });
  if (next === "history") loadHistory();
  if (next === "game") {
    renderKey = "";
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
function accept(s, verb = "") {
  if (s.mode !== "demo" || s.result) stopAuto();
  const previous = state,
    same = previous?.id === s.id;
  if (
    !same ||
    previous.moves.length !== s.moves.length ||
    s.result ||
    previous.coach_allowed !== s.coach_allowed
  ) {
    $("creatorFeedback").textContent = "";
    clearHintMarks();
  }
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
  state = s;
  received = Date.now();
  const delta = same ? s.moves.length - previous.moves.length : 0;
  if (!same || delta || s.result !== previous?.result) closeTimeline();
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
  GameAudio.transition(previous, s, verb);
  if (s.result && premove) {
    premove = null;
    NexAudio.play(38);
  }
  if (same && !previous.result && s.result) {
    queueResult(s);
  }
  if (delta > 0) {
    const frames = (s.frames || []).filter((f) => f.ply > previous.moves.length + (predicted ? 1 : 0));
    if (tab === "game" && frames.length && paintedFen && placement(paintedFen) !== placement(s.fen))
      animateFrames(frames);
  }
  renderKey = tab === "game" ? renderKey : "";
  if (tab === "game") render();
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

// Hand-drawn silhouettes share the same plinth and visual weight.
const foot = '<path d="M25 76Q19 77 18 87H82Q81 77 75 76Z"/><path d="M27 76h46" fill="none"/>';
const pieceShapes = {
  p: '<path d="M27 79c0-7 7-10 10-17l5-16c-14-9-8-28 8-28s22 19 8 28l5 16c3 7 10 10 10 17Z"/><path d="M37 48h26M31 74h38" fill="none"/><path d="M26 78H74L77 87H23Z"/>',
  r:
    '<path d="M19 14h14v12h10V14h14v12h10V14h14v26l-12 9 2 17 6 10H23l6-10 2-17-12-9Z"/><path fill="none" d="M21 40h58M31 49h38M30 66h40"/>' +
    foot,
  n:
    '<path d="M24 76q1-12 15-20c9-5 12-9 12-17l-10 4-13 12-12-3-1-10 15-19 6-3-3-12 13 8C69 14 83 33 78 76Z"/><path d="M49 21q22 10 19 43M25 45l-3 2M26 75h48" fill="none"/><path d="m34 31 5-2" fill="none" stroke-width="5"/>' +
    foot,
  b:
    '<circle cx="50" cy="13" r="6"/><path d="M50 19C41 27 27 35 28 48q1 8 11 13l-11 15h44L61 61q10-5 11-13c1-13-13-21-22-29Z"/><path d="M60 29 48 45M37 60h26M33 66h34" fill="none"/>' +
    foot,
  q:
    '<path d="m15 28 17 17 0-26 12 21 6-24 6 24 12-21v26l17-17-15 35 4 13H26l4-13Z"/><circle cx="15" cy="25" r="5"/><circle cx="32" cy="16" r="5"/><circle cx="50" cy="11" r="5"/><circle cx="68" cy="16" r="5"/><circle cx="85" cy="25" r="5"/><path d="M27 56q23-8 46 0M30 63h40M30 69h40" fill="none"/>' +
    foot,
  k:
    '<path d="M50 8v19M41 16h18" stroke-width="6"/><path d="M38 36q0-11 12-11t12 11l-12 22Z"/><path d="M50 50C45 29 15 23 16 43c0 10 12 17 15 21l-4 12h46l-4-12c3-4 15-11 15-21C85 23 55 29 50 50Z"/><path d="M31 63q19-7 38 0M31 70q19-6 38 0M50 49v9" fill="none"/>' +
    foot,
};
const pieceCache = new Map();
const NS = "http://www.w3.org/2000/svg";
function makePiece(p) {
  if (pieceCache.has(p)) return pieceCache.get(p).cloneNode(true);
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", "0 0 100 100");
  svg.setAttribute("aria-hidden", "true");
  const white = p === p.toUpperCase();
  const group = document.createElementNS(NS, "g");
  group.setAttribute("fill", white ? "#fffdf5" : "#222b30");
  group.setAttribute("stroke", white ? "#253033" : "#101d22");
  group.setAttribute("stroke-width", "3.5");
  group.setAttribute("stroke-linecap", "round");
  group.setAttribute("stroke-linejoin", "round");
  group.innerHTML = pieceShapes[p.toLowerCase()];
  if (!white)
    for (const detail of group.querySelectorAll('[fill="none"]')) detail.setAttribute("stroke", "#bec6be");
  svg.append(group);
  pieceCache.set(p, svg);
  return svg.cloneNode(true);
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
      el.tabIndex = ri===7 && fi===0 ? 0 : -1;
      el.onfocus = () => {
        for(const cell of cells.values()) cell.tabIndex = cell===el ? 0 : -1;
      };
      el.onkeydown = e => {
        const offset = {ArrowLeft:[-1,0], ArrowRight:[1,0], ArrowUp:[0,-1], ArrowDown:[0,1]}[e.key];
        if(!offset) return;
        e.preventDefault();
        const file=files[fi+offset[0]], rank=ranks[ri+offset[1]];
        if(file && rank) cells.get(file+rank).focus({preventScroll:true});
      };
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
    const inCheck = interactive && state.check && p === (state.turn === "white" ? "K" : "k");
    el.classList.toggle("checked", inCheck);
    el.setAttribute("aria-pressed", String(interactive && selected === sq));
    el.setAttribute(
      "aria-label",
      sq +
        (p ? " " + (p === p.toUpperCase() ? tr("белый") : tr("чёрный")) + " " + names[p.toLowerCase()] : "") +
        (inCheck ? tr(" · Шах") : "") +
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
  return "translate(" + x + unit + "," + y + unit + ")";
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
      item.el.dataset.side = p === p.toUpperCase() ? "white" : "black";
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
    if (from) glide(item, start, origin?.from === from && origin?.to === sq ? 70 : 155);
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
        el.animate(
          [
            { opacity: 1, scale: "1" },
            { opacity: 0, scale: ".58" },
          ],
          { duration: 160, easing: "ease-out" }
        )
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
          : Math.round(155 * ({ fast: 0.68, normal: 1, smooth: 1.45 }[pref("anim-speed", "normal")] || 1))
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
    const active = !state.waiting && !state.result && (preview ? state.turn !== color : state.turn === color);
    let ms = state[color + "_ms"];
    if (preview && state.seconds) {
      if (active) ms -= Date.now()-preview.at;
      else ms = Math.max(0,ms-(preview.at-received)) + state.increment*1000;
    }
    if (active && !preview) {
      ms -= Date.now() - received;
      if (tab === "game") GameAudio.clock(state, ms, pref("low-time", "on") === "on");
    }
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
    state.assisted,
    flipped,
    busy,
    preview?.move,
    premove,
  ]);
  if (renderKey === uiKey) return;
  // Rotate only the artwork. Drags and animations own the parent transform.
  $("game").dataset.facing = state.mode === "local" ? (flipped ? "white" : "black") : "";
  drawBoard();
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
  $("gameType").textContent = state.unreal ? "Unreal" : state.device ? tr("На устройстве") : tr(modeText[state.mode] || "Chess");
  $("invitePanel").hidden = !state.waiting || state.mode !== "friend";
  $("roomCode").value = state.id;
  $("resign").hidden = !!state.result;
  $("resign").disabled = !!state.result || busy;
  $("resign").textContent = state.waiting
    ? tr("Отменить поиск")
    : tr(state.mode === "local" ? "Завершить" : "Сдаться");
  $("claimDraw").hidden = !state.claim_draw || !!state.result;
  $("claimDraw").disabled = busy;
  const key = state.id + ":" + state.moves.length;
  if (moveListKey !== key) {
    moveListKey = key;
    moveList();
    syncTimeline();
  }
  renderNegotiation();
  renderExtras();
}
function promotionButton(q, white, onClick) {
  const b = btn("", onClick);
  b.setAttribute("aria-label", names[q]);
  $("promote").classList.remove("opposite");
  b.append(makePiece(white ? q.toUpperCase() : q));
  return b;
}
function choose(sq) {
  if (busy || !state || state.result || state.waiting) return;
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
    $("promote").classList.toggle("opposite", $("game").dataset.facing === state.turn);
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
  if (selected && !own) NexAudio.play(20);
  selected = own && selected !== sq ? sq : "";
  drawBoard();
}
async function action(fn) {
  if (busy || !authReady) return;
  busy = true;
  generation++;
  error("");
  document.querySelectorAll("[data-mode],#join,#unrealStart").forEach((b) => (b.disabled = true));
  try {
    await fn();
  } catch (e) {
    error(e);
  } finally {
    busy = false;
    generation++;
    document
      .querySelectorAll("[data-mode],#join,#unrealStart")
      .forEach((b) => (b.disabled = offlineShell && b.dataset.mode !== "local"));
    if (state && tab === "game") render();
    if(dirty && socketRoom) queueMicrotask(refreshRoom);
    tryPremove();
  }
}
function play(move) {
  if (busy || !authReady || !state?.can_move || !state.legal.includes(move)) return;
  action(async () => {
    const id = state.id,
      ply = state.moves.length;
    clearVisualQueue();
    preview = previewMove(state, move);
    preview.at = Date.now();
    selected = "";
    drawBoard();
    clocks();
    $("status").textContent = state.mode === "bot" ? tr("Компьютер думает…") : tr("Ход отправляется…");
    try { GameAudio.predict(state, move, parse(state.fen)); } catch (_) {}
    if (pref("haptics", "on") === "on")
      try {
        if (tg?.HapticFeedback?.impactOccurred) tg.HapticFeedback.impactOccurred("light");
        else navigator.vibrate?.(12);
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
function start(mode, opening = "", unreal = false) {
  action(async () => {
    const custom = $("customTime"),
      seconds = custom.value ? Math.round(Number(custom.value) * 60) : Number($("time").value);
    if (custom.value && (!custom.checkValidity() || !Number.isFinite(seconds)))
      throw Error(tr("Укажи время от 1 до 180 минут."));
    if (!unreal && seconds && (!$("increment").checkValidity() || !$("increment").value))
      throw Error(tr("Добавление от 0 до 60 секунд"));
    accept(
      await api("new", {
        mode,
        seconds: unreal ? seconds || 300 : seconds,
        increment: unreal ? 1 : seconds ? Number($("increment").value) : 0,
        rated: mode === "match" && $("rated").checked,
        ...(mode === "bot" ? { difficulty: unreal ? 200 : Number($("level").value) } : {}),
        color: mode === "bot" && !opening ? $("botColor").value : "white",
      })
    );
    page("game");
    if (opening && state.legal.includes(opening))
      accept(await api("room/" + state.id + "/move", { move: opening, ply: 0 }));
  });
}
function extract(value) {
  return value.match(/[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}/i)?.[0] || value.trim();
}
function join(value) {
  return action(async () => {
    const code = extract(value);
    if (!code) throw Error(tr("Неверный код комнаты"));
    accept(await api("join", { id: code }));
    $("joinDialog").close();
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
    NexAudio.play(77);
    success("Ссылка скопирована");
  } catch (e) {
    $("roomCode").select();
    error(tr("Скопируй код вручную"));
  }
};
$("share").onclick = () => {
  const link = invitation();
  if (tg?.initData && tg.openTelegramLink) {
    tg.openTelegramLink(
      "https://t.me/share/url?url=" +
        encodeURIComponent(link) +
        "&text=" +
        encodeURIComponent(tr("Сыграем в Chess?"))
    );
    NexAudio.play(61);
  } else if (navigator.share)
    navigator
      .share({ title: "Chess", url: link })
      .then(() => NexAudio.play(61))
      .catch((e) => {
        if (e.name !== "AbortError") $("copy").click();
      });
  else $("copy").click();
};
$("flip").onclick = () => {
  cancelDrag(false);
  stopAnimation();
  closeTimeline();
  flipped = !flipped;
  render();
};
$("leave").onclick = () => navigate("home");
$("join").onclick = () => join($("joinCode").value);
$("cancelPromotion").onclick = () => $("promote").close();
$("resign").onclick = async () => {
  const current = state;
  if (
    await ask(
      current.waiting ? "Отменить поиск?" : "Завершить партию?",
      current.waiting ? "Отменить поиск" : "Завершить",
      "Продолжить игру"
    )
  ) {
    if (state?.id === current.id && !state.result && state.waiting === current.waiting)
      action(async () => accept(await api("room/" + current.id + "/resign", {})));
  }
};
$("claimDraw").onclick = async () => {
  const id = state.id, move = state.claim_move || "", ply = state.moves.length;
  if ((await ask(tr("Требовать ничью по правилам"), undefined, undefined, move ? tr("Объявить ход")+" "+move : "")) &&
      state?.id === id && state.moves.length===ply && state.claim_draw)
    action(async () => accept(await api("room/" + id + "/claim-draw", {move, ply})));
};
document.querySelectorAll("[data-mode]").forEach((b) => (b.onclick = () => start(b.dataset.mode)));
document.querySelectorAll("[data-tab]").forEach((b) => (b.onclick = () => navigate(b.dataset.tab)));
async function loadHistory() {
  try {
    const j = navigator.onLine ? await api("history") : { games: [] };
    historyCache = [...DeviceGame.history(), ...j.games];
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
      accept(s, verb);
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
  const add = (text, kind, verb) =>
    n.append(btn(text, () => requestOffer(kind, verb, () => send(kind, verb))));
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
          NexAudio.play(77);
          success("Код скопирован");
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
    info.append(node("strong", a.title), node("small", a.description + " · " + a.progress + "/" + a.target));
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
      : l.legal.filter((m) => m.startsWith(lessonSelection) && lessonSelection).map((m) => m.slice(2, 4));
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
  reviewIndex = 0;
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
function updatePrefs() {
  applyTheme();
  for (const id of ["homeSound", "gameSound"]) {
    $(id).replaceChildren(symbol(NexAudio.enabled ? "sound" : "mute", 19));
    $(id).setAttribute("aria-pressed", String(NexAudio.enabled));
    $(id).title = tr("Звук") + (id === "gameSound" ? " (M)" : "");
  }
  document.body.classList.toggle("no-motion", pref("motion", "on") === "off");
  $("soundToggle").textContent = tr("Звук: ") + (NexAudio.enabled ? tr("вкл") : tr("выкл"));
  $("motionToggle").textContent = tr("Анимация: ") + (pref("motion", "on") === "on" ? tr("вкл") : tr("выкл"));
}
$("themeToggle").onclick = () => {
  savePref("theme", document.body.classList.contains("light-theme") ? "dark" : "light");
  updatePrefs();
};
$("soundToggle").onclick = () => {
  NexAudio.mute(!NexAudio.enabled);
  updatePrefs();
};
$("motionToggle").onclick = () => {
  savePref("motion", pref("motion", "on") === "on" ? "off" : "on");
  updatePrefs();
};
$("fullScreen").onclick = () => {
  try {
    if (tg?.isFullscreen && tg.exitFullscreen) tg.exitFullscreen();
    else if (tg?.requestFullscreen && tg.isVersionAtLeast?.("8.0")) tg.requestFullscreen();
    else if (document.fullscreenElement) document.exitFullscreen();
    else if (document.documentElement.requestFullscreen)
      document.documentElement.requestFullscreen().catch(() => error(tr("Полноэкранный режим недоступен")));
    else if (tg?.expand) tg.expand();
    else error(tr("Полноэкранный режим недоступен"));
  } catch (e) {
    error(tr("Полноэкранный режим недоступен"));
  }
};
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
  if (d.item) NexAudio.play(7);
  else if (!selected) NexAudio.play(9);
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
      NexAudio.play(8);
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
    if (returnSmooth) {
      NexAudio.play(10);
      glide(d.item, transform(d.px, d.py, "px"), 170);
    } else {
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
  NexAudio.play(20, "", 95);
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
    for (const [c, val] of Object.entries(r.ratings)) b.append(node("div", tr(c) + " · " + val, "rankrow"));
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
              10 + (280 * i) / Math.max(1, values.length - 1) + "," + (70 - (60 * (v - min)) / (max - min))
          )
          .join(" ")
      );
      line.setAttribute("stroke", "var(--accent)");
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
    if (daily) {
      const today = btn(tr("Задача дня") + " · " + daily.title, () => openLesson({ ...daily }), "primary");
      today.prepend(symbol(daily.done ? "check" : "puzzle", 20));
      list.append(today);
    }
    for (const p of j.items)
      if (p !== daily)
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
  $("retryError").hidden = !a || !["Inaccuracy", "Mistake", "Missed", "Blunder"].includes(a.classification);
  $("analyzeMove").disabled = analysisBusy || reviewIndex === 0 || !!a;
  $("deepAnalyze").disabled = analysisBusy || reviewIndex === 0 || !!a?.deep;
  $("deepAnalyze").textContent = tr("Глубокий анализ");
  $("compareMove").hidden = !a?.best_uci;
  analysisArrows(reviewFrames[reviewIndex], comparing ? a?.best_uci : null);
  if (a)
    box.textContent =
      (a.deep ? tr("Глубокий анализ") + " · " : "") +
      tr(a.classification) +
      tr(" · лучший: ") +
      a.best +
      tr(" · оценка белых ") +
      (a.white_cp / 100).toFixed(2) +
      tr(" · точность хода ") +
      a.accuracy +
      tr("% · глубина ") +
      a.depth +
      (a.deep && a.pv?.length ? " · PV " + a.pv.join(" ") : "");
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
    tr("Оценка позиции") + " · " + items.map((x) => x.ply + " → " + (x.white_cp / 100).toFixed(2)).join(", ")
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
$("analyzeMove").onclick = () => analyzePly(false);
$("deepAnalyze").onclick = () => analyzePly(true);
async function analyzePly(deep) {
  if (analysisBusy || !reviewIndex || !reviewRoom) return;
  const id = reviewRoom,
    i = reviewIndex;
  analysisBusy = true;
  showAnalysis();
  let failure = "";
  try {
    const a = await api("room/" + id + (deep ? "/analysis/deep" : "/analysis/move"), { ply: i });
    if (reviewRoom === id) analyses.set(i, a);
  } catch (e) {
    failure = e.message;
  } finally {
    analysisBusy = false;
    if (reviewRoom === id && reviewIndex === i && !failure && replayTimer === null) paintReview(true);
    else showAnalysis();
    if (reviewRoom === id && reviewIndex === i && failure) $("analysisStatus").textContent = failure;
  }
}
let comparing = false;
$("compareMove").onclick = () => {
  stopReplay();
  paintReview(!comparing);
};
function paintReview(compare = false) {
  const frame = reviewFrames[reviewIndex];
  if (!frame) return;
  const b = $("reviewBoard");
  b.replaceChildren();
  comparing = !!(compare && reviewIndex && analyses.get(reviewIndex)?.best_uci);
  $("compareMove").textContent = tr(comparing ? "После хода" : "Сравнить ходы");
  $("compareMove").setAttribute("aria-pressed", String(comparing));
  const pos = parse(comparing ? reviewFrames[reviewIndex - 1].fen : frame.fen);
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
  $("reviewLabel").textContent =
    reviewIndex +
    " / " +
    (reviewFrames.length - 1) +
    " · " +
    frame.san +
    (comparing ? " · " + tr("До хода") : "");
  $("reviewPrev").disabled = reviewIndex === 0;
  $("reviewNext").disabled = reviewIndex === reviewFrames.length - 1;
  updatePrefs();
  showAnalysis();
}
$("reviewGame").onclick = async () => {
  try {
    const id = state.id;
    const [r, a] = await Promise.all([api("room/" + id + "/replay"), api("room/" + id + "/analysis")]);
    if (state?.id !== id || tab !== "game") return;
    $("analysisStatus").closest(".panel").hidden = !!state.device;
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
    NexAudio.play(77);
    success("PGN скопирован");
  } catch (e) {
    $("pgnText").select();
  }
};
updatePrefs();

function queuePremove(sq) {
  if (!state || !["friend", "match"].includes(state.mode) || !state.color) return;
  const p = parse(state.fen)[sq],
    own = p && (p === p.toUpperCase()) === (state.color === "white");
  if (own) {
    if (premove) NexAudio.play(38);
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
          NexAudio.play(37);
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
    NexAudio.play(37);
    selected = "";
  } else if (premove) {
    premove = null;
    NexAudio.play(38);
  }
  render();
}
function tryPremove() {
  if (!premove || !state || busy || drag?.active || tab !== "game" || !state.can_move || state.result) return;
  const m = premove;
  premove = null;
  if (state.legal.includes(m)) play(m);
  else {
    NexAudio.play(38);
    render();
  }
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
        (x) => (x.mode === "survival" ? "Survival" : "Rush " + x.duration / 60 + tr(" мин")) + ": " + x.best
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
    (seconds === null ? "" : " · " + Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0"));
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
  const reverse = id === "pastBoard" && flipped;
  for (let row = 0; row < 8; row++)
    for (const file of reverse ? "hgfedcba" : "abcdefgh") {
      const r = reverse ? row + 1 : 8 - row;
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
        d.dataset.side = p === p.toUpperCase() ? "white" : "black";
        d.append(makePiece(p));
        el.append(d);
      }
      if (id === "homeBoard") {
        if (file === "a") el.append(node("span", r, "coord"));
        if (r === 1) el.append(node("span", file, "coord file"));
      }
      b.append(el);
    }
}
async function loadWatch() {
  if (!authReady) return;
  GameAudio.watch("");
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
    GameAudio.watch(j.result ? "" : id);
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
  if (retryData) staticBoard("retryBoard", retryData.fen, "", chooseRetry, retrySelected, retryData.legal);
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
  if (pastPly !== null) closeTimeline();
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
  } catch {
    $("languageSelect").value=locale;
    error(tr("Не удалось сохранить язык"));
    return;
  }
  try {
    sessionStorage.setItem("chess-language-return", JSON.stringify({ tab, id: tab === "game" ? state?.id : "", at: Date.now(), lang }));
  } catch (_) {}
  location.reload();
};
$("focusGame").onclick = () => {
  closeTimeline();
  document.body.classList.toggle("focus-game");
  $("focusGame").setAttribute("aria-pressed", String(document.body.classList.contains("focus-game")));
  cancelDrag(false);
  if (state) drawBoard();
};
function refreshConnection() {
  if (tab !== "game") return;
  const label = state?.device
    ? tr("На устройстве")
    : navigator.onLine === false
      ? tr("Нет сети")
      : !socketRoom
        ? tr("Сервер")
        : socket?.readyState === 1
          ? tr("Онлайн")
          : tr("Резервное соединение");
  const text = label;
  $("connectionLabel").title = latency && navigator.onLine && !state?.device ? latency + " " + tr("мс") : "";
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
    button.append(node("small", (tr(g.result) || tr("В процессе")) + " · " + g.plies + tr(" полуходов")));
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
    favorite.setAttribute("aria-label", tr(favs.has(g.id) ? "Убрать из избранного" : "Добавить в избранное"));
    favorite.setAttribute("aria-pressed", String(favs.has(g.id)));
    if (g.grandmaster || g.assisted)
      button.append(node("small", tr("Тренировочная партия с помощью ИИ · вне статистики")));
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
  downloadGame(reviewRoom, $("pgnText").value);
};
$("copyFen").onclick = async () => {
  const fen = reviewFrames[reviewIndex - (comparing ? 1 : 0)]?.fen;
  if (!fen) return;
  try {
    await navigator.clipboard.writeText(fen);
    NexAudio.play(77);
    success("FEN скопирован");
  } catch (_) {
    await ask("FEN", "Закрыть", null, "", fen);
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
    const next = await api("admin/auto/" + id + "/step", { ply, difficulty: Number($("autoLevel").value) });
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
    accept(await api("admin/auto/start", { difficulty: Number($("autoLevel").value) }));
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
        title: tr(["Все разделы", "Игроки", "Партии", "Рейтинг", "Задачи и анализ", "Журнал действий"][i]),
      }))
    );
    filterReports();
    $("systemStatus").textContent =
      "Chess " +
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
    const data = await api("admin/report/" + key + "?offset=" + adminOffset + "&q=" + encodeURIComponent(q));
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
        td.title = td.textContent;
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
    a.download = "Chess-" + key + ".csv";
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
  if (!(await ask(spec.title, "Подтвердить", "Отмена", [target, reason].filter(Boolean).join("\n")))) return;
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

let reconnectDelay = 1000;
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
    let connected = false;
    ws.onopen = () => {
      if (socket !== ws) return;
      connected = true;
      reconnectDelay = 1000;
      GameAudio.connection(true);
      refreshConnection();
    };
    ws.onmessage = (event) => {
      if (socket === ws) {
        const message = JSON.parse(event.data);
        if (message.type === "presence") {
          GameAudio.presence(message.online);
          return;
        }
        if (message.type === "audience") {
          if (state?.watch_public && !state.result) NexAudio.play(message.joined ? 63 : 64);
          return;
        }
        if (message.type !== "changed") return;
        dirty = true;
        refreshRoom();
      }
    };
    ws.onclose = () => {
      if (socket === ws) {
        if (connected) GameAudio.connection(false);
        dirty = true;
        socket = null;
        socketRetry = Date.now() + reconnectDelay + Math.random() * 250;
        reconnectDelay = Math.min(15000, reconnectDelay * 2);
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
let nextBotRetry = 0, retryingBot = false;
async function recoverBot() {
  if (retryingBot || busy || tab!=="game" || state?.mode!=="bot" || state.can_move ||
      state.result || !navigator.onLine || document.hidden || Date.now()<nextBotRetry) return;
  const id=state.id, ply=state.moves.length;
  retryingBot=true;
  try {
    const s=await api("room/"+id+"/bot-reply",{ply});
    if(state?.id===id && !busy && !state.result) { error(""); accept(s); }
  } catch(e) {
    if(state?.id===id && !state.result) { error(e); await refreshRoom(); }
  } finally {
    nextBotRetry=Date.now()+5000;
    retryingBot=false;
  }
}
setInterval(recoverBot,1500);
async function refreshRoom() {
  if (!state || busy || polling || tab !== "game" || document.hidden || (!navigator.onLine && !state.device))
    return;
  polling = true;
  dirty = false;
  lastPull = Date.now();
  const id = state.id,
    version = generation;
  try {
    const s = await api("room/" + id);
    if (tab === "game" && !busy && generation === version && state.id === id) {
      error("");
      accept(s);
      if (s.rematch_room) await followRematch(s.rematch_room);
    }
  } catch (e) {
    if (state?.id===id && tab==="game" && generation===version) {
      error(e);
      lastPull = Date.now() - 16000;
    }
  } finally {
    polling = false;
    if (dirty && !busy) queueMicrotask(refreshRoom);
  }
}
setInterval(() => {
  if (!state || document.hidden || tab !== "game" || (!navigator.onLine && !state.device)) return;
  syncSocket();
  const remaining = state[state.turn + "_ms"] - (Date.now() - received);
  if (
    (socketRoom && (dirty || Date.now() - lastPull >= (socket?.readyState === 1 ? 18000 : 1450))) ||
    (!state.result && !state.waiting && state.seconds && remaining <= 0 && Date.now() - lastPull > 500)
  )
    refreshRoom();
}, 300);
setInterval(() => {
  if (tab === "game" && !document.hidden && !state?.result && state?.seconds && !state.waiting) clocks();
}, 200);
window.addEventListener("offline", () => {
  if (state?.device && tab === "game") return;
  GameAudio.connection(false);
  if (tab === "game" && !state?.result) ask("Нет сети", "Закрыть", null, "Подключимся автоматически.");
  socket?.close();
  refreshConnection();
});
window.addEventListener("online", () => {
  if (offlineShell) {
    document.body.dataset.backOnline = "1";
    if (tab !== "game") location.reload();
    return;
  }
  if ($("question").open && $("questionTitle").textContent === tr("Нет сети")) $("question").close();
  GameAudio.connection(true);
  socketRetry = 0;
  syncSocket();
  refreshRoom();
});
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && tab === "game") refreshRoom();
});

initStudio();
const startingFen = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";
document.querySelectorAll("[data-mode],#join,#unrealStart").forEach((b) => (b.disabled = true));
// Avoid an empty board during cold starts. Fast sessions draw just once.
setTimeout(() => {
  if (!authReady && tab === "home" && !$("homeBoard").childElementCount) {
    $("homeBoard").dataset.preview = "1";
    staticBoard("homeBoard", startingFen);
  }
}, 180);
function localHome() {
  document.body.dataset.offline = "1";
  $("homeBoard").removeAttribute("aria-busy");
  offlineShell = true;
  authReady = true;
  account = { name: tr("На устройстве") };
  $("deviceOnly").checked = true;
  $("deviceOnly").disabled = true;
  $("welcome").replaceChildren(node("strong", tr("Нет сети")));
  $("joinOpen").hidden = true;
  $("botOptions").hidden = true;
  document.querySelector(".preview-pane").hidden = true;
  $("leagueLink").hidden = true;
  $("watchLink").hidden = true;
  for (const button of document.querySelectorAll("[data-mode]")) {
    button.hidden = button.dataset.mode !== "local";
    button.disabled = button.hidden;
  }
  document.querySelector('[data-picker="level"]').hidden = true;
  document.querySelector(".device-choice").hidden = true;
  $("ratingOption").hidden = true;
  syncTime();
  staticBoard("homeBoard", startingFen);
  DeviceGame.refresh();
}
(async () => {
  try {
    try { tg?.ready(); tg?.expand(); } catch (_) {}
    try {
      tg?.disableVerticalSwipes?.();
    } catch (_) {}
    if (offlineShell || !navigator.onLine) {
      localHome();
      return;
    }
    if (/tgWebAppData=/i.test(location.hash) && !tg?.initData) {
      throw Error(tr("Не удалось подключиться к Telegram."));
    }
    const j = await api("auth", { initData: tg?.initData || "" });
    authReady = true;
    $("homeBoard").removeAttribute("aria-busy");
    account = j;
    $("ratingOption").hidden = !j.telegram;
    DeviceGame.refresh();
    updatePrefs();
    syncTime();
    $("rated").disabled = !j.telegram;
    document.querySelectorAll("[data-mode],#join,#unrealStart").forEach((el) => (el.disabled = false));
    ownerReady = !!j.admin;
    $("adminOpen").hidden = !j.admin;
    const code = tg?.initDataUnsafe?.start_param || new URLSearchParams(location.search).get("room");
    let resume = null;
    try {
      const saved = sessionStorage.getItem("chess-language-return");
      sessionStorage.removeItem("chess-language-return");
      sessionStorage.removeItem("nex-resume");
      const from = JSON.parse(saved || "null");
      // Only an immediate, intentional language switch can restore a game.
      if (from?.lang === locale && Date.now() - from.at < 120000 &&
          performance.getEntriesByType("navigation")[0]?.type === "reload") resume = from;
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
    } else if (code && performance.getEntriesByType("navigation")[0]?.type !== "reload") {
      GameAudio.invite();
      // A direct invitation skips the lobby. Only load it if joining failed.
      await join(code);
      if (tab === "home") await dashboard();
    } else await dashboard();
  } catch (e) {
    if (!navigator.onLine) {
      localHome();
      return;
    }
    if (await ask(e?.message || tr("Нет соединения с сервером."), "Повторить", "Закрыть")) location.reload();
  }
})();

let creatorBusy = false,
  creatorHintSquares = [];
function clearHintMarks() {
  creatorHintSquares = [];
  document
    .querySelectorAll(".creator-hint-square")
    .forEach((el) => el.classList.remove("creator-hint-square"));
}
function updateCreatorControls() {
  const valid = !!state && !state.result && !state.waiting && !state.rated;
  const bot = valid && state.mode === "bot" && state.color === "white";
  const friend = valid && state.mode === "friend" && !state.grandmaster;
  $("creatorControls").hidden = !(ownerReady && (bot || friend));
  $("creatorWin").hidden = !bot;
  $("creatorWin").disabled = busy || creatorBusy;
  $("creatorHint").disabled = busy || creatorBusy || !state?.can_move || (!bot && !state?.coach_allowed);
  $("coachConsent").hidden = !(valid && state.coach_invite);
  $("coachAllow").checked = !!state?.coach_allowed;
  const notice = $("assistanceNotice");
  notice.hidden = !(state?.mode === "friend" && (state.assisted || state.coach_allowed));
  notice.textContent = tr(
    state?.assisted ? "Тренировочная партия с помощью ИИ · вне статистики" : "Подсказки Stockfish разрешены"
  );
  if (ownerReady && friend && !state.coach_allowed)
    $("creatorFeedback").textContent = tr("Нужно согласие соперника");
}
$("creatorHint").onclick = async () => {
  if (!ownerReady || creatorBusy || busy || !state?.can_move) return;
  const id = state.id,
    ply = state.moves.length;
  creatorBusy = true;
  updateCreatorControls();
  try {
    const j = await api("admin/room/" + id + "/hint", { ply });
    if (state?.id !== id || state.moves.length !== ply || !state.can_move) return;
    clearHintMarks();
    selected = j.move.slice(0, 2);
    drawBoard();
    for (const sq of [j.move.slice(0, 2), j.move.slice(2, 4)])
      cells.get(sq)?.classList.add("creator-hint-square");
    const goals = {
      mate: "Мат",
      promotion: "Превращение пешки",
      king_safety: "Безопасность короля",
      defense: "Защита фигур",
      capture_queen: "Взятие ферзя",
      capture_pawn: "Взятие пешки",
      capture: "Взятие",
      center: "Контроль центра",
      development: "Развитие фигур",
      pawns: "Продвижение пешек",
      pressure: "Давление на фигуры",
      mobility: "Улучшение подвижности",
      king_activity: "Активизация короля",
      position: "Улучшение позиции",
      forks: "Вилка",
      pins: "Связка",
      material: "Материальное преимущество",
      open_files: "Открытая линия",
    };
    $("creatorFeedback").textContent =
      tr("Подсказка") +
      " · " +
      j.san +
      " (" +
      j.move +
      ")" +
      (j.goal ? " · " + tr(goals[j.goal] || "Улучшение позиции") : "") +
      (j.check && !j.mate ? " · " + tr("Шах") : "");
  } catch (e) {
    $("creatorFeedback").textContent = e.message;
  } finally {
    creatorBusy = false;
    if (state) updateCreatorControls();
  }
};
$("creatorWin").onclick = async () => {
  if (!ownerReady || creatorBusy || busy || state?.mode !== "bot" || state.result) return;
  if (!(await ask("Завершить как тестовую победу? Она не учитывается в статистике."))) return;
  const id = state.id;
  action(async () => {
    const j = await api("admin/room/" + id + "/win-test", { confirm: true });
    if (state?.id === id) accept(j);
  });
};
$("coachAllow").onchange = async () => {
  if (!state?.coach_invite || state.result) return;
  const id = state.id;
  try {
    await api("room/" + id + "/coach/consent", { allowed: $("coachAllow").checked });
    if (state?.id === id) accept(await api("room/" + id));
  } catch (e) {
    error(e);
    $("coachAllow").checked = !!state?.coach_allowed;
  }
};
$("botReconnect").onclick = async () => {
  if (!ownerReady) return;
  $("botReconnect").disabled = true;
  try {
    const j = await api("admin/bot/reconnect", {});
    $("botDiagnostics").textContent = j.message + " · @" + (j.bot || "") + " · pending " + (j.pending ?? 0);
  } catch (e) {
    $("botDiagnostics").textContent = e.message;
  } finally {
    $("botReconnect").disabled = false;
  }
};
