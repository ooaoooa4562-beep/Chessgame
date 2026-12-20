"""Browser regression against real ASGI, DB, Stockfish and isolated identities."""

from time import sleep
from .session import running, OUTPUT


def center(page, sq):
    b = page.locator(f"#board .sq[data-square={sq}]").bounding_box()
    return (b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)


def moves(p, *line):
    n = p.evaluate("state.moves.length")
    for move in line:
        for square in (move[:2], move[2:]):
            (
                p.touchscreen.tap
                if p.evaluate("navigator.maxTouchPoints")
                else p.mouse.click
            )(*center(p, square))
        n += 1
        p.wait_for_function(f"!busy && state.moves.length==={n}")


def shot(p, key):
    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth"), key
    p.screenshot(path=OUTPUT / (key + ".png"))


def mobile(s):
    p = s.page(width=360, height=740, touch=True)
    p.click("[data-mode=local]")
    p.wait_for_selector("#board .sq")
    assert p.evaluate("""() => {
    const all=[...document.querySelectorAll('#board .sq')].map(el=>el.getBoundingClientRect());
    return all.length===64&&all.every(b=>Math.abs(b.width-b.height)<1 && Math.abs(b.width-all[0].width)<1)
    }""")
    shot(p, "mobile")
    c = p.context.new_cdp_session(p)

    def drag(a, b):
        for event, sq in [("touchStart", a), ("touchMove", b), ("touchEnd", b)]:
            x, y = center(p, sq)
            c.send(
                "Input.dispatchTouchEvent",
                {
                    "type": event,
                    "touchPoints": [] if event == "touchEnd" else [{"x": x, "y": y}],
                },
            )
            if event == "touchMove":
                p.wait_for_timeout(50)
                assert p.evaluate("!!drag")

    drag("f2", "f5")
    p.wait_for_timeout(300)
    assert p.evaluate("!drag && !state.moves.length")
    drag("f2", "f3")
    p.wait_for_function("state.moves.length===1&&!busy")
    moves(p, "e7e5", "g2g4")
    p.evaluate("""() => {
        window.shown=[]; window.times=[];
        new MutationObserver(()=>{if($('resultDialog').open)shown.push([...pieceNodes.values()].filter(i=>i.anim||i.timer).length)})
        .observe($('resultDialog'),{attributes:true,attributeFilter:['open']});
        requestAnimationFrame(function sample(t){times.push(t);if(!shown.length)requestAnimationFrame(sample)})
    }""")
    moves(p, "d8h4")
    p.wait_for_selector("#resultDialog[open]")
    assert p.evaluate(
        "shown.length===1 && shown[0]===0 && state.ending==='checkmate' && $('outcome').innerText==='Победа'"
    )
    print(
        "Final move through dialog, rAF samples and interval ms",
        p.evaluate("[times.length,Math.round(times.at(-1)-times[0])]"),
    )
    p.wait_for_timeout(480)
    shot(p, "checkmate")
    with p.expect_download() as dl:
        p.click("#resultSave")
    assert "Qh4#" in dl.value.path().read_text()
    p.click("#resultAnalysis")
    p.click("#reviewNext")
    p.click("#analyzeMove")
    p.wait_for_function("analyses.has(1)")
    assert p.locator("#analysisChart circle").count() == 1
    p.click("#deepAnalyze")
    p.wait_for_function("analyses.get(1)?.deep && comparing && !analysisBusy")
    assert p.locator("#reviewBoard .arrows path").count()
    p.click("#compareMove")
    assert not p.evaluate("comparing")
    p.click("#reviewAuto")
    p.wait_for_function("reviewIndex===4")
    p.click("#reviewX")
    p.evaluate("async()=>accept(await api('room/'+state.id))")
    p.wait_for_timeout(350)
    assert p.evaluate("shown.length===1")
    p.click("#negotiation button")
    p.click("#questionYes")
    p.wait_for_function("!busy && !state.result && !state.moves.length")
    p.click("#resign")
    p.click("#questionYes")
    p.wait_for_selector("#resultDialog[open]")
    p.click("#resultHome")
    p.click("#openProfile")
    p.wait_for_selector("#profileBody .metric")
    shot(p, "profile")
    p.click("[data-tab=learn]")
    p.click("#rush3")
    p.wait_for_function("run && !run.finished")
    assert not p.is_visible("#lessonHint")
    p.reload()
    p.wait_for_function("authReady")
    p.click("[data-tab=learn]")
    p.wait_for_function("run && !run.finished && activeLesson?.challenge")
    p.click("#endRun")
    p.wait_for_function("run?.finished || !run")
    p.context.close()
    print(
        "Touch, illegal drop, checkmate, PGN, Stockfish, replay, rematch, profile, Rush OK"
    )


def online(s):
    a = s.page(1001, "Анна")
    b = s.page(1002, "Бек", width=320, height=568, http_only=True)
    for p in (a, b):
        p.click("[data-mode=match]")
        p.wait_for_function("!busy && !!state")
    for p in (a, b):
        p.wait_for_function("!state.waiting")
    a.wait_for_function("socket?.readyState===1")
    shot(a, "desktop")
    shot(b, "compact")
    assert b.evaluate(
        "$('bottomClock').getBoundingClientRect().bottom<=document.querySelector('nav').getBoundingClientRect().top"
    )
    a.check("#allowWatch")
    a.wait_for_function("state.watch_allowed && !busy")
    spectator = s.page(width=768, height=1024)
    spectator.click("[data-tab=watch]")
    spectator.wait_for_selector("#watchList p")
    b.check("#allowWatch")
    b.wait_for_function("state.watch_public && !busy")
    spectator.click("#refreshWatch")
    spectator.click("#watchList button")
    spectator.wait_for_selector("#watchBoard .sq")
    assert spectator.locator("#watchBoard button").count() == 0
    spectator.context.close()
    b.evaluate("window.scrollTo(0,0)")
    a.mouse.move(*center(a, "e2"))
    a.mouse.down()
    a.mouse.move(*center(a, "e4"), steps=8)
    a.mouse.up()
    b.wait_for_function("state.moves.length===1")
    a.evaluate("socket.close()")
    moves(b, "e7e5")
    a.wait_for_function("socket?.readyState===1 && state.moves.length===2")
    b.reload()
    b.wait_for_selector("#resumeGame")
    assert b.evaluate("tab==='home' && !state && $('game').hidden")
    b.click("#resumeGame")
    b.wait_for_function("state?.moves.length===2 && !busy")
    a.click("#negotiation button")
    a.click("#questionYes")
    b.wait_for_function("state.draw_offer==='incoming'")
    b.locator("#negotiation button").first.click()
    b.click("#questionYes")
    for p in (a, b):
        p.wait_for_selector("#resultDialog[data-kind=draw][open]")
    a.click("#resultRematch")
    a.click("#questionYes")
    b.wait_for_function("state.rematch_offer==='incoming'")
    b.click("#resultRematch")
    b.click("#questionYes")
    for p in (a, b):
        p.wait_for_function("!busy && !state.result && !state.waiting")
    assert a.evaluate("state.id") == b.evaluate("state.id")
    a.click("#resign")
    a.click("#questionYes")
    a.wait_for_selector("#resultDialog[data-kind=loss][open]")
    b.wait_for_selector("#resultDialog[data-kind=win][open]")
    a.context.close()
    b.context.close()
    print(
        "Mouse, two players, WebSocket, reconnect, HTTP fallback, reload, agreement, rematch and resignation OK"
    )


def rated(s):
    a = s.page(301, "Leo", width=390, height=844, touch=True)
    b = s.page(302, "Noor", width=390, height=844, touch=True)
    for p in (a, b):
        p.click("#openProfile")
        p.wait_for_selector("#profileBody input[readonly]")
    b.fill("#friendCode", a.input_value("#profileBody input[readonly]"))
    b.click("#addFriend")
    b.wait_for_selector(".friendcard")
    a.click("[data-tab=profile]")
    a.locator(".friendcard button").first.click()
    a.wait_for_function("!busy && $('friendList').innerText.includes('Профиль')")
    a.locator(".friendcard button").first.click()
    a.wait_for_selector("#friendDialog[open]")
    assert "Noor" in a.inner_text("#friendView")
    a.click("#friendDialog button")
    for p in (a, b):
        p.click("[data-tab=home]")
        p.click("#moreTime")
        p.fill("#increment", "2")
        p.check("#rated")
        p.click("[data-mode=match]")
        p.wait_for_function("!!state && !busy")
    a.wait_for_function("state.rated && state.can_move")
    assert not a.is_visible("#allowWatch")
    for sq in ("e7", "e5"):
        b.touchscreen.tap(*center(b, sq))
    b.wait_for_function("premove==='e7e5'")
    for sq in ("e2", "e4"):
        a.touchscreen.tap(*center(a, sq))
    for p in (a, b):
        p.wait_for_function("!busy && state.moves.length===2")
    b.click("#resign")
    b.click("#questionYes")
    a.wait_for_selector("#resultDialog[open]")
    assert a.evaluate("state.people.white.delta===16 && state.people.black.delta===-16")
    assert "+16" in a.inner_text("#duo")
    shot(a, "rated-win")
    a.click("#resultHome")
    a.click("#leagueLink")
    a.wait_for_selector("#ratingBody svg")
    assert "816" in a.inner_text("#ratingBody")
    a.context.close()
    b.context.close()
    print(
        "Friend request, profile, rated search, premove, increment, Elo and rating graph OK"
    )


def owner(s):
    p = s.page(8261666607)
    p.click("#openProfile")
    p.click("#adminOpen")
    p.wait_for_selector("#adminTable table, #adminTable tr")
    shot(p, "admin")
    p.select_option("#adminGroup", "audit")
    p.wait_for_function("$('adminReport').value==='audit'")
    p.fill("#adminSearch", "auto")
    p.click("#adminLoad")
    with p.expect_download() as evt:
        p.click("#adminExport")
    assert evt.value.suggested_filename.endswith(".csv")
    p.select_option("#adminGroup", "people")
    p.click("#autoStart")
    p.wait_for_function("state?.mode==='demo' && state.moves.length>=2")
    p.click("#autoPause")
    assert p.evaluate("!autoRunning && !state.rated")
    p.context.close()
    print("Owner reports and isolated autoplay OK")


def special(s):
    p = s.page(175, name="Test", width=412, height=880, touch=True)
    p.evaluate("savePref('theme','dark');updatePrefs()")
    p.click("#settingsOpen")
    for button in [
        "themeToggle",
        "soundToggle",
        "boardTheme button:nth-child(2)",
        "fullScreen",
    ]:
        p.click("#" + button)
    assert p.evaluate(
        "tg.isFullscreen && document.body.classList.contains('light-theme')"
    )
    p.click("#settingsClose")
    p.click("#moreTime")
    assert p.is_visible("#increment")
    p.click("#moreTime")
    p.click("#boardExpand")
    p.click("#homeBoard [aria-label=e2]")
    p.click("#homeBoard [aria-label=e4]")
    p.click("#quickLocal")
    p.wait_for_function("!busy && state.moves.length===1")
    p.click("#focusGame")
    assert not p.is_visible("nav")
    p.click("#focusGame")
    moves(p, "e7e5", "g1f3", "b8c6", "f1c4", "f8c5", "e1g1")
    assert p.evaluate(
        "state.frames.at(-1).paths.length===2 && pieceNodes.get('f1').p==='R'"
    )
    p.click("#flip")
    shot(p, "castle-light")
    p.click("#resign")
    p.click("#questionYes")
    p.click("#resultNew")
    p.wait_for_function("!busy && state.moves.length===0")
    moves(p, "a2a4", "h7h5", "a4a5", "h5h4", "a5a6", "h4h3", "a6b7", "h3g2")
    for square in ("b7", "a8"):
        p.touchscreen.tap(*center(p, square))
    p.wait_for_selector("#promote[open]")
    assert p.locator("#promotionOptions button").count() == 4
    p.locator("#promotionOptions button").last.click()
    p.wait_for_function("!busy && state.moves.length===9")
    assert p.evaluate("pieceNodes.get('a8').p==='N'")
    p.click("#leave")
    p.click("#questionYes")
    p.click("#resumeGame")
    p.wait_for_function("tab==='game' && !busy")
    p.click("#resign")
    p.click("#questionYes")
    p.click("#resultClose")
    p.click("[data-tab=home]")
    p.click("[data-mode=bot]")
    p.wait_for_function("state.mode==='bot'&&!busy")

    def delay(route):
        sleep(0.35)
        route.continue_()

    p.route("**/move", delay)
    for sq in ("d2", "d4"):
        p.touchscreen.tap(*center(p, sq))
    p.wait_for_function("busy && preview?.move==='d2d4'")
    assert p.evaluate("pieceNodes.has('d4')")
    p.wait_for_function("!busy && state.moves.length===2")
    p.wait_for_selector("#botGoal")
    p.context.close()
    print(
        "Light theme, focus, quick start, castling, promotion, restore, real bot on delayed transport OK"
    )


def languages(s):
    for lang in ("en", "uz"):
        p = s.page(width=375, height=812, touch=True)
        p.evaluate("lang=>localStorage.setItem('nex-language',lang)", lang)
        p.reload()
        p.wait_for_function("authReady")
        for tab in ["home", "profile", "learn", "history", "home", "watch"]:
            p.click("[data-tab=" + tab + "]")
            p.wait_for_timeout(380)
            shot(p, lang + "-" + tab)
            leak = p.evaluate(
                "document.body.innerText.split('\\n').filter(x=>/[а-яё]/i.test(x))"
            )
            assert not leak, (lang, tab, leak[:6])
        p.click("[data-tab=home]")
        p.click("[data-mode=local]")
        p.wait_for_function("!busy && state")
        p.click("#resign")
        p.click("#questionYes")
        p.wait_for_selector("#resultDialog[open]")
        shot(p, lang + "-result")
        assert not p.evaluate("/[а-яё]/i.test($('resultDialog').innerText)")
        p.context.close()
    print("EN/UZ navigation and mobile widths OK")


if __name__ == "__main__":
    with running() as s:
        try:
            mobile(s)
            special(s)
            online(s)
            rated(s)
            owner(s)
            languages(s)
            assert not s.responses, s.responses
        except Exception:
            s.capture("failure")
            raise
