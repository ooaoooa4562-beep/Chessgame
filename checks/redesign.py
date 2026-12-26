"""Interaction checks for Chess 3.0. No production state or Telegram calls."""

from .session import running
from .browser import moves, shot


def audio_test(s, fallback=False, blocked=False):
    p = s.page(width=375, height=812, touch=True)
    if fallback:
        p.add_init_script("window.AudioContext = window.webkitAudioContext = undefined")
        if blocked:
            p.add_init_script(
                "HTMLMediaElement.prototype.play=()=>Promise.reject(new DOMException('Blocked','NotAllowedError'))"
            )
        p.reload()
        p.wait_for_function("authReady")
    p.click("#settingsOpen")
    p.click("#mixerTitle")
    p.click("#audioTest")
    expected = "Воспроизведение не началось" if blocked else "Воспроизведение началось"
    p.wait_for_function(
        "expected => $('audioQuickStatus').textContent === expected",
        arg=expected,
        timeout=5500,
    )
    p.context.close()


def themes(s):
    for width, height, lang in [(320, 620, "ru"), (768, 1024, "uz"), (1366, 768, "en")]:
        p = s.page(width=width, height=height, touch=width < 1000)
        p.evaluate("lang=>localStorage.setItem('nex-language',lang)", lang)
        p.reload()
        p.wait_for_function("authReady && $('homeBoard').children.length")
        shot(p, "play-" + lang)
        p.click("#settingsOpen")
        swatches = p.locator("#boardTheme button")
        assert swatches.count() == 10
        colors = set()
        for button in swatches.all():
            button.click()
            assert button.get_attribute("aria-pressed") == "true"
            colors.add(p.evaluate("document.body.style.getPropertyValue('--dark')"))
        assert len(colors) == 10
        shot(p, "themes-" + lang)
        if lang != "ru":
            leaks = p.evaluate(StringJS)
            assert not leaks, (lang, leaks)
        p.click("#settingsClose")
        p.click("#moreTime")
        p.fill("#customTime", "4")
        p.fill("#increment", "3")
        label = "Grossmeyster" if lang == "uz" else "GrandMaster"
        if not p.is_visible("#level"):
            p.click("#botOptions summary")
        for menu in ("#level", "#autoLevel"):
            option = p.locator(f'{menu} option[value="90"]')
            assert option.text_content() == f"90 · {label}", (lang, menu, option.text_content())
        p.select_option("#level", "90")
        assert p.locator("#levelRange").input_value() == "90"
        p.locator("#levelRange").press("ArrowRight")
        assert p.locator("#level").input_value() == "91"
        p.locator("#levelRange").press("End")
        assert p.locator("#level").input_value() == "200"
        assert p.is_visible("#unrealStart")
        p.fill("#levelNumber", "157")
        assert p.locator("#levelRange").input_value() == "157"
        assert p.locator("#level").input_value() == "157"
        assert not p.is_visible("#unrealStart")
        shot(p, "strength-" + lang)
        if lang != "ru":
            p.select_option("#level", "90")
        p.select_option("#botColor", "black")
        p.click("[data-mode=bot]")
        p.wait_for_function("state?.mode==='bot' && !busy && state.moves.length===1")
        assert p.evaluate(
            "state.color==='black' && state.turn==='black' && state.seconds===240 && state.increment===3"
        )
        assert p.evaluate("state.difficulty") == (157 if lang == "ru" else 90)
        assert p.evaluate("!state.grandmaster")
        shot(p, "black-" + lang)
        if lang != "ru":
            leaks = p.evaluate(StringJS)
            assert not leaks, (lang, leaks)
        p.context.close()


StringJS = r"""document.body.innerText.split('\n').filter(x=>x.trim()!=='Русский' && /[а-яё]/i.test(x))"""


def unreal(s):
    p = s.page(width=360, height=740, touch=True)
    assert not p.is_visible("#unrealStart")
    p.locator('[data-time="180"][data-inc="2"]').click()
    p.click("#botOptions summary")
    p.select_option("#level", "100")
    assert not p.is_visible("#unrealStart")
    p.select_option("#level", "200")
    p.locator("#unrealStart").scroll_into_view_if_needed()
    assert p.is_visible("#unrealStart")
    assert p.inner_text("#unrealClock") == "3+1"
    assert p.evaluate("""() => {
        const r = $('unrealStart').getBoundingClientRect();
        return $('unrealStart').contains(document.elementFromPoint(r.x + 10, r.bottom - 3));
    }""")
    shot(p, "unreal-entry")
    p.click("#unrealStart")
    p.wait_for_function("state?.unreal && !busy")
    assert p.evaluate("state.black === 'Enormous' && state.difficulty === 200 && state.seconds === 180 && state.increment === 1")
    assert p.inner_text("#gameType") == "Unreal"
    for square in ["e2", "e4"]:
        p.click(f'#board .sq[data-square="{square}"]')
    p.wait_for_function("state.moves.length === 2 && !busy")
    assert p.evaluate("state.turn === 'white' && state.black_ms > 180000")
    shot(p, "unreal-board")
    p.click("#resign")
    p.click("#questionYes")
    p.wait_for_selector("#resultDialog[open]")
    p.click("#resultNew")
    p.wait_for_function("!busy && state.unreal && state.moves.length === 0 && !state.result")
    assert p.evaluate("state.increment === 1 && state.seconds === 180")
    p.context.close()


def offline(s):
    p = s.page(width=390, height=844, touch=True)
    p.wait_for_function("!!navigator.serviceWorker.controller")
    p.context.set_offline(True)
    p.reload(wait_until="domcontentloaded")
    p.wait_for_function("offlineShell && authReady")
    p.click("[data-mode=local]")
    p.wait_for_function("state?.device && tab==='game' && !busy")
    p.click("#resign")
    p.click("#questionNo")
    assert p.evaluate("!state.result")
    moves(p, "f2f3", "e7e5")
    p.click("#leave")
    p.click("#questionYes")
    p.reload(wait_until="domcontentloaded")
    p.wait_for_function("offlineShell && authReady")
    p.click("#resumeDevice")
    p.wait_for_function(
        "state?.device && state.moves.length===2 && !busy && tab==='game'"
    )
    moves(p, "g2g4", "d8h4")
    p.wait_for_selector("#resultDialog[open]")
    assert p.evaluate("state.ending==='checkmate' && state.result==='0-1'")
    with p.expect_download() as download:
        p.click("#resultSave")
    assert download.value.suggested_filename.startswith("Chess")
    assert "Qh4#" in download.value.path().read_text()
    p.click("#resultAnalysis")
    p.click("#reviewNext")
    p.wait_for_selector("#reviewBoard .arrows path")
    assert not p.is_visible("#deepAnalyze")
    p.click("#reviewX")
    p.click("[data-tab=history]")
    p.wait_for_selector("#historyList .historyitem")
    p.context.close()
    print(
        "Offline navigation, persistence, cancellation, mate, replay, history and PGN OK"
    )


if __name__ == "__main__":
    with running() as s:
        try:
            offline(s)
            audio_test(s)
            audio_test(s, fallback=True)
            audio_test(s, fallback=True, blocked=True)
            print("Web Audio, HTML media fallback and blocked playback detection OK")
            unreal(s)
            themes(s)
            print(
                "All ten themes, RU/UZ/EN, phone/tablet/desktop, custom time and black vs bot OK"
            )
            assert not s.responses, s.responses
        except Exception:
            s.capture("redesign-failure")
            raise
