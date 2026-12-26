"use strict";

const GameAudio = (() => {
  const { play, music } = NexAudio;

  const moves = {
    p: 1,
    n: 2,
    b: 3,
    r: 4,
    q: 5,
    k: 6
  };

  const warnings = [
    [1000, 47],
    [5000, 46],
    [10000, 45],
    [30000, 44],
    [60000, 43],
  ];

  const shared = (s) =>
    s.mode === "local" || s.mode === "demo";

  const myTurn = (s) =>
    shared(s) || s.turn === s.color;

  let clockKey = "",
    remaining = null,
    boardKey = "",
    background = 93,
    peerTimer,
    peerAway = false,
    offline = false;

  let watcher = "",
    scope = "",
    stats = {},
    pendingInvite = false,
    changed = false;

  function frameId(f) {
    if (f.uci.length === 5) return 19;

    if (
      f.mover === "k" &&
      Math.abs(
        f.uci.charCodeAt(0) -
        f.uci.charCodeAt(2)
      ) === 2
    ) {
      return f.uci[2] === "g" ? 17 : 18;
    }

    if (f.en_passant) return 16;

    return f.taken
      ? 10 + moves[f.taken]
      : moves[f.mover];
  }

  function predict(s, uci, pos) {
    const mover =
      pos[uci.slice(0, 2)]?.toLowerCase();

    const taken =
      pos[uci.slice(2, 4)]?.toLowerCase();

    const id = frameId({
      uci,
      mover,
      taken,
      en_passant:
        mover === "p" &&
        !taken &&
        uci[0] !== uci[2]
    });

    play(
      id,
      s.id + "/" +
      (s.moves.length + 1) + "/" +
      uci
    );
  }

  function scene(s) {
    if (!s || s.waiting) {
      music(92);
      return;
    }

    if (s.result) {
      music(0);
      return;
    }

    if (boardKey !== s.fen) {
      boardKey = s.fen;

      let material = 0;

      for (
        const piece of
        s.fen.split(" ")[0].toLowerCase()
      ) {
        material += {
          q: 9,
          r: 5,
          b: 3,
          n: 3
        }[piece] || 0;
      }

      background = material <= 18 ? 94 : 93;
    }

    const low =
      s.seconds &&
      myTurn(s) &&
      s[s.turn + "_ms"] <= 10000 &&
      pref("low-time", "on") === "on";

    music(low ? 95 : background);
  }

  function clock(s, ms, alarm) {
    if (
      !s.seconds ||
      s.waiting ||
      s.result ||
      !myTurn(s)
    ) return;

    if (!alarm) {
      if (ms <= 10000) music(background);

      remaining = ms;
      return;
    }

    const key = s.id + "/" + s.moves.length;

    if (clockKey !== key) {
      clockKey = key;
      remaining = ms;
    }

    if (remaining !== null && ms < remaining) {
      const hit = warnings.find(
        ([limit]) =>
          remaining > limit && ms <= limit
      );

      if (hit && ms > 0) {
        play(hit[1], key);
      }
    }

    if (ms <= 10000 && ms > 0) {
      music(95);
    }

    remaining = ms;
  }

  function begin(s, joined = false) {
    if (s.result) return;

    if (s.waiting) {
      play(
        s.mode === "match" ? 53 : 51,
        s.id
      );

      return;
    }

    if (joined) {
      play(
        s.mode === "match" ? 54 : 52,
        s.id
      );
    }

    if (s.seconds) {
      play(41, s.id, joined ? 220 : 0);
    }

    play(55, s.id, joined ? 380 : 110);
  }

  function transition(old, s, verb) {
    if (old?.id !== s.id) {
      clearTimeout(peerTimer);

      peerAway = false;
      clockKey = "";
      remaining = null;

      if (tab === "game") scene(s);

      return;
    }

    const diff =
      s.moves.length - old.moves.length;

    if (old.waiting && !s.waiting) {
      begin(s, true);
    }

    if (!old.draw_offer && s.draw_offer) {
      play(31);

      if (s.draw_offer !== "mine") {
        globalThis.playVoice?.(
          "Соперник предлагает ничью"
        );
      }
    }

    if (!old.rematch_offer && s.rematch_offer) {
      play(34);
    }

    if (
      verb !== "cancel" &&
      old.draw_offer === "mine" &&
      !s.draw_offer &&
      !s.result &&
      !diff
    ) {
      play(33);
    }

    if (
      verb !== "cancel" &&
      old.rematch_offer === "mine" &&
      !s.rematch_offer &&
      !s.rematch_room
    ) {
      play(36);
    }

    if (!old.rematch_room && s.rematch_room) {
      play(35, s.id);
    }

    if (diff > 0) {
      const first =
        diff === 2 && s.mode === "bot"
          ? s.frames?.at(-2)
          : null;

      if (first?.check_type) {
        const key =
          s.id + "/" +
          first.ply + "/" +
          first.uci;

        play(
          {
            double: 22,
            discovered: 23
          }[first.check_type] || 21,
          key
        );
      }

      const frame = s.frames?.at(-1);

      if (frame) {
        const key =
          s.id + "/" +
          frame.ply + "/" +
          frame.uci;

        play(frameId(frame), key);

        // Голосовое сопровождение шаха

        if (!s.result && s.check) {
          play(
            {
              double: 22,
              discovered: 23
            }[frame.check_type] || 21,
            key,
            100
          );

          globalThis.playVoice?.("Шах");
        }

        if (s.seconds && !s.result) {
          play(42, key, 48);

          if (
            s.increment &&
            (!myTurn(s) || shared(s))
          ) {
            play(49, key, 145);
          }
        }
      }
    }

    if (!old.result && s.result) {
      clearTimeout(peerTimer);

      if (s.seconds && !old.waiting) {
        play(
          s.ending === "timeout" ? 48 : 50,
          s.id
        );
      }

      if (s.ending === "agreement") {
        play(32, s.id);
      }

      if (s.result !== "aborted") {
        play(65, s.id, 115);
      }

      music(0);

    } else if (
      (diff || old.waiting !== s.waiting) &&
      tab === "game"
    ) {
      scene(s);
    }
  }

  function result(s) {
    const draw = s.result === "1/2-1/2";

    const won =
      !draw &&
      (
        shared(s) ||
        (s.result === "1-0") ===
        (s.color === "white")
      );

    // Голосовое сопровождение окончания партии

    if (s.result !== "aborted") {
      if (s.ending === "checkmate") {
        globalThis.playVoice?.("Шах и мат");

      } else if (draw) {
        globalThis.playVoice?.("Ничья");

      } else if (!shared(s)) {
        globalThis.playVoice?.(
          won
            ? "Вы победили"
            : "Вы проиграли"
        );
      }
    }

    let cue = {
      checkmate: 24,
      stalemate: 25,
      resign: shared(s) ? 28 : won ? 27 : 28,
      timeout: draw ? 26 : won ? 29 : 30,
    }[s.ending];

    if (!cue && draw) cue = 26;

    if (cue) {
      play(cue, s.id, 180);
    }

    const delta =
      s.people?.[s.color]?.delta;

    if (delta) {
      play(
        delta > 0 ? 83 : 84,
        s.id,
        1070
      );
    }

    music(
      draw
        ? 99
        : won
          ? (
              s.ending === "checkmate"
                ? 96
                : 97
            )
          : 98
    );
  }

  function connection(online) {
    if (offline === !online) return;

    offline = !online;

    clearTimeout(peerTimer);

    play(online ? 59 : 58);
  }

  function presence(online) {
    clearTimeout(peerTimer);

    if (online) {
      if (peerAway) play(57);

      peerAway = false;

    } else {
      peerTimer = setTimeout(() => {
        if (
          !offline &&
          tab === "game" &&
          !state?.result &&
          !peerAway
        ) {
          peerAway = true;
          play(56);
        }
      }, 950);
    }
  }

  let audience = null,
    retryWatch = 0;

  function watch(id) {
    if (watcher !== id) {
      if (audience) {
        audience.onclose = null;
        audience.close();
        audience = null;
      }

      if (watcher) play(64);

      watcher = id;
      retryWatch = 0;

      if (id) play(63);
    }

    if (
      !id ||
      audience ||
      !navigator.onLine ||
      !window.WebSocket ||
      Date.now() < retryWatch
    ) return;

    try {
      audience = new WebSocket(
        (
          location.protocol === "https:"
            ? "wss:"
            : "ws:"
        ) +
        "//" +
        location.host +
        "/ws/watch/" +
        id
      );

      audience.onclose = () => {
        audience = null;
        retryWatch = Date.now() + 15000;
      };

    } catch {
      retryWatch = Date.now() + 15000;
    }
  }

  function navigate(from, to, s) {
    if (from === to) return;

    if (from === "watch") watch("");

    if (from === "game") {
      clearTimeout(peerTimer);

      peerAway = false;

      NexAudio.resetScene();
    }

    if (to === "game") {
      scene(s);

    } else {
      music(92);

      play({
        profile: 70,
        history: 80
      }[to] || 69);
    }
  }

  function remember(obj) {
    Object.assign(stats, obj);

    if (scope) {
      try {
        localStorage.setItem(
          scope,
          JSON.stringify(stats)
        );
      } catch {}
    }
  }

  function profile(j) {
    const unlocked =
      j.achievements.filter(
        (a) => a.unlocked
      );

    const fresh = unlocked.filter(
      (a) =>
        a.newly_earned ||
        (
          stats.earned &&
          !stats.earned.includes(a.id)
        )
    );

    if (
      fresh.some(
        (a) =>
          /^(games|wins|draws|friends|puzzles|rating)_/
            .test(a.id)
      )
    ) {
      play(81);
    }

    if (
      fresh.some(
        (a) =>
          !/^(games|wins|draws|friends|puzzles|rating)_/
            .test(a.id)
      )
    ) {
      play(82, "", 680);
    }

    if (
      j.streak >= 2 &&
      j.streak > (stats.streak || 0)
    ) {
      play(90, j.recent[0]?.id, 1250);
    }

    remember({
      earned: unlocked.map((a) => a.id),
      streak: j.streak
    });
  }

  function response(path, data, j) {
    if (path === "auth") {
      scope =
        "nex.audio.progress." +
        j.audio_scope;

      stats = {};

      try {
        const prior = JSON.parse(
          localStorage.getItem(scope)
        );

        if (
          prior &&
          typeof prior === "object" &&
          !Array.isArray(prior)
        ) {
          stats = prior;
        }

      } catch {}

      for (
        const k of [
          "friends",
          "incoming",
          "earned"
        ]
      ) {
        if (!Array.isArray(stats[k])) {
          delete stats[k];
        }
      }

      if (!stats.earned) {
        remember({
          earned: j.earned || []
        });
      }

    } else if (
      path === "new" ||
      path === "admin/auto/start"
    ) {
      if (
        !j.moves.length ||
        (
          j.mode === "bot" &&
          j.color === "black" &&
          j.moves.length === 1
        )
      ) {
        begin(
          j,
          !j.waiting && j.mode === "match"
        );
      }

    } else if (path === "join") {
      if (!j.moves.length) {
        begin(j, !j.waiting);
      }

    } else if (path === "profile") {
      profile(j);

    } else if (
      path === "leagues" &&
      j.eligible
    ) {
      if (
        stats.tier !== undefined &&
        j.tier > stats.tier
      ) {
        play(85);
      }

      remember({
        tier: j.tier
      });

    } else if (path === "friends") {
      const incoming = j.items
        .filter(
          (x) => x.status === "incoming"
        )
        .map((x) => x.id);

      const friends = j.items
        .filter(
          (x) => x.status === "accepted"
        )
        .map((x) => x.id);

      if (
        incoming.some(
          (id) => !stats.incoming?.includes(id)
        )
      ) {
        play(74);
      }

      if (
        stats.friends &&
        friends.some(
          (id) => !stats.friends.includes(id)
        )
      ) {
        play(62);
      }

      remember({
        incoming,
        friends
      });

    } else if (
      path === "friends/request" ||
      path.startsWith("admin/action/")
    ) {
      play(76);

    } else if (path.endsWith("/hint")) {
      play(39);

    } else if (
      /\/analysis\/(move|deep)$/.test(path)
    ) {
      play(40);

    } else if (
      /^(challenges|puzzles)\/[^/]+\/move$/
        .test(path) &&
      typeof j.correct === "boolean"
    ) {
      if (j.daily && j.correct) {
        if (stats.daily !== j.daily) {
          remember({
            daily: j.daily
          });

          play(86, j.daily, 220);
        }

      } else {
        play(j.correct ? 87 : 88);
      }

      if (j.record) {
        play(89, j.id, 570);
      }

    } else if (
      path.endsWith("/retry/move")
    ) {
      play(j.correct ? 76 : 88);

    } else if (
      path.endsWith("/draw") &&
      data?.action === "decline"
    ) {
      play(33);

    } else if (
      path.endsWith("/rematch") &&
      data?.action === "decline"
    ) {
      play(36);
    }
  }

  function invite() {
    if (pendingInvite) return;

    pendingInvite = true;

    function first() {
      if (!pendingInvite) return;

      pendingInvite = false;

      play(60);
    }

    if (navigator.userActivation?.hasBeenActive) {
      first();

    } else {
      document.addEventListener(
        "nex:audio",
        first,
        { once: true }
      );
    }
  }

  document.addEventListener(
    "click",
    (e) => {
      const b = e.target.closest("button");

      if (
        !b ||
        b.disabled ||
        b.matches(
          ".sq,[data-tab],#soundToggle,#voiceToggle,#audition,#themeToggle,#settingsOpen,[data-mode],#leave,#openProfile,#audioTest,#boardTheme button"
        )
      ) {
        return;
      }

      play(66);
    },
    true
  );

  document.addEventListener(
    "change",
    (e) => {
      if (
        e.target.closest("#settingsDialog") &&
        e.target.id !== "soundPicker"
      ) {
        changed = true;
      }
    }
  );

  for (
    const id of [
      "themeToggle",
      "boardTheme",
      "motionToggle",
      "soundToggle",
      "voiceToggle"
    ]
  ) {
    document
      .getElementById(id)
      ?.addEventListener("click", () => {
        changed = true;

        if (
          id === "themeToggle" ||
          id === "boardTheme"
        ) {
          play(72);
        }
      });
  }

  for (
    const d of document.querySelectorAll("dialog")
  ) {
    if (
      ["resultDialog", "promote"].includes(d.id)
    ) continue;

    new MutationObserver(() => {
      if (d.open) {
        play(
          d.id === "settingsDialog" ? 71 : 67
        );

      } else if (
        d.id === "settingsDialog" &&
        changed
      ) {
        changed = false;
        play(73);

      } else {
        play(68);
      }

    }).observe(d, {
      attributes: true,
      attributeFilter: ["open"]
    });
  }

  return {
    predict,
    frameId,
    clock,
    begin,
    transition,
    result,
    watch,
    presence,
    connection,
    navigate,
    response,
    invite,
    tournamentWin: () => music(100),
  };

})();
