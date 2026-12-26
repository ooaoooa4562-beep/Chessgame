"use strict";
(() => {
  const L = VoiceLines,
    P = VoicePacks,
    el = (id) => document.getElementById(id);
  const dialog = el("voiceDialog"),
    quick = el("voiceQuick"),
    report = el("voiceReport");
  const defaults = {
    enabled: false,
    language: "auto",
    voices: {},
    style: 0,
    volume: 85,
    rate: 1,
    frequency: 35,
    duck: true,
    moves: true,
    alerts: true,
    countdown: false,
    quiet: false,
    menus: true,
  };
  let cfg = { ...defaults };
  try {
    const prior = localStorage.getItem("voiceEnabled") ?? localStorage.getItem("voiceMode");
    cfg = { ...defaults, enabled: prior === "true", ...JSON.parse(localStorage.getItem("chess.voice.v2")) };
  } catch {}
  cfg.voices = { ...cfg.voices };
  const lang = () => (L.languages.includes(cfg.language) ? cfg.language : locale);
  const gender = () => (cfg.voices?.[lang()] === "f" ? "f" : "m");
  const name = () => lang() + "-" + gender();
  const t = (key) => L.t(lang(), key),
    ui = (row) => L.local(locale, row);
  const message = (id, row) => {
    if (el(id)) el(id).textContent = row ? ui(row) : "";
  };
  const status = (row) => message("vStatus", row);
  const unavailable =
    "Речь недоступна. Проверьте голос устройства.|Speech unavailable. Check your device voices.|Nutq mavjud emas. Qurilma ovozlarini tekshiring.";
  const indicator = "Воспроизведение|Speaking|Ovoz ijro etilmoqda";
  const fallback = "Голос устройства|Device voice|Qurilma ovozi";
  const wave =
    '<svg width="21" height="21" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M3 10v4m4-8v12m5-16v20m5-16v12m4-8v4"/></svg>';
  const audio = new Audio();
  audio.setAttribute("playsinline", "");
  let pack,
    loading,
    requestId = 0,
    reportId = 0,
    downloading = false;
  function numberParts(parts, pack) {
    if (!pack || pack.partial) return parts;
    return parts.flatMap((x) => {
      if (!/^\d+$/.test(x) || Number(x) <= 100) return [x];
      const n = Number(x);
      const groups = [Math.floor(n / 1000) * 1000, Math.floor((n % 1000) / 100) * 100, n % 100]
        .filter(Boolean)
        .map(String);
      return groups.every((y) => Object.hasOwn(pack.clips, y)) ? groups : [x];
    });
  }
  const tick = VoiceQueue.clock(),
    rotate = VoiceQueue.rotation();
  function refresh() {
    const id = ++requestId;
    pack = null;
    loading = P.open(name())
      .then(async (data) => {
        if (id !== requestId) return;
        pack = data;
        if (cfg.enabled && !cfg.quiet && navigator.onLine && !navigator.connection?.saveData) {
          for (const key of ["check", "checkmate"]) {
            if (id !== requestId) break;
            await P.clips(data, [t(key)]).catch(() => {});
          }
        }
      })
      .catch(() => {})
      .finally(() => {
        if (id === requestId) packView();
      });
  }
  function controls() {
    quick.setAttribute("aria-pressed", String(cfg.enabled && !cfg.quiet));
    quick.title = ui("Голосовой режим|Voice mode|Ovozli rejim");
    el("voiceToggle").classList.toggle("v-on", cfg.enabled && !cfg.quiet);
    report.replaceChildren(symbol("play", 15), ui("Обзор партии|Game summary|O‘yin sharhi"));
    report.disabled = cfg.quiet || !cfg.volume;
  }
  function persist() {
    try {
      localStorage.setItem("chess.voice.v2", JSON.stringify(cfg));
    } catch {}
    controls();
  }
  function speaking(active) {
    NexAudio.speech(active && cfg.duck);
    for (const node of [quick, dialog, report]) node.classList.toggle("v-speaking", active);
    if (active) status(indicator);
    else if (el("vStatus")?.textContent === ui(indicator)) status("");
    if (!active) {
      const failed = report.textContent === ui(unavailable);
      controls();
      if (failed && el("resultDialog").open) report.textContent = ui(unavailable);
    }
  }
  const queue = VoiceQueue.create(play, speaking, () => {
    status(unavailable);
    if (el("resultDialog").open) report.textContent = ui(unavailable);
  });
  function stop() {
    reportId++;
    queue.stop();
  }
  function perform(target, signal, start, cleanup, timeout) {
    return new Promise((resolve, reject) => {
      const cancel = () => end(true);
      const timer = setTimeout(() => end(false), timeout);
      let finished = false;
      function end(ok) {
        if (finished) return;
        finished = true;
        clearTimeout(timer);
        signal.removeEventListener("abort", cancel);
        target.onended = target.onend = target.onerror = null;
        cleanup();
        if (ok) resolve();
        else reject(Error("playback"));
      }
      if (signal.aborted) return cancel();
      signal.addEventListener("abort", cancel, { once: true });
      target.onended = target.onend = () => end(true);
      target.onerror = () => end(false);
      try {
        Promise.resolve(start()).catch(() => end(false));
      } catch {
        end(false);
      }
    });
  }
  // The old export pads short cues with up to a second of silence.
  // Decode only the current clip on the already gesture-unlocked game context.
  async function legacyClip(ctx, blob, signal, speed) {
    const buf = await ctx.decodeAudioData(await blob.arrayBuffer());
    if (signal.aborted) return;
    const samples = buf.getChannelData(0),
      hz = buf.sampleRate;
    let first = 0,
      last = samples.length - 1,
      energy = 0,
      peak = 0;
    while (first < last && Math.abs(samples[first]) < 0.004) first++;
    while (last > first && Math.abs(samples[last]) < 0.004) last--;
    if (last - first < 0.035 * hz) throw Error("silent");
    for (let i = first; i <= last; i++) {
      energy += samples[i] * samples[i];
      peak = Math.max(peak, Math.abs(samples[i]));
    }
    const rms = Math.sqrt(energy / (last - first + 1));
    const level = (Math.min(2.2, 0.91 / peak, 0.105 / rms) * cfg.volume) / 100;
    const start = Math.max(0, first / hz - 0.04),
      end = Math.min(buf.duration, last / hz + 0.085);
    const source = ctx.createBufferSource(),
      gain = ctx.createGain();
    source.buffer = buf;
    source.playbackRate.value = speed;
    source.connect(gain);
    gain.connect(ctx.destination);
    const now = ctx.currentTime,
      duration = (end - start) / speed;
    gain.gain.setValueAtTime(0, now);
    gain.gain.linearRampToValueAtTime(level, now + 0.006);
    gain.gain.setValueAtTime(level, now + duration - 0.009);
    gain.gain.linearRampToValueAtTime(0, now + duration);
    await perform(
      source,
      signal,
      () => source.start(now, start, end - start),
      () => {
        try {
          source.stop();
        } catch {}
        source.disconnect();
        gain.disconnect();
      },
      duration * 1000 + 1500,
    );
  }
  async function play(item, signal) {
    const speed = Math.max(
      0.75,
      Math.min(
        1.5,
        cfg.rate * item.mood * (item.group === "timer" ? 1 : [1, 0.96, 1.02, 1.09, 1.04][cfg.style]),
      ),
    );
    if (!loading) refresh();
    if (!pack) await Promise.race([loading, new Promise((r) => setTimeout(r, 300))]);
    if (signal.aborted || item.until < Date.now()) return;
    let blobs;
    try {
      blobs = await P.clips(pack, numberParts(item.parts, pack), signal);
    } catch {}
    if (signal.aborted || item.until < Date.now()) return;
    if (blobs) {
      try {
        for (const blob of blobs) {
          if (signal.aborted) return;
          const ctx = NexAudio.speechContext;
          if (ctx && pack?.partial && Math.abs(speed - 1) < 0.12) {
            await legacyClip(ctx, blob, signal, speed);
            continue;
          }
          const url = URL.createObjectURL(blob);
          await perform(
            audio,
            signal,
            () => {
              audio.src = url;
              audio.volume = cfg.volume / 100;
              audio.preservesPitch = true;
              audio.playbackRate = speed;
              return audio.play();
            },
            () => {
              audio.pause();
              audio.removeAttribute("src");
              URL.revokeObjectURL(url);
            },
            20000,
          );
        }
        return;
      } catch {
        if (signal.aborted) return;
      }
    }
    // A partial pack may lack the move description. Preserve critical cues
    // on WebViews without a speech engine in the requested language.
    const synth = window.speechSynthesis;
    if (
      !synth ||
      !window.SpeechSynthesisUtterance ||
      (synth.getVoices().length &&
        !synth.getVoices().some((v) => v.lang.toLowerCase().split(/[-_]/)[0] === lang()))
    ) {
      const backup =
        item.priority === 80 ? [t("check")] : item.parts.filter((x) => pack && Object.hasOwn(pack.clips, x));
      if (item.group !== "report" && backup.length && backup.join() !== item.parts.join())
        return play({ ...item, parts: backup }, signal);
      throw Error("no voice");
    }
    const sentence =
      item.group === "report" ? item.parts.join(". ") : item.parts.join(item.group === "end" ? ". " : " ");
    const utter = new SpeechSynthesisUtterance(sentence);
    const wanted = L.voices[lang()][Number(gender() === "f")];
    const candidates = synth.getVoices().filter((v) => v.lang.toLowerCase().split(/[-_]/)[0] === lang());
    const exact = candidates.find((v) =>
      v.name.toLowerCase().includes(wanted.split("-")[2].replace("Neural", "").toLowerCase()),
    );
    const preferred =
      gender() === "f"
        ? /female|zira|irina|milena|samantha|katya|tatyana/i
        : /\bmale\b|david|pavel|alex|daniel|yuri/i;
    const voice =
      exact ||
      candidates.find((v) => preferred.test(v.name)) ||
      candidates.find((v) => v.localService) ||
      candidates[0];
    if (voice) utter.voice = voice;
    else if (synth.getVoices().length) throw Error("language");
    utter.lang = voice?.lang || wanted.slice(0, 5);
    utter.rate = speed;
    utter.pitch = item.mood;
    utter.volume = cfg.volume / 100;
    status(fallback);
    await perform(
      utter,
      signal,
      () => synth.speak(utter),
      () => {
        if (synth.speaking || synth.pending) synth.cancel();
      },
      45000,
    );
  }
  function say(parts, priority, group, ttl, mood = 1) {
    if ((!cfg.enabled && !["test", "report"].includes(group)) || !cfg.volume || cfg.quiet || document.hidden)
      return;
    if (parts.length && parts.every(Boolean)) queue.push(parts, priority, group, ttl, mood);
  }
  function variant(key) {
    return L.local(lang(), rotate(key, cfg.style, L.variants[key]));
  }
  function clock(s, ms) {
    if (!cfg.enabled || !cfg.alerts || cfg.quiet || document.hidden) return;
    const n = tick(s, ms, cfg.countdown);
    if (n)
      say([n <= 5 && cfg.countdown ? String(n) : t("alert" + n)], 70, "timer", n <= 5 ? 900 : 1800, 1.08);
  }
  function transition(old, s, visible) {
    if (old?.id !== s.id) {
      stop();
      if (!s.result && !s.waiting && s.mode === "bot" && s.moves.length === 1 && cfg.moves && s.frames?.[0])
        say(L.move(lang(), s.frames[0]), 40, "move", 3500);
      return;
    }
    if (!visible || old.result) return;
    const diff = s.moves.length - old.moves.length;
    if (s.result) {
      stop();
      if (s.result === "aborted") return;
      const personal = s.color && !["local", "demo"].includes(s.mode) && s.result !== "1/2-1/2";
      const won = (s.result === "1-0") === (s.color === "white");
      const outcome = L.outcome(lang(), s);
      if (personal) outcome[outcome.length - 1] = t(won ? "win" : "loss");
      say(outcome, s.ending === "timeout" ? 90 : 100, "end", 8000, personal ? (won ? 1.09 : 0.93) : 1);
      return;
    }
    if (diff <= 0 || !cfg.enabled || cfg.quiet) return;
    queue.clearTurn();
    const frames = s.frames?.slice(-Math.min(diff, 2)) || [];
    for (const [i, f] of frames.entries()) {
      if (!f.uci || !f.mover) continue;
      const last = i === frames.length - 1;
      const check = last ? s.check : !!f.check_type;
      const special =
        f.uci.length === 5 || (f.mover === "k" && Math.abs(f.uci.charCodeAt(0) - f.uci.charCodeAt(2)) === 2);
      const priority = check ? 80 : f.taken ? 60 : special ? 50 : 40;
      const parts = cfg.moves ? L.move(lang(), f) : [];
      if (check) parts.push(variant("check"));
      if (parts.length) say(parts, priority, "move", 4500, check ? 1.06 : special ? 1.04 : 1);
      if (last && Math.random() * 100 < cfg.frequency) {
        const fact = L.observation(i ? frames[i - 1].fen : old.fen, s, f);
        if (fact)
          say([t(fact)], 30, "comment", 4400, ["combo", "double", "discovered"].includes(fact) ? 1.1 : 1);
        else if (!check)
          say(
            [variant(f.taken ? "capture" : "move")],
            f.taken ? 30 : 20,
            "comment",
            4000,
            f.taken ? 1.04 : 1,
          );
      }
    }
  }
  // UI and audio failures must never interrupt an accepted move or clock repaint.
  function safe(fn) {
    return (...args) => {
      try {
        fn(...args);
      } catch (error) {
        console.warn("Voice", error.name);
      }
    };
  }
  window.ChessVoice = { transition: safe(transition), clock: safe(clock), stop: safe(stop) };
  window.playVoice = (key) =>
    say([key === "Соперник предлагает ничью" ? t("offer") : translate(key)], 30, "comment");
  const reverse = new Map();
  for (const [key, pair] of Object.entries(LEX)) {
    reverse.set(key, key);
    reverse.set(RU[key] || key, key);
    for (const value of pair) if (!reverse.has(value)) reverse.set(value, key);
  }
  function translate(text) {
    const key = reverse.get(text?.trim());
    if (!key) return "";
    return lang() === "ru" ? RU[key] || key : LEX[key][lang() === "en" ? 0 : 1];
  }
  function menu(target) {
    if (
      !target ||
      !cfg.enabled ||
      !cfg.menus ||
      target.closest(".board,#voiceDialog,#resultDialog,#game,#voiceToggle")
    )
      return;
    const line = translate(target?.getAttribute("aria-label") || target?.textContent);
    if (line && !queue.active) say([line], 20, "menu", 1400);
  }
  document.addEventListener("click", (e) => menu(e.target.closest("button,[role=button]")), true);
  document.addEventListener("change", (e) => {
    if (e.target.matches("select")) menu(e.target.selectedOptions[0]);
  });
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) stop();
  });
  window.addEventListener("pagehide", stop);
  window.addEventListener("online", () => {
    if (!downloading && (cfg.enabled || dialog.open)) refresh();
  });
  report.onclick = async () => {
    const cancel = queue.active === "report";
    controls();
    stop();
    if (cancel || !state?.result) return;
    const id = reportId,
      game = state;
    let items = [];
    if (!game.device && navigator.onLine) {
      try {
        items =
          (
            await Promise.race([
              api("room/" + game.id + "/analysis"),
              new Promise((r) => setTimeout(() => r({}), 1500)),
            ])
          ).items || [];
      } catch {}
    }
    if (reportId !== id || game.id !== state?.id || !el("resultDialog").open) return;
    say(L.report(lang(), game, items), 100, "report", 8000);
    if (queue.active === "report")
      report.textContent = ui("Остановить обзор|Stop summary|Sharhni to‘xtatish");
  };
  el("resultDialog").addEventListener("close", () => {
    reportId++;
    if (queue.active === "report") queue.stop();
  });
  const labels = {
    enabled: "Озвучка|Voice mode|Ovozli rejim",
    language: "Язык речи|Speech language|Nutq tili",
    voice: "Голос|Voice|Ovoz",
    style: "Характер|Personality|Uslub",
    moves: "Объявлять ходы|Announce moves|Yurishlarni aytish",
    menus: "Читать кнопки меню|Read menu controls|Menyu tugmalarini o‘qish",
    alerts: "Предупреждения таймера|Time alerts|Vaqt ogohlantirishlari",
    countdown: "Отсчёт последних 5 секунд|Count down the last 5 seconds|Oxirgi 5 soniyani sanash",
    duck: "Приглушать игру во время речи|Lower game audio during speech|Nutq paytida o‘yin ovozini pasaytirish",
    quiet: "Не беспокоить|Do not disturb|Bezovta qilmang",
    volume: "Комментатор|Commentator|Sharhlovchi",
    rate: "Скорость|Speed|Tezlik",
    frequency: "Частота реплик|Comment frequency|Sharhlar tezligi",
    fx: "Шахматные звуки|Chess sounds|Shaxmat tovushlari",
    notifications: "Уведомления|Notifications|Bildirishnomalar",
  };
  const styles = [
    "Классический|Classic|Klassik",
    "Профессиональный|Professional|Professional",
    "Дружелюбный|Friendly|Do‘stona",
    "Эмоциональный|Expressive|Hissiy",
    "Юмористический|Playful|Hazilomuz",
  ];
  const fields = { fx: "volume-fx", notifications: "volume-alerts" };
  const label = (key) => ui(labels[key]);
  function toggle(key) {
    return (
      '<label class="v-toggle">' +
      label(key) +
      '<input type="checkbox" role="switch" id="v-' +
      key +
      '" ' +
      (cfg[key] ? "checked" : "") +
      "></label>"
    );
  }
  function select(key, options, value) {
    return (
      "<label>" +
      label(key) +
      '<select id="v-' +
      key +
      '">' +
      options
        .map(
          ([k, v]) => '<option value="' + k + '" ' + (k === value ? "selected" : "") + ">" + v + "</option>",
        )
        .join("") +
      "</select></label>"
    );
  }
  function display(key, value) {
    return key === "rate" ? Number(value).toFixed(2) + "×" : value + "%";
  }
  function slider(key) {
    const v = fields[key] ? el(fields[key]).value : cfg[key];
    return (
      '<label class="v-level">' +
      label(key) +
      '<output for="v-' +
      key +
      '">' +
      display(key, v) +
      "</output>" +
      '<input id="v-' +
      key +
      '" type="range" ' +
      (key === "rate" ? 'min="0.75" max="1.5" step="0.05"' : 'min="0" max="100"') +
      ' value="' +
      v +
      '"></label>'
    );
  }
  function setLevel(key, v) {
    const input = el(fields[key]);
    input.value = v;
    input.dispatchEvent(new Event("input"));
  }
  function render() {
    const options = L.voices[lang()].map((v, i) => [
      "mf"[i],
      v.split("-")[2].replace("Neural", "") + " · " + ui(i ? "Женский|Female|Ayol" : "Мужской|Male|Erkak"),
    ]);
    dialog.innerHTML =
      '<div class="v-head">' +
      wave +
      '<h2 id="voiceHeading">' +
      ui("Голосовой режим|Voice mode|Ovozli rejim") +
      '</h2><button id="vClose" aria-label="' +
      ui("Закрыть|Close|Yopish") +
      '">' +
      icon("close", 20) +
      "</button></div>" +
      '<div class="v-grid"><section>' +
      toggle("enabled") +
      select(
        "language",
        [
          ["auto", ui("Как в игре|Match game|O‘yin tili")],
          ["ru", "Русский"],
          ["en", "English"],
          ["uz", "O‘zbekcha"],
        ],
        cfg.language,
      ) +
      select("voice", options, gender()) +
      select(
        "style",
        styles.map((v, i) => [i, ui(v)]),
        cfg.style,
      ) +
      '<div class="v-row"><button class="primary" id="vTest">' +
      icon("play", 14) +
      ui("Прослушать|Preview|Tinglash") +
      '</button><small role="status" id="vStatus"></small></div>' +
      ["moves", "menus", "alerts", "countdown"].map(toggle).join("") +
      "</section><section>" +
      ["volume", "fx", "notifications", "rate", "frequency"].map(slider).join("") +
      toggle("duck") +
      toggle("quiet") +
      '<div class="v-pack"><strong>' +
      ui("Офлайн-пакет|Offline pack|Oflayn to‘plam") +
      '</strong><small id="vSize"></small><progress id="vProgress" aria-label="' +
      ui("Загрузка|Download|Yuklash") +
      '"></progress>' +
      '<div class="v-row"><button id="vSave" hidden></button><button id="vRemove" hidden>' +
      ui("Удалить|Remove|O‘chirish") +
      '</button></div><small id="vError" role="status"></small></div></section></div>' +
      '<button id="vReset">' +
      icon("retry", 16) +
      ui("Сбросить настройки|Reset settings|Sozlamalarni tiklash") +
      "</button>";
    el("vClose").onclick = () => dialog.close();
    el("vReset").onclick = () => {
      stop();
      cfg = { ...defaults, voices: {} };
      setLevel("fx", 78);
      setLevel("notifications", 48);
      persist();
      refresh();
      render();
    };
    el("vTest").onclick = () => {
      const playing = queue.active === "test";
      stop();
      if (!playing)
        say(
          [
            pack?.partial && !pack.clips[t("preview")] && pack.files.length
              ? Object.keys(pack.clips)[0]
              : t("preview"),
          ],
          100,
          "test",
          6000,
        );
    };
    el("vSave").onclick = downloadPack;
    el("vRemove").onclick = async () => {
      try {
        await P.remove(name());
        await packView();
      } catch {
        message("vError", storageError);
      }
    };
    for (const input of dialog.querySelectorAll("input,select"))
      input.oninput = () => {
        const key = input.id.slice(2);
        if (input.type === "range") {
          input.previousElementSibling.textContent = display(key, input.value);
          if (fields[key]) return setLevel(key, input.value);
          cfg[key] = Number(input.value);
          if (key === "volume") audio.volume = cfg.volume / 100;
        } else {
          stop();
          if (key === "voice") cfg.voices[lang()] = input.value;
          else
            cfg[key] =
              input.type === "checkbox" ? input.checked : key === "style" ? Number(input.value) : input.value;
          if (key === "language" || key === "voice") {
            refresh();
            render();
            el("v-" + key).focus();
          }
        }
        persist();
        sync();
      };
    sync();
    packView();
  }
  function sync() {
    el("v-countdown").disabled = !cfg.alerts;
    el("vTest").disabled = cfg.quiet || !cfg.volume;
    el("vTest").title = cfg.quiet ? label("quiet") : "";
    for (const id of ["v-language", "v-voice", "vReset", "vRemove"]) el(id).disabled = downloading;
  }
  const storageError =
    "Хранилище недоступно или заполнено|Storage unavailable or full|Xotira mavjud emas yoki to‘la";
  const retry =
    "Загрузка прервана. Попробуйте снова.|Download interrupted. Try again.|Yuklash uzildi. Qayta urinib ko‘ring.";
  function progress(done, size) {
    const bar = el("vProgress");
    bar.max = size || 1;
    bar.value = done;
    bar.hidden = !size;
    const mb = (size / 1048576).toFixed(2);
    message("vSize", pack.partial ? "Неполный · |Partial · |Qisman · " : "||");
    el("vSize").textContent += mb + " MB · " + Math.floor((100 * done) / size) + "%";
  }
  async function packView() {
    if (!dialog.open || downloading) return;
    const current = pack,
      save = el("vSave"),
      remove = el("vRemove");
    save.hidden = remove.hidden = el("vProgress").hidden = true;
    if (!current?.files.length) {
      message(
        "vSize",
        "Нет записей. Используется голос устройства.|No recordings. Using device speech.|Yozuv yo‘q. Qurilma ovozi ishlatiladi.",
      );
      return;
    }
    try {
      const info = await P.status(current);
      if (pack !== current || downloading || save !== el("vSave")) return;
      progress(info.done, info.size);
      remove.hidden = !info.exists;
      save.hidden = info.size === info.done && !info.old;
      message(
        "vSave",
        info.old
          ? "Обновить|Update|Yangilash"
          : info.done
            ? "Продолжить|Resume|Davom etish"
            : "Скачать|Download|Yuklash",
      );
    } catch {
      message("vSize", storageError);
    }
  }
  async function downloadPack() {
    if (downloading) return P.pause();
    downloading = true;
    sync();
    message("vError", "");
    message("vSave", "Пауза|Pause|Pauza");
    try {
      await P.save(pack, progress);
    } catch (e) {
      message("vError", e.name === "QuotaExceededError" || e.message === "quota" ? storageError : retry);
    } finally {
      downloading = false;
      sync();
      packView();
    }
  }
  quick.innerHTML = wave;
  quick.onclick = () => {
    stop();
    cfg.enabled = !cfg.enabled;
    if (cfg.enabled) cfg.quiet = false;
    persist();
    if (cfg.enabled && !downloading) refresh();
  };
  el("voiceToggle").onclick = () => {
    stop();
    dialog.showModal();
    render();
    if (!downloading) refresh();
    else {
      el("vSave").hidden = false;
      message("vSave", "Пауза|Pause|Pauza");
    }
  };
  dialog.onclose = () => {
    if (queue.active === "test") stop();
  };
  controls();
  if (cfg.enabled) refresh();
})();
