"use strict";

// A single gesture-unlocked context. Effects share a small decoded LRU. Music
// stays out of the LRU: retain only the current track and a fading predecessor.
const NexAudio = (() => {
  const { cues, label } = NEX_BANK;
  const defaults = { fx: 76, music: 18, alerts: 54, ui: 32 };
  const names = {
    fx: "Эффекты|Effects|Effektlar",
    music: "Музыка|Music|Musiqa",
    alerts: "Уведомления|Alerts|Bildirishnomalar",
    ui: "Интерфейс|Interface|Interfeys",
  };
  const levels = { ...defaults },
    buses = {},
    pending = new Map(),
    cache = new Map(),
    active = new Set();
  const seen = new Set(),
    last = new Map(),
    delays = new Set();
  const cap = 2621440;
  let enabled = true,
    ctx,
    master,
    used = 0,
    primed = false,
    epoch = 0,
    track = null,
    desired = 92,
    version = 0;
  let launched = false,
    demo = 0,
    demoSource,
    requested = 0,
    fading,
    loading;
  const el = (id) => document.getElementById(id);
  const previewButton = el("audition"),
    picker = el("soundPicker"),
    notice = el("audioNotice");
  try {
    enabled = localStorage.getItem("sound") !== "off";
    const saved = JSON.parse(localStorage.getItem("nex.audio.levels") || "{}");
    for (const key in levels)
      if (Number.isFinite(saved[key])) levels[key] = Math.max(0, Math.min(100, saved[key]));
  } catch {}
  function smooth(param, to, seconds) {
    const t = ctx.currentTime;
    param.cancelScheduledValues(t);
    param.setValueAtTime(param.value, t);
    param.linearRampToValueAtTime(to, t + seconds);
  }
  function create() {
    if (ctx) return;
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return;
    try {
      ctx = new AC({ sampleRate: 32000, latencyHint: "interactive" });
    } catch {
      ctx = new AC();
    }
    master = ctx.createGain();
    master.gain.value = enabled ? 1 : 0;
    const limiter = ctx.createDynamicsCompressor();
    limiter.threshold.value = -8;
    limiter.knee.value = 5;
    limiter.ratio.value = 10;
    limiter.attack.value = 0.003;
    limiter.release.value = 0.18;
    master.connect(limiter);
    limiter.connect(ctx.destination);
    for (const key in levels) {
      const gain = ctx.createGain();
      gain.gain.value = levels[key] / 100;
      gain.connect(master);
      buses[key] = gain;
    }
  }
  const canPlay = () => enabled && ctx?.state === "running" && !document.hidden;
  async function unlock() {
    if (!enabled || document.hidden) return;
    try {
      create();
      if (!ctx) return;
      if (ctx.state !== "running") await ctx.resume();
      if (!canPlay()) return;
      if (!primed) {
        primed = true;
        // Two requests at a time, prioritising the board over library sounds.
        const warm = [1, 7, 2, 9, 8, 11, 3, 4, 5, 6, 42, 66, 21, 20, 10, 12, 13, 14, 15];
        const worker = async () => {
          while (warm.length && canPlay()) {
            const id = warm.shift();
            if (levels[cues[id - 1].group]) await load(id).catch(() => {});
          }
        };
        worker();
        worker();
      }
      if (!launched) {
        launched = true;
        play(79);
        if (desired === 92 && !navigator.connection?.saveData) desired = 91;
      }
      syncMusic();
    } catch {
      /* The next gesture can retry a suspended WebView. */
    }
  }
  async function decode(id, signal) {
    const response = await fetch(cues[id - 1].url, { cache: "force-cache", signal });
    if (!response.ok) throw Error("Audio HTTP " + response.status);
    const bytes = await response.arrayBuffer();
    return new Promise((resolve, reject) => ctx.decodeAudioData(bytes, resolve, reject));
  }
  function load(id) {
    const hit = cache.get(id);
    if (hit) {
      cache.delete(id);
      cache.set(id, hit);
      return Promise.resolve(hit);
    }
    if (pending.has(id)) return pending.get(id);
    const result = decode(id)
      .then((buffer) => {
        const size = (b) => b.length * b.numberOfChannels * 4;
        cache.set(id, buffer);
        used += size(buffer);
        while (used > cap) {
          const oldest = cache.keys().next().value;
          used -= size(cache.get(oldest));
          cache.delete(oldest);
        }
        return buffer;
      })
      .finally(() => pending.delete(id));
    pending.set(id, result);
    return result;
  }
  function forget(source) {
    if (!source) return;
    source.onended = null;
    try {
      source.stop();
    } catch {}
    source.disconnect();
    active.delete(source);
  }
  function started(id, source) {
    // No player data or requests. Also useful to follow actual starts in tests.
    document.dispatchEvent(
      new CustomEvent("nex:audio", {
        detail: { id, group: cues[id - 1].group, duration: source.buffer.duration },
      })
    );
  }
  function failure() {
    notice.textContent = label("Не удалось воспроизвести звук|Could not play audio|Ovoz ijro etilmadi");
  }
  function play(id, key = "", delay = 0) {
    if (!Number.isInteger(id) || id < 1 || id > 90) return;
    if (key) {
      const stamp = id + "/" + key;
      if (seen.has(stamp)) return;
      seen.add(stamp);
      if (seen.size > 256) seen.delete(seen.values().next().value);
    }
    if (!canPlay() || demo || !levels[cues[id - 1].group]) return;
    if (delay) {
      const timer = setTimeout(() => {
        delays.delete(timer);
        effect(id, false, !!key);
      }, delay);
      delays.add(timer);
    } else effect(id, false, !!key);
  }
  async function effect(id, audition = false, keyed = false) {
    const cue = cues[id - 1],
      now = performance.now(),
      serial = epoch;
    if (!canPlay() || !levels[cue.group] || (!audition && demo)) return;
    // Separate plies can arrive less than 65 ms apart. The key already deduplicates those.
    if (!audition && !keyed) {
      if (now - (last.get(id) ?? -Infinity) < (id === 75 ? 800 : 65)) return;
      last.set(id, now);
    }
    try {
      const buffer = await load(id);
      if (!canPlay() || serial !== epoch || !levels[cue.group] || (audition ? demo !== id : demo))
        return;
      if (!audition) {
        if (performance.now() - now > (cue.priority >= 3 ? 1600 : 400)) return;
        if (active.size >= 5) {
          const low = [...active].sort((a, b) => a.priority - b.priority)[0];
          if (low.priority > cue.priority) return;
          forget(low);
        }
        if (cue.priority >= 4) {
          for (const v of active) if (v.priority === 1) forget(v);
          const p = buses.music.gain,
            t = ctx.currentTime;
          smooth(p, levels.music * 0.003, 0.045);
          p.setValueAtTime(levels.music * 0.003, t + 0.34);
          p.linearRampToValueAtTime(levels.music / 100, t + 0.94);
        }
      }
      const source = ctx.createBufferSource();
      source.buffer = buffer;
      source.priority = cue.priority;
      source.connect(buses[cue.group]);
      active.add(source);
      if (audition) demoSource = source;
      source.onended = () => {
        source.disconnect();
        active.delete(source);
        if (source === demoSource) {
          demoSource = null;
          endPreview();
        }
      };
      source.start();
      started(id, source);
    } catch {
      if (audition && demo === id) {
        endPreview();
        failure();
      }
    }
  }
  function retire(seconds) {
    if (!track) return;
    if (fading) {
      forget(fading.source);
      fading.gain.disconnect();
    }
    const old = track;
    fading = old;
    track = null;
    smooth(old.gain.gain, 0, seconds);
    old.source.onended = () => {
      old.source.disconnect();
      old.gain.disconnect();
      if (fading === old) fading = null;
    };
    old.source.stop(ctx.currentTime + seconds + 0.02);
  }
  async function syncMusic() {
    const id = demo > 90 ? demo : desired;
    const target = canPlay() && levels.music ? id : 0;
    if (requested === target && (!target || track?.id === target || loading)) return;
    requested = target;
    const gen = ++version;
    loading?.abort();
    loading = null;
    if (!target) {
      retire(0.32);
      return;
    }
    if (track?.id === target) return;
    const controller = new AbortController();
    loading = controller;
    try {
      const buffer = await decode(target, controller.signal);
      if (gen !== version || !canPlay()) return;
      retire(0.78);
      const source = ctx.createBufferSource(),
        gain = ctx.createGain();
      source.buffer = buffer;
      source.loop = demo <= 90 && target >= 92 && target <= 95;
      gain.gain.value = 0;
      source.connect(gain);
      gain.connect(buses.music);
      track = { source, gain, id: target };
      source.onended = () => {
        source.disconnect();
        gain.disconnect();
        if (track?.source !== source) return;
        track = null;
        requested = 0;
        if (demo > 90) endPreview();
        else {
          desired = target === 91 ? 92 : 0;
          syncMusic();
        }
      };
      source.start();
      smooth(gain.gain, demo && demo <= 90 ? 0 : 1, source.loop ? 0.91 : 0.18);
      started(target, source);
    } catch (e) {
      if (gen !== version) return;
      requested = 0;
      if (demo > 90) {
        endPreview();
        failure();
      } else {
        retire(0.25);
        desired = target === 91 ? 92 : 0;
      }
    } finally {
      if (gen === version) loading = null;
    }
  }
  function music(id) {
    if (desired === id || (id === 92 && desired === 91)) return;
    desired = id;
    syncMusic();
  }
  function clear() {
    epoch++;
    for (const timer of delays) clearTimeout(timer);
    delays.clear();
    for (const source of active) forget(source);
    demoSource = null;
  }
  function resetScene() {
    for (const timer of delays) clearTimeout(timer);
    delays.clear();
  }
  function previewState() {
    const muted = !enabled || !levels[cues[Number(picker.value) - 1].group];
    previewButton.textContent = demo ? label("Стоп|Stop|To‘xtatish") : label("Слушать|Listen|Tinglash");
    previewButton.disabled = muted && !demo;
    notice.textContent = muted ? label("Звук выключен|Channel muted|Ovoz o‘chirilgan") : "";
  }
  function endPreview() {
    if (demo) {
      const wasMusic = demo > 90;
      demo = 0;
      epoch++;
      forget(demoSource);
      demoSource = null;
      if (wasMusic) retire(0.24);
      else if (track) smooth(track.gain.gain, 1, 0.26);
      syncMusic();
    }
    previewState();
  }
  function mute(on) {
    enabled = on;
    try {
      localStorage.setItem("sound", on ? "on" : "off");
    } catch {}
    if (master) smooth(master.gain, on ? 1 : 0, 0.025);
    if (on) unlock();
    else {
      clear();
      endPreview();
      syncMusic();
    }
    previewState();
  }
  function volume(key, v) {
    levels[key] = v;
    try {
      localStorage.setItem("nex.audio.levels", JSON.stringify(levels));
    } catch {}
    if (buses[key]) smooth(buses[key].gain, v / 100, 0.045);
    if (demo && cues[demo - 1].group === key && !v) endPreview();
    if (key === "music") syncMusic();
    previewState();
  }
  function controls() {
    el("mixerTitle").textContent = label("Аудио и громкость|Audio and volume|Ovoz va balandlik");
    el("libraryTitle").textContent = label(
      "Фонотека · 100 записей|Library · 100 tracks|Fonoteka · 100 yozuv"
    );
    for (const [key, name] of Object.entries(names)) {
      const row = document.createElement("label"),
        input = document.createElement("input"),
        out = document.createElement("output");
      row.className = "audio-level";
      input.type = "range";
      input.min = 0;
      input.max = 100;
      input.value = levels[key];
      input.id = "volume-" + key;
      out.textContent = input.value + "%";
      out.htmlFor = input.id;
      input.oninput = () => {
        out.textContent = input.value + "%";
        volume(key, Number(input.value));
      };
      input.onchange = () => play({ fx: 1, alerts: 74, ui: 66 }[key]);
      row.append(label(name), input, out);
      el("mixerRows").append(row);
    }
    let group;
    for (const cue of cues) {
      if (cue.section) {
        group = document.createElement("optgroup");
        group.label = cue.section;
        picker.append(group);
      }
      group.append(new Option(cue.id + " · " + cue.name, cue.id));
    }
    picker.onchange = endPreview;
    previewButton.onclick = async () => {
      if (demo) {
        endPreview();
        return;
      }
      if (!canPlay()) await unlock();
      if (!canPlay()) {
        failure();
        return;
      }
      clear();
      demo = Number(picker.value);
      previewState();
      if (demo > 90) retire(0.16);
      else if (track) smooth(track.gain.gain, 0, 0.05);
      syncMusic();
      if (demo <= 90) effect(demo, true);
    };
    el("audioMixer").addEventListener("toggle", () => {
      if (!el("audioMixer").open) endPreview();
    });
    el("settingsDialog").addEventListener("close", endPreview);
    previewState();
  }
  controls();
  function gesture(e) {
    if (e.isTrusted && (!ctx || ctx.state !== "running")) unlock();
  }
  for (const type of ["pointerdown", "touchend", "keydown", "click"])
    document.addEventListener(type, gesture, { capture: true, passive: true });
  function suspend() {
    if (!ctx) return;
    clear();
    endPreview();
    ctx.suspend().catch(() => {});
  }
  function resume() {
    if (ctx && launched && enabled && !document.hidden) unlock();
  }
  document.addEventListener("visibilitychange", () => (document.hidden ? suspend() : resume()));
  window.addEventListener("pagehide", suspend);
  window.addEventListener("pageshow", resume);
  return {
    play,
    music,
    mute,
    resetScene,
    get enabled() {
      return enabled;
    },
  };
})();
