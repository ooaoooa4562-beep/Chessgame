"""One-time Stars purchases. No recurring charges or client-side entitlements."""
import hashlib
import hmac
import json
import logging
import os
import uuid
from datetime import timedelta
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
import re
import socket

from django.conf import settings
from django.db import transaction, IntegrityError
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST
from .models import PremiumOrder, AdminSwitch, AdminAudit
from .admin_access import OWNER, blocked

log = logging.getLogger(__name__)
PLANS = {7:30, 30:100, 90:250, 365:800}
WEBHOOK_PATH = "/telegram/nex-premium"
FEATURES = "История до 200 партий, расширенный анализ Stockfish, 4 дополнительные темы доски и значок Premium. Без автопродления."
# Sales are intentionally enabled only through a real Telegram bot after webhook registration.
def sales_enabled():
    return AdminSwitch.objects.filter(pk="premium-sales",enabled=True).exists()

def expires(uid):
    end = None
    if not uid or not uid.startswith("tg:"):
        return end
    rows = PremiumOrder.objects.filter(player=uid, paid_at__isnull=False, refunded_at__isnull=True).order_by("paid_at", "pk")
    for when, days in rows.values_list("paid_at", "days"):
        end = max(end, when) + timedelta(days=days) if end else when + timedelta(days=days)
    return end

def active(uid):
    if uid==OWNER:return True
    end = expires(uid)
    return bool(end and end > timezone.now())

def status(uid):
    if uid==OWNER:return {"active":True,"expires":None,"creator":True}
    end = expires(uid)
    return {"active": bool(end and end > timezone.now()), "expires": end.isoformat() if end else None,"creator":False}

def webhook_secret():
    return hmac.new(settings.SECRET_KEY.encode(), b"nex-premium-webhook-v1", hashlib.sha256).hexdigest()

class TelegramError(Exception):
    pass

def bot(method, **data):
    token = os.getenv("BOT_TOKEN", "").strip()
    if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+",token):
        raise TelegramError("BOT_TOKEN missing or malformed")
    try:
        req = Request("https://api.telegram.org/bot"+token+"/"+method,
                      data=json.dumps(data).encode(), headers={"Content-Type":"application/json"})
        with urlopen(req, timeout=8 if method in ("getWebhookInfo","setWebhook","getMe","getMyCommands","setMyCommands") else 4) as response:
            result = json.loads(response.read())
        if result.get("ok"):
            return result.get("result")
        raise TelegramError(method+": Telegram API error")
    except HTTPError as exc:
        # Never print arbitrary response text, exception URLs, or tokens.
        raise TelegramError(method+": HTTP "+str(exc.code)) from None
    except (socket.timeout,TimeoutError):
        raise TelegramError(method+": network timeout") from None
    except URLError as exc:
        kind=type(exc.reason).__name__
        raise TelegramError(method+": network "+kind) from None
    except (ValueError, OSError):
        raise TelegramError(method+": transport error") from None

def register():
    if not os.getenv("BOT_TOKEN"):
        return {"ok":False,"message":"BOT_TOKEN missing"}
    host=os.getenv("RENDER_EXTERNAL_HOSTNAME","").strip()
    if not re.fullmatch(r"[A-Za-z0-9.-]+",host):
        return {"ok":False,"message":"Render hostname missing"}
    url="https://"+host+WEBHOOK_PATH
    try:
        identity=bot("getMe")
        username=str(identity.get("username",""))
        configured=os.getenv("BOT_USERNAME","").strip().lstrip("@")
        if configured and configured.lower()!=username.lower():
            raise TelegramError("BOT_USERNAME does not match BOT_TOKEN")
        current=bot("getWebhookInfo")
        if current.get("url") and current["url"]!=url:
            raise TelegramError("Another webhook configured; not overwritten")
        bot("setWebhook",url=url,secret_token=webhook_secret(),
            allowed_updates=["message","callback_query","pre_checkout_query"],max_connections=4,drop_pending_updates=False)
        final=bot("getWebhookInfo")
        if final.get("url")!=url:raise TelegramError("Webhook URL not confirmed")
        result={"ok":True,"message":"Webhook registered","pending":final.get("pending_update_count",0),"bot":username}
        try:
            commands={item["command"]:item for item in bot("getMyCommands") or []}
            commands.setdefault("start",{"command":"start","description":"Открыть NEX Chess"})
            commands["premium"]={"command":"premium","description":"NEX Chess Premium"}
            commands["paysupport"]={"command":"paysupport","description":"Поддержка по платежам"}
            bot("setMyCommands",commands=list(commands.values())[:100])
        except TelegramError as exc:
            result["message"]+="; command menu: "+str(exc)
        log.warning("NEX Premium: %s",result["message"])
        return result
    except TelegramError as exc:
        log.warning("NEX Premium registration: %s",str(exc))
        return {"ok":False,"message":str(exc)}

def send(chat, text, **kwargs):
    return bot("sendMessage", chat_id=chat, text=text, **kwargs)

def valid_user(user):
    uid = user.get("id") if isinstance(user, dict) else None
    return uid if type(uid) is int and 0 < uid < 2**63 else None

def menu(chat, uid):
    st = status("tg:"+str(uid))
    if st.get("creator"):
        send(chat,"NEX Creator · Premium навсегда, бесплатно. Все функции Premium активны. /paysupport")
        return
    expiry = st["expires"][:10] if st["active"] else "нет"
    if not sales_enabled():
        send(chat,"NEX Chess Premium\n"+FEATURES+"\nАктивен до (UTC): "+expiry+"\nПродажи пока закрыты. /paysupport")
        return
    buttons = [[{"text":str(d)+" дн. · "+str(n)+" ⭐", "callback_data":"nex-premium:"+str(d)}] for d,n in PLANS.items()]
    send(chat, "NEX Chess Premium\n"+FEATURES+"\nАктивен до (UTC): "+expiry+
         "\nНовая покупка продлевает срок. Оплата только Stars. Поддержка: /paysupport.",
         reply_markup={"inline_keyboard":buttons})

def invoice(chat, uid, days):
    if not sales_enabled():
        send(chat,"Продажи пока закрыты. /paysupport")
        return
    player = "tg:"+str(uid)
    if player==OWNER:
        send(chat,"NEX Creator: Premium уже активен навсегда.")
        return
    if blocked(player):
        send(chat, "Аккаунт ограничен. /paysupport")
        return
    order = PremiumOrder.objects.create(player=player, days=days, stars=PLANS[days])
    bot("sendInvoice", chat_id=chat, title="NEX Chess Premium · "+str(days)+" дней",
        description=FEATURES, payload="nex:"+str(order.pk), currency="XTR",
        prices=[{"label":"Premium "+str(days)+" дней", "amount":order.stars}],
        start_parameter="nex-premium")

def order_id(payload):
    if not isinstance(payload,str) or not payload.startswith("nex:"):
        raise ValueError("Invalid payload")
    return uuid.UUID(payload[4:])

def verify_checkout(data):
    uid = valid_user(data.get("from"))
    if not sales_enabled() or not uid or "tg:"+str(uid)==OWNER or data.get("currency") != "XTR":
        return False
    key = order_id(data.get("invoice_payload"))
    with transaction.atomic():
        row = PremiumOrder.objects.select_for_update().filter(pk=key).first()
        if not row or row.paid_at or row.refunded_at or row.player != "tg:"+str(uid) or row.stars != data.get("total_amount") or not row.stars:
            return False
        if blocked(row.player) or row.created < timezone.now()-timedelta(days=1):
            return False
        qid = data.get("id")
        if not isinstance(qid,str) or len(qid)>255 or not qid:
            return False
        if row.checkout_id and row.checkout_id != qid:
            return False
        row.checkout_id = qid
        row.save(update_fields=["checkout_id"])
        return True

def record_payment(uid, data):
    # Telegram may retry the same success update; unique charge + locked order prevent double credit.
    key = order_id(data.get("invoice_payload"))
    charge = data.get("telegram_payment_charge_id")
    if not isinstance(charge,str) or not charge or len(charge)>255:
        raise ValueError("Invalid charge")
    with transaction.atomic():
        row = PremiumOrder.objects.select_for_update().get(pk=key)
        if row.player != "tg:"+str(uid) or data.get("currency") != "XTR" or row.stars != data.get("total_amount") or not row.stars:
            raise ValueError("Invalid payment")
        if row.paid_at:
            if row.charge != charge:
                raise ValueError("Unexpected second charge")
            return row, False
        if not row.checkout_id:
            raise ValueError("No checkout")
        row.charge = charge
        row.paid_at = timezone.now()
        row.save(update_fields=["charge","paid_at"])
        return row, True

def record_refund(uid, data):
    charge = data.get("telegram_payment_charge_id")
    if not charge or data.get("currency") != "XTR":
        return
    with transaction.atomic():
        row = PremiumOrder.objects.select_for_update().filter(player="tg:"+str(uid),charge=charge,paid_at__isnull=False).first()
        if row and row.stars == data.get("total_amount") and not row.refunded_at:
            row.refunded_at = timezone.now()
            row.save(update_fields=["refunded_at"])

def refund(owner_chat, order_key):
    # Only the bot owner can invoke this, with an explicit CONFIRM.
    row = PremiumOrder.objects.filter(pk=uuid.UUID(order_key), stars__gt=0, paid_at__isnull=False, refunded_at__isnull=True).first()
    if not row or not row.charge:
        send(owner_chat,"Оплаченный заказ не найден.")
        return
    bot("refundStarPayment", user_id=int(row.player[3:]), telegram_payment_charge_id=row.charge)
    with transaction.atomic():
        row = PremiumOrder.objects.select_for_update().get(pk=row.pk)
        if not row.refunded_at:
            row.refunded_at=timezone.now()
            row.save(update_fields=["refunded_at"])
        AdminAudit.objects.create(actor=OWNER, action="premium-refund", target=str(row.pk),
                                  reason="Confirmed in private bot chat", details={"stars":row.stars})
    send(owner_chat,"Возврат выполнен: "+str(row.stars)+" ⭐")

def process(update):
    q = update.get("pre_checkout_query")
    if isinstance(q,dict):
        try:
            ok = verify_checkout(q)
        except (ValueError,TypeError):
            ok = False
        data={"pre_checkout_query_id":q["id"],"ok":ok}
        if not ok:
            data["error_message"]="Счёт недействителен. Откройте /premium и создайте новый."
        bot("answerPreCheckoutQuery", **data)
        return
    callback=update.get("callback_query")
    if isinstance(callback,dict):
        uid=valid_user(callback.get("from"))
        msg=callback.get("message") or {}
        chat=msg.get("chat") or {}
        value=callback.get("data","")
        if uid and chat.get("type")=="private" and chat.get("id")==uid and isinstance(value,str) and value.startswith("nex-premium:"):
            bot("answerCallbackQuery",callback_query_id=callback["id"])
            try:
                days=int(value.split(":")[1])
            except ValueError:
                return
            if days in PLANS:
                invoice(uid,uid,days)
        return
    msg=update.get("message")
    if not isinstance(msg,dict):
        return
    uid=valid_user(msg.get("from"))
    chat=msg.get("chat") or {}
    if not uid or chat.get("type")!="private" or chat.get("id")!=uid:
        return
    if isinstance(msg.get("successful_payment"),dict):
        row, created=record_payment(uid,msg["successful_payment"])
        if created:
            try:
                send(uid,"Premium активирован! Заказ "+str(row.pk)+"\nДействует до "+status(row.player)["expires"][:10]+" (UTC). Откройте игру заново.")
            except TelegramError:
                log.warning("Premium receipt message not sent; entitlement stored")
        return
    if isinstance(msg.get("refunded_payment"),dict):
        record_refund(uid,msg["refunded_payment"])
        return
    text=msg.get("text","")
    if not isinstance(text,str):
        return
    parts=text.strip().split(maxsplit=1)
    if not parts:
        return
    command=parts[0].split("@")[0]
    if command=="/premium":
        menu(uid,uid)
    elif command=="/start":
        url="https://"+os.getenv("RENDER_EXTERNAL_HOSTNAME","nex-chess.onrender.com")
        send(uid,"NEX Chess · Играть бесплатно или открыть /premium.",reply_markup={"inline_keyboard":[[{"text":"Играть","web_app":{"url":url}}]]})
    elif command=="/paysupport":
        send(uid,"По вопросам оплаты отправьте /support и описание проблемы (без паролей или платёжных данных). Укажите ID заказа, если есть.")
    elif command=="/support" and len(parts)>1:
        try:
            send(int(OWNER[3:]),"NEX payment support · TG "+str(uid)+"\n"+parts[1][:1500])
            send(uid,"Запрос отправлен владельцу.")
        except TelegramError:
            send(uid,"Не удалось передать запрос. Попробуйте позже.")
    elif command=="/refund" and "tg:"+str(uid)==OWNER and len(parts)>1:
        args=parts[1].split()
        if len(args)==2 and args[1]=="CONFIRM":
            refund(uid,args[0])
        else:
            send(uid,"Для возврата: /refund UUID CONFIRM")
    elif command=="/reply" and "tg:"+str(uid)==OWNER and len(parts)>1:
        args=parts[1].split(maxsplit=1)
        if len(args)==2 and args[0].isdigit() and 0<int(args[0])<2**63:
            send(int(args[0]),"NEX Support: "+args[1][:1500])

@csrf_exempt
@require_POST
def webhook(request):
    supplied=request.headers.get("X-Telegram-Bot-Api-Secret-Token","")
    if not os.getenv("BOT_TOKEN") or not hmac.compare_digest(supplied.encode("utf-8"),webhook_secret().encode("ascii")):
        return JsonResponse({"error":"Forbidden"},status=403)
    if len(request.body)>512000:
        return JsonResponse({"error":"Too large"},status=413)
    try:
        update=json.loads(request.body)
        if not isinstance(update,dict):
            raise ValueError()
        process(update)
        return JsonResponse({"ok":True})
    except (ValueError, TypeError, KeyError, PremiumOrder.DoesNotExist, IntegrityError):
        log.warning("Invalid or conflicting premium update")
        return JsonResponse({"ok":False},status=400)
    except TelegramError:
        return JsonResponse({"ok":False},status=503)

@require_GET
def account_status(request):
    uid=request.session.get("player","")
    if not uid:
        return JsonResponse({"error":"Sign in first"},status=401)
    result=status(uid)
    result["bot"]=os.getenv("BOT_USERNAME","").lstrip("@")
    result["sales"]=sales_enabled()
    response=JsonResponse(result)
    response["Cache-Control"]="no-store"
    return response
