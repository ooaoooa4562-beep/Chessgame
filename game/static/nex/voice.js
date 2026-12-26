"use strict";
(() => {
  const base = "/static/nex/audio/voice/",
    toggle = $("voiceToggle"),
    slider = $("voiceLevel");
  let enabled = pref("voiceEnabled", pref("voiceMode", "false")) === "true";
  let current,
    pending,
    serial = 0;
  slider.value = pref("voiceVolume", "85");
  const volume = () => Number(slider.value) / 100;
  const allowed = () => enabled && NexAudio.enabled && !document.hidden && volume() > 0;
  function stop() {
    ++serial;
    if (current) {
      current.onerror = null;
      current.pause();
      current = null;
    }
    if (window.speechSynthesis?.speaking) window.speechSynthesis.cancel();
  }
  function manifest() {
    return (pending ||= fetch(base + "manifest.json?v=2")
      .then((r) => {
        if (!r.ok) throw Error();
        return r.json();
      })
      .catch(() => {
        pending = null;
        return {};
      }));
  }
  function speak(text) {
    if (!window.speechSynthesis || !window.SpeechSynthesisUtterance) return;
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = { ru: "ru-RU", en: "en-US", uz: "uz-UZ" }[locale];
    utterance.volume = volume();
    const voice = speechSynthesis
      .getVoices()
      .find((v) => v.lang.toLowerCase().startsWith(locale) && v.localService);
    if (voice) utterance.voice = voice;
    speechSynthesis.speak(utterance);
  }
  async function playVoice(text, ui = false) {
    if (!allowed() || !text) return;
    const ticket = ++serial;
    const files = await manifest();
    if (ticket !== serial || !allowed()) return;
    const key = Object.hasOwn(files, text) ? text : Object.keys(files).find((k) => tr(k) === text);
    // Never pass user names, message contents or identifiers to speech services.
    if (ui && !key && !Object.hasOwn(LEX, text)) return;
    stop();
    const src = files[key]?.[locale],
      phrase = tr(key || text);
    if (!src) return speak(phrase);
    const clip = (current = new Audio(base + src));
    clip.volume = volume();
    const fallback = () => {
      if (current !== clip) return;
      current = null;
      if (allowed()) speak(phrase);
    };
    clip.onerror = fallback;
    try {
      await clip.play();
    } catch {
      fallback();
    }
  }
  window.playVoice = playVoice;
  window.stopVoice = stop;
  function update() {
    toggle.setAttribute("aria-pressed", String(enabled));
    toggle.classList.toggle("voice-active", enabled);
    slider.disabled = !enabled;
  }
  slider.oninput = () => {
    savePref("voiceVolume", slider.value);
    if (current) current.volume = volume();
    if (!volume()) stop();
  };
  toggle.onclick = () => {
    enabled = !enabled;
    savePref("voiceEnabled", String(enabled));
    update();
    if (enabled) playVoice("Голосовое сопровождение");
    else stop();
  };
  document.addEventListener(
    "click",
    (event) => {
      const b = event.target.closest("button,[role=button]");
      if (!b || b.closest(".board,#adminDialog,#voiceToggle,#soundToggle,#gameSound,#homeSound")) return;
      playVoice(b.getAttribute("aria-label") || b.textContent.trim(), true);
    },
    true,
  );
  document.addEventListener("change", (event) => {
    if (event.target.matches("select") && !event.target.closest("#adminDialog"))
      playVoice(event.target.selectedOptions[0]?.textContent.trim(), true);
  });
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) stop();
  });
  if (enabled) manifest();
  update();
})();
