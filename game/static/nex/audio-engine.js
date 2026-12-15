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
      ctx = new AC({ latencyHint: "interactive" });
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
  // Android Telegram WebView may leave AudioContext suspended or reject MP3 decoding.
  // Use the browser's native media pipeline there, with a Web Audio fallback elsewhere.
  let native = /Android/i.test(navigator.userAgent), activated = false, unlocking = null;
  let nativeTrack = null, nativeTarget = 0, nativeSerial = 0;
  const nativeVoices = [];
  const canPlay = () => enabled && !document.hidden && (native ? activated : ctx?.state === "running");
  const audioStatus = () => {
    const node=el("audioQuickStatus");
    if(node)node.textContent=!enabled?label("Звук выключен|Audio off|Ovoz o‘chiq"):
      label("Аудио|Audio|Ovoz")+": "+(native?"MP3":(ctx?.state||"ready"));
  };
  function media() {
    const a=new Audio();
    a.preload="auto";
    a.setAttribute("playsinline","");
    return a;
  }
  function mediaStop(a) {
    if(!a)return;
    a.onended=null;
    a.onerror=null;
    a.pause();
    try{a.currentTime=0}catch{}
  }
  function mediaNotice(error) {
    failure();
    const node=el("audioQuickStatus");
    if(node)node.textContent=label("Нажми «Проверить звук»|Tap Test sound|Ovozni tekshiring")+" · "+(error?.name||"MP3");
  }
  function mediaStarted(id,a) {
    audioStatus();
    document.dispatchEvent(new CustomEvent("nex:audio",{detail:{id,group:cues[id-1].group,duration:Number.isFinite(a.duration)?a.duration:0}}));
  }
  function nativeClear() {
    for(const v of nativeVoices){v.token++;mediaStop(v.a);v.busy=false}
  }
  function nativeEffect(id,audition=false) {
    if(!canPlay()||!levels[cues[id-1].group]||(!audition&&demo))return;
    const cue=cues[id-1];
    let voice=nativeVoices.find(v=>!v.busy||v.a.ended||v.a.paused);
    if(!voice&&nativeVoices.length<5){voice={a:media(),busy:false,token:0,priority:0};nativeVoices.push(voice)}
    if(!voice){
      voice=[...nativeVoices].sort((a,b)=>a.priority-b.priority)[0];
      if(!audition&&voice.priority>cue.priority)return;
    }
    const a=voice.a, token=++voice.token;
    mediaStop(a);voice.busy=true;voice.priority=cue.priority;voice.group=cue.group;
    a.src=cue.url;a.volume=levels[cue.group]/100;a.muted=false;
    const ended=()=>{if(voice.token!==token)return;voice.busy=false;if(audition&&demo===id)endPreview()};
    a.onended=ended;
    a.onerror=()=>{if(voice.token!==token)return;voice.busy=false;mediaNotice(a.error);if(audition&&demo===id)endPreview()};
    try{
      Promise.resolve(a.play()).then(()=>{if(voice.token===token)mediaStarted(id,a)}).catch(e=>{
        if(voice.token!==token)return;
        voice.busy=false;mediaNotice(e);if(audition&&demo===id)endPreview()
      });
    }catch(e){voice.busy=false;mediaNotice(e)}
  }
  function nativeMusic() {
    const id=canPlay()&&levels.music?(demo>90?demo:desired):0;
    if(nativeTarget===id&&(!id||nativeTrack&&!nativeTrack.paused)) {
      if(nativeTrack)nativeTrack.volume=demo&&demo<=90?0:levels.music/100;
      return;
    }
    if(!nativeTrack)nativeTrack=media();
    const a=nativeTrack, gen=++nativeSerial;
    mediaStop(a);nativeTarget=id;
    if(!id)return;
    a.src=cues[id-1].url;
    a.loop=demo<=90&&id>=92&&id<=95;
    a.volume=demo&&demo<=90?0:levels.music/100;a.muted=false;
    a.onended=()=>{
      if(gen!==nativeSerial)return;
      nativeTarget=0;
      if(demo>90)endPreview();
      else {desired=id===91?92:0;nativeMusic()}
    };
    a.onerror=()=>{if(gen!==nativeSerial)return;nativeTarget=0;mediaNotice(a.error);if(demo>90)endPreview()};
    try{Promise.resolve(a.play()).then(()=>{if(gen===nativeSerial)mediaStarted(id,a)}).catch(e=>{
      if(gen!==nativeSerial)return;
      nativeTarget=0;mediaNotice(e);if(demo>90)endPreview()
    })}catch(e){nativeTarget=0;mediaNotice(e)}
  }
  function useNative() {
    if(native)return;
    try{clear();retire(.05);loading?.abort();loading=null;version++;ctx?.suspend().catch(()=>{})}catch{}
    native=true;requested=0;audioStatus();
  }
  async function unlock() {
    if (!enabled || document.hidden) return;
    try {
      if(!native){
        create();
        if(!ctx)useNative();
        else if(ctx.state!=="running"){
          await Promise.race([ctx.resume(),new Promise(resolve=>setTimeout(resolve,500))]);
          if(ctx.state!=="running")useNative();
        }
      }
      if (!canPlay()) return;
      audioStatus();
      if (!native && !primed) {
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
    } catch (e) {
      useNative();
      if(canPlay())nativeMusic();
      else mediaNotice(e);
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
    if (!canPlay() || demo || !levels[cues[id - 1].group]) return;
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
        if(native)nativeEffect(id);else effect(id, false, !!key);
      }, delay);
      delays.add(timer);
    } else if(native)nativeEffect(id);else effect(id, false, !!key);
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
        if (performance.now() - now > (cue.priority >= 3 ? 3500 : 1600)) return;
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
    } catch(e) {
      if(!canPlay()||serial!==epoch)return;
      useNative();
      nativeEffect(id,audition);
      nativeMusic();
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
    if(native){nativeMusic();return}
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
      if(activated && e.name!=="AbortError"){useNative();nativeMusic();return}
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
    nativeClear();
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
      if(native){nativeClear();if(wasMusic){nativeSerial++;mediaStop(nativeTrack);nativeTarget=0}}
      else if (wasMusic) retire(0.24);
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
    if (on) {activated=true;unlock()}
    else {
      clear();
      endPreview();
      syncMusic();
    }
    previewState();audioStatus();
  }
  function volume(key, v) {
    levels[key] = v;
    try {
      localStorage.setItem("nex.audio.levels", JSON.stringify(levels));
    } catch {}
    if (buses[key]) smooth(buses[key].gain, v / 100, 0.045);
    if(native)for(const voice of nativeVoices)if(voice.group===key)voice.a.volume=v/100;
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
      activated=true;
      if (!canPlay()) await unlock();
      if (!canPlay()) {
        failure();
        return;
      }
      clear();
      demo = Number(picker.value);
      previewState();
      if(!native){if (demo > 90) retire(0.16);
      else if (track) smooth(track.gain.gain, 0, 0.05)}
      syncMusic();
      if (demo <= 90) {if(native)nativeEffect(demo,true);else effect(demo, true)}
    };
    el("audioMixer").addEventListener("toggle", () => {
      if (!el("audioMixer").open) endPreview();
    });
    el("settingsDialog").addEventListener("close", endPreview);
    previewState();
  }
  controls();
  function gesture(e) {
    if(!e.isTrusted)return;
    activated=true;
    if(!enabled||document.hidden)return;
    if(native){
      if(!launched)unlock();
      else if(!nativeTarget&&desired)nativeMusic();
      return;
    }
    if((!ctx||ctx.state!=="running")&&!unlocking)
      unlocking=unlock().finally(()=>{unlocking=null});
  }
  for (const type of ["pointerdown", "touchend", "keydown", "click"])
    document.addEventListener(type, gesture, { capture: true, passive: true });
  function suspend() {
    if(native){clear();endPreview();nativeSerial++;mediaStop(nativeTrack);nativeTarget=0;return}
    if (!ctx) return;
    clear();
    endPreview();
    ctx.suspend().catch(() => {});
  }
  function resume() {
    if ((ctx||native) && launched && enabled && !document.hidden) unlock();
  }
  document.addEventListener("visibilitychange", () => (document.hidden ? suspend() : resume()));
  window.addEventListener("pagehide", suspend);
  window.addEventListener("pageshow", resume);
  el("audioTest").onclick=()=>{
    activated=true;
    enabled=true;
    try{localStorage.setItem("sound","on")}catch{}
    for(const key in levels){if(!levels[key])volume(key,defaults[key]);const input=el("volume-"+key);if(input){input.value=levels[key];input.nextElementSibling.textContent=levels[key]+"%"}}
    if(master)smooth(master.gain,1,.025);
    endPreview();
    // Direct user gesture: native MP3 playback even when WebAudio is suspended.
    useNative();
    nativeEffect(1);
    nativeMusic();
    el("soundToggle").textContent=label("Звук: вкл|Sound: on|Ovoz: yoqilgan");
    audioStatus();
  };
  audioStatus();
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
