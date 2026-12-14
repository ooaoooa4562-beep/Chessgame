import uuid
import chess
from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST
from .models import Profile, Friendship, Room
from .views import player, body, err, payload, board, clock, tick

def me(request):
    uid=player(request)
    if not uid:return None
    p,_=Profile.objects.get_or_create(player=uid,defaults={"name":request.session.get("name","Игрок")})
    return p

def public(p, own=False):
    games=Room.objects.filter(Q(white=p.player)|Q(black=p.player)).exclude(mode="local").exclude(result="").exclude(moves=[])
    played=games.count()
    wins=games.filter(Q(white=p.player,result="1-0")|Q(black=p.player,result="0-1")).count()
    draws=games.filter(result="1/2-1/2").count()
    mates=sum(1 for r in games.filter(Q(white=p.player,result="1-0")|Q(black=p.player,result="0-1")) if board(r).is_checkmate())
    friends=Friendship.objects.filter(Q(sender=p)|Q(receiver=p),accepted=True).count()
    learned=len(set(p.lessons))
    achievements=[
      ("first_game","Первый ход","♟","Заверши первую партию",played,1),
      ("first_win","Первая победа","🥉","Выиграй одну партию",wins,1),
      ("five_wins","Победитель","🥈","Выиграй пять партий",wins,5),
      ("ten_wins","Мастер побед","🥇","Выиграй десять партий",wins,10),
      ("first_mate","Шах и мат","👑","Поставь мат сопернику",mates,1),
      ("marathon","Марафонец","🏅","Сыграй двадцать партий",played,20),
      ("friend","Командный игрок","🤝","Добавь друга",friends,1),
      ("student","Ученик","🎓","Пройди все уроки",learned,len(LESSONS)),
    ]
    data={"name":p.name,"played":played,"wins":wins,"draws":draws,"losses":played-wins-draws,"friends":friends,"learned":learned,
      "achievements":[{"id":a,"title":b,"icon":c,"description":d,"progress":min(e,f),"target":f,"unlocked":e>=f} for a,b,c,d,e,f in achievements]}
    if own:data["code"]=str(p.code)
    return data

@require_GET
def profile(request):
    p=me(request)
    if not p:return err("Сначала войдите",401)
    return JsonResponse(public(p,True))

@require_GET
def friends(request):
    p=me(request)
    if not p:return err("Сначала войдите",401)
    rows=Friendship.objects.filter(Q(sender=p)|Q(receiver=p)).select_related("sender","receiver").order_by("-created")
    return JsonResponse({"items":[{"id":r.id,"name":(r.receiver if r.sender_id==p.player else r.sender).name,
      "status":"accepted" if r.accepted else "outgoing" if r.sender_id==p.player else "incoming"} for r in rows]})

@require_GET
def friend_profile(request,pk):
    p=me(request)
    if not p:return err("Сначала войдите",401)
    f=Friendship.objects.filter(Q(sender=p)|Q(receiver=p),pk=pk,accepted=True).select_related("sender","receiver").first()
    if not f:return err("Друг не найден",404)
    return JsonResponse(public(f.receiver if f.sender_id==p.player else f.sender))

@require_POST
def friend_request(request):
    p=me(request)
    if not p:return err("Сначала войдите",401)
    try:code=uuid.UUID(str(body(request).get("code","")))
    except ValueError:return err("Неверный код друга")
    target=Profile.objects.filter(code=code).first()
    if not target or target.player==p.player:return err("Игрок не найден")
    with transaction.atomic():
        list(Profile.objects.select_for_update().filter(pk__in=[p.player,target.player]).order_by("pk"))
        row=Friendship.objects.filter(Q(sender=p,receiver=target)|Q(sender=target,receiver=p)).first()
        if row:return err("Заявка или дружба уже существует",409)
        Friendship.objects.create(sender=p,receiver=target)
    return JsonResponse({"ok":True})

@require_POST
def friend_action(request,pk):
    p=me(request)
    if not p:return err("Сначала войдите",401)
    action=body(request).get("action")
    with transaction.atomic():
        f=Friendship.objects.select_for_update().filter(Q(sender=p)|Q(receiver=p),pk=pk).first()
        if not f:return err("Заявка не найдена",404)
        if action=="accept" and f.receiver_id==p.player and not f.accepted:
            f.accepted=True;f.save(update_fields=["accepted"])
        elif action=="remove":f.delete()
        else:return err("Недопустимое действие",403)
    return JsonResponse({"ok":True})

@require_POST
def draw(request,code):
    uid=player(request)
    if not uid:return err("Сначала войдите",401)
    action=body(request).get("action")
    with transaction.atomic():
        r=Room.objects.select_for_update().filter(pk=code).first()
        if not r or uid not in (r.white,r.black):return err("Нет доступа",404)
        b=board(r);now=timezone.now();tick(r,b,now)
        if r.result or not r.black or r.mode not in ("friend","match"):return err("Ничья по соглашению доступна в активной онлайн-партии",409)
        if action=="offer" and not r.draw_by:r.draw_by=uid
        elif action in ("accept","decline") and r.draw_by and r.draw_by!=uid:
            if action=="accept":
                r.white_ms,r.black_ms=clock(r,b,now);r.result="1/2-1/2"
            r.draw_by=""
        elif action=="cancel" and r.draw_by==uid:r.draw_by=""
        else:return err("Предложение изменилось",409)
        r.save()
        return JsonResponse(payload(r,uid))

@require_POST
def rematch(request,code):
    uid=player(request)
    if not uid:return err("Сначала войдите",401)
    action=body(request).get("action")
    with transaction.atomic():
        r=Room.objects.select_for_update().filter(pk=code).first()
        if not r or uid not in (r.white,r.black):return err("Нет доступа",404)
        if not r.result or not r.black:return err("Сначала завершите партию",409)
        if r.rematch_room:return JsonResponse(payload(r,uid))
        if action=="offer" and r.mode in ("local","bot"):create=True
        elif action=="offer" and not r.rematch_by:r.rematch_by=uid;create=False
        elif action=="accept" and r.rematch_by and r.rematch_by!=uid:create=True
        elif action=="decline" and r.rematch_by and r.rematch_by!=uid:r.rematch_by="";create=False
        elif action=="cancel" and r.rematch_by==uid:r.rematch_by="";create=False
        else:return err("Предложение изменилось",409)
        if create:
            swap=r.mode in ("friend","match")
            new=Room.objects.create(white=r.black if swap else r.white,black=r.white if swap else r.black,
                white_name=r.black_name if swap else r.white_name,black_name=r.white_name if swap else r.black_name,
                mode=r.mode,level=r.level,seconds=r.seconds,white_ms=r.seconds*1000,black_ms=r.seconds*1000,started=timezone.now())
            r.rematch_room=new.id;r.rematch_by=""
        r.save(update_fields=["rematch_by","rematch_room"])
        return JsonResponse(payload(r,uid))

LESSONS=[
 ("pawn","Пешка","Пешка движется прямо, а берёт по диагонали. С начальной клетки можно пройти две.","rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",["e2e4"],"Передвинь пешку e2 на e4."),
 ("knight","Конь","Конь ходит буквой Г и может перепрыгивать фигуры.","rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",["g1f3"],"Выведи коня g1 на f3."),
 ("bishop","Слон","Слон движется по диагоналям.","4k3/8/8/8/8/8/8/2B1K3 w - - 0 1",["c1g5"],"Передвинь слона c1 на g5."),
 ("rook","Ладья","Ладья движется по горизонтали и вертикали.","4k3/8/8/8/8/8/8/R3K3 w - - 0 1",["a1a7"],"Передвинь ладью a1 на a7."),
 ("queen","Ферзь","Ферзь сочетает ходы ладьи и слона.","4k3/8/8/8/8/8/8/3QK3 w - - 0 1",["d1h5"],"Передвинь ферзя d1 на h5."),
 ("king","Король","Король ходит на одну клетку и не может идти под шах.","4k3/8/8/8/8/8/8/4K3 w - - 0 1",["e1e2"],"Передвинь короля e1 на e2."),
 ("capture","Взятие","Пешка может взять чужую фигуру на соседней диагональной клетке.","4k3/8/8/3p4/4P3/8/8/4K3 w - - 0 1",["e4d5"],"Возьми чёрную пешку d5."),
 ("castle","Рокировка","При короткой рокировке король переходит на g1, ладья — на f1.","4k3/8/8/8/8/8/8/4K2R w K - 0 1",["e1g1"],"Сделай короткую рокировку."),
 ("mate","Мат","Мат — шах, от которого нет законного спасения.","7k/5Q2/6K1/8/8/8/8/8 w - - 0 1",["f7g7"],"Поставь мат ходом ферзя на g7."),
]
def lesson_data(row):
    key,title,description,fen,solutions,task=row
    b=chess.Board(fen)
    return {"id":key,"title":title,"description":description,"task":task,"fen":fen,
       "legal":[m.uci() for m in b.legal_moves],"captures":[m.uci() for m in b.legal_moves if b.is_capture(m)]}

@require_GET
def lessons(request):
    p=me(request)
    if not p:return err("Сначала войдите",401)
    return JsonResponse({"items":[{**lesson_data(row),"done":row[0] in p.lessons} for row in LESSONS]})

@require_POST
def lesson_move(request,key):
    p=me(request)
    if not p:return err("Сначала войдите",401)
    row=next((r for r in LESSONS if r[0]==key),None)
    if not row:return err("Урок не найден",404)
    b=chess.Board(row[3])
    try:m=chess.Move.from_uci(body(request).get("move",""))
    except (ValueError,TypeError):return err("Некорректный ход")
    if m not in b.legal_moves:return err("Недопустимый ход")
    if m.uci() not in row[4]:return JsonResponse({"correct":False,"message":"Ход допустим, но попробуй выполнить задание."})
    b.push(m)
    with transaction.atomic():
        p=Profile.objects.select_for_update().get(pk=p.pk)
        if key not in p.lessons:p.lessons=[*p.lessons,key];p.save(update_fields=["lessons"])
    return JsonResponse({"correct":True,"fen":b.fen(),"message":"Отлично! Урок пройден."})
