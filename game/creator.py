"""Owner-only training controls. Human games require explicit opponent consent."""
from django.core.cache import cache
from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_POST
import chess.engine
from .admin_access import OWNER,is_owner,switch_enabled
from .models import Room, AdminAudit
from .realtime import notify
from .results import playing_rated, finish
from .views import body,board,clock,tick,payload,player,err,engine_reply,finish_move,BOT_LEVELS

def flag(name):
    return switch_enabled(name)

def friend_training(r):
    return r.mode=="friend" and not r.rated and OWNER in (r.white,r.black) and bool(r.black) and r.white!=r.black

@require_POST
def consent(request,code):
    uid=player(request)
    allowed=body(request).get("allowed")
    if not uid or uid==OWNER or type(allowed) is not bool:
        return err("Only the other player may consent",403)
    with transaction.atomic():
        r=Room.objects.select_for_update().filter(pk=code).first()
        if not r or not friend_training(r) or uid not in (r.white,r.black) or r.result:
            return err("Private training only",403)
        if allowed and (not flag("owner-coach") or playing_rated(uid)):
            return err("Training unavailable",409)
        r.coach_allowed=allowed
        r.save(update_fields=["coach_allowed"])
        AdminAudit.objects.create(actor=uid,action="coach-consent",target=str(r.pk),reason="Explicit training consent",details={"allowed":allowed})
        notify(r.pk)
        return JsonResponse({"allowed":allowed})

@require_POST
def hint(request,code):
    if not is_owner(request):return err("Forbidden",403)
    if not flag("owner-coach") or playing_rated(OWNER):return err("Training unavailable",403)
    data=body(request)
    if type(data.get("ply")) is not int:return err("Invalid ply")
    if not cache.add("owner-hint-cooldown",1,3):return err("Repeat in 3 seconds",429)
    with transaction.atomic():
        r=Room.objects.select_for_update().filter(pk=code).first()
        if not r or r.rated or OWNER not in (r.white,r.black) or r.result:
            return err("Private training only",403)
        if not (r.mode=="bot" and r.white==OWNER and r.black=="engine") and not (friend_training(r) and r.coach_allowed):
            return err("Opponent consent required",403)
        b=board(r)
        if len(r.moves)!=data["ply"] or (r.white if b.turn else r.black)!=OWNER:
            return err("Position changed",409)
        tick(r,b,timezone.now())
        if r.result:return err("Game ended",409)
        try:
            move=engine_reply(r,b,level=21,max_budget=2.0 if r.grandmaster else .4)
        except (OSError,chess.engine.EngineError,TimeoutError):
            return err("Stockfish unavailable",503)
        if move is None or move not in b.legal_moves:return err("Stockfish unavailable",503)
        if friend_training(r) and not r.assisted:
            r.assisted=True
            r.save(update_fields=["assisted"])
            notify(r.pk)
        AdminAudit.objects.create(actor=OWNER,action="coach-hint",target=str(r.pk),reason="Private training",details={"ply":len(r.moves)})
        san=b.san(move)
        from .bot_strategy import last_move_goal
        after=b.copy(stack=True);after.push(move)
        return JsonResponse({"move":move.uci(),"san":san,"ply":len(r.moves),"goal":last_move_goal(after),"check":after.is_check(),"mate":after.is_checkmate()})

@require_POST
def win_test(request,code):
    if not is_owner(request):return err("Forbidden",403)
    if playing_rated(OWNER):return err("Training unavailable",403)
    data=body(request)
    if data.get("confirm") is not True:return err("Confirmation required")
    with transaction.atomic():
        r=Room.objects.select_for_update().filter(pk=code,mode="bot",white=OWNER,black="engine",rated=False,result="").first()
        if not r:return err("Only your private bot game",403)
        b=board(r)
        tick(r,b,timezone.now())
        if r.result:return err("Game ended",409)
        r.white_ms,r.black_ms=clock(r,b,timezone.now())
        # Convert to a demonstration: no ordinary wins, medal progress, Elo or league points.
        r.mode="demo"
        r.rating_done=True
        finish(r,"1-0","creator_test",timezone.now())
        r.save()
        AdminAudit.objects.create(actor=OWNER,action="creator-win-test",target=str(r.pk),reason="Explicit demonstration",details={"rated":False})
        notify(r.pk)
        return JsonResponse(payload(r,OWNER))

@require_POST
def reconnect(request):
    if not is_owner(request):return err("Forbidden",403)
    if not cache.add("owner-webhook-reconnect",1,30):return err("Repeat in 30 seconds",429)
    from .premium import register
    result=register()
    AdminAudit.objects.create(actor=OWNER,action="bot-reconnect",target="telegram",reason="Owner requested",details={"ok":result["ok"]})
    return JsonResponse(result,status=200 if result["ok"] else 503)


@require_POST
def auto_consent(request,code):
    uid=player(request)
    allowed=body(request).get("allowed")
    if not uid or uid==OWNER or type(allowed) is not bool:
        return err("Only the other player may consent",403)
    with transaction.atomic():
        r=Room.objects.select_for_update().filter(pk=code).first()
        if not r or not friend_training(r) or uid not in (r.white,r.black) or r.result:
            return err("Private training only",403)
        if allowed and (not flag("owner-coach") or playing_rated(uid)):
            return err("Training unavailable",409)
        r.auto_allowed=allowed
        r.save(update_fields=["auto_allowed"])
        AdminAudit.objects.create(actor=uid,action="autoplay-consent",target=str(r.pk),
                                  reason="Explicit consent to play against creator AI",
                                  details={"allowed":allowed})
        notify(r.pk)
        return JsonResponse({"allowed":allowed})

@require_POST
def friend_step(request,code):
    if not is_owner(request):
        return err("Forbidden",403)
    data=body(request)
    ply=data.get("ply")
    level=data.get("level",21)
    if type(ply) is not int or type(level) is not int or level not in BOT_LEVELS:
        return err("Invalid input",400)
    if not flag("owner-coach") or playing_rated(OWNER):
        return err("Training unavailable",403)
    if not cache.add("creator-friend-step",1,1):
        return err("Repeat in 1 second",429)
    with transaction.atomic():
        r=Room.objects.select_for_update().filter(pk=code).first()
        if not r or not friend_training(r) or r.result or not r.auto_allowed:
            return err("Autoplay consent required",403)
        b=board(r)
        if ply!=len(r.moves) or (r.white if b.turn else r.black)!=OWNER:
            return err("Position changed",409)
        tick(r,b,timezone.now())
        if r.result:
            return JsonResponse(payload(r,OWNER))
        try:
            move=engine_reply(r,b,level=level,max_budget=3.0 if r.grandmaster else .65)
        except (OSError,chess.engine.EngineError,TimeoutError):
            return err("Stockfish unavailable",503)
        now=timezone.now()
        tick(r,b,now)
        if r.result:
            return JsonResponse(payload(r,OWNER))
        if move is None or move not in b.legal_moves:
            return err("Stockfish unavailable",503)
        r.assisted=True
        if r.draw_by and r.draw_by!=OWNER:
            r.draw_by=""
        finish_move(r,b,move,now)
        r.save()
        AdminAudit.objects.create(actor=OWNER,action="friend-autoplay",target=str(r.pk),
                                  reason="Consented unrated training",details={"ply":ply,"move":move.uci()})
        notify(r.pk)
        return JsonResponse(payload(r,OWNER))
