"""One invalidation per committed revision. Never broadcast private, player-specific snapshots."""

import json
import time
from urllib.parse import urlsplit

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer
from django.conf import settings
from django.http.request import split_domain_port, validate_host

from . import arena, events
from .api import Problem, need
from .models import Profile, Room
from .security import alive, cached, throttle


class SameOrigin:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        try:
            headers = dict(scope.get("headers", []))
            host = headers[b"host"].decode("ascii").lower()
            domain, port = split_domain_port(host)
            origin = urlsplit(headers[b"origin"].decode("ascii"))
            valid = (
                domain
                and validate_host(domain, settings.ALLOWED_HOSTS)
                and origin.netloc.lower() == host
                and origin.scheme in ("http", "https")
                and (not settings.SESSION_COOKIE_SECURE or origin.scheme == "https")
                and not origin.path
                and not origin.query
                and not origin.fragment
            )
        except (KeyError, ValueError, UnicodeError):
            valid = False
        if not valid:
            return await send({"type": "websocket.close", "code": 4403})
        return await self.app(scope, receive, send)


def sync(fn, *args):
    # A slow engine must not monopolise the thread-sensitive executor of every socket.
    return database_sync_to_async(fn, thread_sensitive=False)(*args)


def identify(session):
    uid = session.get("player")
    need(uid and Profile.objects.filter(pk=uid).exists(), "Сначала войдите", 401)
    throttle("ws-open:" + uid, 40)
    return uid


def ping(uid, code, revision):
    alive(uid, code)
    if not code:
        return {}
    # Even if a Redis event was dropped, recover the current game on heartbeat.
    r = Room.objects.filter(pk=code).values("revision", "white", "black", "id").first()
    need(r, "Нет доступа", 404)
    if uid not in (r["white"], r["black"]) or revision != r["revision"]:
        return {"state": arena.snapshot(code, uid)}
    other = r["black"] if r["white"] == uid else r["white"]
    if other and other not in ("engine", uid):
        show = Profile.objects.filter(pk=other).values_list("show_online", flat=True).first()
        return {"opponent": bool(cached("get", f"here:{code}:{other}")) if show else None}
    return {}


class ChessSocket(AsyncWebsocketConsumer):
    group = None
    revision = -1

    async def send_data(self, kind, **payload):
        await self.send(
            text_data=json.dumps(
                {"type": kind, **payload}, ensure_ascii=False, separators=(",", ":")
            )
        )

    async def connect(self):
        self.code = self.scope["url_route"]["kwargs"].get("code")
        self.born = time.monotonic()
        try:
            self.uid = await sync(identify, self.scope["session"])
            target = events.game_group(self.code) if self.code else events.user_group(self.uid)
            await self.channel_layer.group_add(target, self.channel_name)
            self.group = target
            if self.code:
                state = await sync(arena.snapshot, self.code, self.uid)
            await sync(alive, self.uid, self.code)
            await self.accept()
            if self.code:
                await self.emit(state)
                if state["color"] != "spectator" and not state["result"]:
                    await self.channel_layer.group_send(
                        target, {"type": "presence", "channel": self.channel_name}
                    )
            else:
                await self.send_data("ready")
        except Problem as exc:
            await self.close(code=4000 + exc.status)

    async def disconnect(self, close_code):
        if self.group:
            await self.channel_layer.group_discard(self.group, self.channel_name)

    async def emit(self, state, request_id=None):
        self.revision = state["revision"]
        await self.send_data("state", state=state, request=request_id)

    async def updated(self, event):
        if self.code and event["revision"] > self.revision:
            await self.refresh()

    async def presence(self, event):
        if event["channel"] != self.channel_name:
            await self.refresh()

    async def refresh(self):
        try:
            await self.emit(await sync(arena.snapshot, self.code, self.uid))
        except Problem:
            await self.close(code=4403)

    async def notice(self, event):
        await self.send_data("notice", **{k: v for k, v in event.items() if k != "type"})

    async def receive(self, text_data=None, bytes_data=None):
        if text_data is None or len(text_data) > 2048:
            return await self.close(code=1009)
        if time.monotonic() - self.born > 21600:
            return await self.close(code=4001)
        request_id = None
        try:
            await sync(throttle, "ws:" + self.uid, 65, 10)
            data = json.loads(text_data)
            need(isinstance(data, dict), "Ожидается объект")
            kind = data.get("type")
            if type(data.get("request")) is int:
                request_id = data["request"]
            if kind == "ping":
                meta = await sync(ping, self.uid, self.code, data.get("revision"))
                if "state" in meta:
                    self.revision = meta["state"]["revision"]
                return await self.send_data("pong", server_ms=round(time.time() * 1000), **meta)
            need(self.code, "Откройте партию")
            if kind == "sync":
                return await self.refresh()
            need(
                kind in ("move", "resign", "draw", "rematch", "cancel", "bot"),
                "Неизвестное действие",
            )
            await sync(throttle, "actions:" + self.uid, 45, 10)
            state = await sync(arena.command, self.code, self.uid, kind, data)
            await self.emit(state, request_id)
        except (ValueError, RecursionError):
            await self.send_data("error", status=400, error="Некорректный JSON", request=request_id)
        except Problem as exc:
            if exc.status == 429:
                return await self.close(code=4429)
            await self.send_data("error", status=exc.status, error=str(exc), request=request_id)
            if self.code and exc.status in (403, 404, 409, 503):
                await self.refresh()
