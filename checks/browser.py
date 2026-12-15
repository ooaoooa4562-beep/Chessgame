"""Full browser flows on a disposable server. Run all or pass individual names."""

import json
import os
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect

from .layout import board_ok, overflow, axe_results
from .session import OUTPUT, ROOT, BROWSER, running

expect.set_options(timeout=8500)


def read(page, path):
    response=page.request.get("/api/"+path)
    assert response.ok,(path,response.status,response.text())
    return response.json()


def click(page,action,root="#app"):
    page.locator(f"{root} [data-act='{action}']:visible").first.click()


def confirm(page):
    click(page,"ok","#dialog")


def nav(page,key):
    if page.locator("#rail").is_visible():
        page.locator(f"#rail [data-nav={key}]").last.click()
    elif key=="profile":
        page.locator("#phone .mini-me").click()
    elif page.locator(f"#dock [data-nav={key}]").is_visible():
        page.locator(f"#dock [data-nav={key}]").click()
    else:
        page.locator('[data-act=more]:visible').first.click()
        page.locator(f"#dialog [data-nav={key}]").click()
    expect(page.locator("body")).to_have_attribute("data-page",key)
    page.locator("#app > :is(.page,.arena)").first.wait_for()


def dialog(page,button):
    click(page,button,"#dialog")


def settings(page):
    page.locator(":is(#phone,#rail) [data-act=settings]:visible").first.click()
    expect(page.locator("#dialog")).to_be_visible()


def settled(page):
    page.wait_for_function("!document.querySelectorAll('.man').length || !document.querySelector('.board').getAnimations({subtree:true}).some(a=>a.playState==='running')")


def square(page,sq):
    return page.locator(f".sq[data-square={sq}]")


def man(page,sq,piece=None):
    return page.locator(f'.man[data-at="{sq}"]'+(f'[data-piece="{piece}"]' if piece else ""))


def pos(page,sq):
    box=square(page,sq).bounding_box()
    return box["x"]+box["width"]/2,box["y"]+box["height"]/2


def move(page,uci,via="click"):
    settled(page)
    start=uci[:2]
    end=uci[2:4]
    if via=="click":
        square(page,start).click()
        square(page,end).click()
    elif via=="tap":
        square(page,start).tap()
        square(page,end).tap()
    else:
        square(page,start).scroll_into_view_if_needed()
        a,b=pos(page,start),pos(page,end)
        if via=="drag":
            page.mouse.move(*a)
            page.mouse.down()
            page.mouse.move(*b,steps=8)
            page.mouse.up()
        elif via=="touch":
            c=page.context.new_cdp_session(page)
            def event(kind,x,y):
                c.send("Input.dispatchTouchEvent",{"type":kind,"touchPoints":[] if kind=="touchEnd" else [{"x":x,"y":y}]})
            event("touchStart",*a)
            for n in range(1,7):
                event("touchMove",a[0]+(b[0]-a[0])*n/6,a[1]+(b[1]-a[1])*n/6)
            event("touchEnd",*b)
            c.detach()
        else:
            raise AssertionError(via)
    if len(uci)>4:
        expect(page.locator("[data-promotion]")).to_have_count(4)
        page.locator("[data-promotion="+uci+"]").click()


def played(page,uci,ply,via="click"):
    move(page,uci,via)
    expect(page.locator("#moves [data-ply]")).to_have_count(ply)
    settled(page)


def room_id(page):
    return parse_qs(urlsplit(page.url).query)["id"][0]


def choose_mode(page,mode):
    button=page.locator(f"#setup [data-mode={mode}]")
    button.click()
    expect(button).to_have_attribute("aria-pressed","true")


def start(page,mode=None):
    if mode: choose_mode(page,mode)
    click(page,"start")
    page.locator(".live-game .board").wait_for()
    expect(page.locator("body")).to_have_attribute("data-page","game")
    return room_id(page)


def snapshot(page):
    return read(page,"room/"+room_id(page))


def room_ready(page):
    page.locator("#game-status h2").wait_for()
    expect(page.locator("[data-act=resign]")).to_be_visible()


def resign(page):
    click(page,"resign")
    confirm(page)
    expect(page.locator("#game-status")).to_contain_text("Сдача")


def duel(s,base,**options):
    a=s.page(base,"Алиса")
    b=s.page(base+1,"Борис",width=390,height=844,touch=True,**options)
    code=start(a,"match")
    expect(a.locator("[data-act=cancel]")).to_be_visible()
    other=start(b,"match")
    assert code==other
    for p in (a,b):room_ready(p)
    return a,b


def appearance(s):
    p=s.page(width=320,height=568,touch=True)
    board_ok(p,32)
    click(p,"practice")
    dialog(p,"close")
    settings(p)
    for key in ("blue","wood","slate","green"):
        p.locator(f"[data-value={key}]").click()
        expect(p.locator("html")).to_have_attribute("data-palette",key)
    p.locator("[data-value=light]").click()
    p.locator("[data-value=modern]").click()
    for key in ("animation","sound","premove","coords"):
        p.locator(f"#dialog input[name={key}]").uncheck()
    dialog(p,"close")
    p.reload()
    expect(p.locator("html")).to_have_attribute("data-theme","light")
    expect(p.locator("html")).to_have_attribute("data-pieces","modern")
    expect(p.locator("html")).to_have_attribute("data-animation","false")
    expect(p.locator(".coord").first).to_be_hidden()
    board_ok(p,32)
    p.set_viewport_size({"width":667,"height":375})
    nav(p,"tournaments")
    p.locator("[data-act=create]").wait_for()
    nav(p,"home")
    p.set_viewport_size({"width":320,"height":568})
    click(p,"custom")
    f=p.locator("#custom")
    f.locator("[name=minutes]").fill("1")
    f.locator("[name=seconds]").fill("12")
    f.locator("[name=inc]").fill("1")
    f.locator("button").click()
    expect(p.locator(".compact-time")).to_contain_text("72 с")
    choose_mode(p,"local")
    p.locator('[name="chess960"]').check()
    start(p)
    room_ready(p)
    data=snapshot(p)
    assert data["chess960"] and data["seconds"]==72 and data["increment"]==1
    board_ok(p,32)
    played(p,"e2e4",1,"touch" if BROWSER=="chromium" else "tap")
    assert snapshot(p)["white_ms"]>64000
    click(p,"flip")
    assert square(p,"h1").evaluate("el=>el===el.parentNode.firstElementChild")
    click(p,"sound")
    click(p,"resign")
    dialog(p,"close")
    resign(p)
    click(p,"back","#phone")
    click(p,"custom")
    p.locator('#dialog [data-seconds="0"]').click()
    p.locator('[name="chess960"]').uncheck()
    start(p,"local")
    assert snapshot(p)["seconds"]==0
    expect(p.locator(".clock .digits").first).to_have_text("∞")
    assert not overflow(p)["overflow"],overflow(p)
    resign(p)


def local_chess(s):
    p=s.page()
    code=start(p,"local")
    room_ready(p)
    board_ok(p,32)
    for edge in [(0,0),(1340,0),(1340,844),(0,844)]:
        p.mouse.move(*pos(p,"g1"))
        p.mouse.down()
        p.mouse.move(*edge,steps=4)
        board_ok(p,32)
        p.mouse.up()
    expect(man(p,"g1","N")).to_be_visible()
    p.screenshot(path=OUTPUT/"local.png")
    square(p,"e2").focus()
    p.keyboard.press("Enter")
    expect(p.locator(".sq.selected")).to_have_count(1)
    expect(p.locator(".sq.target")).to_have_count(2)
    p.keyboard.press("ArrowUp")
    p.keyboard.press("ArrowUp")
    p.keyboard.press("Enter")
    expect(man(p,"e4","P")).to_be_visible()
    expect(p.locator(".sq.last")).to_have_count(2)
    settled(p)
    played(p,"d7d5",2,"drag")
    square(p,"e4").click()
    expect(square(p,"d5")).to_have_class(__import__("re").compile("capture"))
    square(p,"d5").click()
    expect(man(p,"d5","P")).to_be_visible()
    expect(p.locator(".captured")).to_contain_text("+1")
    board_ok(p,31)
    settled(p)
    played(p,"d8d5",4)
    played(p,"b1c3",5)
    played(p,"d5e5",6)
    expect(square(p,"e1")).to_have_class(__import__("re").compile("checked"))
    p.locator("[data-seek=first]").click()
    board_ok(p,32)
    p.locator("[data-seek=next]").click()
    expect(man(p,"e4","P")).to_be_visible()
    p.locator("[data-seek=last]").click()
    p.locator("[data-seek=prev]").click()
    click(p,"return")
    resign(p)
    assert snapshot(p)["result"]=="0-1"
    with p.expect_download() as download:
        p.locator("a[download]").click()
    assert "Qe5+" in download.value.path().read_text()
    click(p,"rematch-offer")
    p.wait_for_url(lambda url:code not in url)
    room_ready(p)
    for i,uci in enumerate(["e2e4","a7a6","e4e5","d7d5","e5d6"],1):played(p,uci,i)
    expect(man(p,"d5")).to_have_count(0)
    board_ok(p,31)
    resign(p)
    nav(p,"history")
    p.locator("select[name=pool]").select_option("blitz")
    p.locator(f'[data-id="{code}"]').click()
    expect(p.locator("#moves [data-ply]")).to_have_count(6)
    p.locator("#moves [data-ply='3']").click()
    expect(man(p,"d5","P")).to_be_visible()
    assert room_id(p)==code
    click(p,"analyse")
    p.locator(".review").wait_for()
    p.locator('[data-seek=last]').click()
    expect(man(p,"e5","q")).to_be_visible()

def run():
    plans=[globals()[k] for k in sys.argv[1:]] if len(sys.argv)>1 else SCENARIOS
    failed=[]
    with running() as session:
        for scenario in plans:
            name=scenario.__name__
            print("START",name,flush=True)
            errors=len(session.errors)
            try:
                scenario(session)
                assert len(session.errors)==errors,session.errors[errors:]
                print("PASS",name,flush=True)
            except Exception:
                import traceback
                traceback.print_exc()
                try:session.capture(name)
                except Exception as ex:print("capture failed",ex)
                failed.append(name)
            finally:
                session.cleanup()
        assert not failed,failed
        print("Passed",len(plans),"browser scenarios with",len(session.sockets),"WebSockets",flush=True)


def multiplayer(s):
    a,b=duel(s,21000)
    code=room_id(a)
    assert a.evaluate("window.Telegram.WebApp.isFullscreen")
    assert snapshot(a)["rated"] and snapshot(b)["color"]=="black"
    # Queue a reply while the opponent is still thinking. A valid premove is
    # executed once, after the client receives a new, legal server revision.
    move(b,"c7c5","tap")
    expect(b.locator(".queue-info")).to_be_visible()
    click(b,"clear")
    expect(b.locator(".queue-info")).to_be_hidden()
    move(b,"e7e5","tap")
    expect(b.locator(".sq.queued")).to_have_count(2)
    move(a,"e2e4","drag")
    for page in [a,b]:
        expect(page.locator("#moves [data-ply]")).to_have_count(2)
        expect(man(page,"e5","p")).to_be_visible()
        assert snapshot(page)["moves"]==["e4","e5"]
        board_ok(page,32)
    b.context.set_offline(True)
    expect(b.locator("#network")).to_contain_text("Нет сети")
    played(a,"g1f3",3)
    b.context.set_offline(False)
    expect(b.locator("#moves [data-ply]")).to_have_count(3)
    b.locator("#network .live").wait_for()
    # Relaunch in a new Telegram webview with no cookies or local storage.
    b.context.close()
    b=s.page(21001,"Борис",width=390,height=844,touch=True)
    room_ready(b)
    assert room_id(b)==code
    played(b,"b8c6",4,"tap")
    expect(a.locator("#moves [data-ply]")).to_have_count(4)
    click(a,"draw-offer")
    click(b,"draw-decline")
    expect(a.locator("[data-act=draw-offer]")).to_be_visible()
    click(a,"draw-offer")
    click(a,"draw-cancel")
    click(b,"draw-offer")
    click(a,"draw-accept")
    for page in [a,b]:
        expect(page.locator("#game-status")).to_contain_text("Ничья")
        assert snapshot(page)["result"]=="1/2-1/2"
        assert len(read(page,"profile")["changes"])==1
    click(a,"rematch-offer")
    click(b,"rematch-decline")
    click(a,"rematch-offer")
    click(a,"rematch-cancel")
    click(b,"rematch-offer")
    click(a,"rematch-accept")
    for page in [a,b]:
        page.wait_for_url(lambda url:code not in url)
        room_ready(page)
        assert not snapshot(page)["rated"]
    assert room_id(a)==room_id(b) and snapshot(a)["color"]=="black"
    played(b,"d2d4",1,"tap")
    resign(a)
    expect(b.locator("#game-status")).to_contain_text("Сдача")
    assert len(read(b,"profile")["changes"])==1
    assert len([w for w in s.sockets if code in w])>=3
    click(b,"report")
    b.locator("#report [name=reason]").select_option("fair_play")
    b.locator("#report [name=details]").fill("Проверка формы в тестовой партии")
    b.locator("#report button").click()
    expect(b.locator("#toasts")).to_contain_text("Жалоба принята")
    nav(a,"profile")
    expect(a.locator(".plot-track")).to_be_visible()
    a.locator(".plot-track").focus()
    a.keyboard.press("Home")
    expect(a.locator(".chart-value")).to_contain_text("До первой партии")
    a.keyboard.press("End")
    expect(a.locator(".chart-value")).to_contain_text("Elo")
    a.locator('[data-medal=earned]').click()
    expect(a.locator(".award.earned").first).to_be_visible()
    a.locator('[data-pool=rapid]').click()
    expect(a.locator("#growth")).to_have_count(0)
    a.locator('[data-pool=blitz]').click()
    a.locator("#ratings summary").click()
    a.locator(f'#ratings [data-id="{code}"]').click()
    expect(a.locator("#game-status")).to_contain_text("Ничья")
    nav(a,"leaders")
    expect(a.locator(".person-row.me")).to_have_count(1)
    a.locator("[data-scope=friends]").click()
    expect(a.locator(".person-row")).to_have_count(1)
    a.locator("[data-pool=bullet]").click()
    expect(a.locator("#app .empty")).to_be_visible()


def fallback(s):
    a,b=duel(s,22000,http_only=True)
    expect(b.locator("#network")).to_contain_text("HTTP")
    if BROWSER=="chromium":
        slow=b.context.new_cdp_session(b)
        slow.send("Network.enable")
        slow.send("Network.emulateNetworkConditions",{"offline":False,"latency":400,"downloadThroughput":75000,"uploadThroughput":30000})
    played(a,"d2d4",1)
    expect(man(b,"d4","P")).to_be_visible()
    played(b,"d7d5",2,"tap")
    expect(man(a,"d5","p")).to_be_visible()
    assert snapshot(a)["fen"]==snapshot(b)["fen"]
    resign(b)
    expect(a.locator("#game-status")).to_contain_text("Сдача")
    change=read(a,"profile")["changes"][0]
    assert change["after"]>change["before"]==800
    assert len(read(b,"profile")["changes"])==1
    assert read(a,"profile")["wins"]==1
    nav(a,"profile")
    expect(a.locator(".chart-value")).to_contain_text("+")


def computer(s):
    p=s.page()
    choose_mode(p,"bot")
    assert p.locator("select[name=level] option").count()>=5
    p.locator("select[name=level]").select_option("1")
    start(p)
    move(p,"e2e4")
    expect(p.locator("#moves [data-ply]")).to_have_count(2,timeout=20000)
    state=snapshot(p)
    assert state["moves"][0]=="e4" and state["level"]==1 and not state["rated"]
    board_ok(p)
    resign(p)
    nav(p,"home")
    move(p,"g1f3")
    dialog(p,"local")
    room_ready(p)
    expect(man(p,"f3","N")).to_be_visible()
    resign(p)


def training(s):
    p=s.page(23001,width=390,height=844,touch=True)
    nav(p,"academy")
    expect(p.locator("#curriculum .list-line")).to_have_count(34)
    p.locator('[data-level="3"]').click()
    p.locator('[data-id="knight_promote"]').click()
    move(p,"e7e8n","tap")
    expect(p.locator("#feedback")).to_contain_text("Урок пройден")
    expect(man(p,"e8","N")).to_be_visible()
    click(p,"reset")
    expect(man(p,"e7","P")).to_be_visible()
    p.locator('#app [data-nav=academy][data-id=""]').click()
    p.locator('[data-id="pawn"]').click()
    move(p,"d2d3","tap")
    expect(p.locator("#feedback")).to_contain_text("Ход d3 допустим")
    expect(man(p,"d2","P")).to_be_visible()
    move(p,"e2e4","tap")
    p.locator('#next').click()
    expect(p.locator(".task-panel h1")).to_have_text("Конь")
    nav(p,"academy")
    p.locator('[data-id="castle"]').click()
    move(p,"e1g1")
    expect(man(p,"g1","K")).to_be_visible()
    expect(man(p,"f1","R")).to_be_visible()
    expect(p.locator("#feedback")).to_contain_text("Урок пройден")
    nav(p,"puzzles")
    expect(p.locator(".task-id")).to_have_count(130)
    p.locator('[data-level="three"]').click()
    expect(p.locator(".task-id")).to_have_count(30)
    key=p.locator(".task-id").first.get_attribute("data-id")
    p.locator(".task-id").first.click()
    data=read(p,"puzzles/"+key)
    puzzles=json.loads((ROOT/"game"/"data"/"puzzles.json").read_text())
    line=next(t["line"] for t in puzzles if t["fen"]==data["fen"])
    wrong=next(m for m in data["legal"] if m!=line[0])
    move(p,wrong,"tap")
    expect(p.locator("#feedback.incorrect")).to_be_visible()
    click(p,"hint")
    expect(p.locator(".sq.hint")).to_have_attribute("data-square",line[0][:2])
    square(p,line[0][:2]).tap()
    move(p,line[0],"tap")
    expect(p.locator("#feedback.positive")).to_be_visible()
    settled(p)
    p.reload()
    expect(p.locator("#remaining progress")).to_have_attribute("value","1")
    assert read(p,"puzzles/"+key)["ply"]==2
    for i in (2,4):
        move(p,line[i],"tap")
        expect(p.locator("#remaining progress")).to_have_attribute("value",str(i//2+1))
    expect(p.locator("#feedback")).to_contain_text("Задача решена")
    settled(p)
    assert read(p,"profile")["solved"]==1
    assert read(p,"profile")["learned"]==3
    click(p,"next")
    p.wait_for_url(lambda u:key not in u)
    click(p,"reset")
    nav(p,"home")
    p.locator(".daily").click()
    p.locator("#remaining").wait_for()
    assert room_id(p)=="daily"
    board_ok(p)


def save_profile(page,handle,visibility="public",online=True):
    nav(page,"profile")
    click(page,"edit")
    d=page.locator("#privacy")
    d.locator("[name=handle]").fill(handle)
    d.locator("[name=visibility]").select_option(visibility)
    d.locator("[name=show_online]").set_checked(online)
    d.locator("[type=submit]").click()
    expect(page.locator("#dialog")).to_be_hidden()
    expect(page.locator(".profile-summary")).to_contain_text("@"+handle)


def add(page,handle):
    click(page,"add")
    page.locator('#send-request [name=person]').fill(handle)
    page.locator('#send-request [type=submit]').click()
    expect(page.locator("#dialog")).to_be_hidden()


def make_friends(a,b,name):
    save_profile(a,name+"a")
    save_profile(b,name+"b",online=False)
    nav(b,"friends")
    nav(a,"friends")
    add(a,"@"+name+"b")
    a.locator('[data-friends=outgoing]').click()
    expect(a.locator("#people")).to_contain_text("@"+name+"b")
    b.locator('[data-friends=incoming]').click()
    click(b,"accept")
    expect(b.locator('#people [data-act=invite]')).to_be_visible()
    a.locator('[data-friends=accepted]').click()
    expect(a.locator('#people [data-act=invite]')).to_be_visible()
    assert read(a,"friends")["items"][0]["online"] is None


def social(s):
    a=s.page(24001,"Мария")
    b=s.page(24002,"Павел",width=360,height=670,touch=True)
    c=s.page(24003,"Наблюдатель")
    make_friends(a,b,"friend")
    a.locator('#people [data-nav=profile]').click()
    expect(a.locator(".profile-summary")).to_contain_text("@friendb")
    click(a,"invite")
    expect(a.locator("#setup")).to_contain_text("@friendb")
    code=start(a)
    click(b,"join")
    room_ready(a)
    room_ready(b)
    assert room_id(b)==code
    nav(c,"live")
    c.locator(f'[data-id="{code}"]').click()
    c.locator(".live-game").wait_for()
    assert snapshot(c)["color"]=="spectator"
    expect(c.locator('[data-act=resign]')).to_have_count(0)
    played(a,"g1f3",1)
    expect(man(c,"f3","N")).to_be_visible()
    # A watcher loses access on the next event when a participant revokes it.
    save_profile(a,"frienda","private")
    played(b,"g8f6",2,"tap")
    expect(c.locator("#setup")).to_be_visible()
    assert c.request.get("/api/room/"+code).status==404
    nav(a,"home")
    a.locator(".resume").click()
    room_ready(a)
    resign(a)
    nav(a,"friends")
    click(a,"manage")
    dialog(a,"block")
    confirm(a)
    expect(a.locator(".person-row")).to_have_count(0)
    click(a,"blocked")
    a.locator("#dialog [data-unblock=friendb]").click()
    expect(a.locator("#dialog")).to_be_hidden()
    expect(a.locator("#toasts")).to_contain_text("Блокировка снята")
    assert not read(a,"friends")["blocked"]
    add(a,read(b,"profile")["code"])
    a.locator('[data-friends=outgoing]').click()
    click(a,"manage")
    dialog(a,"remove")
    confirm(a)
    expect(a.locator("#people .person-row")).to_have_count(0)
    assert not read(b,"friends")["items"]
    earned=[m["id"] for m in read(a,"profile")["achievements"] if m["unlocked"]]
    assert "friend" in earned


SCENARIOS = [appearance, local_chess, multiplayer, fallback, computer, training, social]
if __name__ == "__main__":
    run()
