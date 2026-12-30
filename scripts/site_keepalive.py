"""Open the live site in a real browser so Streamlit Community Cloud does not put it to sleep, and wake it if it has.

Community Cloud puts an app to sleep after 12 hours with no visitor (docs.streamlit.io, "App hibernation", read
17 Dec 2026). A plain HTTP request does not count as a visit: the app answers a bare GET with a login redirect, and
a visit is a browser session on the app's websocket. So this opens the site in Chromium, presses "Yes, get this app
back up!" when the sleep page shows, waits until the app has drawn a page ("Filings to ..." or the older "Data to ..."), and stays
a little longer so the session is counted.

Run by .github/workflows/site-keepalive.yml every 2 hours. Exit 0 when the site is up (awake or woken), 1 when it
did not come up in time, so a failing run shows in Actions.

    python scripts/site_keepalive.py [URL]
"""
from __future__ import annotations

import re
import sys
import time

URL = 'https://insiders.streamlit.app/'
WAKE_BUTTON = re.compile(r'get this app back up', re.I)
WAIT_SECONDS = 420      # waking rebuilds the container; a few minutes is normal
STAY_SECONDS = 30       # stay on the page once it is up, so the visit is a real session


def page_state(text: str) -> str:
    """What the browser shows, from the text of all its frames: 'asleep', 'error', 'awake' or 'loading'."""
    t = (text or '').lower()
    if 'get this app back up' in t or 'gone to sleep' in t:
        return 'asleep'
    if 'oh no.' in t or 'error running app' in t:
        return 'error'
    # the main pages end with "Filings to 29 Dec 2026" (from 27 Dec 2026), the older ones begin with "Data to ..."
    if 'data to ' in t or re.search(r'filings to \d', t):
        return 'awake'
    return 'loading'


def _all_text(page) -> str:
    parts = []
    for frame in page.frames:
        try:
            parts.append(frame.evaluate('() => document.body ? document.body.innerText : ""'))
        except Exception:  # noqa: BLE001 -- a frame navigating away mid-read; the next poll reads it again
            continue
    return '\n'.join(parts)


def _press_wake(page) -> bool:
    for frame in page.frames:
        button = frame.get_by_role('button', name=WAKE_BUTTON)
        try:
            if button.count():
                button.first.click()
                return True
        except Exception:  # noqa: BLE001
            continue
    return False


def visit(url: str = URL, wait_seconds: int = WAIT_SECONDS, stay_seconds: int = STAY_SECONDS) -> str:
    """Open `url`, wake the app if asleep, and return the last state seen ('awake' on success)."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={'width': 1280, 'height': 900})
        start = time.monotonic()
        page.goto(url, wait_until='domcontentloaded', timeout=120_000)
        state, pressed = 'loading', 0
        while time.monotonic() - start < wait_seconds:
            page.wait_for_timeout(3000)
            state = page_state(_all_text(page))
            if state == 'awake':
                break
            if state == 'asleep' and pressed < 3 and _press_wake(page):
                pressed += 1
                print(f'asleep: pressed the wake button ({pressed}) at {time.monotonic() - start:.0f}s', flush=True)
        took = time.monotonic() - start
        if state == 'awake':
            page.wait_for_timeout(stay_seconds * 1000)
            print(f'{"woken" if pressed else "awake"}: page drawn after {took:.0f}s; stayed {stay_seconds}s', flush=True)
        else:
            print(f'not up after {took:.0f}s: last state {state}; text seen: {_all_text(page)[:300]!r}', flush=True)
        browser.close()
    return state


if __name__ == '__main__':
    sys.exit(0 if visit(sys.argv[1] if len(sys.argv) > 1 else URL) == 'awake' else 1)
