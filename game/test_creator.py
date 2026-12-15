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

    def test_friend_autoplay_explicit_separate_consent(self):
        r=post(self.owner,"new",mode="friend",seconds=0).json()
        self.assertEqual(post(self.friend,"join",id=r["id"]).status_code,200)
        path="admin/room/"+r["id"]+"/friend-step"
        consent="room/"+r["id"]+"/coach/auto-consent"
        self.assertEqual(post(self.owner,consent,allowed=True).status_code,403)
        self.assertEqual(post(self.friend,"room/"+r["id"]+"/coach/consent",allowed=True).status_code,200)
        self.assertEqual(post(self.owner,path,ply=0).status_code,403)
        cache.clear()
        self.assertEqual(post(self.friend,consent,allowed=True).status_code,200)
        self.assertEqual(post(self.friend,path,ply=0).status_code,403)
        with patch("game.creator.engine_reply",return_value=chess.Move.from_uci("e2e4")) as engine:
            result=post(self.owner,path,ply=0)
            self.assertEqual(result.status_code,200)
            self.assertEqual(result.json()["moves"],["e4"])
            self.assertTrue(result.json()["assisted"])
            self.assertEqual(engine.call_count,1)
        cache.clear()
        self.assertEqual(post(self.owner,path,ply=1).status_code,409)
        self.assertEqual(post(self.friend,"room/"+r["id"]+"/move",ply=1,move="e7e5").status_code,200)
        self.assertEqual(post(self.friend,consent,allowed=False).status_code,200)
        cache.clear()
        with patch("game.creator.engine_reply") as engine:
            self.assertEqual(post(self.owner,path,ply=2).status_code,403)
            engine.assert_not_called()
        self.assertTrue(Room.objects.get(pk=r["id"]).assisted)

    def test_autoplay_cannot_touch_online_match(self):
        r=Room.objects.create(white=OWNER,black="tg:123",white_name="A",black_name="B",rated=False,mode="match",auto_allowed=True)
        self.assertEqual(post(self.owner,"admin/room/"+str(r.pk)+"/friend-step",ply=0).status_code,403)

    def test_autoplay_black_side(self):
        r=post(self.friend,"new",mode="friend",seconds=0).json()
        self.assertEqual(post(self.owner,"join",id=r["id"]).status_code,200)
        self.assertEqual(post(self.friend,"room/"+r["id"]+"/coach/auto-consent",allowed=True).status_code,200)
        self.assertEqual(post(self.friend,"room/"+r["id"]+"/move",ply=0,move="e2e4").status_code,200)
        with patch("game.creator.engine_reply",return_value=chess.Move.from_uci("e7e5")):
            result=post(self.owner,"admin/room/"+r["id"]+"/friend-step",ply=1)
            self.assertEqual(result.status_code,200)
            self.assertEqual(result.json()["moves"],["e4","e5"])

    def test_grandmaster_invitation_disclosure_and_single_acceptance(self):
        self.assertEqual(post(self.friend,"new",mode="friend",grandmaster=True).status_code,403)
        self.assertEqual(post(self.owner,"new",mode="match",grandmaster=True).status_code,403)
        r=post(self.owner,"new",mode="friend",seconds=0,grandmaster=True).json()
        self.assertTrue(r["grandmaster"])
        self.assertTrue(r["assisted"])
        self.assertFalse(r["rated"])
        self.assertFalse(r["auto_allowed"])
        self.assertTrue(self.friend.get("/api/invitation/"+r["id"]).json()["grandmaster"])
        self.assertEqual(post(self.friend,"join",id=r["id"]).status_code,409)
        self.assertFalse(Room.objects.get(pk=r["id"]).black)
        joined=post(self.friend,"join",id=r["id"],accept_grandmaster=True).json()
        self.assertTrue(joined["coach_allowed"])
        self.assertTrue(joined["auto_allowed"])
        self.assertTrue(joined["grandmaster"])
        with patch("game.creator.engine_reply",return_value=chess.Move.from_uci("e2e4")) as engine:
            response=post(self.owner,"admin/room/"+r["id"]+"/hint",ply=0)
            self.assertEqual(response.status_code,200)
            self.assertIn("goal",response.json())
            self.assertEqual(engine.call_args.kwargs["max_budget"],2.0)
            response=post(self.owner,"admin/room/"+r["id"]+"/friend-step",ply=0)
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.json()["moves"],["e4"])
            self.assertEqual(engine.call_args.kwargs["max_budget"],3.0)
        self.assertEqual(self.owner.get("/api/dashboard").json()["active"]["id"],r["id"])
        self.assertEqual(post(self.friend,"room/"+r["id"]+"/coach/auto-consent",allowed=False).status_code,200)
        cache.clear()
        self.assertEqual(post(self.owner,"admin/room/"+r["id"]+"/friend-step",ply=1).status_code,403)

    def test_normal_invitation_never_grants_automatic_consent(self):
        r=post(self.owner,"new",mode="friend",seconds=0).json()
        joined=post(self.friend,"join",id=r["id"],accept_grandmaster=True).json()
        self.assertFalse(joined["grandmaster"])
        self.assertFalse(joined["coach_allowed"])
        self.assertFalse(joined["auto_allowed"])
