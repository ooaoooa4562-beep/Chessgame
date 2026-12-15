from unittest.mock import patch
import chess
from django.core.cache import cache
from django.test import TestCase, Client
from .test_professional import telegram,post
from .models import Room,PremiumOrder
from .admin_access import OWNER
from .premium import status,active

class CreatorTests(TestCase):
    def setUp(self):
        cache.clear()
        self.owner=Client()
        telegram(self.owner,int(OWNER[3:]))
        self.friend=Client()
        post(self.friend,"auth")

    def test_permanent_premium(self):
        self.assertTrue(active(OWNER))
        self.assertEqual(status(OWNER),{"active":True,"expires":None,"creator":True})
        self.assertFalse(PremiumOrder.objects.filter(player=OWNER).exists())
        self.assertFalse(self.friend.get("/api/premium").json()["active"])

    def test_bot_win_is_demo(self):
        r=post(self.owner,"new",mode="bot",seconds=0).json()
        path="admin/room/"+r["id"]+"/win-test"
        self.assertEqual(post(self.friend,path,confirm=True).status_code,403)
        self.assertEqual(post(self.owner,path,confirm=False).status_code,400)
        result=post(self.owner,path,confirm=True).json()
        self.assertEqual(result["result"],"1-0")
        self.assertEqual(result["mode"],"demo")
        self.assertEqual(result["ending"],"creator_test")
        self.assertFalse(result["rated"])
        self.assertEqual(Room.objects.get(pk=r["id"]).mode,"demo")

    def test_friend_hint_requires_consent(self):
        r=post(self.owner,"new",mode="friend",seconds=0).json()
        self.assertEqual(post(self.friend,"join",id=r["id"]).status_code,200)
        path="admin/room/"+r["id"]+"/hint"
        consent="room/"+r["id"]+"/coach/consent"
        self.assertEqual(post(self.owner,consent,allowed=True).status_code,403)
        self.assertEqual(post(self.owner,path,ply=0).status_code,403)
        cache.clear()
        self.assertEqual(post(self.friend,consent,allowed=True).status_code,200)
        with patch("game.creator.engine_reply",return_value=chess.Move.from_uci("e2e4")):
            self.assertEqual(post(self.owner,path,ply=0).json()["move"],"e2e4")
        self.assertEqual(post(self.friend,consent,allowed=False).status_code,200)
        cache.clear()
        self.assertEqual(post(self.owner,path,ply=0).status_code,403)

    def test_webhook_reconnect_owner_only(self):
        self.assertEqual(post(self.friend,"admin/bot/reconnect").status_code,403)
        with patch("game.premium.register",return_value={"ok":True,"message":"Webhook registered"}):
            self.assertEqual(post(self.owner,"admin/bot/reconnect").status_code,200)

    def test_admin_cannot_grant_hint_to_rated_game(self):
        r=Room.objects.create(white=OWNER,black="tg:123",white_name="A",black_name="B",rated=True,mode="match")
        self.assertEqual(post(self.owner,"admin/room/"+str(r.pk)+"/hint",ply=0).status_code,403)
