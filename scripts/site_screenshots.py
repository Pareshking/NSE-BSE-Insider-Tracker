"""Screenshot every page of a running site and fail on a page error.

    python scripts/site_screenshots.py http://localhost:8501 OUT_DIR

Used by .github/workflows/site-preview.yml to check the site on the real R2
data before it goes live: each page at desktop (1440 px) and phone (390 px)
width, and each page's text at desktop width (`NAME-desktop.txt`). A page that shows Streamlit's error box or a traceback fails the run,
so a broken page is caught even when nobody looks at the pictures.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from pathlib import Path

from playwright.async_api import async_playwright

PAGES = [('', 'this-week'), ('my-stocks', 'my-stocks'), ('evidence', 'evidence'), ('insiders', 'insiders'), ('funds', 'funds'), ('new-and-exits', 'new-and-exits'), ('foreign-investors', 'foreign-investors'), ('deals', 'deals'),
         ('investors', 'investors'), ('sectors', 'sectors'), ('warnings', 'warnings'), ('stakes', 'stakes'), ('dates', 'dates'), ('offers', 'offers'), ('ideas', 'ideas'), ('results', 'results'),
         ('filings-all', 'filings'), ('about', 'about'),
         ('company?symbol=HCLTECH', 'company-hcltech'), ('company?symbol=SUPREMEIND', 'company-supreme'), ('company?symbol=PARAS', 'company-paras'), ('company?symbol=SAIL', 'company-sail'),
         # the older pages, every table and filter (27 Dec 2026: kept at their own address or at "-full")
         ('dashboard', 'dashboard'), ('today', 'today'), ('ideas-full', 'ideas-full'), ('insiders-full', 'insiders-full'), ('funds-full', 'funds-full'), ('foreign-investors-full', 'foreign-investors-full'),
         ('deals-full', 'deals-full'), ('stakes-full', 'stakes-full'), ('situations', 'situations'), ('results-full', 'results-full'), ('calendar', 'calendar'), ('company-full?symbol=IIFL', 'company-full-iifl'),
         ('data-health', 'data-health'), ('watchlist?watch=HAVELLS,JSL,HCLTECH,TITAN', 'watchlist'), ('raises', 'raises'), ('risks', 'risks'), ('investors-full', 'investors-full'), ('sectors-full', 'sectors-full'),
         ('glossary', 'glossary'), ('method', 'method'), ('track-record', 'track-record'), ('filings-all-full', 'filings-full'), ('data', 'data'), ('market', 'old-market-address'), ('proto-today', 'old-proto-address'),
         # the shared date control (ui/dates.py): a preset, a Custom range and a past day, each from the address; the first two are old addresses
         ('insiders?range=1m', 'insiders-1m'), ('deals?from=2026-10-01&to=2026-10-31', 'deals-custom'),
         ('today?day=2026-11-10', 'today-past-day'), ('calendar?range=3m', 'calendar-3m'),
         ('entity?id=sbi-mutual-fund', 'entity-sbi-mf'), ('ownership', 'holders'), ('investor-flows', 'investor-flows'),
         ('ownership', 'holders-90d'), ('foreign-investors-full', 'foreign-investors-ytd')]
# A period button pressed before the screenshot, where the default period is often empty.
CLICK = {'holders-90d': '90 days', 'foreign-investors-ytd': 'YTD'}   # the sector tabs are the first with a YTD
# Tall viewports: Streamlit scrolls inside its own container, so a "full page"
# screenshot would stop at the first screen.
WIDTHS = {'desktop': (1440, 2600), 'phone': (390, 2200)}
# Long pages get a tall window: Streamlit scrolls inside its own container, so a full-page shot stops at the window's
# height and the lower sections were never seen on real data (19 Nov 2026).
TALL = {'foreign-investors-full': 7000, 'foreign-investors-ytd': 7000, 'funds-full': 9000, 'results-full': 7000, 'company-full-iifl': 9000, 'dashboard': 7000, 'entity-sbi-mf': 5000, 'holders-90d': 3000,
        'insiders-full': 6000, 'insiders-1m': 7000, 'deals-full': 6000, 'stakes-full': 5000, 'foreign-investors': 4000, 'company-hcltech': 4500, 'company-supreme': 4500, 'company-paras': 4500,
        'company-sail': 4500, 'funds': 3000, 'about': 3000}
# The page head the preview waits for: the older heads are `.head`, the redesign's (ui/v4.py) is `.v4-head`. Waiting on one
# alone made every rebuilt page "never render" after 90 s (28 Nov 2026).
HEAD_SELECTOR = '.head h1, .v4-head h1, .pl h1'
# Streamlit marks the app "notRunning" once a script run has finished.
RUN_FINISHED = "() => document.querySelector('[data-testid=\"stApp\"]')?.dataset.testScriptState === 'notRunning'"
ERROR_MARKERS = ('Traceback (most recent call last)', 'This app has encountered an error', 'Error running app')


def memory_mb() -> float | None:
    """What the site's own process holds, when it runs on this machine (SITE_PID)."""
    try:
        lines = Path(f"/proc/{os.environ['SITE_PID']}/status").read_text().splitlines()
        return round(int(next(ln for ln in lines if ln.startswith('VmRSS')).split()[1]) / 1024)
    except (KeyError, OSError, StopIteration):
        return None


async def main(base: str, out: Path) -> int:
    out.mkdir(parents=True, exist_ok=True)
    problems, timings = [], []
    async with async_playwright() as p:
        browser = await p.chromium.launch()

        async def width(label: str, w: int, h: int) -> None:   # the two widths side by side: half the wait (27 Dec 2026)
            page = await browser.new_page(viewport={'width': w, 'height': h})
            for path, name in PAGES:
                await page.set_viewport_size({'width': w, 'height': h})
                await page.goto(f'{base.rstrip("/")}/{path}', wait_until='networkidle', timeout=120_000)
                # Streamlit draws after the first paint; the first page also
                # loads every table from R2. Wait for the page head itself.
                t0 = time.monotonic()
                try:
                    await page.wait_for_selector(HEAD_SELECTOR, timeout=90_000)
                except Exception:  # noqa: BLE001 -- recorded as a problem below
                    problems.append({'page': name, 'width': label, 'error': 'page never rendered (no heading in 90 s)'})
                # Then wait for the script run to finish: tables lower down are
                # computed after the head is drawn.
                try:
                    await page.wait_for_function(RUN_FINISHED, timeout=90_000)
                    await page.wait_for_timeout(1500)
                except Exception:  # noqa: BLE001
                    problems.append({'page': name, 'width': label, 'error': 'page still running after 90 s'})
                if name in CLICK:
                    try:
                        # by its text: Streamlit 1.67 gives a segmented control's options role="radio", not "button"
                        await page.locator('button', has_text=CLICK[name]).first.click()
                        await page.wait_for_timeout(1000)
                        await page.wait_for_function(RUN_FINISHED, timeout=90_000)
                        await page.wait_for_timeout(1500)
                    except Exception as e:  # noqa: BLE001
                        problems.append({'page': name, 'width': label, 'error': f'could not press {CLICK[name]!r}: {e}'})
                timings.append({'page': name, 'width': label, 'seconds': round(time.monotonic() - t0, 1)} | ({'site_mb': mb} if (mb := memory_mb()) else {}))
                if name in TALL:
                    await page.set_viewport_size({'width': w, 'height': TALL[name] if label == 'desktop' else int(TALL[name] * 1.6)})
                    await page.wait_for_timeout(1500)
                await page.screenshot(path=str(out / f'{name}-{label}.png'), full_page=(label == 'desktop'))
                if name in TALL:
                    await page.set_viewport_size({'width': w, 'height': h})
                text = await page.inner_text('body')
                if label == 'desktop':   # the whole page as text: a tall page's foot is past any screenshot (13 Dec 2026)
                    (out / f'{name}-desktop.txt').write_text(text)
                hit = next((m for m in ERROR_MARKERS if m in text), None)
                if hit:
                    problems.append({'page': name, 'width': label, 'error': hit})
        await asyncio.gather(*(width(label, w, h) for label, (w, h) in WIDTHS.items()))
        await browser.close()
    (out / 'problems.json').write_text(json.dumps(problems, indent=2))
    (out / 'timings.json').write_text(json.dumps(timings, indent=2))
    for t in timings:
        print(f'  {t["page"]} ({t["width"]}): ready in {t["seconds"]} s')
    for pr in problems:
        print(f'  ERROR on {pr["page"]} ({pr["width"]}): {pr["error"]}')
    print(f'  {len(PAGES) * len(WIDTHS)} screenshots, {len(problems)} pages with errors')
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(asyncio.run(main(sys.argv[1], Path(sys.argv[2]))))
