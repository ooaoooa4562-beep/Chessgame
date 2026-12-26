"use strict";

let account = null,
  latency = null,
  queuedOpening = "",
  homeFrom = "",
  homeVersion = 0;
let resultToken = 0,
  scheduledId = "";
const presented = new Set();
const modeText = { friend: "С другом", bot: "Компьютер", match: "Онлайн", local: "На двоих" };
const reasonText = {
  creator_test: "Тестовая победа (без статистики)",
  checkmate: "Мат",
  stalemate: "Пат",
  resign: "Сдача",
  agreement: "Ничья по соглашению",
  timeout: "Время истекло",
  threefold_repetition: "Троекратное повторение",
  fivefold_repetition: "Пятикратное повторение",
  insufficient_material: "Недостаточно материала",
  fifty_moves: "Правило 50 ходов",
  seventyfive_moves: "Правило 75 ходов",
};

function symbol(name, size = 20) {
  const t = document.createElement("template");
  t.innerHTML = icon(name, size);
  return t.content.firstChild;
}
function setupShell() {
  const host = window.Telegram?.WebApp;
  function insets() {
    const top = (host?.safeAreaInset?.top || 0) + (host?.contentSafeAreaInset?.top || 0);
    const bottom = (host?.safeAreaInset?.bottom || 0) + (host?.contentSafeAreaInset?.bottom || 0);
    const css = document.documentElement.style;
    css.setProperty("--safe-top", "max(env(safe-area-inset-top,0px)," + top + "px)");
    css.setProperty("--safe-bottom", "max(env(safe-area-inset-bottom,0px)," + bottom + "px)");
  }
  insets();
  for (const event of ["contentSafeAreaChanged", "safeAreaChanged", "fullscreenChanged"])
    host?.onEvent?.(event, insets);
  const get = (id) => document.getElementById(id);
  for (const [id, key] of Object.entries({
    gameFullscreen: "fullscreen",
    resultClose: "close",
    reviewX: "close",
    flip: "flip",
    reviewNext: "next",
    reviewPrev: "prev",
    adminPrev: "prev",
    adminNext: "next",
  })) {
    const el = get(id),
      label = el.getAttribute("aria-label") || el.textContent;
    el.title = tr(
      { reviewNext: "Вперёд", reviewPrev: "Назад", adminNext: "Вперёд", adminPrev: "Назад" }[id] || label
    );
    el.setAttribute("aria-label", el.title);
    el.replaceChildren(symbol(key));
    el.classList.add("square-button");
  }
  for (const b of document.querySelectorAll("[data-mode]")) {
    b.querySelector(".symbol").append(
      symbol({ match: "globe", bot: "bot", local: "local", friend: "friends" }[b.dataset.mode], 26)
    );
    b.append(symbol("chevron", 18));
  }
  for (const b of document.querySelectorAll("nav button")) {
    b.prepend(
      symbol(
        {
          settings: "settings",
          history: "history",
          profile: "profile",
          learn: "puzzle",
          watch: "watch",
          home: "chess",
        }[b.dataset.tab || "settings"],
        22
      )
    );
  }
  for (const [id, key] of Object.entries({
    resultRematch: "retry",
    resultAnalysis: "analysis",
    resultHome: "back",
    resultSave: "download",
    resultNew: "play",
    leave: "back",
    focusGame: "focus",
    resumeGame: "play",
    reviewGame: "analysis",
    adminOpen: "sliders",
  }))
    get(id).prepend(symbol(key, 18));
  get("brand").onclick = () => navigate("home");
  get("leagueLink").onclick = () => {
    navigate("profile");
    requestAnimationFrame(() => get("leagueHeading").scrollIntoView({ block: "start" }));
  };
  get("resultClose").onclick = () => get("resultDialog").close();
  get("resultHome").onclick = () => {
    get("resultDialog").close();
    page("home");
  };
  get("resultNew").onclick = () => {
    get("resultDialog").close();
    if (["local", "bot"].includes(state.mode)) {
      const { mode, seconds, level, difficulty, increment } = state;
      action(async () => {
        accept(
          await api("new", {
            mode,
            seconds,
            ...(difficulty ? { difficulty } : { level }),
            increment,
            device: state.device,
            color: mode === "bot" ? state.color : "white",
          })
        );
        page("game");
      });
    } else {
      page("home");
      document.querySelector("[data-mode=match]").focus();
    }
  };
  get("resultAnalysis").onclick = () => {
    get("resultDialog").close();
    get("reviewGame").click();
  };
  get("resultRematch").onclick = () => {
    get("resultDialog").close();
    document.body.classList.remove("focus-game");
    get("negotiation").querySelector("button")?.click();
  };
  get("resultSave").onclick = async () => {
    const id = state.id,
      el = get("resultSave");
    el.disabled = true;
    try {
      const data = await api("room/" + id + "/replay");
      downloadGame(id, data.pgn);
      NexAudio.play(76);
      success("PGN сохранён");
    } catch (e) {
      get("ending").textContent = e.message;
    } finally {
      el.disabled = false;
    }
  };
  get("reviewX").onclick = () => get("reviewDialog").close();
  get("quickCancel").onclick = () => get("quick").close();
  for (const [id, mode] of [
    ["quickBot", "bot"],
    ["quickLocal", "local"],
  ])
    get(id).onclick = () => {
      get("quick").close();
      start(mode, queuedOpening);
    };
  get("adminGroup").onchange = () => {
    filterReports();
    adminLoad(true);
  };
  get("adminSearch").onkeydown = (e) => {
    if (e.key === "Enter") adminLoad(true);
  };
  for (const el of document.querySelectorAll("[data-mode],#join")) el.disabled = true;
}

function avatar(name, photo) {
  const el = node("span", Array.from(name || "N")[0].toUpperCase(), "avatar");
  el.setAttribute("aria-hidden", "true");
  if (photo) {
    const img = new Image();
    img.alt = "";
    img.referrerPolicy = "no-referrer";
    img.onerror = () => img.remove();
    img.src = photo;
    el.append(img);
  }
  return el;
}
function person(side, s, final = false) {
  const name =
    s.mode === "demo"
      ? "Chess · " + tr(side === "white" ? "Белые" : "Чёрные")
      : s.mode === "local" && (s.device || side === "black")
        ? tr(side === "black" ? "Игрок 2" : "Игрок 1")
        : localizedName(s[side]) || tr("Ожидание");
  const box = node("div", undefined, "person"),
    info = s.people?.[side],
    text = node("span");
  const badge = node("span", undefined, "side-label " + side);
  const rating = info?.rating;
  text.append(node("strong", name));
  const detail = node("small");
  detail.append(badge, tr(side === "white" ? "Белые" : "Чёрные"));
  if (s.difficulty && s.mode === "bot" && side !== s.color) detail.append(" · " + tr("Уровень ИИ") + " " + s.difficulty);
  else if (rating != null && s.seconds) detail.append(" · " + rating);
  if (final && info?.delta != null) {
    const n = info.delta;
    detail.append(node("b", " " + (n > 0 ? "+" : "") + n, n < 0 ? "minus" : "plus"));
  }
  text.append(detail);
  box.append(avatar(name, info?.avatar), text);
  return box;
}
function playerCards() {
  for (const pos of ["top", "bottom"]) {
    const side = (pos === "top") === flipped ? "white" : "black";
    const container = $(pos + "Name");
    const viewKey = JSON.stringify([side, state[side], state.people?.[side], state.seconds]);
    if (container.dataset.key !== viewKey) {
      container.replaceChildren(person(side, state));
      container.dataset.key = viewKey;
    }
  }
}
function renderMaterial() {
  const box = $("material");
  for (const side of ["white", "black"]) {
    const icons = node("span", undefined, "taken");
    const pieces = state.captured?.[side] || [];
    if (pieces.length) {
      icons.append(tr(side === "white" ? "Белые" : "Чёрные"));
      for (const p of pieces) icons.append(makePiece(p));
      icons.setAttribute("aria-label", tr("Взято фигур") + " · " + pieces.length);
      box.append(icons);
    }
  }
}
function downloadGame(id, pgn) {
  const path = URL.createObjectURL(new Blob([pgn], { type: "application/x-chess-pgn;charset=utf-8" }));
  const a = node("a");
  a.href = path;
  a.download = "Chess-" + id + ".pgn";
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(path), 2000);
}
function queueResult(s) {
  if (!["1-0", "0-1", "1/2-1/2"].includes(s.result) || scheduledId === s.id || presented.has(s.id)) return;
  const token = ++resultToken;
  scheduledId = s.id;
  function afterMove() {
    if (resultToken !== token) return;
    if (state?.id !== s.id || tab !== "game") {
      scheduledId = "";
      return;
    }
    if (document.hidden || document.querySelector("dialog[open]")) {
      setTimeout(afterMove, 180);
      return;
    }
    if (
      visualTimer !== null ||
      visualQueue.length ||
      [...pieceNodes.values()].some((item) => item.anim || item.timer)
    ) {
      requestAnimationFrame(afterMove);
      return;
    }
    scheduledId = "";
    presented.add(s.id);
    if (presented.size > 150) presented.delete(presented.values().next().value);
    showResult(state);
  }
  requestAnimationFrame(() => requestAnimationFrame(afterMove));
}
function showResult(s) {
  const dialog = $("resultDialog"),
    draw = s.result === "1/2-1/2",
    white = s.result === "1-0";
  const shared = ["local", "demo"].includes(s.mode);
  const won = !draw && (shared || white === (s.color === "white"));
  dialog.dataset.kind = draw ? "draw" : won ? "win" : "loss";
  $("outcome").textContent = tr(draw ? "Ничья" : won ? "Победа" : "Поражение");
  $("ending").textContent = [
    shared && !draw ? tr(white ? "Белые победили" : "Чёрные победили") : "",
    tr(reasonText[s.ending] || "Партия завершена"),
    s.unreal ? "Unreal · 200" : s.rated ? "Elo · " + tr(s.category) : tr("Тренировка"),
  ]
    .filter(Boolean)
    .join(" · ");
  const decor = $("celebrate");
  decor.replaceChildren(symbol(won ? "trophy" : draw ? "draw" : "chess", 50));
  $("duo").replaceChildren(
    person("white", s, true),
    node("b", draw ? "½–½" : white ? "1–0" : "0–1", "final-score"),
    person("black", s, true)
  );
  const stats = $("facts");
  stats.replaceChildren();
  for (const [label, value] of [
    ["Ходы", Math.ceil(s.moves.length / 2)],
    ["Время", s.duration_ms == null ? "—" : format(Math.floor(s.duration_ms / 1000) * 1000)],
    ["Взято фигур", s.captured.white.length + s.captured.black.length],
  ]) {
    const field = node("div");
    field.append(node("strong", value), node("small", tr(label)));
    stats.append(field);
  }
  $("resultRematch").hidden = s.mode === "demo";
  $("resultRematch").replaceChildren(
    symbol("retry", 17),
    tr(s.rematch_offer === "incoming" ? "Принять реванш" : s.rematch_room ? "Открыть реванш" : "Реванш")
  );
  $("resultSave").replaceChildren(symbol("download", 17), tr("Сохранить PGN"));
  $("resultAnalysis").replaceChildren(symbol("analysis",17),tr("Анализ партии"));
  $("resultNew").replaceChildren(symbol("play",16),tr("Новая партия"));
  dialog.showModal();
  GameAudio.result(s);
}
const wideDesk = matchMedia("(min-width: 901px) and (min-height: 521px), (min-width: 901px) and (pointer: fine)");

function setupDesk() {
  function layout() {
    document.body.classList.toggle("desk", wideDesk.matches);
    $("botOptions").open = wideDesk.matches;
    if (!wideDesk.matches) closeTimeline();
  }
  layout();
  wideDesk.addEventListener("change", layout);
  const expand = $("boardExpand");
  expand.onclick = () => {
    const open = expand.getAttribute("aria-expanded") !== "true";
    expand.setAttribute("aria-expanded", String(open));
    expand.textContent = tr(open ? "Скрыть доску" : "Показать доску");
    if (open) $("homeBoard").scrollIntoView({ block: "nearest" });
  };
  for (const id of ["homeSound", "gameSound"]) $(id).onclick = () => $("soundToggle").click();
  $("newsOpen").prepend(symbol("news"));
  $("newsClose").replaceChildren(symbol("close"));
  for (const [id, glyph] of [["plyFirst", "first"], ["plyPrev", "prev"], ["plyNext", "next"]])
    $(id).replaceChildren(symbol(glyph, 17));
  $("plyFirst").onclick = () => viewPly(0);
  $("plyPrev").onclick = () => viewPly((pastPly ?? state.moves.length) - 1);
  $("plyNext").onclick = () => viewPly((pastPly ?? state.moves.length) + 1);
  $("plyLive").onclick = closeTimeline;
  document.addEventListener("keydown", (event) => {
    if (!wideDesk.matches || tab !== "game" || event.altKey || event.ctrlKey || event.metaKey ||
        event.shiftKey || event.target.closest("#board .sq") || document.querySelector("dialog[open]") ||
        event.target.closest("input,select,textarea,[contenteditable=true]")) return;
    const action = { KeyF: "flip", KeyM: "gameSound", KeyZ: "focusGame",
      ArrowLeft: "plyPrev", ArrowRight: "plyNext", Home: "plyFirst", End: "plyLive", Escape: "plyLive" }[event.code];
    if (!action || !$(action).getClientRects().length || $(action).disabled) return;
    if (!event.repeat || event.code.startsWith("Arrow")) $(action).click();
    event.preventDefault();
  });
  for (const [id, key] of [["flip", "F"], ["focusGame", "Z"], ["plyPrev", "←"], ["plyNext", "→"]])
    $(id).title = ($(id).getAttribute("aria-label") || $(id).textContent) + " (" + key + ")";
}

function showNews(items) {
  const open = $("newsOpen");
  open.hidden = !items.length;
  if (open.hidden) return;
  const key = "chess.news." + account.audio_scope;
  const latest = items[0].updated;
  open.classList.toggle("unread", pref(key, "") !== latest);
  open.onclick = () => {
    const date = new Intl.DateTimeFormat(locale, { day: "numeric", month: "long", year: "numeric" });
    $("bulletins").replaceChildren(...items.map((item) => {
      const post = node("article");
      post.append(node("small", date.format(new Date(item.updated))), node("p", item.body));
      return post;
    }));
    $("newsDialog").showModal();
    open.classList.remove("unread");
    savePref(key, latest);
  };
}

// Historical positions are read-only. Live clocks and socket updates keep running.
let pastPly = null, timelineVersion = 0, pastLine = null;
function syncTimeline() {
  const end = state?.moves.length || 0;
  const index = pastPly ?? end;
  $("plyFirst").disabled = $("plyPrev").disabled = index === 0;
  $("plyNext").disabled = $("plyLive").disabled = pastPly == null;
  $("plyLabel").textContent = pastPly == null ? "" :
    index + " / " + end + (state.seconds && !state.result ? " · " + tr("Часы идут") : "");
}
function closeTimeline() {
  timelineVersion++;
  pastPly = null;
  $("pastBoard").hidden = true;
  $("board").inert = false;
  $("board").style.visibility = "";
  syncTimeline();
}
async function viewPly(index) {
  if (busy || drag || !wideDesk.matches || tab !== "game" || !state || index < 0) return;
  const { id, moves } = state;
  if (index >= moves.length) return closeTimeline();
  const version = ++timelineVersion;
  try {
    if (pastLine?.id !== id || pastLine.count !== moves.length) {
      const { Chess } = await import("./chess.js?v=4");
      if (version !== timelineVersion || busy || drag || tab !== "game" || state.id !== id ||
          state.moves.length !== moves.length) return;
      const game = new Chess();
      const frames = [{ fen: game.fen(), uci: "" }];
      for (const san of moves) {
        const m = game.move(san);
        frames.push({ fen: game.fen(), uci: m.from + m.to });
      }
      pastLine = { id, count: moves.length, frames };
    }
    const frame = pastLine.frames[index];
    staticBoard("pastBoard", frame.fen, frame.uci);
    $("pastBoard").hidden = false;
    $("board").inert = true;
    $("board").style.visibility = "hidden";
    pastPly = index;
    syncTimeline();
  } catch {
    closeTimeline();
    error(tr("Загрузи игру один раз с интернетом"));
  }
}

function showOpening() {
  const s = account.opening;
  staticBoard(
    "homeBoard",
    s.fen,
    "",
    (sq) => {
      const move = homeFrom + sq;
      if (s.legal.includes(move)) {
        queuedOpening = move;
        homeFrom = "";
        $("quickTitle").textContent = tr("Первый ход") + " · " + move.slice(0, 2) + "–" + sq;
        $("quick").showModal();
      } else homeFrom = homeFrom !== sq && s.legal.some((m) => m.startsWith(sq)) ? sq : "";
      showOpening();
    },
    homeFrom,
    s.legal
  );
}
async function dashboard() {
  if (!account) return;
  const version = ++homeVersion;
  homeFrom = "";
  $("homeBoard").onclick = null;
  if (
    !$("homeBoard").childElementCount ||
    $("homeBoard").dataset.preview ||
    $("homeBoard").dataset.resume ||
    $("homeBoard").querySelector(".selected")
  )
    showOpening();
  delete $("homeBoard").dataset.preview;
  const info = $("welcome"),
    resume = $("resumeGame");
  info.replaceChildren(
    avatar(localizedName(account.name), account.avatar),
    node("strong", localizedName(account.name))
  );
  $("formLine").replaceChildren();
  $("previewTitle").textContent = tr("Первый ход");
  $("previewTip").textContent = tr("Сделай ход, чтобы выбрать соперника");
  $("leagueLink").replaceChildren(symbol("trophy"), tr("Лиги"));
  resume.hidden = true;
  try {
    const data = await api("dashboard");
    if (version !== homeVersion || tab !== "home") return;
    showNews(data.news || []);
    info.append(node("small", tr("blitz") + " · " + data.rating));
    $("leagueLink").replaceChildren(
      symbol("trophy"),
      tr(data.tier || "Лиги") + (data.tier ? tr(" лига") : "")
    );
    for (const result of data.recent) $("formLine").append(resultIcon(result));
    $("homeBoard").dataset.resume = data.active ? "yes" : "";
    if (data.active) {
      const open = () =>
        action(async () => {
          accept(await api("room/" + data.active.id));
          page("game");
        });
      $("previewTitle").textContent = tr("Продолжить партию");
      $("previewTip").textContent = tr(modeText[data.active.mode] || "Chess");
      resume.hidden = false;
      resume.onclick = open;
      staticBoard("homeBoard", data.active.fen, data.active.last);
      $("homeBoard").onclick = open;
    } else $("homeBoard").onclick = null;
  } catch (e) {
    error(e);
  }
}
function resultIcon(result) {
  const badge = node("span", undefined, "result-mark " + result);
  badge.append(symbol(result === "win" ? "check" : result === "loss" ? "close" : "minus", 14));
  badge.setAttribute("aria-label", tr({ win: "Победа", loss: "Поражение", draw: "Ничья" }[result]));
  badge.setAttribute("role", "img");
  return badge;
}
function profileDetail(p, own) {
  const summary = node("div", undefined, "strip");
  summary.append(
    avatar(localizedName(p.name), p.avatar),
    node("h2", localizedName(p.name)),
    node("small", p.friends + tr(" друзей"))
  );
  const stats = node("div", undefined, "socialgrid");
  for (const [label, value] of [
    ["Партии", p.played],
    ["Победы", p.wins],
    ["Ничьи", p.draws],
    ["Поражения", p.losses],
    ["Доля побед", p.played ? Math.round((1000 * p.wins) / p.played) / 10 + "%" : "—"],
    ["Серия побед", p.streak],
    ["Решено", p.solved],
    ["Любимый режим", tr(modeText[p.favorite] || "—")],
  ]) {
    const tile = node("div", undefined, "metric");
    tile.append(node("strong", value), node("small", tr(label)));
    stats.append(tile);
  }
  if (own)
    for (const [label, value] of [
      ["Рекорд Elo", p.peak],
      ["Победы матом", p.mates],
      ["Точность ходов", p.accuracy == null ? "—" : p.accuracy + "%"],
      ["Разобрано ходов", p.analyzed],
    ]) {
      const metric = node("div", undefined, "metric");
      metric.append(node("strong", value), node("small", tr(label)));
      stats.append(metric);
    }
  const root = node("div");
  root.append(summary, stats);
  if (own && p.recent.length) {
    root.append(node("h3", tr("Последние партии")));
    for (const r of p.recent) {
      const b = btn(
        localizedName(r.opponent),
        () =>
          action(async () => {
            accept(await api("room/" + r.id));
            page("game");
          }),
        "recent"
      );
      b.prepend(resultIcon(r.score));
      b.append(symbol("chevron", 17));
      root.append(b);
    }
  }
  return root;
}
function filterReports() {
  const group = $("adminGroup").value;
  const items = adminData.reports.filter((r) => !group || group === groupOf(r.id));
  fillAdminSelect("adminReport", items);
}
function groupOf(id) {
  if (["users", "telegram", "guests", "blocked", "friends", "requests"].includes(id)) return "people";
  if (
    ["ratings", "rating-history", "bullet", "blitz", "rapid", "classical", "leagues", "medals"].includes(id)
  )
    return "rating";
  if (["solved", "rush", "survival", "runs-active", "analysis"].includes(id)) return "study";
  if (id === "audit") return "audit";
  return "play";
}
