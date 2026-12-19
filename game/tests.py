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

    def test_lessons_removed(self):
        self.assertEqual(self.client.get("/api/lessons").status_code,404)
        self.assertEqual(self.post("lessons/pawn/move",{"move":"e2e4"}).status_code,404)

    def test_puzzle_catalog(self):
        import chess
        from .competition import puzzles
        rows=puzzles()
        self.assertEqual(len(rows),50)
        self.assertEqual(len({fen for key,fen,move in rows}),50)
        for key,fen,move in rows:
            b=chess.Board(fen)
            self.assertTrue(b.is_valid())
            m=chess.Move.from_uci(move)
            self.assertIn(m,b.legal_moves)
            b.push(m)
            self.assertTrue(b.is_checkmate())
    def test_rating_idempotency(self):
        from .models import Profile, Room, Rating, RatingChange
        from .competition import settle
        Profile.objects.create(player="tg:101",name="A")
        Profile.objects.create(player="tg:102",name="B")
        r=Room.objects.create(white="tg:101",black="tg:102",white_name="A",black_name="B",mode="match",rated=True,result="1-0",seconds=300,moves=["e2e4","e7e5"])
        settle(r);settle(r)
        self.assertEqual(Rating.objects.get(profile_id="tg:101",category="blitz").value,816)
        self.assertEqual(Rating.objects.get(profile_id="tg:102",category="blitz").value,784)
        self.assertEqual(RatingChange.objects.filter(room=r).count(),2)
    def test_increment(self):
        r=self.post("new",{"mode":"local","seconds":300,"increment":3}).json()
        r=self.post("room/"+r["id"]+"/move",{"move":"e2e4","ply":0}).json()
        self.assertGreater(r["white_ms"],300000)

    def test_analysis_classifier(self):
        from .analysis import classify
        self.assertEqual(classify(0,80,80,True,False,False),"Best")
        self.assertEqual(classify(250,150,-100,False,False,False),"Blunder")
        self.assertEqual(classify(99900,100000,100,False,False,False),"Missed")
    def test_analysis_unfinished_game_is_private(self):
        r=self.post("new",{"mode":"local","seconds":0}).json()
        self.assertEqual(self.post("room/"+r["id"]+"/analysis/move",{"ply":1}).status_code,404)

    def test_bot_difficulties(self):
        from .views import BOT_LEVELS
        self.assertEqual(BOT_LEVELS[22], ("GrandMaster", 20, 5.0, None))
        for path in ("/", "/offline/"):
            page = self.client.get(path)
            self.assertContains(page, "90 · GrandMaster</option>", count=2)
            self.assertContains(page, "100 · Absolute</option>", count=2)
            self.assertContains(page, 'type="range" min="1" max="100"', count=2)
        for level,(name,skill,budget,depth) in BOT_LEVELS.items():
            self.assertTrue(0<=skill<=20)
            self.assertGreater(budget,0)
            r=self.post("new",{"mode":"bot","seconds":0,"level":level})
            self.assertEqual(r.status_code,200)
            self.assertIn(name,r.json()["black"])
            self.assertFalse(r.json()["grandmaster"])
            self.assertEqual(Room.objects.get(pk=r.json()["id"]).level, level)
        self.assertEqual(self.post("new",{"mode":"bot","seconds":0,"level":99}).status_code,400)

    def test_challenge_duplicate_and_three_errors(self):
        import chess
        from .play_modes import catalog
        j=self.post("challenges/start",{"mode":"survival"}).json()
        path="challenges/"+j["id"]+"/move"
        for n in range(3):
            b=chess.Board(j["item"]["fen"])
            solution=catalog()[j["item"]["id"]][1]
            wrong=next(m.uci() for m in b.legal_moves if m.uci()!=solution)
            j=self.post(path,{"cursor":n,"move":wrong}).json()
            self.assertEqual(j["mistakes"],n+1)
            if n==0:self.assertEqual(self.post(path,{"cursor":0,"move":wrong}).status_code,409)
        self.assertTrue(j["finished"])
        self.assertEqual(j["score"],0)

    def test_rush_expiry(self):
        from django.utils import timezone
        from .models import PuzzleRun
        from datetime import timedelta
        j=self.post("challenges/start",{"mode":"rush","duration":180}).json()
        PuzzleRun.objects.filter(pk=j["id"]).update(deadline=timezone.now()-timedelta(seconds=1))
        self.assertTrue(self.client.get("/api/challenges/"+j["id"]).json()["finished"])

    def test_spectators_consent(self):
        a=self.post("new",{"mode":"friend","seconds":0}).json()
        other,viewer=Client(),Client()
        self.post("auth",{"initData":""},other);self.post("auth",{"initData":""},viewer)
        self.post("join",{"id":a["id"]},other)
        path="room/"+a["id"]+"/watch";url="/api/watch/"+a["id"]
        self.assertEqual(viewer.get(url).status_code,404)
        self.post(path,{"allow":True})
        self.assertEqual(viewer.get(url).status_code,404)
        self.post(path,{"allow":True},other)
        self.assertEqual(viewer.get(url).status_code,200)
        self.assertEqual(self.post("room/"+a["id"]+"/move",{"move":"e2e4","ply":0},viewer).status_code,404)
        self.post(path,{"allow":False},other)
        self.assertEqual(viewer.get(url).status_code,404)

    def test_league_points_and_promotion(self):
        from .models import Profile,Room,LeagueWeek
        from .competition import settle
        from .play_modes import monday
        from datetime import timedelta
        a=Profile.objects.create(player="tg:901",name="A")
        b=Profile.objects.create(player="tg:902",name="B")
        LeagueWeek.objects.create(profile=a,week=monday()-timedelta(days=7),tier=0,points=12)
        r=Room.objects.create(white=a.pk,black=b.pk,white_name="A",black_name="B",mode="match",rated=True,result="1-0",moves=["e2e4","e7e5"])
        settle(r);settle(r)
        row=LeagueWeek.objects.get(profile=a,week=monday())
        self.assertEqual((row.tier,row.points),(1,3))

    def test_retry_error(self):
        from .models import MoveAnalysis
        r=self.post("new",{"mode":"local","seconds":0}).json()
        path="room/"+r["id"]
        self.post(path+"/move",{"move":"e2e4","ply":0})
        self.post(path+"/resign",{})
        MoveAnalysis.objects.create(room_id=r["id"],ply=1,data={"classification":"Mistake","best_uci":"d2d4"})
        self.assertEqual(self.client.get("/api/"+path+"/retry?ply=1").status_code,200)
        self.assertFalse(self.post(path+"/retry/move",{"ply":1,"move":"e2e4"}).json()["correct"])
        self.assertTrue(self.post(path+"/retry/move",{"ply":1,"move":"d2d4"}).json()["correct"])

    def test_special_moves(self):
        r=self.post("new",{"mode":"local","seconds":0}).json()
        for i,m in enumerate(["e2e4","a7a6","e4e5","d7d5","e5d6","g8f6","g1f3","e7e6","f1e2","f8e7","e1g1"]):
            path="room/"+r["id"]+"/move"
            r=self.post(path,{"move":m,"ply":i}).json()
            self.assertIn("fen",r,m)
        self.assertIn("p",r["captured"]["white"])
        self.assertIn("g1",r["frames"][-1]["uci"])
        self.assertEqual(r["frames"][-1]["paths"],["e1g1","h1f1"])

    def test_threefold_requires_claim(self):
        r=self.post("new",{"mode":"local","seconds":0}).json()
        path="room/"+r["id"]
        self.assertEqual(self.post(path+"/claim-draw",{}).status_code,409)
        for i,m in enumerate(["g1f3","g8f6","f3g1","f6g8"]*2):
            r=self.post(path+"/move",{"move":m,"ply":i}).json()
            self.assertEqual(r["result"],"")
        self.assertTrue(r["claim_draw"])
        self.assertEqual(self.post(path+"/claim-draw",{}).json()["result"],"1/2-1/2")

    def test_malformed_move_and_settings(self):
        self.assertEqual(self.post("new",{"mode":"local","seconds":True}).status_code,400)
        self.assertEqual(self.post("new",{"mode":"local","seconds":1.5}).status_code,400)
        self.assertEqual(self.post("new",{"mode":"match","rated":True}).status_code,403)
        r=self.post("new",{"mode":"local","seconds":0}).json()
        for value in (None,123,["e","2","e","4"],{},True):
            self.assertEqual(self.post("room/"+r["id"]+"/move",{"ply":0,"move":value}).status_code,400)
        self.assertEqual(self.post("room/"+r["id"]+"/move",{"ply":False,"move":"e2e4"}).status_code,409)

    def test_cancel_waiting_room(self):
        r=self.post("new",{"mode":"friend"}).json()
        self.assertEqual(self.post("room/"+r["id"]+"/resign",{}).json()["result"],"aborted")
        other=Client();self.post("auth",{"initData":""},other)
        self.assertEqual(self.post("join",{"id":r["id"]},other).status_code,409)

    def test_no_rating_for_instant_result(self):
        from .models import Profile,RatingChange,LeagueWeek
        from .competition import settle
        a=Profile.objects.create(player="tg:771",name="A")
        b=Profile.objects.create(player="tg:772",name="B")
        r=Room.objects.create(white=a.pk,black=b.pk,white_name="A",black_name="B",mode="match",rated=True,result="1/2-1/2")
        settle(r)
        self.assertFalse(RatingChange.objects.filter(room=r).exists())
        self.assertFalse(LeagueWeek.objects.filter(profile=a).exists())
        self.assertTrue(Room.objects.get(pk=r.pk).rating_done)

    def test_timeout_settles_without_followup_poll(self):
        from datetime import timedelta
        from django.utils import timezone
        from .models import Profile,RatingChange
        from .views import board,tick
        a=Profile.objects.create(player="tg:881",name="A")
        b=Profile.objects.create(player="tg:882",name="B")
        r=Room.objects.create(white=a.pk,black=b.pk,white_name="A",black_name="B",mode="match",rated=True,seconds=60,white_ms=1,black_ms=60000,started=timezone.now()-timedelta(seconds=1),moves=["e2e4","e7e5"])
        tick(r,board(r),timezone.now())
        self.assertEqual(r.result,"0-1")
        self.assertEqual(RatingChange.objects.filter(room=r).count(),2)

    def test_cached_position_isolation(self):
        from .views import board,position_info,replay_info
        r=Room(moves=["e2e4"])
        b=board(r);b.push_uci("e7e5")
        self.assertEqual(len(board(r).move_stack),1)
        self.assertEqual(position_info(tuple(r.moves))[0],board(r).fen())
        self.assertEqual(replay_info(tuple(r.moves))[0],["e4"])

    def test_real_bot_move(self):
        import os,shutil
        from .views import close_bot
        engine=os.getenv("STOCKFISH_PATH","/usr/games/stockfish")
        if not os.path.isfile(engine) and not shutil.which(engine):self.skipTest("Stockfish not installed")
        try:
            r=self.post("new",{"mode":"bot","seconds":0,"level":1}).json()
            response=self.post("room/"+r["id"]+"/move",{"move":"e2e4","ply":0})
            self.assertEqual(response.status_code,200)
            r=response.json()
            self.assertEqual(len(r["moves"]),2)
            self.assertEqual(r["turn"],"white")
            self.assertTrue(r["can_move"])
        finally:close_bot()

    def test_study_hints_do_not_complete_tasks(self):
        from .models import PuzzleResult
        from .competition import puzzles
        key,fen,solution=puzzles()[0]
        response=self.client.get("/api/puzzles/"+key+"/hint")
        self.assertEqual(response.json()["square"],solution[:2])
        self.assertEqual(PuzzleResult.objects.count(),0)
        self.assertEqual(self.client.get("/api/puzzles/unknown/hint").status_code,404)
        self.assertEqual(Client().get("/api/puzzles/"+key+"/hint").status_code,401)

    def test_strategy_prioritizes_mate(self):
        import chess, chess.engine
        from .bot_strategy import choose_candidate
        b=chess.Board("7k/5Q2/6K1/8/8/8/8/8 w - - 0 1")
        mate=chess.Move.from_uci("f7g7")
        other=next(m for m in b.legal_moves if m!=mate)
        infos=[{"pv":[other],"score":chess.engine.PovScore(chess.engine.Cp(900),chess.WHITE)},
               {"pv":[mate],"score":chess.engine.PovScore(chess.engine.Mate(1),chess.WHITE)}]
        self.assertEqual(choose_candidate(b,infos,1),mate)

    def test_strategy_rejects_large_tactical_loss(self):
        import chess, chess.engine
        from .bot_strategy import choose_candidate
        b=chess.Board()
        a=chess.Move.from_uci("e2e4");bad=chess.Move.from_uci("h2h4")
        infos=[{"pv":[a],"score":chess.engine.PovScore(chess.engine.Cp(30),chess.WHITE)},
               {"pv":[bad],"score":chess.engine.PovScore(chess.engine.Cp(-500),chess.WHITE)}]
        self.assertEqual(choose_candidate(b,infos,1),a)
        self.assertEqual(len(b.move_stack),0)

    def test_strategy_pawn_and_development(self):
        import chess
        from .bot_strategy import move_features
        b=chess.Board()
        self.assertGreater(move_features(b,chess.Move.from_uci("g1f3"))["development"],0)
        self.assertGreater(move_features(b,chess.Move.from_uci("e2e4"))["center"],0)
        p=chess.Board("4k3/8/8/8/4P3/8/8/4K3 w - - 0 1")
        self.assertGreater(move_features(p,chess.Move.from_uci("e4e5"))["pawns"],0)

    def test_strategy_capture_queen_description(self):
        import chess
        from .bot_strategy import last_move_goal
        b=chess.Board("4k3/8/8/8/8/8/q7/R3K3 w - - 0 1")
        b.push_uci("a1a2")
        self.assertEqual(last_move_goal(b),"capture_queen")

    def test_strategy_black_score_perspective(self):
        import chess,chess.engine
        from .bot_strategy import choose_candidate
        b=chess.Board();b.push_uci("e2e4")
        a=chess.Move.from_uci("e7e5");bad=chess.Move.from_uci("h7h5")
        infos=[{"pv":[a],"score":chess.engine.PovScore(chess.engine.Cp(-40),chess.WHITE)},
               {"pv":[bad],"score":chess.engine.PovScore(chess.engine.Cp(500),chess.WHITE)}]
        self.assertEqual(choose_candidate(b,infos,3),a)

    def owner_client(self):
        import os,time,hmac,hashlib
        from urllib.parse import urlencode
        from unittest.mock import patch
        token="123:test-only"
        data={"auth_date":str(int(time.time())),"user":json.dumps({"id":8261666607,"first_name":"Owner"})}
        canonical="\n".join(k+"="+v for k,v in sorted(data.items()))
        secret=hmac.new(b"WebAppData",token.encode(),hashlib.sha256).digest()
        data["hash"]=hmac.new(secret,canonical.encode(),hashlib.sha256).hexdigest()
        client=Client()
        with patch.dict(os.environ,{"BOT_TOKEN":token}):
            response=self.post("auth",{"initData":urlencode(data)},client)
        self.assertTrue(response.json()["admin"])
        return client

    def test_owner_only_and_reports(self):
        from .admin_panel import REPORTS,ACTIONS
        self.assertEqual(self.client.get("/api/admin/catalog").status_code,403)
        self.assertEqual(self.client.get("/api/admin/export/users").status_code,403)
        self.assertEqual(self.post("admin/action/disable-bot",{"confirm":"disable-bot","reason":"test"}).status_code,403)
        client=self.owner_client()
        self.assertGreater(len(REPORTS)*2+len(ACTIONS),50)
        self.assertEqual(client.get("/api/admin/catalog").status_code,200)
        for key in REPORTS:
            self.assertEqual(client.get("/api/admin/report/"+key+"?q=test").status_code,200,key)
            self.assertEqual(client.get("/api/admin/export/"+key).status_code,200,key)

    def test_admin_actions_audit_and_guards(self):
        from django.core.cache import cache
        from .models import AdminAudit,Moderation
        client=self.owner_client()
        uid=self.client.session["player"]
        def act(key,target=""):
            return self.post("admin/action/"+key,{"target":target,"reason":"Regression test","confirm":key},client)
        self.assertEqual(act("block","tg:8261666607").status_code,400)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(act("block",uid).status_code,200)
        self.assertTrue(Moderation.objects.get(profile_id=uid).blocked)
        self.assertEqual(self.client.get("/api/history").status_code,403)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(act("unblock",uid).status_code,200)
        self.assertEqual(self.client.get("/api/history").status_code,200)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(act("disable-bot").status_code,200)
        self.assertEqual(self.post("new",{"mode":"bot"}).status_code,503)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(act("enable-bot").status_code,200)
        self.assertEqual(AdminAudit.objects.count(),4)
        self.assertEqual(self.post("admin/action/disable-local",{"reason":"test"},client).status_code,400)
        cache.clear()

    def test_admin_forged_telegram_data(self):
        import os,time
        from urllib.parse import urlencode
        from unittest.mock import patch
        client=Client()
        data=urlencode({"user":json.dumps({"id":8261666607}),"auth_date":str(int(time.time())),"hash":"0"*64})
        with patch.dict(os.environ,{"BOT_TOKEN":"123:test-only"}):
            self.assertEqual(self.post("auth",{"initData":data},client).status_code,403)
        self.assertEqual(client.get("/api/admin/catalog").status_code,403)

    def test_admin_cannot_abort_rated_or_finished_game(self):
        from .models import AdminAudit
        client=self.owner_client()
        for rated,result in ((True,""),(False,"1-0")):
            room=Room.objects.create(white="tg:123",black="tg:456",white_name="A",black_name="B",mode="match",rated=rated,result=result)
            r=self.post("admin/action/abort-game",{"target":str(room.pk),"reason":"test","confirm":"abort-game"},client)
            self.assertEqual(r.status_code,400)
            room.refresh_from_db()
            self.assertEqual(room.result,result)
        self.assertEqual(AdminAudit.objects.count(),0)

    def test_admin_csv_formula_escape(self):
        from .admin_panel import csv_cell
        self.assertEqual(csv_cell("=1+1"),"'=1+1")
        self.assertEqual(csv_cell("normal"),"normal")

    def test_admin_difficulty_scale(self):
        client = self.owner_client()
        path = "admin/auto/start"
        self.assertEqual(self.post(path, {"difficulty": 102}, client).status_code, 400)
        data = self.post(path, {"difficulty": 101}, client).json()
        self.assertEqual(data["difficulty"], 101)
        path = "admin/auto/" + data["id"] + "/step"
        for ply in (0, 1):
            response = self.post(path, {"difficulty": 101, "ply": ply}, client)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(len(response.json()["moves"]), ply + 1)

    def test_auto_demo_is_owner_only_and_isolated(self):
        import chess
        from unittest.mock import patch
        client=self.owner_client()
        self.assertEqual(self.post("admin/auto/start",{"level":3}).status_code,403)
        demo=self.post("admin/auto/start",{"level":3},client).json()
        self.assertEqual(demo["mode"],"demo")
        self.assertFalse(demo["rated"])
        self.assertFalse(demo["can_move"])
        self.assertEqual(self.post("room/"+demo["id"]+"/move",{"move":"e2e4","ply":0},client).status_code,403)
        path="admin/auto/"+demo["id"]+"/step"
        with patch("game.views.engine_reply",return_value=chess.Move.from_uci("e2e4")):
            self.assertEqual(self.post(path,{"ply":0,"level":3}).status_code,403)
            result=self.post(path,{"ply":0,"level":3},client)
            self.assertEqual(result.status_code,200)
            self.assertEqual(result.json()["moves"],["e4"])
            self.assertEqual(self.post(path,{"ply":0,"level":3},client).status_code,409)
        for mode in ("friend","match","bot","local"):
            room=Room.objects.create(white="tg:8261666607",black="engine" if mode=="bot" else "tg:123",white_name="A",black_name="B",mode=mode,seconds=0)
            with patch("game.views.engine_reply") as engine:
                self.assertEqual(self.post("admin/auto/"+str(room.pk)+"/step",{"ply":0,"level":3},client).status_code,403)
                engine.assert_not_called()
