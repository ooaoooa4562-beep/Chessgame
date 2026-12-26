"use strict";
// Loaded after the app. Every data request also requires a verified owner session.
(() => {
  const words = {
    notices: "Уведомления|Notifications|Bildirishnomalar",
    users: "Пользователи|Users|Foydalanuvchilar",
    campaigns: "Рассылки|Campaigns|Xabarnomalar",
    all: "Всего пользователей|Known users|Jami foydalanuvchilar",
    bot: "Пользователи бота|Bot users|Bot foydalanuvchilari",
    subscribed: "Подписаны|Subscribed|Obuna bo‘lgan",
    active: "Подписаны без блокировки|Subscribed, not blocked|Obuna bo‘lgan, bloklamagan",
    unconfirmed: "Нет подтверждения|Unconfirmed|Tasdiqlanmagan",
    everyone: "Все статусы|All statuses|Barcha holatlar",
    off: "Отписаны|Opted out|Obunani bekor qilgan",
    command: "Использовали /unsubscribe|Used /unsubscribe|/unsubscribe yuborgan",
    blocked: "Заблокировали бота|Blocked the bot|Botni bloklagan",
    failed: "Ошибка доставки|Delivery failed|Yetkazilmadi",
    unknown: "Нет подтверждения|Unconfirmed|Tasdiqlanmagan",
    pending: "Ожидание|Pending|Kutilmoqda",
    sending: "Отправка|Sending|Yuborilmoqda",
    sent: "Принято Telegram|Accepted by Telegram|Telegram qabul qildi",
    skipped: "Пропущено|Skipped|O‘tkazib yuborildi",
    deleted: "Удалено|Deleted|O‘chirildi",
    search: "Имя, @username или ID|Name, @username or ID|Ism, @username yoki ID",
    status: "Статус|Status|Holat",
    new: "Сначала новые|Newest first|Avval yangilari",
    name: "По имени|By name|Ism bo‘yicha",
    byOff: "По дате отписки|Last opt-out|Obunani bekor qilish sanasi",
    bySent: "По дате доставки|Last delivery|Yetkazilgan sana",
    last: "Доставка|Last delivery|Yetkazildi",
    whenOff: "Отписка|Last opt-out|Obuna bekor qilindi",
    history: "История подписки|Subscription history|Obuna tarixi",
    start: "Начало подписки|Initial subscription|Obuna boshlandi",
    subscribe: "/subscribe",
    unsubscribe: "/unsubscribe",
    button_off: "Отписка кнопкой|Opt-out button|Tugma orqali bekor qilindi",
    unblocked: "Бот разблокирован|Bot unblocked|Bot blokdan chiqarildi",
    publish: "Публикация|Publication|E’lon",
    edit: "Изменение|Edit|Tahrir",
    delete: "Удаление|Deletion|O‘chirish",
    done: "Завершено|Completed|Tugadi",
    preview: "Предпросмотр|Preview|Ko‘rib chiqish",
    cancelled: "Отменено|Cancelled|Bekor qilindi",
    queued: "В очереди|Queued|Navbatda",
    awaiting: "Черновик|Draft|Qoralama",
    attempts: "Попытки|Attempts|Urinishlar",
    sort: "Сортировка|Sort|Saralash",
    empty: "Нет записей|No records|Yozuvlar yo‘q",
    connect: "Нет соединения|Connection failed|Ulanish yo‘q",
    configuration: "Настройки бота|Bot configuration|Bot sozlamalari",
    rate_limit: "Лимит Telegram|Telegram limit|Telegram limiti",
    forbidden: "Нет доступа|Forbidden|Ruxsat yo‘q",
    no_chat: "Нет чата|No chat|Chat yo‘q",
    inactive: "Аккаунт недоступен|Account unavailable|Hisob mavjud emas",
    interrupted: "Отправка прервана|Interrupted|To‘xtatildi",
    bad_request: "Запрос отклонён|Rejected|Rad etildi",
    hint: "Учитываются бот и Mini App. Статус доставки относится к последней рассылке для пользователя. Группы могут пересекаться.|Includes the bot and Mini App. Delivery refers to the user’s latest campaign. Groups may overlap.|Bot va Mini App hisobga olinadi. Holat foydalanuvchining oxirgi xabarnomasiga tegishli. Guruhlar kesishishi mumkin.",
  };
  const t = (key) => words[key]?.split("|")[["ru", "en", "uz"].indexOf(locale)] || key;
  const date = (value) =>
    value ? new Date(value).toLocaleString(locale, { dateStyle: "short", timeStyle: "short" }) : "—";
  const who = (r) => [r.name, r.username && "@" + r.username, r.id].filter(Boolean).join(" · ");
  const root = $("notices"),
    dialog = $("adminDialog"),
    toggle = root.querySelector("summary");
  toggle.replaceChildren(symbol("news", 18), t("notices"));
  const tools = node("div", undefined, "notice-tools"),
    stats = node("div", undefined, "notice-stats"),
    list = node("div"),
    footer = node("div", undefined, "notice-tools"),
    heading = node("div");
  list.setAttribute("aria-live", "polite");
  root.append(stats, heading, tools, list, footer);
  let version = 0,
    view = "users",
    offset = 0,
    parentOffset = 0,
    timer;
  const search = node("input");
  search.type = "search";
  search.placeholder = t("search");
  search.setAttribute("aria-label", t("search"));
  function select(keys, label, names = {}) {
    const el = node("select");
    el.setAttribute("aria-label", t(label));
    for (const k of keys) el.add(new Option(t(names[k] || k || "everyone"), k));
    el.onchange = () => load(0);
    return el;
  }
  const filter = select(
      ["", "bot", "subscribed", "active", "off", "command", "blocked", "failed", "unknown", "pending"],
      "status",
    ),
    sort = select(["new", "status", "name", "sent", "off"], "sort", { sent: "bySent", off: "byOff" }),
    delivery = select(
      ["", "sent", "failed", "pending", "sending", "unknown", "skipped", "deleted"],
      "status",
    );
  search.oninput = () => {
    clearTimeout(timer);
    timer = setTimeout(() => load(0), 250);
  };
  function enter(path, start = 0) {
    clearTimeout(timer);
    if (path.includes("/")) {
      parentOffset = offset;
      delivery.value = "";
    }
    view = path;
    tools.replaceChildren();
    for (const key of ["users", "campaigns"]) {
      const button = btn(t(key), () => enter(key, view.startsWith(key + "/") ? parentOffset : 0));
      button.setAttribute("aria-pressed", String(view.startsWith(key)));
      tools.append(button);
    }
    if (view === "users") tools.append(search, filter, sort);
    if (view.startsWith("campaigns/")) tools.append(delivery);
    tools.append(btn(tr("Обновить"), () => load(offset)));
    load(start);
  }
  function line(label, detail, go) {
    const el = go ? btn("", go, "notice-line") : node("div", undefined, "notice-line");
    el.append(node("strong", label), node("small", detail));
    list.append(el);
  }
  async function load(start) {
    const ticket = ++version;
    offset = start;
    const params = new URLSearchParams({
      offset,
      filter: view === "users" ? filter.value : view.startsWith("campaigns/") ? delivery.value : "",
    });
    if (view === "users") {
      params.set("q", search.value);
      params.set("sort", sort.value);
    }
    const url = "admin/notifications" + (view === "users" ? "" : "/" + view);
    list.textContent = "…";
    heading.replaceChildren();
    footer.replaceChildren();
    stats.replaceChildren();
    try {
      const data = await api(url + "?" + params);
      if (ticket !== version || !root.open || !dialog.open) return;
      list.replaceChildren();
      if (data.counts) {
        for (const key of [
          "all",
          "bot",
          "subscribed",
          "active",
          "off",
          "command",
          "blocked",
          "failed",
          "unknown",
          "pending",
        ]) {
          const item = btn("", () => {
            filter.value = key === "all" ? "" : key;
            search.value = "";
            load(0);
          });
          item.append(node("strong", data.counts[key]), node("small", t(key)));
          stats.append(item);
        }
        heading.append(node("small", t("hint")));
      }
      if (data.user) heading.append(node("h3", t("history") + " · " + who(data.user)));
      if (data.campaign) {
        const c = data.campaign;
        heading.append(
          node("h3", c.label),
          node(
            "small",
            [c.id, t(c.kind), t(c.status), date(c.created), c.target].filter(Boolean).join(" · "),
          ),
        );
        for (const g of data.groups)
          heading.append(
            node(
              "p",
              [t(g.status), t(g.failure), g.n, t("attempts") + " " + g.attempts].filter(Boolean).join(" · "),
            ),
          );
      }
      for (const r of data.items) {
        if (view === "users") {
          const status = [
            r.enabled ? t("subscribed") : t("off"),
            r.blocked && t("blocked"),
            t(r.status),
            r.reason !== "blocked" && t(r.reason),
          ].filter(Boolean);
          line(
            who(r),
            status.join(" · ") +
              "\n" +
              t("whenOff") +
              " " +
              date(r.off) +
              " · " +
              t("last") +
              " " +
              date(r.sent),
            () => enter("users/" + r.id),
          );
        } else if (view === "campaigns") {
          line(r.label, [date(r.created), t(r.kind), t(r.status), r.sent + "/" + r.total].join(" · "), () =>
            enter("campaigns/" + r.id),
          );
        } else if (data.user) line(t(r.kind), date(r.at));
        else
          line(
            who(r),
            [
              t(r.status),
              t(r.reason),
              date(r.at),
              t("attempts") + " " + r.attempts,
              r.message_id && "#" + r.message_id,
            ]
              .filter(Boolean)
              .join(" · "),
          );
      }
      if (!data.items.length) list.textContent = t("empty");
      const prev = btn("←", () => load(Math.max(0, offset - data.limit))),
        next = btn("→", () => load(offset + data.limit));
      prev.disabled = !offset;
      next.disabled = offset + data.limit >= data.total;
      prev.setAttribute("aria-label", tr("Назад"));
      next.setAttribute("aria-label", tr("Далее"));
      footer.append(
        prev,
        node(
          "small",
          data.total ? offset + 1 + "–" + (offset + data.items.length) + " / " + data.total : "0",
        ),
        next,
      );
    } catch (e) {
      if (ticket === version) list.textContent = e.message;
    }
  }
  function clear() {
    version++;
    clearTimeout(timer);
    search.value = "";
    filter.value = "";
    for (const el of [stats, heading, list, tools, footer]) el.replaceChildren();
  }
  root.ontoggle = () => (root.open && dialog.open ? enter("users") : clear());
  dialog.addEventListener("close", () => {
    root.open = false;
    clear();
  });
})();
