FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends stockfish && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN DEBUG=1 DATABASE_URL=sqlite:////tmp/nexchess-ci.sqlite3 python manage.py check && DEBUG=1 DATABASE_URL=sqlite:////tmp/nexchess-ci.sqlite3 python manage.py test --noinput
EXPOSE 10000
CMD ["sh","-c","python manage.py migrate --noinput && daphne -b 0.0.0.0 -p ${PORT:-10000} config.asgi:application"]
