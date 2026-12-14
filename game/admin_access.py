"""Authorization based only on server-verified Telegram initData and signed session."""
import time
from django.core.cache import cache
from django.http import JsonResponse
from .models import Moderation, AdminSwitch
OWNER="tg:8261666607"
SWITCHES=("match","rated","friend","bot","local","challenge","spectator")

def is_owner(request):
    verified=request.session.get("verified_telegram_at")
    return (request.session.get("player")==OWNER and
            type(verified) is int and -60<=time.time()-verified<=86400)

def blocked(uid):
    if not uid or uid==OWNER:return False
    key="nex-block:"+uid
    value=cache.get(key)
    if value is None:
        value=Moderation.objects.filter(profile_id=uid,blocked=True).exists()
        cache.set(key,value,30)
    return value

def switch_enabled(key):
    value=cache.get("nex-switch:"+key)
    if value is None:
        value=AdminSwitch.objects.filter(pk=key).values_list("enabled",flat=True).first()
        value=True if value is None else value
        cache.set("nex-switch:"+key,value,30)
    return value

class AccountModeration:
    def __init__(self,get_response):self.get_response=get_response
    def __call__(self,request):
        if request.path.startswith("/api/") and request.path!="/api/auth" and blocked(request.session.get("player","")):
            return JsonResponse({"error":"Account restricted"},status=403)
        if request.method=="POST" and request.path=="/api/challenges/start" and not switch_enabled("challenge"):
            return JsonResponse({"error":"New challenges disabled"},status=503)
        if request.path.startswith("/api/watch") and not switch_enabled("spectator"):
            return JsonResponse({"error":"Spectating disabled"},status=503)
        return self.get_response(request)
