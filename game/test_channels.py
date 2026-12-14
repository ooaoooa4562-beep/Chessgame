from asgiref.testing import ApplicationCommunicator
from channels.testing import WebsocketCommunicator
from django.conf import settings
from django.test import TransactionTestCase

from config.asgi import application

from .testing import Clients


class LiveSocket(WebsocketCommunicator):
    # Channels’ test helper patches connection cleanup. Exercise the production
    # cleanup path instead, including when using a bounded PostgreSQL pool.
    receive_output = ApplicationCommunicator.receive_output
    send_input = ApplicationCommunicator.send_input


def socket(client, route, host="localhost", origin="http://localhost"):
    headers = [(b"host", host.encode()), (b"origin", origin.encode())]
    if client:
        session = client.cookies[settings.SESSION_COOKIE_NAME].value
        headers.append((b"cookie", f"{settings.SESSION_COOKIE_NAME}={session}".encode()))
    return LiveSocket(application, route, headers=headers)


class ChannelsTests(Clients, TransactionTestCase):
    def setUp(self):
        super().setUp()
        self.code = self.pair()
        self.route = f"/ws/room/{self.code}/"

    async def test_two_players_reconnect_duplicate_and_recovery(self):
        white = socket(self.a, self.route)
        black = socket(self.b, self.route)
        self.assertTrue((await white.connect())[0])
        self.assertEqual((await white.receive_json_from())["state"]["color"], "white")
        self.assertTrue((await black.connect())[0])
        self.assertEqual((await black.receive_json_from())["state"]["color"], "black")
        self.assertTrue((await white.receive_json_from())["state"]["people"]["black"]["online"])
        move = {"type": "move", "move": "e2e4", "ply": 0, "request": 1}
        await white.send_json_to(move)
        ack = await white.receive_json_from()
        self.assertEqual(ack["request"], 1)
        self.assertEqual(ack["state"]["moves"], ["e4"])
        update = await black.receive_json_from()
        self.assertTrue(update["state"]["can_move"])
        await white.send_json_to(move)
        self.assertEqual((await white.receive_json_from())["status"], 409)
        self.assertEqual((await white.receive_json_from())["state"]["moves"], ["e4"])
        await white.disconnect()
        await black.send_json_to({"type": "move", "move": "e7e5", "ply": 1, "request": 2})
        revision = (await black.receive_json_from())["state"]["revision"]
        white = socket(self.a, self.route)
        self.assertTrue((await white.connect())[0])
        recovered = (await white.receive_json_from())["state"]
        self.assertEqual(recovered["revision"], revision)
        self.assertEqual(recovered["moves"], ["e4", "e5"])
        await white.send_json_to({"type": "ping", "revision": 0})
        self.assertEqual((await white.receive_json_from())["state"]["moves"], ["e4", "e5"])
        await white.disconnect()
        await black.disconnect()

    async def test_bad_origin_session_and_spectator(self):
        for client, origin in [
            (self.a, "https://unrelated.example"),
            (None, "http://localhost"),
            (self.c, "http://localhost"),
        ]:
            ws = socket(client, self.route, origin=origin)
            self.assertFalse((await ws.connect())[0])
            await ws.disconnect()

    async def test_lobby_frame_limits(self):
        ws = socket(self.a, "/ws/lobby/")
        self.assertTrue((await ws.connect())[0])
        self.assertEqual((await ws.receive_json_from())["type"], "ready")
        await ws.send_to(text_data="<")
        self.assertEqual((await ws.receive_json_from())["status"], 400)
        await ws.send_json_to({"type": "resign"})
        self.assertEqual((await ws.receive_json_from())["status"], 400)
        await ws.send_to(text_data="a" * 2049)
        self.assertEqual((await ws.receive_output())["code"], 1009)
        await ws.disconnect()
