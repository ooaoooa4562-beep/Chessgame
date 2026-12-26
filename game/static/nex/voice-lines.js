"use strict";
// Shared by the browser and the offline pack compiler. No DOM or game globals.
const VoiceLines = (() => {
  const voices = {
    ru: ["ru-RU-DmitryNeural", "ru-RU-SvetlanaNeural"],
    en: ["en-US-GuyNeural", "en-US-JennyNeural"],
    uz: ["uz-UZ-SardorNeural", "uz-UZ-MadinaNeural"],
  };
  const languages = Object.keys(voices);
  const local = (lang, row) => row.split("|")[languages.indexOf(lang)];
  const rows = {
    preview: "Голосовое сопровождение|Voice guidance|Ovozli hamrohlik",
    white: "Белые победили|White wins|Oqlar g‘alaba qozondi",
    black: "Чёрные победили|Black wins|Qoralar g‘alaba qozondi",
    win: "Вы победили|You won|Siz g‘alaba qozondingiz",
    loss: "Вы проиграли|You lost|Siz yutqazdingiz",
    draw: "Ничья|Draw|Durang",
    checkmate: "Шах и мат|Checkmate|Kish va mot",
    stalemate: "Пат|Stalemate|Pat",
    check: "Шах|Check|Kish",
    resign: "Сдача партии|Resignation|Taslim bo‘lish",
    agreement: "Ничья по соглашению|Draw by agreement|Kelishuvga ko‘ra durang",
    timeout: "Время вышло|Time is up|Vaqt tugadi",
    threefold_repetition: "Троекратное повторение позиции|Threefold repetition|Vaziyat uch marta takrorlandi",
    fivefold_repetition: "Пятикратное повторение позиции|Fivefold repetition|Vaziyat besh marta takrorlandi",
    insufficient_material:
      "Недостаточно материала|Insufficient material|Mot qo‘yish uchun donalar yetarli emas",
    fifty_moves: "Правило пятидесяти ходов|Fifty move rule|Ellik yurish qoidasi",
    seventyfive_moves: "Правило семидесяти пяти ходов|Seventy-five move rule|Yetmish besh yurish qoidasi",
    creator_test: "Тестовая партия|Test game|Sinov o‘yini",
    offer: "Соперник предлагает ничью|Your opponent offers a draw|Raqib durang taklif qildi",
    short: "Короткая рокировка|Kingside castling|Qisqa rokirovka",
    long: "Длинная рокировка|Queenside castling|Uzun rokirovka",
    ep: "Взятие на проходе|En passant capture|Yo‘lakay olish",
    double: "Двойной шах!|Double check!|Qo‘sh kish!",
    discovered: "Вскрытый шах!|Discovered check!|Ochilgan kish!",
    leadW: "У белых больше материала|White is ahead in material|Oqlarda moddiy ustunlik bor",
    leadB: "У чёрных больше материала|Black is ahead in material|Qoralarda moddiy ustunlik bor",
    equal: "Материал снова равен|Material is level again|Moddiy kuchlar yana teng",
    combo: "Взятие с шахом!|A capture with check!|Dona olindi va kish berildi!",
    alert60: "Осталась минута|One minute left|Bir daqiqa qoldi",
    alert30: "Осталось тридцать секунд|Thirty seconds left|O‘ttiz soniya qoldi",
    alert10: "Осталось десять секунд|Ten seconds left|O‘n soniya qoldi",
    alert5: "Осталось пять секунд|Five seconds left|Besh soniya qoldi",
    plies: "Всего полуходов|Total half moves|Jami yarim yurishlar",
    captures: "Взятий|Captures|Olingan donalar",
    checks: "Шахов|Checks|Kishlar",
    seconds: "Длительность в секундах|Duration in seconds|Davomiyligi soniyalarda",
    analyzed: "Проанализировано полуходов|Half moves analyzed|Tahlil qilingan yarim yurishlar",
    mistakes: "Ошибок|Mistakes|Xatolar",
    blunders: "Грубых ошибок|Blunders|Qo‘pol xatolar",
    accuracy: "Средняя точность в процентах|Mean move accuracy in percent|O‘rtacha aniqlik foizda",
  };
  // Two signature lines per style, followed by the rest of the rotation.
  const variants = {
    move: [
      "Ход сделан.|Move played.|Yurish bajarildi.",
      "Игра продолжается.|Play continues.|O‘yin davom etmoqda.",
      "На доске новая позиция.|A new position on the board.|Taxtada yangi vaziyat.",
      "Очередь соперника.|The opponent is on move.|Endi raqibning navbati.",
      "Посмотрим на ответ.|Let’s see the reply.|Javobni ko‘ramiz.",
      "А что дальше?|What comes next?|Keyin nima bo‘larkin?",
      "Вот и ход!|There’s the move!|Mana yurish!",
      "И снова очередь меняется!|And the turn passes again!|Navbat yana almashdi!",
      "Эстафета передана.|The baton changes hands.|Estafeta topshirildi.",
      "Доска не скучает.|The board is keeping busy.|Taxta zerikmayapti.",
    ],
    capture: [
      "Взятие.|A capture.|Dona olindi.",
      "На доске стало свободнее.|There’s more space on the board.|Taxtada joy ochildi.",
      "Ход со взятием.|A capturing move.|Dona olish bilan yurildi.",
      "Материальный баланс изменился.|The material count has changed.|Moddiy muvozanat o‘zgardi.",
      "Одной фигурой меньше.|One fewer piece in play.|Bir dona kamaydi.",
      "Посмотрим, что будет после взятия.|Let’s see what follows the capture.|Olishdan keyin nima bo‘lishini ko‘ramiz.",
      "В центре внимания взятие!|A capture takes the spotlight!|Diqqat markazida dona olish!",
      "Вот это взятие!|What a capture!|Qoyil, dona olindi!",
      "Кто-то покидает доску.|Someone’s leaving the board.|Kimdir taxtani tark etdi.",
      "Одно место освободилось.|A vacancy on the board.|Bir joy bo‘shadi.",
    ],
    check: [
      rows.check,
      "Король под шахом.|The king is in check.|Shohga kish berildi.",
      "Ход с шахом.|The move gives check.|Kish bilan yurildi.",
      "Атака на короля.|An attack on the king.|Shohga hujum.",
      "Внимание, шах!|Watch out, check!|Diqqat, kish!",
      "Теперь король под ударом.|Now the king is under attack.|Endi shoh hujum ostida.",
      "Шах! Игра обостряется.|Check! Things heat up.|Kish! O‘yin keskinlashdi.",
      "Король в опасности!|The king is in danger!|Shoh xavfda!",
      "Шах! Покой королю только снится.|Check! No rest for royalty.|Kish! Shohga tinchlik yo‘q.",
      "Шах! Королю не до скуки.|Check! The king has company.|Kish! Shoh zerikmaydi.",
    ],
  };
  const columns = {
    ru: [
      "а бэ цэ дэ е эф жэ аш",
      "один два три четыре пять шесть семь восемь",
      "пешка конь слон ладья ферзь король",
      "пешку коня слона ладью ферзя короля",
    ],
    en: [
      "ay bee see dee ee eff gee aitch",
      "one two three four five six seven eight",
      "pawn knight bishop rook queen king",
    ],
    uz: [
      "a be se de e ef ge ash",
      "bir ikki uch to‘rt besh olti yetti sakkiz",
      "piyoda ot fil rux farzin shoh",
    ],
  };
  const t = (lang, key) => rows[key] && local(lang, rows[key]);
  const types = "pnbrqk";
  function move(lang, f) {
    const [files, ranks, pieces, objects] = columns[lang].map((x) => x.split(" "));
    const { uci, mover, taken, ply } = f;
    if (mover === "k" && Math.abs(uci.charCodeAt(0) - uci.charCodeAt(2)) === 2)
      return [t(lang, uci[2] === "g" ? "short" : "long")];
    const sq = files["abcdefgh".indexOf(uci[2])] + " " + ranks[Number(uci[3]) - 1];
    const name = pieces[types.indexOf(mover)],
      victim = types.indexOf(taken || "-");
    const feminine = "pr".includes(mover);
    const side = local(
      lang,
      ply % 2
        ? feminine
          ? "Белая|White|Oq"
          : "Белый|White|Oq"
        : feminine
          ? "Чёрная|Black|Qora"
          : "Чёрный|Black|Qora",
    );
    const subject = side + " " + name;
    const parts = [subject];
    if (lang === "uz") {
      parts.push(sq);
      parts.push(victim >= 0 ? "katagidagi " + pieces[victim] + "ni oldi" : "katagiga yurdi");
      if (f.en_passant) parts.push(t(lang, "ep"));
      if (uci[4]) parts.push(pieces[types.indexOf(uci[4])] + "ga aylandi");
      return parts;
    }
    if (victim >= 0)
      parts.push(lang === "ru" ? "берёт " + objects[victim] + " на" : "takes the " + pieces[victim] + " on");
    else parts.push(lang === "ru" ? "идёт на" : "to");
    parts.push(sq);
    if (f.en_passant) parts.push(t(lang, "ep"));
    if (uci[4]) {
      const i = types.indexOf(uci[4]);
      parts.push(lang === "ru" ? "превращается в " + objects[i] : "promotes to a " + pieces[i]);
    }
    return parts;
  }
  function balance(fen) {
    let sum = 0;
    for (const p of fen.split(" ")[0]) {
      const v = { p: 1, n: 3, b: 3, r: 5, q: 9 }[p.toLowerCase()] || 0;
      sum += p === p.toUpperCase() ? v : -v;
    }
    return sum;
  }
  function observation(before, s, f) {
    if (s.rated || !["bot", "demo", "local"].includes(s.mode)) return "";
    if (["double", "discovered"].includes(f.check_type)) return f.check_type;
    if (f.taken && s.check) return "combo";
    if (f.taken && before && s.fen) {
      const a = balance(before),
        b = balance(s.fen);
      if (b === 0 && a !== 0) return "equal";
      if (Math.abs(b) >= 3 && Math.abs(b) > Math.abs(a)) return b > 0 ? "leadW" : "leadB";
    }
    return "";
  }
  function outcome(lang, s) {
    return [
      t(lang, s.ending),
      t(lang, { "1-0": "white", "0-1": "black", "1/2-1/2": "draw" }[s.result]),
    ].filter(Boolean);
  }
  function report(lang, s, items = []) {
    const moves = s.moves;
    const lines = outcome(lang, s);
    const add = (key, n) => lines.push(t(lang, key), String(n));
    add("plies", moves.length);
    add("captures", moves.filter((x) => x.includes("x")).length);
    add("checks", moves.filter((x) => /[+#]/.test(x)).length);
    if (Number.isFinite(s.duration_ms)) add("seconds", Math.floor(s.duration_ms / 1000));
    const analyzed = items.filter((a) => a.ply > 0 && a.ply <= moves.length && a.classification);
    if (analyzed.length) {
      add("analyzed", analyzed.length);
      for (const [key, kind] of [
        ["mistakes", "Mistake"],
        ["blunders", "Blunder"],
      ])
        add(key, analyzed.filter((a) => a.classification === kind).length);
      if (analyzed.every((a) => Number.isFinite(a.accuracy)))
        add("accuracy", Math.round(analyzed.reduce((v, a) => v + a.accuracy, 0) / analyzed.length));
    }
    return lines;
  }
  function catalog(lang, lex, ru) {
    const phrases = new Map();
    const add = (text, mood = "normal") => {
      if (text?.trim() && !phrases.has(text)) phrases.set(text, mood);
    };
    for (const [key, row] of Object.entries(rows))
      add(
        local(lang, row),
        key.startsWith("alert") || key === "timeout"
          ? "urgent"
          : ["combo", "double", "discovered", "win", "checkmate", "check"].includes(key)
            ? "excited"
            : key === "loss"
              ? "soft"
              : "normal",
      );
    for (const group of Object.values(variants)) for (const row of group) add(local(lang, row));
    for (let n = 0; n <= 100; n++) add(String(n), n >= 1 && n <= 5 ? "urgent" : "normal");
    for (let n = 200; n <= 900; n += 100) add(String(n));
    for (let n = 1000; n <= 24000; n += 1000) add(String(n));
    for (const mover of types)
      for (const ply of [1, 2])
        for (const taken of ["", ..."pnbrq"])
          for (const piece of "nbrq")
            move(lang, { mover, ply, taken, uci: "a7a8" + piece }).forEach((x) => add(x));
    for (const file of "abcdefgh")
      for (const rank of "12345678")
        move(lang, { mover: "p", ply: 1, uci: "a2" + file + rank }).forEach((x) => add(x));
    const col = languages.indexOf(lang) - 1;
    for (const [key, pair] of Object.entries(lex))
      if (Array.isArray(pair)) add(col < 0 ? ru[key] || key : pair[col]);
    return Object.fromEntries(phrases);
  }
  return { voices, languages, local, t, variants, move, observation, outcome, report, catalog };
})();
if (typeof module !== "undefined") module.exports = VoiceLines;
