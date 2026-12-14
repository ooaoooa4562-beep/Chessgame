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
