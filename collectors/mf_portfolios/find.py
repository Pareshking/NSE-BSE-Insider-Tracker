"""Find a fund house's month-end portfolio file(s) for a month on its disclosure page.

A page is read either as plain HTML (requests) or rendered in a headless browser (Playwright) when the links are
drawn by script. Every link (text and address) is scored against the month: its name or address must name the month
(October 2026 / Oct-26 / 31102026 / 2026-10-31 ...) and read as a monthly portfolio, not a fortnightly, debt-only,
risk-o-meter, AAUM or factsheet file. A fund house that files one workbook for all schemes gives one file
(`mode='one'`); one that files a workbook per scheme gives all of them (`mode='all'`).
A page whose list is drawn from a JSON call has `api` (collectors/mf_portfolios/apis.py): the call is read directly,
per month, and gives the same (text, href) links.
Nothing is guessed: no candidate means "not found", reported with the page's link count.
"""
from __future__ import annotations

import calendar
import re
from dataclasses import dataclass, field, replace
from typing import Callable
from urllib.parse import unquote, urljoin, urlparse

FILE = re.compile(r'\.(xlsx|xls|xlsm|zip)(\?|#|$)', re.I)
EXCLUDE = re.compile(r'fortnight|debt|risk|a?aum|factsheet|fact-sheet|half|proxy|voting|commission|transaction|dashboard|'
                     r'riskometer|ter\b|expense|nav\b|dividend(?![ _-]?yield)|idcw|brsr|esg-score|stress|liquidity|scheme-differentiation|'
                     r'stewardship|investor-complaint|unclaimed|kim|sid\b|top-?10|sector', re.I)
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36'


@dataclass
class House:
    key: str                     # short id, used in storage paths
    name: str                    # as AMFI lists it
    page: str                    # the disclosure page (from AMFI's Portfolio Disclosure list)
    render: bool = False         # links drawn by script: read the page in a browser
    mode: str = 'one'            # 'one' workbook for all schemes, or 'all' (a workbook per scheme)
    must: str | None = None      # a regex a candidate must also match (when the page lists other monthly files)
    exclude: str | None = None   # a regex that rules a candidate out, on top of EXCLUDE
    click: list = field(default_factory=list)   # texts to click (tabs) before reading links, in a browser
    api: Callable[[str], list] | None = None    # month -> (text, href) links, for a page whose list is a JSON call
    base_exclude: bool = True    # apply EXCLUDE; off where every link is a scheme's portfolio and EXCLUDE's words
                                 # (debt, dividend, sector ...) would drop scheme names
    kind: str = 'mf'             # 'mf' (a mutual fund house, SEBI) or 'pension' (an NPS pension fund manager, PFRDA)
    value_unit: str = 'lakh'     # the unit of the filed market value: 'lakh' (SEBI format) or 'rupee' (NPS: "Amount in Rs.")
    pages: Callable[[str], list] | None = None   # month -> page addresses, for a page that lists one month at a time
                                 # (its links name no month, so the month is added to their text)
    browser_fetch: bool = False  # download through the browser (a site whose certificate chain only a browser completes)
    own_name: bool = False       # ask under the client's own name (python-requests), not as a browser: the site refuses a
                                 # script that says it is a browser and serves one that says what it is (HDFC Pension)
    needs_india_runner: bool = False   # the site answers machines in India only (geography, not a bot check): left out
                                 # of the default run; read by hand with --house from a runner located in India
    index: str | None = None     # the house's name in Advisorkhoj's link index (INDEX), the second place to look when
                                 # the house's own page gives no file for a month: set only for a house checked there
    stand_in: dict = field(default_factory=dict)   # month -> the one file to read in place of the month's list, where the list is short
                                 # and another statement of the house for the same day holds every scheme


def misspelt(name: str) -> str:
    """A month's full name, or with two neighbouring letters swapped or one letter left out, as a regex. Samco filed eight of its thirteen
    April 2026 workbooks as 'Apirl' and they read as not there. The first letter stands; March and shorter names lose no letter."""
    swaps = {name[:i] + name[i + 1] + name[i] + name[i + 2:] for i in range(1, len(name) - 1)} if len(name) >= 5 else set()
    drops = {name[:i] + name[i + 1:] for i in range(1, len(name))} if len(name) >= 6 else set()
    return '(?:' + '|'.join([name, *sorted((swaps | drops) - {name})]) + ')'


def month_tokens(month: str) -> re.Pattern:
    """A regex that matches a reference to the month-end of `month` ('2026-10')."""
    y, m = (int(x) for x in month.split('-'))
    full, short = misspelt(calendar.month_name[m].lower()), calendar.month_abbr[m].lower()
    last = calendar.monthrange(y, m)[1]
    yy = f'{y % 100:02d}'
    if m == 9:
        short = 'sept?'          # Sep or Sept
    nl = '(?<![a-z])'            # not inside a word; unlike \b, '_Oct_26' counts
    parts = [
        # a two-digit year ends at a non-digit, not a word boundary: 'March_26_1d35b5e950.xlsx' (Old Bridge) counts
        rf'{full}[^a-z0-9]{{0,3}}(?:{y}|{yy}(?![0-9]))', rf'{nl}{short}[^a-z0-9]{{0,3}}(?:{y}|{yy}(?![0-9]))',
        rf'{full}(?:{y}|{yy}(?![0-9]))', rf'{short}(?:{y}|{yy}\b)',
        rf'(?:{y}|{yy})[^a-z0-9]{{0,3}}{full}', rf'(?:{y})[^a-z0-9]{{0,3}}{short}\b',
        rf'{last}(?:st|nd|rd|th)?[^a-z0-9]{{0,3}}{full}[^a-z0-9]{{0,3}},?[^a-z0-9]{{0,3}}{y}',
        rf'{last}[^0-9]?{m:02d}[^0-9]?{y}', rf'{y}[^0-9]?{m:02d}[^0-9]?{last}', rf'{last}{m:02d}{yy}\b',
        rf'(?<![0-9]){last}[ ._-]{m:02d}[ ._-]{yy}(?![0-9])',   # Axis: 'Monthly Portfolio-31 03 26' (Nov 2025 to Jun 2026)
        rf'{full}[^a-z0-9]{{0,3}}{last},?[^a-z0-9]{{0,3}}{y}',
        rf'{nl}{short}[^a-z0-9]{{0,3}}{last},?[^a-z0-9]{{0,3}}{y}',     # Oct 31 2026
    ]
    return re.compile('|'.join(f'(?:{p})' for p in parts), re.I)


def candidates(links: list[tuple[str, str]], month: str, house: House) -> list[str]:
    """Addresses of the month's portfolio file(s) among (text, href) links, best first."""
    tok = month_tokens(month)
    must = re.compile(house.must, re.I) if house.must else None
    excl = re.compile(house.exclude, re.I) if house.exclude else None
    scored = []
    for text, href in links:
        if not href or not (house.api or FILE.search(href)):   # an api lists files; some are served without an extension
            continue
        hay = f'{text} {unquote(href)}'.lower()
        base = f'{text} {unquote(href).split("?")[0].rsplit("/", 1)[-1]}'.lower()   # folder names say nothing of the file
        if not tok.search(hay) or (house.base_exclude and EXCLUDE.search(base)) or (excl and excl.search(base)) or (must and not must.search(hay)):
            continue
        score = (2 if 'monthly' in hay else 0) + (2 if re.search(r'all[ -_]?schemes?|consolidat|combined', hay) else 0) \
            + (1 if 'portfolio' in hay else 0)
        scored.append((score, href))
    if any(FILE.search(h) for _, h in scored):      # 360 ONE, April and June 2026: 'Notice - Monthly Portfolio' (a PDF) came before the workbook
        scored = [(s, h) for s, h in scored if not re.search(r'\.pdf(?:\?|#|$)', h, re.I)]
    seen, out = set(), []
    for _, h in sorted(scored, key=lambda x: -x[0]):
        if h not in seen:
            seen.add(h)
            out.append(h)
    if house.mode == 'one':
        return out[:1]
    return out


# A second place to look (15 Dec 2026). Advisorkhoj's Form Download Centre keeps, per fund house, links to every monthly
# portfolio the house has filed, older months included: links to the house's own addresses, not copies of the files. Old
# months drop off some houses' pages (Tata, Shriram) or carry names our reader cannot date (Old Bridge 'OBFE_9d7d1d029f.xlsx');
# the index names each link 'Monthly Portfolio Disclosure - <scheme> - <Month Year>'. Only a link to the house's own site
# is taken, so the file is still the house's own, downloaded from the house. A house is read there only once checked
# (House.index): elsewhere a month there can be a list of single-scheme files, and one of them is not the whole month.
INDEX = 'https://www.advisorkhoj.com/form-download-centre/Mutual-Funds/{}/Monthly-Portfolio-Disclosures'
INDEX_MUST = r'monthly[ _-]?portfolio'
_TWO_PART_SUFFIX = {'co.in', 'org.in', 'net.in', 'gov.in', 'co.uk'}


def site_of(url: str) -> str:
    """The registered domain of an address: 'betacms.tatamutualfund.com' -> 'tatamutualfund.com', 'cdn.x.co.in' -> 'x.co.in'."""
    host = (urlparse(url).hostname or '').lower()
    parts = host.split('.')
    n = 3 if '.'.join(parts[-2:]) in _TWO_PART_SUFFIX else 2
    return '.'.join(parts[-n:])


def index_links(house: House, session=None) -> list[tuple[str, str]]:
    """The house's links in the index that point at the house's own site (the site of its disclosure page)."""
    own = site_of(house.page)
    return [(t, h) for t, h in links_plain(INDEX.format(house.index), session) if site_of(h) == own]


def index_candidates(links: list[tuple[str, str]], month: str, house: House) -> list[str]:
    """The month's file(s) among the index's links: the house's own rules, except that a file must have a file's
    extension (a page link is not a file) and read as a monthly portfolio in the index's label or its address, in
    place of the house's `must`, which is written for its own page's names."""
    return candidates(links, month, replace(house, api=None, pages=None, must=INDEX_MUST))


def refused_hint(server: str | None, body: str) -> str:
    """Who answered a refusal and what its page says ('server cloudflare, title "Just a moment..."'), so a report
    tells a bot check from a plain block without a second visit."""
    m = re.search(r'<title[^>]*>(.*?)</title>', (body or '')[:20000], re.I | re.S)
    title = ' '.join(m.group(1).split())[:80] if m else ''
    return f"server {server or '?'}" + (f', title "{title}"' if title else '')


def raise_for_status(r) -> None:
    """requests' raise_for_status, with `refused_hint` in the message (before the address, which can be long)."""
    if r.status_code >= 400:
        r.reason = f'{r.reason} ({refused_hint(r.headers.get("Server"), r.text)})'
    r.raise_for_status()


def links_plain(url: str, session=None, timeout: int = 60, ua: str | None = UA) -> list[tuple[str, str]]:
    import requests
    from bs4 import BeautifulSoup
    s = session or requests.Session()
    r = s.get(url, headers={'User-Agent': ua} if ua else None, timeout=timeout)
    raise_for_status(r)
    soup = BeautifulSoup(r.text, 'lxml')
    out = [(a.get_text(' ', strip=True), urljoin(r.url, a['href'])) for a in soup.find_all('a', href=True)]
    # Links in script data (JSON) rather than anchors
    out += [('', urljoin(r.url, m)) for m in re.findall(r'["\']([^"\'\s<>]+\.(?:xlsx|xls|xlsm|zip))["\']', r.text, re.I)]
    return out


# The process's one headless browser. Playwright's sync API runs its event loop on the calling thread, so a second
# sync_playwright() while one is started raises "It looks like you are using Playwright Sync API inside the asyncio
# loop": the collector's browser (render=True houses) and the list readers that drive a page (Bandhan,
# Mahindra Manulife in apis2.py) must share one, never start their own beside it.
_PW: dict = {}


def shared_browser():
    """The shared headless Chromium, started on first use (CHROMIUM_PATH: a browser installed apart from the
    Python package, for local runs). Closed by `close_browser`. Playwright's sync API answers only on the thread
    that started it: a call from another thread raises here (the house is reported, the browser is not disturbed)."""
    import threading
    if 'browser' in _PW and _PW.get('thread') != threading.get_ident():
        raise RuntimeError('the shared browser was asked for from a thread other than the one that started it')
    if 'browser' not in _PW:
        import os
        from playwright.sync_api import sync_playwright
        pw = sync_playwright().start()
        exe = os.environ.get('CHROMIUM_PATH')
        try:
            _PW['browser'] = pw.chromium.launch(**({'executable_path': exe, 'args': ['--no-sandbox']} if exe else {}))
        except Exception:
            pw.stop()
            raise
        _PW['pw'] = pw
        _PW['thread'] = threading.get_ident()
    return _PW['browser']


def close_browser() -> None:
    b, pw = _PW.pop('browser', None), _PW.pop('pw', None)
    _PW.pop('thread', None)
    try:
        if b is not None:
            b.close()
    finally:
        if pw is not None:
            pw.stop()


def links_rendered(url: str, browser, click: list | None = None, wait_ms: int = 5000) -> list[tuple[str, str]]:
    ctx = browser.new_context(user_agent=UA, accept_downloads=False)
    page = ctx.new_page()
    seen: list[tuple[str, str]] = []
    page.on('request', lambda r: seen.append(('', r.url)) if FILE.search(r.url) else None)
    first: list = []   # the page's own answer (its first document response)
    page.on('response', lambda r: first.append(r) if not first and r.request.resource_type == 'document' else None)
    try:
        try:
            page.goto(url, wait_until='networkidle', timeout=90000)
        except Exception:  # noqa: BLE001 - a page that never goes idle still has its links
            pass
        page.wait_for_timeout(wait_ms)
        js = "() => [...document.querySelectorAll('a')].map(a => [a.innerText || a.title || '', a.href])"
        anchors = page.evaluate(js) if click else []
        html = ''
        for t in click or []:
            try:
                if t.startswith('select:'):            # 'select:N:Label' picks Label in the page's N-th <select>
                    _, i, label = t.split(':', 2)
                    page.locator('select').nth(int(i)).select_option(label=label, timeout=5000)
                elif t.startswith(('css=', 'xpath=')):  # a Playwright selector (a pager's next button)
                    page.locator(t).first.click(timeout=5000)
                else:
                    page.get_by_text(t, exact=False).first.click(timeout=5000)
                page.wait_for_timeout(2500)
            except Exception:  # noqa: BLE001
                pass
            anchors += page.evaluate(js)              # links after every step: a pager shows one page at a time
            html += page.content()
        anchors += page.evaluate(js)
        html += page.content()
    finally:
        ctx.close()
    if not any(h for _, h in anchors):
        # A page with no link at all was refused or never drawn (Bajaj on a GitHub runner, 19-20 Nov 2026): say who
        # answered and with what, rather than 'no file for the month on the page'.
        status, server = (first[0].status, first[0].headers.get('server')) if first else ('none', None)
        raise RuntimeError(f'the page drew no links (HTTP {status}, {refused_hint(server, html)}) for {url}')
    out = [(t.strip(), h) for t, h in anchors if h]
    out += [('', urljoin(url, m)) for m in re.findall(r'["\']([^"\'\s<>]+\.(?:xlsx|xls|xlsm|zip))["\']', html, re.I)]
    return out + seen


def fetch_rendered(url: str, browser, timeout_ms: int = 120000) -> tuple[bytes, str | None, int]:
    """A file downloaded by the browser itself (its own network and certificate handling), as a visitor's click would."""
    ctx = browser.new_context(user_agent=UA, accept_downloads=True)
    page = ctx.new_page()
    try:
        with page.expect_download(timeout=timeout_ms) as d:
            try:
                page.goto(url, timeout=timeout_ms)
            except Exception:  # noqa: BLE001 - a file address starts a download instead of a page
                pass
        path = d.value.path()
        with open(path, 'rb') as f:
            return f.read(), None, 200
    finally:
        ctx.close()
