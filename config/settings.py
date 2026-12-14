import os
from pathlib import Path

import dj_database_url

BASE_DIR = Path(__file__).resolve().parent.parent
DEBUG = os.getenv("DEBUG", "0") == "1"
SECRET_KEY = os.getenv("SECRET_KEY") or ("local-development-only" if DEBUG else "")
if not SECRET_KEY:
    raise RuntimeError("SECRET_KEY must be configured")
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "[::1]"]
ALLOWED_HOSTS += [x.strip() for x in os.getenv("ALLOWED_HOSTS", "").split(",") if x.strip()]
if os.getenv("RENDER_EXTERNAL_HOSTNAME"):
    ALLOWED_HOSTS.append(os.environ["RENDER_EXTERNAL_HOSTNAME"])

INSTALLED_APPS = [
    "daphne",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.staticfiles",
    "channels",
    "game",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "game.security.ApiGuard",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
]
ROOT_URLCONF = "config.urls"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
    }
]
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"
DATABASES = {
    "default": dj_database_url.config(
        default="sqlite:///" + str(BASE_DIR / "db.sqlite3"), conn_max_age=0
    )
}
db = DATABASES["default"]
db.setdefault("OPTIONS", {})
if db["ENGINE"].endswith("postgresql"):
    db["DISABLE_SERVER_SIDE_CURSORS"] = True  # Neon transaction pooler
    db["OPTIONS"].update(
        {
            "prepare_threshold": None,
            "pool": {
                "min_size": 0,
                "max_size": int(os.getenv("DB_POOL_SIZE", "5")),
                "timeout": 8,
                "max_idle": 120,
                "max_lifetime": 1800,
            },
        }
    )
else:
    db["OPTIONS"]["transaction_mode"] = "IMMEDIATE"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
USE_TZ = True
TIME_ZONE = "UTC"
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}
WHITENOISE_AUTOREFRESH = DEBUG
WHITENOISE_MAX_AGE = 300
REDIS_URL = os.getenv("REDIS_URL", "")
# The in-memory layer is for local, single-process development only.
if not REDIS_URL and not DEBUG:
    raise RuntimeError("REDIS_URL must be configured outside DEBUG")
if REDIS_URL:
    CHANNEL_LAYERS = {
        "default": {
            "BACKEND": "channels_redis.core.RedisChannelLayer",
            "CONFIG": {
                "hosts": [REDIS_URL],
                "expiry": 15,
                "group_expiry": 86400,
                "capacity": 100,
                "prefix": "nexws",
            },
        }
    }
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": REDIS_URL,
            "KEY_PREFIX": "nex",
            "OPTIONS": {"socket_connect_timeout": 1, "socket_timeout": 1},
        }
    }
else:
    CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "nex",
            "OPTIONS": {"MAX_ENTRIES": 5000},
        }
    }
CACHES["emergency"] = {
    "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
    "LOCATION": "emergency",
    "OPTIONS": {"MAX_ENTRIES": 5000},
}

DATA_UPLOAD_MAX_MEMORY_SIZE = 128 * 1024
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = not DEBUG and os.getenv("HTTPS_ONLY", "1") == "1"
SECURE_REDIRECT_EXEMPT = [r"^health$"]
SECURE_HSTS_SECONDS = 0 if DEBUG else 86400 * 30
SECURE_REFERRER_POLICY = "no-referrer"
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = CSRF_COOKIE_SAMESITE = "Lax" if DEBUG else "None"
SESSION_COOKIE_AGE = 86400 * 7
SESSION_ENGINE = "django.contrib.sessions.backends.signed_cookies"
TRUST_PROXY = bool(os.getenv("RENDER_EXTERNAL_HOSTNAME")) or os.getenv("TRUST_PROXY") == "1"
API_LIMIT = int(os.getenv("API_LIMIT", "240"))
STOCKFISH_PATH = os.getenv("STOCKFISH_PATH", "/usr/games/stockfish")
ENGINE_SLOTS = max(1, min(8, int(os.getenv("ENGINE_SLOTS", "1"))))
ENGINE_HASH_MB = max(4, min(64, int(os.getenv("ENGINE_HASH_MB", "12"))))
ANALYSIS_MS = max(20, min(500, int(os.getenv("ANALYSIS_MS", "120"))))
