"""Test clients exercise signed initData without relying on Telegram or a real bot."""

import hashlib
import hmac
import json
import os
import time
import uuid
from unittest.mock import patch
from urllib.parse import urlencode

from django.test import Client

TEST_TOKEN = "test-only-telegram-signing-key"


def signed(uid, age=0, name="Алексей"):
    values = {
        "auth_date": str(int(time.time()) - age),
        "user": json.dumps(
            {"id": uid, "first_name": name, "photo_url": "https://t.me/i/userpic/320/avatar.jpg"}
        ),
        "query_id": "test",
    }
    canonical = "\n".join(k + "=" + v for k, v in sorted(values.items()))
    secret = hmac.digest(b"WebAppData", TEST_TOKEN.encode(), "sha256")
    values["hash"] = hmac.new(secret, canonical.encode(), hashlib.sha256).hexdigest()
    return urlencode(values)


def post(client, path, **data):
    return client.post("/api/" + path, data, content_type="application/json")


def login(number=None):
    c = Client()
    with patch.dict(os.environ, {"BOT_TOKEN": TEST_TOKEN}):
        response = post(c, "auth", initData=signed(number) if number else "")
        assert response.status_code == 200, response.content
    return c


class Clients:
    def setUp(self):
        super().setUp()
        self.enterContext(patch("game.security.RATE_NAMESPACE", "test:" + uuid.uuid4().hex))
        self.a = login(1001)
        self.b = login(1002)
        self.c = login(1003)
        self.u = "tg:1001"
        self.v = "tg:1002"

    def pair(self, rated=True, **opts):
        settings = {"mode": "match", "seconds": 300, "rated": rated, **opts}
        a = post(self.a, "new", **settings).json()
        b = post(self.b, "new", **settings).json()
        self.assertEqual(a["id"], b["id"])
        self.assertEqual(b["color"], "black")
        return a["id"]

    def make_friends(self, a=None, b=None):
        a = a or self.a
        b = b or self.b
        self.assertEqual(
            post(a, "friends/request", code=b.get("/api/profile").json()["code"]).status_code, 200
        )
        row = b.get("/api/friends").json()["items"][0]
        self.assertEqual(
            post(b, "friends/" + str(row["id"]) + "/action", action="accept").status_code, 200
        )
        return row["id"]
