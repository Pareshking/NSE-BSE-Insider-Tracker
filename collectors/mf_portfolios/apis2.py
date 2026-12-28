"""Listing services of fund houses whose disclosure page draws its file list from an endpoint instead of links.

Each function takes a month ('2026-10') and returns (text, href) pairs of the house's portfolio files, read from the
same service the house's own page calls, with nothing guessed: `find.candidates` then picks the month's monthly
file(s) from them exactly as it does from page links. A service that cannot be read raises; the collector reports it.
Two houses (Bandhan, Mahindra Manulife) fill their list only after a month is picked in a browser; those read the page in a
headless browser (CHROMIUM_PATH, as for render=True houses).
"""
from __future__ import annotations

import calendar
import contextlib
import functools
import json
import re
from datetime import date, timedelta
from urllib.parse import urljoin

from collectors.mf_portfolios.find import UA, links_plain, raise_for_status, shared_browser

TIMEOUT = 90


def _session():
    import requests
    s = requests.Session()
    s.headers['User-Agent'] = UA
    return s


def _anchors(html: str, base: str) -> list[tuple[str, str]]:
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, 'lxml')
    return [(a.get_text(' ', strip=True), urljoin(base, a['href'].strip())) for a in soup.find_all('a', href=True)]


def _ym(month: str) -> tuple[int, int]:
    y, m = (int(x) for x in month.split('-'))
    return y, m


@contextlib.contextmanager
def _browser():
    """The process's shared browser (find.shared_browser): a second sync_playwright() beside the collector's raises
    "Playwright Sync API inside the asyncio loop", which is what Edelweiss and Bandhan answered in every run with a
    render=True house. Each reader opens and closes its own context in it; the browser stays for the next."""
    yield shared_browser()


# --- Franklin Templeton: the literature JSON its Reports page is built from -----------------------------------------
FRANKLIN = 'https://www.franklintempletonindia.com'


@functools.lru_cache(maxsize=1)
def _franklin_lit() -> dict:
    r = _session().get(f'{FRANKLIN}/api/literature/v1/responseLitJson?type=report', timeout=TIMEOUT)
    raise_for_status(r)
    return r.json()


def franklin(month: str) -> list[tuple[str, str]]:
    out = []
    for group in _franklin_lit().get('FirstDropDown', []):
        if group.get('id') != 'MONTHLY-PORTFOLIO-DSCLR':
            continue
        for rec in (group.get('dataRecords') or {}).get('linkdata', []):
            if rec.get('literatureHref'):   # the page's download address is /download + the document's address
                out.append((rec.get('dctermsTitle') or '', f'{FRANKLIN}/download{rec["literatureHref"]}'))
    return out


# --- Canara Robeco: the monthly-portfolio page filtered by year and month, in pages of 15 schemes --------------------
CANARA = 'https://www.canararobeco.com/documents/statutory-disclosures/scheme-dashboard/scheme-monthly-portfolio/'


def canara(month: str) -> list[tuple[str, str]]:
    y, m = _ym(month)
    s, out, seen = _session(), [], set()
    for page in range(1, 21):
        links = links_plain(f'{CANARA}?filteryear={y}&filtermonth={m:02d}&pagination={page}', session=s)
        files = [(t, h) for t, h in links if '/wp-content/uploads/' in h and re.search(r'\.(xlsx?|zip)$', h, re.I)]
        new = [(t, h) for t, h in files if h not in seen]
        if not new:
            break
        seen.update(h for _, h in new)
        out += new
    return out


# --- Invesco: the holdings service behind its Monthly Holdings tabs (one row per scheme, a column per month) ----------
INVESCO = 'https://www.invescomutualfund.com/api/CompleteMonthlyHoldings'
INVESCO_CLASSES = ('equity', 'hybrid', 'index-funds', 'exchange-traded-fund')   # the tabs that hold equity shares


def invesco(month: str) -> list[tuple[str, str]]:
    y, m = _ym(month)
    s, out = _session(), []
    ab = calendar.month_abbr[m]
    for c in INVESCO_CLASSES:
        r = s.get(INVESCO, params={'year': y, 'classification': c}, timeout=TIMEOUT)
        raise_for_status(r)
        for row in r.json():
            url = (row.get(f'{ab}Url') or '').strip()
            if url:   # labelled as the page labels it: "<scheme> - October-2026"
                out.append((f'{(row.get("Name") or "").strip()} - {calendar.month_name[m]}-{y}', url))
    return out


# --- quant: the statutory-disclosures accordion, filled by a page method per year --------------------------------------
def quant(month: str) -> list[tuple[str, str]]:
    y, _ = _ym(month)
    r = _session().post('https://quantmutual.com/statutorydisclosures.aspx/displaydisclouser',
                        data=json.dumps({'id': str(y), 'cat': 'MONTHLY PORTFOLIO'}),
                        headers={'Content-Type': 'application/json; charset=utf-8'}, timeout=TIMEOUT)
    raise_for_status(r)
    return _anchors(r.json().get('d') or '', 'https://quantmutual.com/')


# --- Sundaram: the portfolio page's AjaxPro method for the Monthly category ------------------------------------------
SUNDARAM = 'https://www.sundarammutual.com/Monthly-Fortnightly-Adhoc-Portfolios'


def sundaram(month: str) -> list[tuple[str, str]]:
    s = _session()
    page = s.get(SUNDARAM, timeout=TIMEOUT)
    page.raise_for_status()
    ajax = re.search(r'/ajax/Modules_Disclosure_Monthly_Fortnightly_Adhoc_Portfolios,[^"\']+\.ashx', page.text)
    if not ajax:
        raise ValueError('portfolio method not on the page')
    r = s.post(urljoin(SUNDARAM, ajax.group(0)) + '?_method=GetCategory&_session=no', data='Catid=Monthly',
               headers={'Content-Type': 'text/plain; charset=utf-8'}, timeout=TIMEOUT)
    raise_for_status(r)
    html = r.text.strip()
    if html.startswith("'") and html.endswith("'"):   # an AjaxPro string: quoted, quotes escaped
        html = html[1:-1].replace("\\'", "'").replace('\\"', '"').replace('\\/', '/')
    return _anchors(html, SUNDARAM)


# --- LIC: the Consolidated Portfolio tab (type 639 = Monthly Portfolio), by month ----------------------------------
LIC = 'https://www.licmf.com'


def lic(month: str) -> list[tuple[str, str]]:
    y, m = _ym(month)
    s = _session()
    s.get(f'{LIC}/downloads/monthly-portfolio', timeout=TIMEOUT).raise_for_status()
    r = s.post(f'{LIC}/downloads/consolidated-portfolio-files', data={'id': '639', 'month': str(m), 'year': str(y)},
               timeout=TIMEOUT)
    raise_for_status(r)
    return _anchors(r.text, f'{LIC}/downloads/monthly-portfolio')


# --- PGIM India: the disclosures service behind its Monthly Portfolio tabs ------------------------------------------
PGIM_TABS = ('Equity',)   # Debt and Fund of Funds tabs hold no Indian equity shares


def pgim(month: str) -> list[tuple[str, str]]:
    r = _session().post('https://www.pgimindia.com/api/v1/brochure/published/disclosure',
                        json={'headerId': 2, 'sectionId': 'SECTION_747960037', 'source': 'W', 'branchCode': None},
                        timeout=TIMEOUT)
    raise_for_status(r)
    out = []
    for tab in r.json().get('data') or []:
        if tab.get('tabName') not in PGIM_TABS:
            continue
        for c in tab.get('content') or []:
            path = re.sub(r'^(?:https?:)?/*', '', (c.get('pdfPath') or '').strip())   # stored as //www..., /www... or https://www...
            if path:
                out.append((f'{c.get("title") or ""} {c.get("dateMonthYear") or ""}'.strip(), 'https://' + path))
    return out


# --- WhiteOak Capital: the CMS its Scheme Portfolios page reads (period Monthly, published after the month-end) -----
def whiteoak(month: str) -> list[tuple[str, str]]:
    y, m = _ym(month)
    end = date(y, m, calendar.monthrange(y, m)[1])
    params = {'filters[period][$eq]': 'Monthly', 'filters[published_date][$gt]': end.isoformat(),
              'filters[published_date][$lte]': (end + timedelta(days=60)).isoformat(),
              'pagination[pageSize]': 200, 'populate': 'doc_file'}
    r = _session().get('https://cms.whiteoakamc.com/api/scheme-portfolios', params=params, timeout=TIMEOUT)
    raise_for_status(r)
    out = []
    for row in r.json().get('data') or []:
        a = row.get('attributes') or {}
        f = ((a.get('doc_file') or {}).get('data') or {}).get('attributes') or {}
        url = f.get('url') or a.get('doc_link')
        if url:
            out.append((a.get('doc_name') or '', url))
    return out


# --- 360 ONE: the download list is in the page's own data (Next.js), as fileName / fileUrl pairs ---------------------
ONE360 = 'https://www.360.one/asset/mutual-funds/downloads/'


def one360(month: str) -> list[tuple[str, str]]:
    r = _session().get(ONE360, timeout=TIMEOUT)
    raise_for_status(r)
    text = r.text.replace('\\"', '"').replace('\\/', '/')
    return [(n, u) for n, u in re.findall(r'"fileName":"([^"]*)","fileUrl":"([^"]+)"', text)]


# --- HSBC: the information library page; its portfolio files are served without an extension ---------------------
HSBC = 'https://www.assetmanagement.hsbc.co.in/en/mutual-funds/investor-resources/information-library'


def hsbc(month: str) -> list[tuple[str, str]]:
    return [(t, h) for t, h in links_plain(HSBC, timeout=240) if re.search(r'/mutual-funds/portfolios/document-\d{8}/', h, re.I)]


EDELWEISS = 'https://www.edelweissmf.com/statutory/portfolio-of-schemes'   # refused (403); its files are read (houses._edelweiss)


# --- Bandhan: Disclosure of Detailed Scheme Portfolios > Monthly; one file per scheme, picked scheme by scheme -------
# The list comes from an encrypted service, so the page is driven as a person would: year, month, then each scheme
# in turn; each file's address is the one its row starts downloading (the download itself is cancelled).
BANDHAN = 'https://bandhanmutual.com/statutory-disclosures/scheme-portfolios/monthly-half-yearly'

NO_SHARES = re.compile(r'fixed term|gilt|liquid|overnight|bond|debt|money|sdl|duration|floating|g-sec|gsec|banking (?:&|and) psu'
                       r'|(?:short|long|medium|dynamic).* term|credit risk|gold|silver', re.I)


def saved_list(key: str, month: str) -> list[tuple[str, str]]:
    """The month's (text, address) pairs of saved_lists.json: taken from the house's own page earlier (scripts/mf_saved_lists.py)."""
    from pathlib import Path
    lists = json.loads((Path(__file__).parent / 'saved_lists.json').read_text())
    y, m = _ym(month)
    return [tuple(u) if isinstance(u, list) else (f'Monthly portfolio {calendar.month_name[m]} {y}', u)
            for u in lists.get(key, {}).get(month, [])]


def bandhan(month: str, shares_only: bool = False) -> list[tuple[str, str]]:
    from urllib.parse import parse_qs, urlparse
    y, m = _ym(month)
    out = saved_list('bandhan', month)   # past months, read once scheme by scheme (28 Dec 2026)
    if out:
        return out

    def pick(page, i, label):
        """Open dropdown i and click option `label` (None: list its options and close it); None when not offered."""
        box = page.locator('button[type=button].w-full').nth(i).locator('xpath=..')
        opts = box.locator('li')
        for _ in range(3):   # the list toggles; make sure it is open
            if opts.count():
                break
            box.locator('button').first.click(force=True, timeout=15000)
            page.wait_for_timeout(1000)
        names = [t.strip() for t in opts.all_inner_texts()]
        if label is None or label not in names:
            if opts.count():
                box.locator('button').first.click(force=True, timeout=15000)
            return names if label is None else None
        k = names.index(label)
        opts.nth(k).scroll_into_view_if_needed(timeout=15000)   # the list scrolls; a click lands only on what shows
        # the page asks its server on every pick and shows the last pick's rows until the answer is in: 2 to 40 seconds
        # (28 Dec 2026: a fixed wait of 2.5 s left Feb-Sep 2026 "no schemes listed")
        with page.expect_response(lambda r: 'cms-call' in r.url and r.request.method == 'POST', timeout=60000):
            opts.nth(k).click(timeout=15000)
        page.wait_for_timeout(700)
        return names

    def shown(page, i):
        return page.locator('button[type=button].w-full').nth(i).inner_text().strip()

    with _browser() as b:
        ctx = b.new_context(user_agent=UA, accept_downloads=True)
        page = ctx.new_page()
        try:
            for load in range(3):   # the page sometimes arrives without its lists; load it again
                try:
                    page.goto(BANDHAN, wait_until='networkidle', timeout=90000)
                except Exception:  # noqa: BLE001
                    pass
                page.wait_for_timeout(4000)
                with contextlib.suppress(Exception):   # the push-notification prompt covers the dropdowns
                    page.get_by_text('May be later').click(timeout=3000)
                try:   # a year or month already shown on arrival is not picked: no answer would follow
                    bad = next((label for i, label in ((0, str(y)), (1, calendar.month_name[m]))
                                if shown(page, i) != label and pick(page, i, label) is None), None)
                except Exception:  # noqa: BLE001 - no lists, or no answer in a minute: load the page again
                    bad = calendar.month_name[m]
                    continue
                schemes = [] if bad else (pick(page, 2, None) or [])
                if bad is None and schemes:
                    break
            else:   # a list that stays empty is the page, not the month: load it again (14 Dec 2026, Jan 2026)
                raise ValueError(f'{bad} not offered on the page' if bad else 'no schemes listed for the month')
            on, missing = schemes[0], []   # the scheme shown on arrival
            todo = sorted((s for s in schemes if not (shares_only and NO_SHARES.search(s))), key=lambda s: bool(NO_SHARES.search(s)))
            for attempt in range(4):   # a pick that gets no answer is tried again on a later pass
                missing = []
                for s in todo:
                    try:
                        if on != s and pick(page, 2, s) is None:
                            missing.append(s)
                            continue
                        on = s
                    except Exception:  # noqa: BLE001 - no answer: what the page shows now is not known
                        on = None
                        missing.append(s)
                        continue
                    rows = page.locator('div.flex-1 > div.text-base')
                    try:
                        if not rows.count():
                            missing.append(s)
                        for k in range(rows.count()):
                            text = rows.nth(k).inner_text().strip()
                            with page.expect_download(timeout=20000) as dl:
                                rows.nth(k).evaluate('e => e.click()')
                            url = dl.value.url
                            dl.value.cancel()
                            out.append((text, parse_qs(urlparse(url).query).get('filepath', [url])[0]))
                    except Exception:  # noqa: BLE001 - a download that never starts: the scheme is tried on a later pass
                        missing.append(s)
                todo = missing
                if not todo:
                    break
            if missing:
                import sys
                print(f'bandhan {month}: {len(missing)} of {len(schemes)} schemes showed no file after 4 passes: {missing}',
                      file=sys.stderr)
                short = [s for s in missing if not NO_SHARES.search(s)]
                if short:   # a month without its equity schemes would read as Bandhan having sold them
                    err = ValueError(f'{len(short)} schemes that can hold shares gave no file: {", ".join(short)}'[:250])
                    err.got = out
                    raise err
        finally:
            ctx.close()
    return list(dict.fromkeys(out))   # a scheme tried again adds its rows again


# --- Mahindra Manulife: Mandatory Disclosures > Portfolio Disclosure > Monthly Portfolio Disclosure ------------------
# The downloads list is shown only after the visitor declares "I am NOT a US person / resident of Canada" (the owner
# made that declaration for this collector, 19 Nov 2026). The list arrives encrypted and the page decrypts it in the
# browser, so the page is opened, the declaration clicked, and the list read as the page itself parses it. The files
# (cms.mahindramanulife.com) need nothing more.
MAHINDRA = 'https://www.mahindramanulife.com/downloads'
_CAPTURE = """(() => { const parse = JSON.parse; window.__lists = [];
  JSON.parse = function (t, r) { const v = parse.call(this, t, r);
    try { if (typeof t === 'string' && t.includes('Downloads fetched')) window.__lists.push(t); } catch (e) {}
    return v; }; })();"""


def mahindra_links(listing: dict) -> list[tuple[str, str]]:
    """(title, file) of every file under the 'Monthly Portfolio Disclosure' category of the downloads list."""
    out = []

    def walk(nodes, inside):
        for c in nodes or []:
            here = inside or (c.get('categoryName') or '').strip().lower() == 'monthly portfolio disclosure'
            if here:
                out.extend(((f.get('title') or '').strip(), f.get('fileUrl') or f.get('redirectUrl') or '')
                           for f in c.get('files') or [] if f.get('fileUrl') or f.get('redirectUrl'))
            walk(c.get('subcategories'), here)

    walk(listing.get('data'), False)
    return out


@functools.lru_cache(maxsize=1)
def _mahindra_listing() -> str:
    with _browser() as b:
        ctx = b.new_context(user_agent=UA)
        ctx.add_init_script(_CAPTURE)
        page = ctx.new_page()
        try:
            try:
                page.goto(MAHINDRA, wait_until='domcontentloaded', timeout=90000)
            except Exception:  # noqa: BLE001 - a page that never finishes loading still shows the declaration
                pass
            page.wait_for_timeout(6000)
            with contextlib.suppress(Exception):   # the welcome pop-up covers the page
                page.locator('button[aria-label="Close welcome message"]').first.click(timeout=5000)
            page.get_by_role('button', name=re.compile(r'I AM NOT A US PERSON', re.I)).first.click(timeout=20000)
            for _ in range(30):
                page.wait_for_timeout(1000)
                lists = page.evaluate('() => window.__lists')
                if lists:
                    return lists[-1]
        finally:
            ctx.close()
    raise ValueError('the downloads list did not arrive after the declaration')


def mahindra(month: str) -> list[tuple[str, str]]:
    return mahindra_links(json.loads(_mahindra_listing()))


# --- ICICI Prudential: Downloads > Other Scheme Disclosures > Monthly Portfolio Disclosures --------------------------
# The page's own calls (www.icicipruamc.com static/js, read 19 Nov 2026): the category list, then the files list for
# the Monthly Portfolio Disclosures sub-category, 20 a page, newest first. Each month is one zip of a workbook per
# scheme, at www.icicipruamc.com/blob + its url. The service answers JSON only with the header the site's request code
# sends on every call (env: api); without it the gateway answers the site's 404 page, and a call without a JSON Accept
# gets an F5 "Please enable JavaScript" page, which is not worked around. apimf.icicipruamc.com resets connections
# from outside India, so the list is read on a GitHub runner (the Mutual fund portfolios workflow).
ICICI = ('https://www.icicipruamc.com/media-center/downloads?currentTabFilter=Disclosures'
         '&subCatTabFilter=MonthlyPortfolioDisclosures')
ICICI_API = 'https://apimf.icicipruamc.com/nms/v1/downloads/'
ICICI_BLOB = 'https://www.icicipruamc.com/blob'
ICICI_MONTHLY = 'MONTHLY_PORTFOLIO_DISCSLO_DWND'


def _icici_headers() -> dict:
    import uuid
    return {'User-Agent': UA, 'Accept': 'application/json, text/plain, */*', 'Origin': 'https://www.icicipruamc.com',
            'Referer': 'https://www.icicipruamc.com/', 'Content-type': 'application/json', 'env': 'api',
            'requestAPIId': str(uuid.uuid4())}


def _ist_day(ms: int) -> date:
    from datetime import datetime, timezone
    return datetime.fromtimestamp(ms / 1000, timezone(timedelta(hours=5, minutes=30))).date()


def icici_links(files: list[dict]) -> list[tuple[str, str]]:
    """(title, address) for each entry of the files list."""
    return [((f.get('title') or {}).get('text') or '', ICICI_BLOB + f['url']) for f in files if f.get('url')]


def icici(month: str, max_pages: int = 10) -> list[tuple[str, str]]:
    s = _session()
    r = s.get(ICICI_API + 'categories', params={'userType': 'Investor'}, headers=_icici_headers(), timeout=TIMEOUT)
    raise_for_status(r)
    cat = sub = None
    for c in (r.json().get('success') or {}).get('data') or []:
        for sc in c.get('subCategory') or []:
            if (sc.get('title') or {}).get('code') == ICICI_MONTHLY:
                cat, sub = c, sc
    if sub is None:
        raise ValueError(f'no {ICICI_MONTHLY} sub-category in the categories list')
    y, m = _ym(month)
    out: list[tuple[str, str]] = []
    for pg in range(1, max_pages + 1):
        r = s.post(ICICI_API + 'files', headers=_icici_headers(), timeout=TIMEOUT,
                   json={'categoryId': sub['id'], 'schemeCategory': '', 'userType': 'Investor', 'fileType': 'All',
                         'page': str(pg), 'size': '20', 'filter': [],
                         'categoryName': (cat.get('title') or {}).get('code')})
        raise_for_status(r)
        data = (r.json().get('success') or {}).get('data') or {}
        files = data.get('files') or []
        out += icici_links(files)
        oldest = min((f.get('applicableMonth') or 0 for f in files), default=0)   # ms: the month-end, IST midnight
        if not data.get('isNext') or not files or (oldest and _ist_day(oldest) < date(y, m, 1)):
            break
    return out


# --- AlphaGrep: Disclosures > Portfolio Disclosure, drawn from its content service (Strapi) ------------------------
# www.alphagrepmf.ai is an Angular page; its script reads cmsweb.alphagrepmf.ai/api/portfolios (each entry: a scheme,
# the accordion it sits in - Monthly - a title such as 'October Report', and the workbook). A workbook per scheme.
# The site and the service are behind the CAMS firewall, which blocks machines outside India; a GitHub runner is
# answered (mf-probe, 19 Nov 2026).
ALPHAGREP = 'https://www.alphagrepmf.ai/disclosures'
ALPHAGREP_CMS = 'https://cmsweb.alphagrepmf.ai'


def alphagrep_links(entries: list[dict]) -> list[tuple[str, str]]:
    """(scheme, accordion, title and file name; address) for each entry of /api/portfolios."""
    out = []
    for e in entries:
        f = e.get('file') or {}
        if not f.get('url'):
            continue
        acc = (e.get('accordian_name') or {}).get('Name') or ''
        text = f"{(e.get('scheme') or {}).get('Name') or ''} {acc} portfolio {e.get('title') or ''} {f.get('name') or ''}"
        out.append((' '.join(text.split()), urljoin(ALPHAGREP_CMS, f['url'])))
    return out


def alphagrep(month: str) -> list[tuple[str, str]]:
    s = _session()
    s.headers.update({'Accept': 'application/json, text/plain, */*', 'Origin': 'https://www.alphagrepmf.ai',
                      'Referer': 'https://www.alphagrepmf.ai/'})
    entries: list[dict] = []
    for pg in range(1, 20):
        r = s.get(f'{ALPHAGREP_CMS}/api/portfolios', timeout=TIMEOUT,
                  params={'populate': '*', 'pagination[pageSize]': 100, 'pagination[page]': pg})
        raise_for_status(r)
        d = r.json()
        entries += d.get('data') or []
        if pg >= (((d.get('meta') or {}).get('pagination') or {}).get('pageCount') or 1):
            break
    return alphagrep_links(entries)


# The readers above that drive a page in the shared browser (`_browser`). Playwright's sync API answers only on the
# thread that started it, so scripts/mf_portfolios.py runs the houses using them on its own thread, one after another.
BROWSER_READERS = (bandhan, mahindra)


# --- Abakkus: its statutory page's own data (Strapi) pairs each upload with a title ("November 30, 2026"); some file
# names carry no year ("Final_Monthly_Portfolio_30_Nov", Nov 2026), so the title is read with the address ----------------
ABAKKUS = 'https://www.abakkusmf.com/statutory-disclosures.html'


def abakkus(month: str) -> list[tuple[str, str]]:
    r = _session().get(ABAKKUS, timeout=TIMEOUT)
    raise_for_status(r)
    text = r.text.replace('\\"', '"').replace('\\/', '/')
    pat = r'"title":"([^"]*)","downloadUrl":(?:null|"[^"]*"),"downloadMedia":\{[^{}]*?"url":"(/uploads/[^"]+)"'
    titled = [(t, urljoin(ABAKKUS, u)) for t, u in re.findall(pat, text)]
    return titled + links_plain(ABAKKUS)   # the page's links as before too: a title only adds to them


# --- Baroda BNP Paribas: each list item has the file's name in a <p class="file-name"> ("Monthly Portfolio - all funds
# as on 30th November 2026") beside its link, whose own text is only "Download" and whose file name carries no year
# ("Monthly_Portfolio_BOBBNPMF_30th_Nov_21254.xls", Nov 2026) -----------------------------------------------------------
BARODABNP = 'https://www.barodabnpparibasmf.in/downloads/monthly-portfolio-scheme'
BARODABNP_OLDER = 'https://www.barodabnpparibasmf.in/archivedownload/monthly-portfolio-scheme'


def barodabnp(month: str) -> list[tuple[str, str]]:
    """The page holds the latest month; its Archive page (another address of the same shape, 28 Dec 2026) the earlier ones."""
    out = _baroda_page(BARODABNP)
    if any(calendar.month_name[_ym(month)[1]].lower()[:3] in t.lower() and str(_ym(month)[0]) in t for t, _ in out):
        return out
    try:
        return out + _baroda_page(BARODABNP_OLDER)
    except Exception as exc:  # noqa: BLE001  the archive refused: the month stays named missing
        print(f'barodabnp archive page: {type(exc).__name__}: {str(exc)[:120]}')
        return out


def _baroda_page(page: str) -> list[tuple[str, str]]:
    from bs4 import BeautifulSoup
    r = _session().get(page, timeout=TIMEOUT)
    raise_for_status(r)
    out = []
    for li in BeautifulSoup(r.text, 'lxml').find_all('li'):
        name = li.find(class_='file-name')
        if not name:
            continue
        for a in li.find_all('a', href=True):
            if a['href'].strip() not in ('', '#') and not a['href'].startswith('javascript'):
                out.append((f'{name.get_text(" ", strip=True)} {a.get_text(" ", strip=True)}', urljoin(page, a['href'].strip())))
    print(f'{page}: {len(out)} files', [t[:70] for t, _ in out[:4] + out[-2:]])
    return out + links_plain(page)   # the page's links as before too: the name beside them only adds
