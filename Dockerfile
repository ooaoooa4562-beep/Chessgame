FROM python:3.12-slim-trixie
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends stockfish \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --create-home --user-group nex
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY config config
COPY game game
COPY templates templates
COPY manage.py serve.py ./
RUN DEBUG=1 python manage.py collectstatic --noinput && chown nex:nex /app
USER nex
EXPOSE 10000
CMD ["python", "serve.py"]
