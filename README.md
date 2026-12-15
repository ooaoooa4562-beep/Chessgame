# NEX Chess 2.4 Professional Update

Шахматы для Telegram Mini App и браузера. Сервер на Django 5.2 и python-chess проверяет каждый ход, ведёт часы и определяет результат. Daphne обслуживает HTTP и WebSocket. Клиент использует HTML, CSS и JavaScript без сборщика. Фигуры, логотип и иконки находятся в проекте. Шрифт Manrope поставляется вместе с лицензией OFL.

[Развёртывание](DEPLOY.md) · [API](API.md) · [Проверки и ограничения](VERIFICATION.md) · [Аудиосистема](AUDIO.md)

## Звук

В разделе **Настройки → Аудио и громкость** доступны четыре независимых регулятора и фонотека с 90 эффектами и 10 музыкальными композициями. Звук включается после первого взаимодействия с приложением. [Как устроены воспроизведение, синтез и проверки](AUDIO.md).

## Как играть

На главной выберите контроль времени и соперника. Для первого хода белыми можно нажать две клетки на стартовой доске и выбрать компьютер или игру на одном устройстве. В Telegram доступны рейтинговый поиск и недельные лиги. По коду комнаты можно сыграть с другом. Для наблюдения нужно согласие обоих участников нерейтинговой онлайн-партии.

На доске работают нажатия, перетаскивание, предходы и выбор превращения. В настройках можно изменить тему, доску, скорость анимаций, подсказки, звук и вибрацию. Поддерживаются русский, английский и узбекский на латинице.

После последней анимации появляется результат с причиной, счётом, фактическим изменением Elo, числом ходов, взятий и длительностью. В локальной партии экран общий и показывает победившую сторону. Отмена поиска не считается поражением. Для старых записей неизвестная длительность обозначается прочерком. Партии уже хранятся на сервере. Сохранение выгружает PGN и добавляет запись в избранное браузера. Фильтры истории работают с последними 50 партиями.

В профиле отображаются статистика, серия побед, любимый режим, рейтинги, друзья и медали. Локальные партии и демонстрации исключены из личной статистики. История графика охватывает последние 100 изменений по всем категориям. Избранное и настройки сохраняются на устройстве.

В разделе задач доступны 50 проверяемых позиций на мат в один ход, задача дня, Puzzle Rush на 3 или 5 минут и Puzzle Survival. Испытание заканчивается после трёх ошибок, истечения времени или исчерпания набора. Сервер хранит прогресс испытания и запрещает обычные подсказки и проверку отдельных задач до его завершения. Старые данные об уроках сохраняются в БД.

## Рейтинг и лиги

Стартовый рейтинг каждой категории составляет 800, коэффициент K равен 32. Категорию определяет сумма начальных секунд и 40 добавлений. До 180 секунд используется Bullet, до 600 Blitz, до 1800 Rapid, далее Classical. Изменения сохраняются отдельно для каждой стороны один раз. Соглашение или сдача раньше двух полуходов не дают рейтинга и очков. Реванш всегда тренировочный.

В восьми лигах за рейтинговую победу начисляется 3 очка, за ничью 1. При достижении недельной цели переход на следующую ступень выполняется при первом посещении или результате после границы недели UTC.

## Stockfish и NEX Strategy Engine

Предусмотрены девять уровней. На первых шести сервер сравнивает легальные кандидаты Stockfish в пределах допустимой потери оценки. В расчёт входят центр, развитие, безопасность короля, пешки, проходные, материал, атаки, защита, связки, вилки, открытые линии, подвижность и активность короля в эндшпиле. Известный форсированный мат имеет приоритет. Три верхних уровня используют решение движка напрямую с максимальными бюджетами 1,1, 1,8 и 3 секунды. Реальная сила зависит от позиции, часов и оборудования.

Анализ доступен участнику завершённой партии по одному полуходу. Запросы используют один слот на процесс, один поток движка, 16 МиБ хэша, до 0,25 секунды и глубины 14 на каждый из двух поисков. Результаты кэшируются в БД. Лимит составляет 20 новых запросов на игрока в минуту на процесс. При активной рейтинговой партии доступ к анализу, его кэшу, повтору ошибки и ходам компьютера закрыт сервером.

### Как читать оценку

Ось графика показывает оценку с точки зрения белых с визуальным ограничением в ±7 пешек. Пропуски между независимыми оценками остаются пустыми. Потеря L измеряется в сантипешках с точки зрения сделавшего ход игрока. Она равна максимуму из нуля и разности оценок лучшего и выбранного ходов. Приблизительная точность хода равна `100 × exp(−min(L, 3000) / 180)`. Среднее каждой стороны учитывает только рассчитанные ходы.

Классификация NEX применяет первое подходящее условие. Это эвристика, результат зависит от глубины и времени поиска.

| Класс | Условие |
|---|---|
| Missed | Упущен найденный движком форсированный мат |
| Great | Единственный легальный ход |
| Brilliant | Выбран лучший ход с неотрицательной оценкой и возможной жертвой. Фигура стоимостью от трёх пешек остаётся под ударом без защиты, а взятый материал существенно дешевле |
| Best | Совпадение с первым выбором Stockfish |
| Excellent | L ≤ 15 |
| Good | L ≤ 50 |
| Inaccuracy | L ≤ 100 |
| Mistake | L ≤ 200 |
| Blunder | L > 200 |

Для Inaccuracy, Mistake, Missed и Blunder можно повторить позицию и найти сохранённый лучший ход. Позиция исходной партии и её результат не меняются.

## Разработка

Используйте Python 3.12, Stockfish и отдельную локальную базу. Для быстрой проверки подойдёт SQLite. На сервере используйте PostgreSQL.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
export DEBUG=1
export DATABASE_URL=sqlite:///db.sqlite3
export STOCKFISH_PATH=/usr/games/stockfish
python manage.py migrate
python manage.py collectstatic --noinput
daphne -b 127.0.0.1 -p 8000 config.asgi:application
```

Откройте http://127.0.0.1:8000/. У гостя отдельная подписанная сессия. Для реального запуска в Telegram требуется HTTPS и настроенный серверный BOT_TOKEN. Секреты хранятся вне репозитория.

## NEX Chess 2.5 Premium
One-time purchases via /premium in the configured Telegram bot, 7/30/90/365 days for 30/100/250/800 XTR. No recurring charge. Entitlements derive from settled, non-refunded orders; repeated charge IDs are idempotent. Includes 200-game history, four board themes, profile badge, and bounded deep analysis (6 new moves/min, .8s/depth 19 per search). Existing free features remain. Admin can grant 30 days and view/export payment and grant reports. /paysupport and /support for payment help; owner-only /reply and /refund UUID CONFIRM. Bot webhook registers on startup only if empty or already points at this app. If another webhook is configured, it is not overwritten. Real payments, refunds, cold-start and actual Telegram UI need verification. No AI coach or promo codes in this release. No withdrawals implemented.

Sales default OFF on new installations; the owner may explicitly enable or stop them using the audited admin actions after verifying payment support, entitlement and Telegram eligibility. Existing settled orders remain valid while sales are closed. Sales reports show recorded non-refunded Stars, not a Telegram withdrawable balance. Existing bot command definitions are preserved during webhook registration where possible.

## 2.5.1 Creator
Permanent Premium is derived from the verified fixed owner identity, not a fake payment. Three profile marks. Private bot game may be converted into an explicitly labelled demo victory (excluded from wins/Elo). Hints require own turn, no rated game, and opponent's revocable consent in friend rooms. Added 18 admin reports and 12 actions (free grants/revocation, switches). Telegram reconnection checks bot identity, provides safe error categories, never overwrites an unrelated webhook. Real Telegram connection remains dependent on network/token and is not assumed working until verified.

## 2.5.2 Friend AI practice
A friend in a private unrated room can independently allow hints or engine autoplay by the verified creator. Autoplay submits one server-validated move on the creator's turn only; explicit separate consent, revocation, stale-ply protection, bounded engine budget and audit logging. Assisted games are marked and excluded from ordinary profile/medal statistics. Autoplay stops on pause, departure, disconnect, hidden app or revoked consent; an in-flight move may finish before revocation. No help in matchmaking/rated rooms.

## 2.5.3 NEX Grandmaster
Verified owner can create a separately labelled, private unrated AI practice invitation. Before joining, the other player accepts a disclosure covering both hints and autoplay. Server rejects undisclosed joins. Both permissions then become available immediately; either may be revoked. Persistent notice for both players, shared links labelled, assisted flag from creation excludes results from statistics. Hint adds observed positional/tactical goal, with up to 2s search; autoplay up to 3s, constrained by level and clock. No claim of matching a named player's style or measured Elo. Normal rooms remain unchanged; rematch is a fresh ordinary room requiring new permissions. Dashboard resumes practice rooms while excluding their results from recent competitive stats.

## 2.5.4
Grandmaster creation and friend autoplay retired, including their endpoints. Data migration closes unfinished Grandmaster rooms and revokes autoplay permissions; historical assisted results and audit records are retained. Creator hints use up to two seconds of Stockfish calculation in bot games or explicitly agreed unrated friend practice. The other player continues to see the training notice. Ordinary online matches do not support live hints. Historical Grandmaster data fields retained to preserve records.

### Audio compatibility hotfix
Android uses native MP3 media playback; other clients use Web Audio at the hardware sample rate and switch to native media on context/decode failures. Test sound button explicitly enables audio and restores zeroed channels, plays the pawn MP3 under a user gesture, and shows playback status. Audio asset version bumped. This is a compatibility fix; actual audible output on individual Telegram devices needs device testing.
