"use strict";

// Only one decision may own the foreground. Esc and Telegram Back are cancellation.
function ask(title, yes = "Подтвердить", no = "Отмена", body = "", data = "") {
  const panel = $("question");
  if (panel.open) return Promise.resolve(false);
  $("questionTitle").textContent = tr(title);
  $("questionBody").textContent = tr(body);
  $("questionBody").hidden = !body;
  $("questionYes").textContent = tr(yes);
  $("questionNo").hidden = !no;
  $("questionNo").textContent = tr(no);
  $("questionData").hidden = !data;
  $("questionData").value = data;
  panel.returnValue = "";
  return new Promise((resolve) => {
    panel.addEventListener("close", () => resolve(panel.returnValue === "yes"), { once: true });
    panel.showModal();
    if (data) $("questionData").select();
  });
}
let toastTimer;
function success(message) {
  const item = $("toast");
  const modal = [...document.querySelectorAll("dialog[open]")].at(-1);
  (modal || document.body).append(item);
  item.textContent = tr(message);
  item.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    item.hidden = true;
  }, 1800);
}
async function navigate(next) {
  const prior = state;
  if (tab === "game" && next !== "game" && prior && !prior.result) {
    if (
      !(await ask(
        "Выйти из партии?",
        "Выйти",
        "Продолжить игру",
        prior.seconds && !prior.waiting
          ? "Партия сохранится. Часы продолжат идти."
          : "К партии можно вернуться с главного экрана."
      ))
    )
      return;
    if (state?.id !== prior.id || state.result) return;
  }
  page(next);
}
function hostBack() {
  const dialog = [...document.querySelectorAll("dialog[open]")].at(-1);
  if (dialog) dialog.close("cancel");
  else if (document.body.classList.contains("focus-game")) $("focusGame").click();
  else if (tab === "learn" && !$("lessonArea").hidden && !run) $("lessonBack").click();
  else if (tab !== "home") navigate("home");
}
function syncHost() {
  try {
    const back = tg?.BackButton;
    if (!back) return;
    if (tab !== "home" || document.querySelector("dialog[open]")) back.show();
    else back.hide();
  } catch {}
}
const themes = {
  green: ["Сосна", "#f0ecd6", "#739571"],
  wood: ["Орех", "#f3dfba", "#aa7653"],
  blue: ["Фарфор", "#e1edf0", "#6686a1"],
  midnight: ["Полночь", "#b7c3d4", "#49566f"],
  ruby: ["Гранат", "#f4ded5", "#a56068"],
  ocean: ["Лагуна", "#c9ebe4", "#42878e"],
  gold: ["Янтарь", "#fff0ca", "#c49349"],
  iris: ["Ирис", "#ebe4f4", "#9584ad"],
  clay: ["Терракота", "#fae8d3", "#bd765d"],
  slate: ["Графит", "#e0e2dd", "#737b80"],
};
function applyTheme() {
  const fallback = tg?.colorScheme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  const light = pref("theme", fallback) === "light";
  const changed = document.body.dataset.scheme !== (light ? "light" : "dark");
  document.body.classList.toggle("light-theme", light);
  document.body.dataset.scheme = light ? "light" : "dark";
  $("themeToggle").replaceChildren(symbol(light ? "sun" : "moon", 18), tr(light ? "Светлая" : "Тёмная"));
  if (changed) {
    const color = light ? "#f4f3ec" : "#191c1a";
    document.querySelector('meta[name="theme-color"]').content = color;
    try {
      tg?.setHeaderColor?.(color);
      tg?.setBackgroundColor?.(color);
      tg?.setBottomBarColor?.(color);
    } catch {}
  }
  const choice = Object.hasOwn(themes, pref("board", "green")) ? pref("board", "green") : "green";
  const picker = $("boardTheme");
  if (!picker.childElementCount) {
    for (const [key, [name, a, b]] of Object.entries(themes)) {
      const item = btn("", () => {
        savePref("board", key);
        applyTheme();
      });
      item.dataset.theme = key;
      item.title = tr(name);
      item.setAttribute("aria-label", tr(name));
      item.style.setProperty("--a", a);
      item.style.setProperty("--b", b);
      item.append(node("i"), node("i"), node("i"), node("i"));
      picker.append(item);
    }
  }
  for (const item of picker.children)
    item.setAttribute("aria-pressed", String(item.dataset.theme === choice));
  document.body.style.setProperty("--light", themes[choice][1]);
  document.body.style.setProperty("--dark", themes[choice][2]);
}
function syncTime() {
  const secs = $("customTime").value ? Number($("customTime").value) * 60 : Number($("time").value);
  $("unrealClock").textContent = (secs || 300) / 60 + "+1";
  const inc = secs ? Number($("increment").value) : 0;
  $("increment").disabled = !secs;
  const estimate = secs + inc * 40;
  const kind = estimate < 180 ? "bullet" : estimate < 600 ? "blitz" : estimate < 1800 ? "rapid" : "classical";
  $("pool").replaceChildren(
    symbol(secs ? kind : "infinity", 16),
    secs ? tr(kind) + " · " + secs / 60 + "+" + inc : tr("Без времени")
  );
  for (const b of document.querySelectorAll("[data-time]"))
    b.setAttribute("aria-pressed", String(Number(b.dataset.time) === secs && Number(b.dataset.inc) === inc));
  $("rated").disabled = !account?.telegram || !secs;
  if ($("rated").disabled) $("rated").checked = false;
}
function initDifficulty(box) {
  const id = box.dataset.picker,
    select = $(id),
    slider = $(id + "Range"),
    bonus = box.querySelector(".bonus-level"),
    summary = box.querySelector("output"),
    presets = Array.from(select.options),
    special = presets.at(-1),
    storageKey = "chess-strength-" + id;
  let custom;
  function update(value) {
    const n = Number.isInteger(value) && value >= 1 && value <= 101 ? value : 10;
    const i = presets.findIndex((option) => Number(option.value) >= n);
    let option = presets[i], cap = Number(option.dataset.cap);
    custom?.remove();
    if (Number(option.value) !== n) {
      const prev = presets[i - 1], base = Number(prev.dataset.cap);
      cap = base + ((cap - base) * (n - Number(prev.value))) / (Number(option.value) - Number(prev.value));
      custom = new Option(n + " · " + prev.textContent.split(" · ")[1], String(n));
      select.insertBefore(custom, option);
      option = custom;
    }
    special.disabled = special.hidden = n !== 101;
    select.value = String(n);
    slider.value = String(Math.min(100, n));
    slider.setAttribute("aria-valuetext", option.textContent);
    bonus.hidden = n < 100;
    bonus.setAttribute("aria-pressed", String(n === 101));
    const demo = id === "autoLevel";
    if (demo) cap = Math.min(cap, 0.65);
    const limit = new Intl.NumberFormat(locale, { maximumFractionDigits: 3 }).format(cap);
    summary.textContent = (demo ? tr("Режим автоигры") + " · " : "") + tr("До") + " " + limit + " " + tr("с на ход");
    if (!demo) {
      $("botSubtitle").textContent = "Stockfish · " + n;
      $("strengthValue").textContent = n;
      $("unrealStart").hidden = n !== 101;
    }
    savePref(storageKey, String(n));
  }
  slider.oninput = () => update(slider.valueAsNumber);
  select.onchange = () => update(Number(select.value));
  bonus.onclick = () => {
    update(select.value === "101" ? 100 : 101);
    if (id === "level" && select.value === "101")
      $("unrealStart").scrollIntoView({ block: "nearest", behavior: "instant" });
  };
  update(Number(pref(storageKey, "10")));
}
function initStudio() {
  setupDesk();
  const challenge = $("unrealStart");
  challenge.querySelector(".unreal-icon").append(symbol("chess", 29));
  challenge.onclick = () => start("bot", "", true);
  document.querySelectorAll("[data-picker]").forEach(initDifficulty);
  syncTime();
  const advanced = document.querySelector(".advanced");
  for (const b of document.querySelectorAll("[data-time]"))
    b.onclick = () => {
      $("time").value = b.dataset.time;
      $("increment").value = b.dataset.inc;
      $("customTime").value = "";
      advanced.open = false;
      syncTime();
    };
  $("moreTime").append(symbol("sliders", 20));
  $("moreTime").onclick = () => {
    advanced.open = !advanced.open;
  };
  advanced.ontoggle = () => $("moreTime").setAttribute("aria-expanded", String(advanced.open));
  $("time").onchange = () => {
    $("customTime").value = "";
    syncTime();
  };
  $("customTime").oninput = $("increment").oninput = syncTime;
  $("joinOpen").prepend(symbol("link", 17));
  $("joinOpen").onclick = () => {
    $("joinDialog").showModal();
    $("joinCode").focus();
  };
  $("cancelJoin").onclick = () => $("joinDialog").close();
  $("joinCode").onkeydown = (e) => {
    if (e.key === "Enter") $("join").click();
  };
  $("gameFullscreen").onclick = () => $("fullScreen").click();
  $("watchLink").prepend(symbol("watch", 18));
  for (const d of document.querySelectorAll("dialog"))
    new MutationObserver(syncHost).observe(d, { attributes: true, attributeFilter: ["open"] });
  try {
    tg?.BackButton?.onClick(hostBack);
    tg?.onEvent?.("themeChanged", applyTheme);
    tg?.onEvent?.("fullscreenFailed", () => error(tr("Полноэкранный режим недоступен")));
  } catch {}
  syncHost();
  if ("serviceWorker" in navigator && !document.body.dataset.offline) {
    navigator.serviceWorker.register("/chess-sw.js").catch(() => {});
  }
}
function requestOffer(kind, verb, execute) {
  const s = state;
  const title =
    kind === "draw"
      ? verb === "accept"
        ? "Принять ничью?"
        : "Предложить ничью?"
      : verb === "accept"
        ? "Принять реванш?"
        : "Сыграть ещё раз?";
  if (!["offer", "accept"].includes(verb)) return execute();
  ask(title, verb === "accept" ? "Принять" : kind === "draw" ? "Предложить ничью" : "Реванш").then((ok) => {
    if (
      ok &&
      state?.id === s.id &&
      state[kind + "_offer"] === s[kind + "_offer"] &&
      state.result === s.result
    )
      execute();
  });
}
function moveList() {
  const list = $("moves");
  const count = state.moves.length;
  if (list.dataset.id !== state.id || count < Number(list.dataset.length)) list.replaceChildren();
  if (list.dataset.id !== state.id) list.dataset.length = "0";
  let start = list.children.length ? Number(list.dataset.length) : 0;
  if (start % 2) {
    list.lastChild.textContent = state.moves[start] || "";
    start++;
  }
  const fragment = document.createDocumentFragment();
  for (let i = start; i < count; i += 2)
    fragment.append(
      node("span", i / 2 + 1 + "."),
      node("span", state.moves[i]),
      node("span", state.moves[i + 1] || "")
    );
  list.append(fragment);
  list.dataset.id = state.id;
  list.dataset.length = String(count);
  list.scrollTop = list.scrollHeight;
  $("movePanel").hidden = !count;
}
// A recommendation belongs to the position BEFORE the selected move.
function analysisArrows(frame, best) {
  const host = $("reviewBoard");
  host.querySelector(".arrows")?.remove();
  if (!frame?.uci) return;
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", "0 0 800 800");
  svg.setAttribute("class", "arrows");
  svg.setAttribute("aria-hidden", "true");
  const pos = (s) => [(s.charCodeAt(0) - 97) * 100 + 50, (8 - Number(s[1])) * 100 + 50];
  function arrow(uci, color) {
    const [x, y] = pos(uci),
      [u, v] = pos(uci.slice(2));
    const len = Math.hypot(u - x, v - y);
    const shape = document.createElementNS(NS, "path");
    shape.setAttribute("fill", color);
    shape.setAttribute("d", "M12 -8 H" + (len - 41) + " v-15 L" + (len - 4) + " 0 l-37 23 v-15 H12Z");
    shape.setAttribute(
      "transform",
      "translate(" + x + " " + y + ") rotate(" + (Math.atan2(v - y, u - x) * 180) / Math.PI + ")"
    );
    svg.append(shape);
  }
  if (frame.uci !== best) arrow(frame.uci, best ? "#bf533c" : "#275a96");
  if (best) arrow(best, "#05804e");
  host.append(svg);
}
