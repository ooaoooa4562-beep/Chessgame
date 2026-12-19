FROM python:3.12-slim-trixie
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
RUN --mount=type=bind,source=requirements.txt,target=/tmp/requirements.txt \
    --mount=type=secret,id=pip_ca \
    set -eu; \
    if [ -r /run/secrets/pip_ca ]; then export PIP_CERT=/run/secrets/pip_ca; fi; \
    apt-get update; \
    apt-get install -y --no-install-recommends stockfish; \
    rm -rf /var/lib/apt/lists/*; \
    useradd --system --create-home --user-group nex; \
    pip install --no-cache-dir -r /tmp/requirements.txt; \
    mkdir -p /opt/syzygy; \
    pip download --no-deps --no-binary=chess --dest /tmp chess==1.11.2; \
    echo 'a8b43e5678fdb3000695bdaa573117ad683761e5ca38e591c4826eba6d25bb39  /tmp/chess-1.11.2.tar.gz' | sha256sum -c -; \
    tar -xzf /tmp/chess-1.11.2.tar.gz -C /opt/syzygy --strip-components=4 chess-1.11.2/data/syzygy/regular; \
    test -s /opt/syzygy/KQvK.rtbw && test -s /opt/syzygy/KPvKP.rtbz; \
    rm /tmp/chess-1.11.2.tar.gz
COPY . .
RUN set -eu; \
    export DEBUG=1 DATABASE_URL=sqlite:////tmp/build.sqlite3; \
    python manage.py collectstatic --noinput; \
    python manage.py check; \
    python manage.py makemigrations --dry-run --check; \
    python manage.py test --noinput; \
    chmod -R a+rX /app
USER nex
EXPOSE 10000
CMD ["sh","-c","python manage.py migrate --noinput && python manage.py shell -c \"from game.telegram_bot import register; register()\" && { python manage.py broadcast_worker & exec daphne -b 0.0.0.0 -p ${PORT:-10000} config.asgi:application; }"]

