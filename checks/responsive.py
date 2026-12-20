"""Regression checks for shared boards, viewport changes, and returning home."""

from .browser import moves, shot
from .session import running


def facing(p, side):
    return p.evaluate(
        """side => [...document.querySelectorAll('#board .piece[data-side='+side+'] svg')]
          .filter(x => getComputedStyle(x).transform.startsWith("matrix(-1,")).length""",
        side,
    )


def shared(s):
    p = s.page(9223, width=390, height=844, touch=True)
    assert not p.is_visible("#homeBoard") and not p.is_visible("#level")
    assert p.locator("[data-time]:visible").count() == 4
    p.click("[data-mode=local]")
    p.wait_for_function("tab==='game' && !busy")
    assert facing(p, "black") == 16 and facing(p, "white") == 0
    moves(p, "e2e4", "d7d5", "f1b5")
    king = p.locator("#board .sq.checked")
    assert king.count() == 1 and king.get_attribute("data-square") == "e8"
    assert "radial-gradient" in king.evaluate("e=>getComputedStyle(e).backgroundImage")
    shot(p, "shared-check")
    p.click("#flip")
    assert facing(p, "white") == 16 and facing(p, "black") == 0
    assert king.get_attribute("data-square") == "e8"
    moves(p, "c7c6")
    assert king.count() == 0
    room = p.evaluate("state.id")
    p.reload()
    p.wait_for_selector("#resumeGame")
    assert p.evaluate("tab === 'home' && !state && $('game').hidden")
    p.click("#resumeGame")
    p.wait_for_function("tab==='game' && !busy")
    assert p.evaluate("state.id") == room
    assert p.evaluate("state.moves.length") == 4
    p.set_viewport_size({"width": 1240, "height": 800})
    p.wait_for_selector("#plyPrev")
    p.keyboard.press("ArrowLeft")
    p.wait_for_selector("#pastBoard")
    assert p.evaluate("pastPly === 3 && $('board').inert && state.moves.length === 4")
    assert p.locator("#pastBoard .sq").count() == 64
    shot(p, "time-travel")
    p.keyboard.press("End")
    assert p.evaluate("pastPly === null && !$('board').inert")
    p.click("#plyFirst")
    p.wait_for_selector("#pastBoard")
    p.set_viewport_size({"width": 375, "height": 667})
    p.wait_for_selector("#board")
    assert not p.is_visible("#pastBoard") and not p.is_visible("#plyFirst")
    p.context.close()
    print("Shared orientation, king danger/defence, resume and read-only timeline OK")


def invitation(s):
    a = s.page(9230)
    assert a.locator("[data-time]:visible").count() == 8
    a.click('[data-time="900"]')
    a.click("[data-mode=friend]")
    a.wait_for_function("state?.waiting && !busy")
    b = s.page(9231, path="/?room=" + a.evaluate("state.id"))
    b.wait_for_function("tab==='game' && !busy && flipped")
    assert b.evaluate("state.seconds===900 && state.increment===10")
    assert not b.evaluate("performance.getEntriesByType('resource').some(r=>r.name.endsWith('/api/dashboard'))")
    for p in (a, b):
        assert facing(p, "black") == 0 and facing(p, "white") == 0
    b.reload()
    b.wait_for_selector("#resumeGame")
    assert b.evaluate("!state && tab === 'home'")
    a.context.close()
    b.context.close()
    print("Explicit invitation, independent online orientation and refresh OK")


def news(s):
    p = s.page(9240, width=320, height=568, touch=True)
    p.wait_for_function("!!$('welcome').querySelector('small')")
    p.evaluate("""showNews([{body:'<b>Chess</b>', updated:'2026-01-01T12:00:00Z'}])""")
    assert p.is_visible("#newsOpen.unread")
    shot(p, "phone-news")
    p.click("#newsOpen")
    assert p.inner_text("#bulletins p") == "<b>Chess</b>"
    assert p.locator("#bulletins b").count() == 0
    p.click("#newsClose")
    assert not p.is_visible("#newsOpen.unread")
    p.context.close()
    print("News rendered as text and unread indicator cleared")


if __name__ == "__main__":
    with running() as session:
        try:
            shared(session)
            invitation(session)
            news(session)
            assert not session.responses, session.responses
        except Exception:
            session.capture("responsive-failure")
            raise
