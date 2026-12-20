// Stable numeric cue IDs across all languages.
const NEX_BANK = (() => {
  const lang = { ru: 0, en: 1, uz: 2 }[locale] ?? 0;
  const label = (row) => row.split("|")[lang];
  const sections = {
    1: "Доска|Board|Taxta",
    21: "Партия|Game|O‘yin",
    41: "Часы|Clock|Soat",
    51: "Онлайн|Online|Onlayn",
    66: "Интерфейс|Interface|Interfeys",
    81: "Награды|Rewards|Mukofotlar",
    91: "Музыка|Music|Musiqa",
  };
  const names = `Ход пешки|Pawn move|Piyoda yurishi
Ход коня|Knight move|Ot yurishi
Ход слона|Bishop move|Fil yurishi
Ход ладьи|Rook move|Rux yurishi
Ход ферзя|Queen move|Farzin yurishi
Ход короля|King move|Shoh yurishi
Поднятие фигуры|Pick up|Donani ko‘tarish
Перетаскивание|Slide|Surish
Касание дерева|Wood tap|Yog‘ochga tegish
Возврат фигуры|Piece returns|Donaning qaytishi
Взятие пешки|Pawn captured|Piyoda olindi
Взятие коня|Knight captured|Ot olindi
Взятие слона|Bishop captured|Fil olindi
Взятие ладьи|Rook captured|Rux olindi
Взятие ферзя|Queen captured|Farzin olindi
Взятие на проходе|En passant|Yo‘lda olish
Короткая рокировка|Kingside castle|Qisqa rokirovka
Длинная рокировка|Queenside castle|Uzun rokirovka
Превращение|Promotion|Piyodani almashtirish
Недопустимый ход|Illegal move|Noto‘g‘ri yurish
Шах|Check|Kisht
Двойной шах|Double check|Qo‘sh kisht
Вскрытый шах|Discovered check|Ochilgan kisht
Мат|Checkmate|Mot
Пат|Stalemate|Pat
Ничья|Draw|Durang
Соперник сдался|Opponent resigned|Raqib taslim bo‘ldi
Вы сдались|You resigned|Taslim bo‘ldingiz
Победа по времени|Won on time|Vaqt bo‘yicha g‘alaba
Поражение по времени|Lost on time|Vaqt bo‘yicha mag‘lubiyat
Предложение ничьей|Draw offered|Durang taklifi
Ничья принята|Draw accepted|Durang qabul qilindi
Ничья отклонена|Draw declined|Durang rad etildi
Предложение реванша|Rematch offered|Qayta o‘yin taklifi
Реванш принят|Rematch accepted|Qayta o‘yin qabul qilindi
Реванш отклонён|Rematch declined|Qayta o‘yin rad etildi
Предход|Premove|Oldindan yurish
Предход отменён|Premove cancelled|Oldindan yurish bekor qilindi
Подсказка|Hint|Maslahat
Анализ завершён|Review ready|Tahlil tayyor
Часы запущены|Clock started|Soat ishga tushdi
Переключение часов|Clock switched|Soat almashdi
Минута|One minute|Bir daqiqa
30 секунд|30 seconds|30 soniya
10 секунд|10 seconds|10 soniya
5 секунд|5 seconds|5 soniya
Секунда|One second|Bir soniya
Время вышло|Flag fell|Vaqt tugadi
Добавление|Increment|Qo‘shimcha vaqt
Часы остановлены|Clock stopped|Soat to‘xtadi
Комната создана|Room created|Xona yaratildi
Друг подключился|Friend joined|Do‘st qo‘shildi
Поиск соперника|Searching|Raqib qidirilmoqda
Соперник найден|Match found|Raqib topildi
Начало партии|Game begins|O‘yin boshlandi
Соперник отключился|Opponent left|Raqib uzildi
Соперник вернулся|Opponent returned|Raqib qaytdi
Связь потеряна|Connection lost|Aloqa uzildi
Связь восстановлена|Reconnected|Aloqa tiklandi
Входящее приглашение|Invite received|Taklif keldi
Отправка приглашения|Invite shared|Taklif jo‘natildi
Новый друг|New friend|Yangi do‘st
Вход в трансляцию|Start watching|Tomosha boshlandi
Выход из трансляции|Stop watching|Tomosha tugadi
Конец партии|Game ended|O‘yin yakunlandi
Нажатие|Button press|Tugma bosildi
Открытие меню|Open menu|Menyuni ochish
Закрытие меню|Close menu|Menyuni yopish
Смена вкладки|Tab change|Bo‘lim almashtirish
Профиль|Profile|Profil
Настройки|Settings|Sozlamalar
Смена темы|Theme change|Mavzu o‘zgardi
Сохранение настроек|Settings saved|Sozlamalar saqlandi
Уведомление|Notification|Bildirishnoma
Ошибка|Error|Xato
Успешное действие|Success|Muvaffaqiyat
Копирование кода|Code copied|Kod nusxalandi
Загрузка|Loading|Yuklanmoqda
Запуск приложения|Launch|Ilova ishga tushdi
История|History|Tarix
Достижение|Achievement|Yutuq
Медаль|Medal|Medal
Рейтинг вырос|Rating increased|Reyting oshdi
Рейтинг снизился|Rating decreased|Reyting pasaydi
Новая лига|League promotion|Yangi liga
Задача дня решена|Daily puzzle solved|Kun masalasi yechildi
Задача решена|Puzzle solved|Masala yechildi
Неверное решение|Incorrect solution|Noto‘g‘ri yechim
Новый рекорд|New record|Yangi rekord
Серия побед|Winning streak|G‘alabalar seriyasi
Увертюра Chess|Chess overture|Chess uvertyurasi
Главное меню|Main menu|Bosh menyu
Партия|In play|O‘yin davomida
Эндшпиль|Endgame|Endshpil
Цейтнот|Time pressure|Vaqt tanqisligi
Победа матом|Checkmate victory|Mot bilan g‘alaba
Победа|Victory|G‘alaba
Поражение|Defeat|Mag‘lubiyat
Ничья|Draw|Durang
Победа в турнире|Tournament victory|Turnir g‘alabasi`.split("\n");
  const cues = names.map((name, index) => {
    const id = index + 1;
    const group =
      id >= 91
        ? "music"
        : id >= 81 ||
            [74, 75].includes(id) ||
            (id >= 51 && id <= 64) ||
            (id >= 31 && id <= 36) ||
            (id >= 43 && id <= 48) ||
            id === 40
          ? "alerts"
          : id >= 66
            ? "ui"
            : "fx";
    const priority =
      (id >= 24 && id <= 30) || id === 48
        ? 5
        : (id >= 20 && id <= 23) || (id >= 43 && id <= 47) || id === 65 || id === 50
          ? 4
          : group === "alerts" || id <= 6 || (id >= 11 && id <= 19)
            ? 3
            : group === "ui" || [7, 8, 9, 42, 49].includes(id)
              ? 1
              : 2;
    return {
      id,
      name: label(name),
      section: sections[id] && label(sections[id]),
      group,
      priority,
      url: "/static/nex/audio/" + String(id).padStart(3, "0") + ".mp3?v=" + (id <= 24 || id === 42 ? 4 : 3),
    };
  });
  return { label, cues };
})();
