"""Disposable ASGI, test identities, no live Telegram traffic."""

from .session import OUTPUT, running

with running() as s:
    guest = s.page()
    assert guest.evaluate("document.getElementById('adminOpen').hidden")
    guest.context.close()
    for width in (360, 768, 1280):
        p = s.page(8261666607, width=width, height=820, touch=width < 900)
        p.click("#openProfile")
        p.click("#adminOpen")
        p.click("#notices summary")
        p.wait_for_selector("#notices .notice-line")
        p.fill("#notices input", "8261666607")
        p.wait_for_timeout(450)
        assert p.locator("#notices .notice-line").count() == 1
        assert p.evaluate(
            "document.getElementById('notices').scrollWidth<=document.getElementById('notices').clientWidth+1"
        )
        p.locator("#notices summary").scroll_into_view_if_needed()
        p.screenshot(path=OUTPUT / f"notifications-{width}.png")
        p.click("#notices .notice-line")
        p.wait_for_selector("#notices h3")
        p.locator("#notices .notice-tools button").nth(1).click()
        p.wait_for_selector("#notices [aria-live]:has-text('Нет записей')")
        p.click("#adminClose")
        p.context.close()
    assert not s.responses, s.responses
    print("Owner notification search, history and campaigns at three widths OK")
