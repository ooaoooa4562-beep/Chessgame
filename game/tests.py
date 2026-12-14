import json
from django.test import TestCase, Client
from .models import Room

class ChessTests(TestCase):
    def setUp(self):
        self.client.post("/api/auth",data=json.dumps({"initData":""}),content_type="application/json")
    def post(self,path,data,client=None):
        return (client or self.client).post("/api/"+path,json.dumps(data),content_type="application/json")
    def test_local_legal_and_illegal(self):
        r=self.post("new",{"mode":"local","seconds":0}).json()
        self.assertEqual(len(r["legal"]),20)
        path="room/"+r["id"]+"/move"
        self.assertEqual(self.post(path,{"move":"e2e5","ply":0}).status_code,400)
        r=self.post(path,{"move":"e2e4","ply":0}).json()
        self.assertEqual(r["turn"],"black")
        self.assertEqual(r["moves"],["e4"])
        self.assertEqual(self.post(path,{"move":"e7e5","ply":0}).status_code,409)
        self.assertEqual(self.post(path,{"move":"e7e5","ply":1}).status_code,200)
    def test_friend_and_turns(self):
        r=self.post("new",{"mode":"friend","seconds":300}).json()
        self.assertTrue(r["waiting"])
        other=Client()
        self.post("auth",{"initData":""},other)
        r2=self.post("join",{"id":r["id"]},other).json()
        self.assertEqual(r2["color"],"black")
        self.assertFalse(r2["waiting"])
        path="room/"+r["id"]+"/move"
        self.assertEqual(self.post(path,{"move":"e2e4","ply":0},other).status_code,403)
        self.assertEqual(self.post(path,{"move":"e2e4","ply":0}).status_code,200)
        self.assertEqual(self.post(path,{"move":"e7e5","ply":1},other).status_code,200)
        self.assertEqual(Client().get("/api/room/"+r["id"]).status_code,401)
    def test_checkmate(self):
        r=self.post("new",{"mode":"local","seconds":0}).json()
        for i,m in enumerate(["f2f3","e7e5","g2g4","d8h4"]):
            r=self.post("room/"+r["id"]+"/move",{"move":m,"ply":i}).json()
        self.assertEqual(r["result"],"0-1")
        self.assertEqual(r["legal"],[])
    def test_invalid_auth(self):
        self.assertIn(self.post("auth",{"initData":"fake=1"}).status_code,(403,503))

    def test_social_draw_rematch(self):
        r=self.post("new",{"mode":"friend","seconds":0}).json()
        other=Client()
        self.post("auth",{"initData":""},other)
        self.post("join",{"id":r["id"]},other)
        path="room/"+r["id"]
        self.assertEqual(self.post(path+"/draw",{"action":"offer"}).json()["draw_offer"],"mine")
        self.assertEqual(self.post(path+"/draw",{"action":"accept"}).status_code,409)
        self.assertEqual(self.post(path+"/draw",{"action":"accept"},other).json()["result"],"1/2-1/2")
        self.assertEqual(self.post(path+"/rematch",{"action":"offer"}).json()["rematch_offer"],"mine")
        new=self.post(path+"/rematch",{"action":"accept"},other).json()["rematch_room"]
        self.assertTrue(new)
        self.assertEqual(other.get("/api/room/"+new).json()["color"],"white")
        self.assertEqual(self.client.get("/api/room/"+new).json()["color"],"black")

    def test_friend_consent(self):
        other=Client()
        self.post("auth",{"initData":""},other)
        code=other.get("/api/profile").json()["code"]
        self.assertEqual(self.post("friends/request",{"code":code}).status_code,200)
        incoming=other.get("/api/friends").json()["items"][0]
        self.assertEqual(incoming["status"],"incoming")
        path="friends/"+str(incoming["id"])+"/action"
        self.assertEqual(self.post(path,{"action":"accept"}).status_code,403)
        self.assertEqual(self.post(path,{"action":"accept"},other).status_code,200)
        self.assertEqual(self.client.get("/api/profile").json()["friends"],1)

    def test_lessons(self):
        import chess
        from .social import LESSONS
        for key,title,desc,fen,solutions,task in LESSONS:
            b=chess.Board(fen)
            self.assertTrue(b.is_valid(),key)
            self.assertIn(chess.Move.from_uci(solutions[0]),b.legal_moves)
            r=self.post("lessons/"+key+"/move",{"move":solutions[0]}).json()
            self.assertTrue(r["correct"],key)
        self.assertEqual(self.client.get("/api/profile").json()["learned"],len(LESSONS))
