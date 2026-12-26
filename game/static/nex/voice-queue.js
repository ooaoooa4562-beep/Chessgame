"use strict";
const VoiceQueue = (() => {
  function create(play, changed, failed) {
    let current = null,
      waiting = [];
    function cancel() {
      const old = current;
      current = null;
      old?.controller.abort();
      if (old) changed(false);
    }
    function stop() {
      waiting = [];
      cancel();
    }
    function pump() {
      if (current) return;
      const item = waiting.find((x) => x.until > Date.now());
      if (!item) {
        waiting = [];
        return;
      }
      waiting = waiting.slice(waiting.indexOf(item) + 1);
      current = item;
      changed(true);
      Promise.resolve()
        .then(() => {
          if (!item.controller.signal.aborted) return play(item, item.controller.signal);
        })
        .catch((e) => {
          if (current === item) failed(e);
        })
        .finally(() => {
          if (current !== item) return;
          current = null;
          changed(false);
          pump();
        });
    }
    function push(parts, priority, group, ttl = 3000, mood = 1) {
      if (priority >= 90) stop();
      if (current?.priority >= 90 && priority < 90) return;
      waiting = waiting.filter((x) => x.group !== group && x.until > Date.now() && x.priority >= priority);
      if (current && (priority > current.priority || (group === "timer" && current.group === "timer")))
        cancel();
      waiting.push({
        parts,
        priority,
        group,
        mood,
        until: Date.now() + ttl,
        controller: new AbortController(),
      });
      waiting.sort((a, b) => b.priority - a.priority);
      waiting.length = Math.min(4, waiting.length);
      pump();
    }
    function clearTurn() {
      waiting = [];
      if (["timer", "comment", "move"].includes(current?.group)) cancel();
    }
    return {
      push,
      stop,
      clearTurn,
      get active() {
        return current?.group;
      },
    };
  }
  function clock() {
    let room,
      prev = {},
      seen = new Set();
    return (s, ms, countdown) => {
      if (room !== s.id) {
        room = s.id;
        prev = {};
        seen.clear();
      }
      const side = s.turn,
        before = prev[side] ?? s.seconds * 1000 + 1;
      prev[side] = ms;
      if (ms <= 0 || before <= ms) return;
      const limits = countdown ? [1, 2, 3, 4, 5, 10, 30, 60] : [5, 10, 30, 60];
      for (const n of limits) {
        if (before > n * 1000 && ms <= n * 1000) {
          const key = side + n;
          if (seen.has(key) || ms < n * 1000 - 990) return;
          seen.add(key);
          return n;
        }
      }
    };
  }
  function rotation() {
    const history = new Map();
    return (group, style, options) => {
      const last = history.get(group) || [];
      const preferred = [2 * style, 2 * style + 1];
      const pool = options.map((_, i) => i).filter((i) => !last.includes(i));
      const next = preferred.find((i) => pool.includes(i)) ?? pool[Math.floor(Math.random() * pool.length)];
      history.set(group, [next, ...last].slice(0, options.length - 1));
      return options[next];
    };
  }
  return { create, clock, rotation };
})();
if (typeof module !== "undefined") module.exports = VoiceQueue;
