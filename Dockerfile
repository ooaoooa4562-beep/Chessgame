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
    pip install --no-cache-dir -r /tmp/requirements.txt
COPY . .
RUN DEBUG=1 python manage.py collectstatic --noinput && chmod -R a+rX /app
USER nex
EXPOSE 10000
CMD ["python", "serve.py"]
