# Проверка Chess 3.0

## Изолированная среда

Установите зависимости из README. Для тестов используйте отдельную SQLite или тестовый экземпляр PostgreSQL. Тесты создают и удаляют собственную базу. Для полной проверки необходимы Stockfish, Node.js с поддержкой ES modules, Chrome или Chromium, ffmpeg и ffprobe. В Windows задайте STOCKFISH_PATH и CHROMIUM_PATH путями к исполняемым файлам. Тестовый сервер в Windows использует Uvicorn с asyncio, в Linux запускается Daphne.

```sh
export DEBUG=1
export STOCKFISH_PATH=/usr/games/stockfish
export DATABASE_URL=sqlite:///db.sqlite3
python manage.py collectstatic --noinput
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test --noinput
ruff check --select F821,F811,F841,F401 game config checks
for file in game/static/nex/*.js game/worker.js; do node --check "$file" || exit 1; done
python -m pip install -r requirements-audio.txt
python -m playwright install chromium
node checks/audio_routes.cjs
python -m checks.audio_files
python -m checks.browser
python -m checks.audio_browser
python -m checks.redesign
python -m checks.latency
```

Параметр NEX_TEST_OUTPUT задаёт каталог снимков экрана и журнала сервера. Для дополнительной проверки с PostgreSQL укажите NEX_E2E_POSTGRES на отдельный локальный сервер с разрешением на создание временной базы. NEX_E2E_REDIS задаёт тестовый канал Redis. Не подставляйте рабочие адреса и секреты.

## Покрытие

| Проверка | Что она проверяет |
|---|---|
| Django | Правила, игровой результат и часы, рейтинг, награды, права доступа, участники разбора, согласие на тренировку, отклонение оплаты и повторная доставка старых квитанций |
| checks.browser | Перетаскивание, нажатия, мат, рокировка, превращение, PGN, обычный и глубокий анализ, сравнение ходов, Stockfish, профиль, друзья, задача на время, онлайн, наблюдение, восстановление, реванш, панель владельца |
| checks.redesign | Офлайн после перезагрузки, отмена сдачи, восстановление позиции, история, PGN, резервный звук и его блокировка, 10 досок, ручные часы, чёрные против компьютера, RU/EN/UZ при ширине 320, 768 и 1366 пикселей |
| checks.audio_files и audio_routes.cjs | Декодирование, уникальность, уровни, непрерывность циклов и маршруты игровых событий |
| checks.audio_browser | Запуск всех 100 записей, микшер, отключение, проверка дубликатов и событий двух клиентов |
| checks.latency | 50 HTTP-запросов хода после разминки на loopback. Эта величина не предсказывает задержку из Telegram до Render |

Браузерные проверки запускают настоящий ASGI и обращаются к временной базе. Для сценариев Telegram используется имитация WebApp и подписанные тестовым ключом данные. Любое системное диалоговое окно считается ошибкой. Проверка переводов оставляет родное название каждого языка в переключателе.

## После развёртывания

Сопоставьте SHA рабочего деплоя и версию в /health, проверьте загрузку главной страницы и файлов service worker. Используйте [инструкцию выпуска](DEPLOY.md) для проверки данных. Отдельно проверяйте на физических устройствах Android и iOS системную громкость, вывод на гарнитуру, вибрацию, возврат из фона, безопасные отступы, скачивание PGN и разрешение Telegram на полноэкранный режим. Браузер не может измерить слышимость через динамик. Для проверки архива используйте тестовые события без реального платежа или возврата.
