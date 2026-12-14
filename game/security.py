import hashlib
import hmac
import json
import os
import time
from urllib.parse import parse_qsl, urlsplit

from django.conf import settings
from django.core.cache import caches
from django.http import JsonResponse
from redis.exceptions import RedisError

from .api import Problem, need


def cached(method, *args, **kwargs):
    try:
        return getattr(caches["default"], method)(*args, **kwargs)
    except (RedisError, OSError):
        # Keep HTTP recovery, presence and local throttling available during a Redis outage.
        return getattr(caches["emergency"], method)(*args, **kwargs)


RATE_NAMESPACE = "rate:"


def limited(key, limit, seconds=60):
    key = (
        RATE_NAMESPACE
        + hashlib.sha256(key.encode()).hexdigest()
        + ":"
        + str(int(time.time()) // seconds)
    )
    if cached("add", key, 1, timeout=seconds + 1):
        return False
    try:
        return cached("incr", key) > limit
    except ValueError:
        return False  # expired between ADD and INCR


def throttle(key, limit, seconds=60):
    need(not limited(key, limit, seconds), "Слишком много запросов. Подождите немного.", 429)


def alive(uid, room=None):
    keys = {"online:" + uid: 1}
    if room:
        keys[f"here:{room}:{uid}"] = 1
    cached("set_many", keys, timeout=38)


class ApiGuard:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not request.path.startswith("/api/"):
            return self.get_response(request)
        uid = request.session.get("player")
        ip = request.META.get("REMOTE_ADDR") or "unknown"
        if settings.TRUST_PROXY:
            ip = request.META.get("HTTP_X_FORWARDED_FOR", ip).split(",")[-1].strip()
        if limited("api:" + (uid or ip), settings.API_LIMIT) or (
            request.path == "/api/auth" and limited("auth:" + ip, 60)
        ):
            return JsonResponse(
                {"error": "Подождите минуту и повторите запрос."},
                status=429,
                headers={"Retry-After": "60"},
            )
        response = self.get_response(request)
        response["Cache-Control"] = "private, no-store"
        return response


def telegram(raw):
    token = os.getenv("BOT_TOKEN")
    need(token, "Не настроен вход через Telegram", 503)
    try:
        pairs = parse_qsl(
            raw, strict_parsing=True, keep_blank_values=True, max_num_fields=32, errors="strict"
        )
        fields = dict(pairs)
        if len(fields) != len(pairs):
            raise ValueError()
        signature = fields.pop("hash")
        canonical = "\n".join(k + "=" + v for k, v in sorted(fields.items()))
        secret = hmac.digest(b"WebAppData", token.encode(), "sha256")
        expected = hmac.new(secret, canonical.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, signature):
            raise ValueError()
        if not -60 <= time.time() - int(fields["auth_date"]) <= 86400:
            raise ValueError()
        user = json.loads(fields["user"])
        user_id = user["id"]
        if type(user_id) is not int or not 0 < user_id < 2**63:
            raise ValueError()
        name = str(user.get("first_name") or "Игрок").strip()[:100]
        photo = str(user.get("photo_url", ""))
        url = urlsplit(photo)
        if (
            url.scheme != "https"
            or len(photo) > 512
            or url.hostname not in ("t.me", "telegram.org")
            and not (url.hostname or "").endswith((".telegram.org", ".telesco.pe"))
        ):
            photo = ""
        return "tg:" + str(user_id), name or "Игрок", photo
    except (KeyError, ValueError, TypeError, AttributeError, RecursionError):
        raise Problem("Telegram не подтвердил подпись или срок входа истёк", 403) from None
