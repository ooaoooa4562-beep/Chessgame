# Запуск NEX Chess
1. Создайте PostgreSQL в Neon, скопируйте connection string с sslmode=require.
2. В Render выберите New Web Service, репозиторий Chessgame, Docker, либо Blueprint render.yaml.
3. Задайте DATABASE_URL, BOT_TOKEN, BOT_USERNAME (без @), SECRET_KEY (случайный секрет, Blueprint генерирует автоматически).
4. После успешного запуска откройте https://<service>.onrender.com/health.
5. В BotFather установите URL Mini App: /setmenubutton для кнопки меню, а для прямых приглашений настройте Main Mini App через /mybots → Bot Settings → Configure Mini App. URL — HTTPS адрес сервиса.
6. Откройте мини-приложение в Telegram. Сервер проверяет подпись initData; в обычном браузере используется гостевой профиль.
Для локального запуска: pip install -r requirements.txt; DEBUG=1 python manage.py migrate; DEBUG=1 python manage.py runserver. Для Stockfish задайте STOCKFISH_PATH, если исполняемый файл находится не в /usr/games/stockfish.
Первая версия использует HTTP polling, не WebSocket; Neon необходим для сохранения на Render. Elo, турниры, анализ партии и тесты реального Telegram-сеанса пока не реализованы.

2.0 uses Daphne ASGI and Channels. Render free single-instance mode can use in-memory channel layer; configure REDIS_URL before increasing process/instance count. HTTP polling backs up notifications. Docker build runs checks and tests on a separate SQLite test database before starting production migrations. Ratings are opt-in only for verified Telegram accounts, 800 initial Elo, K=32, time classes base + 40 increments. Rematches are unrated. No existing data is deleted.

For 2.1.1 the /health response includes version. Verify live deploy commit before advertising an update. Docker test gate uses isolated SQLite; no production tables are modified by tests. PostgreSQL queue matching uses an advisory transaction lock.
