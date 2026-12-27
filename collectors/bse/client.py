"""A polite BSE client for api.bseindia.com.

Endpoints, parameters and caps confirmed with real answers on 12 Oct 2026
(fixtures in tests/fixtures/bse/):

* insider (SEBI PIT): Corp_Regulation_DownloadCSV_ng/w?scripCode=&Regulation=
  &fromDT=YYYYMMDD&ToDate=YYYYMMDD&Isdefault=2, the CSV behind the download
  button of BSE's insider page. Filters on the date reported to BSE; no cap
  seen (01-10 Oct 2026: 368 rows; a 30-day window = the sum of its three
  10-day windows). The JSON form of the same search (getCorp_Regulation_ng)
  stops at 25 rows, newest first, so it can't carry history.
* bulk / block deals: BulkDealData_ng/w?DealType=1|2&sc_code=&FDate=DD/MM/YYYY
  &TDate=DD/MM/YYYY. Filters on the deal date; no cap seen (30 days = the sum
  of three 10-day windows, 1,516 rows).
* SAST: Corporatesast/w?scripcode=&ddlregul=ALL&fromdate=YYYYMMDD&todate=
  YYYYMMDD. Filters on the first acquisition date. Some windows answer []
  although a wider window holds rows for those days (08-14 Mar 2026: [] ;
  01-31 Mar 2026: 315 rows in it), so callers tile and split (events.py).
* announcements: AnnSubCategoryGetData/w?pageno=N&strCat=-1&strPrevDate=YYYYMMDD
  &strScrip=&strSearch=P&strToDate=YYYYMMDD&strType=C&subcategory=-1 (13 Oct
  2026): 50 rows a page, newest first, Table1 ROWCNT the day's count. The
  attachment is at www.bseindia.com/xml-data/corpfiling/AttachLive/<ATTACHMENTNAME>
  (its size equals Fld_Attachsize).
* corporate actions: DefaultData/w?ddlcategorys=E&ddlindustrys=&segment=0
  &strSearch=S&Fdate=YYYYMMDD&TDate=YYYYMMDD&Purposecode=&scripcode=.
  Filters on the ex-date; a year in one call = the sum of its months.
* board meetings: boardmeeting_fno/w?securityName=&txtDate=DD/MM/YYYY
  &txtTodate=DD/MM/YYYY&ddlPurpose=&ddlindustry=&ddlsegment=C, the call behind
  BSE's board-meetings page. Filters on the meeting date, past and ahead (Jul
  2025 and Sep-Dec 2026 answered); no cap seen (Feb 2026: 3,603 meetings = its
  two halves, 3,422 + 181). `Table` holds each meeting once, its purposes
  joined by ';'; `Table1` the earlier dates of meetings that were moved
  (CancelFla 'Revised', same intimation time as the new date in `Table`).
* shareholding pattern: Corp_Shareholding_ng/w?scripcode=&flag=&indtype=, the
  filings list behind BSE's shareholding search. No dates: `flag` is a period
  back from today (1 today, 2 a week, 3 15 days, 4 a month, 5 3 months, 6 a
  year; 12 Oct 2026: flag 6 = 23,818 filings of 5,110 companies). No holdings
  in it: each row links its filing as inline XBRL (XBRLFILES/SHPXBRLDataXML/
  ..._SP.html on www.bseindia.com), SEBI's in-bse-shp taxonomy with NSE's
  context names (parsers.ixbrl_facts).

Same headers as the `bse` package, which the nightly market-cap step already
uses from GitHub's runners. 4-6 s between calls, 3 retries on network errors
and 5xx, a hard stop on 401/403/429. Every answer is stored byte for byte in
raw_v2/ before it is read.

In-page fetch: notes from 09 Oct had BSE's API answering 403 outside a
browser. Plain requests with BSE's own Origin and Referer answer 200 from
here (12 Oct), so they come first; if BSE refuses them, the client moves to
an XHR made from inside a bseindia.com page in headless Chrome (the way BSE's
own pages call the API) for the rest of the run. Its raw copy is the page's
response text in UTF-8, marked `via: in_page_xhr` in the fetch record.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import random
import time
from datetime import date
from urllib.parse import urlencode

import requests

API = 'https://api.bseindia.com/BseIndiaAPI/api/'
HOME = 'https://www.bseindia.com/'
UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) '
      'Chrome/153.0.0.0 Safari/537.36')
HEADERS = {'User-Agent': UA, 'Accept': 'application/json, text/plain, */*', 'Accept-Language': 'en-US,en;q=0.5',
           'Origin': 'https://www.bseindia.com', 'Referer': HOME, 'Connection': 'keep-alive',
           'Sec-Fetch-Site': 'same-site'}
PACE_SECONDS = (4.0, 6.0)
RETRIES = 3
STOP_STATUSES = (401, 403, 429)
INSIDER_CSV_HEAD = 'Security Code,Security Name,Name of Person'


class Blocked(RuntimeError):
    """BSE refused us (401/403/429) or sent something that is not data. Stop."""


class Failed(RuntimeError):
    """Still failing after the retries (network error or 5xx)."""


class Missing(Failed):
    """A filing's file answered 404: that file only, not a refusal."""


def ymd(d: date) -> str:
    return d.strftime('%Y%m%d')


def dmy(d: date) -> str:
    return d.strftime('%d/%m/%Y')


class InPage:
    """api.bseindia.com called by an XHR from inside a bseindia.com page.
    (`fetch` with credentials fails BSE's CORS rule; a plain XHR passes.)"""

    SCRIPT = ("const cb = arguments[arguments.length - 1]; const x = new XMLHttpRequest();"
              "x.open('GET', arguments[0]); x.timeout = 90000;"
              "x.onload = () => cb([x.status, x.getResponseHeader('content-type') || '', x.responseText]);"
              "x.onerror = x.ontimeout = () => cb([0, '', '']); x.send();")

    def __init__(self, driver_factory=None):
        self._factory = driver_factory or self._chrome
        self._driver = None

    @staticmethod
    def _chrome():
        from selenium import webdriver
        from selenium.webdriver.chrome.options import Options
        o = Options()
        for a in ('--headless=new', '--no-sandbox', '--disable-dev-shm-usage', '--disable-gpu',
                  '--disable-blink-features=AutomationControlled', f'--user-agent={UA}'):
            o.add_argument(a)
        d = webdriver.Chrome(options=o)
        d.set_script_timeout(120)
        return d

    def get(self, url: str) -> tuple[int, str, bytes]:
        if self._driver is None:
            self._driver = self._factory()
            self._driver.get(HOME)
        status, ctype, text = self._driver.execute_async_script(self.SCRIPT, url)
        return int(status or 0), ctype, (text or '').encode('utf-8')

    def close(self):
        if self._driver is not None:
            self._driver.quit()
            self._driver = None


class BSEClient:
    def __init__(self, session=None, sleep=time.sleep, rng=None, pace=PACE_SECONDS, raw=None,
                 in_page: InPage | None = None, allow_in_page: bool = True):
        self.raw = raw  # insiders_clean.raw_store.RawStore, or None (dry run)
        self.session = session or requests.Session()
        self.session.headers.update(HEADERS)
        self.sleep, self.rng, self.pace = sleep, rng or random.Random(), pace
        self.in_page, self.allow_in_page = in_page, allow_in_page
        self.via = 'in_page_xhr' if in_page is not None else 'requests'
        self.calls = 0

    def _wait(self):
        if self.calls:
            self.sleep(self.rng.uniform(*self.pace))
        self.calls += 1

    def _fetch(self, url: str, params: dict) -> tuple[int, str, bytes]:
        if self.via == 'in_page_xhr':
            return self.in_page.get(f'{url}?{urlencode(params)}' if params else url)
        r = self.session.get(url, params=params, timeout=45)
        return r.status_code, r.headers.get('Content-Type', ''), r.content

    def get(self, path: str, params: dict, dataset: str, covers: dict | None = None) -> bytes:
        return self.fetch_url(API + path, params, dataset, covers)

    def fetch_url(self, url: str, params: dict, dataset: str, covers: dict | None = None,
                  file: bool = False) -> bytes:
        """`file`: one filing's file (a 404 is Missing, not a refusal), kept
        gzip-compressed in raw_v2 (no timestamp, so the same file is one
        blob), with the SHA-256 of the bytes as sent."""
        last = None
        for _ in range(RETRIES + 1):
            self._wait()
            try:
                status, ctype, body = self._fetch(url, params)
            except requests.RequestException as e:
                last = f'{type(e).__name__}: {e}'
                continue
            if status in STOP_STATUSES and self.via == 'requests' and self.allow_in_page:
                # BSE refused a plain request: the rest of the run goes through the page.
                self.in_page = self.in_page or InPage()
                self.via = 'in_page_xhr'
                try:
                    status, ctype, body = self._fetch(url, params)
                except Exception as e:  # noqa: BLE001 -- no browser: report the refusal itself
                    raise Blocked(f'HTTP {status} from {url}; in-page fetch failed ({type(e).__name__}: {e})') from e
            if status in STOP_STATUSES:
                raise Blocked(f'HTTP {status} from {url} ({self.via})')
            if status == 0 or status >= 500:
                last = f'HTTP {status} from {url} ({self.via})'
                continue
            if status == 404 and file:
                raise Missing(f'HTTP 404 from {url}')
            if status != 200:
                raise Blocked(f'HTTP {status} from {url} ({self.via})')
            if self.raw is not None:
                stored, kw = body, {}
                if file:
                    stored = gzip.compress(body, 9, mtime=0)
                    kw = {'params': dict(params or {}, stored_as='gzip', sha256_as_sent=hashlib.sha256(body).hexdigest()),
                          'content_type': 'application/gzip'}
                try:  # exact bytes first, before any parsing
                    self.raw.put('bse', dataset, stored, url=url, status=status,
                                 **({'params': params, 'content_type': ctype or None} | kw),
                                 covers=dict(covers or {}, via=self.via))
                except Exception as e:  # noqa: BLE001 -- never continue without the raw copy
                    raise Failed(f'raw store write failed: {type(e).__name__}: {e}') from e
            return body
        raise Failed(f'{last} (after {RETRIES} retries)')

    # --- endpoints -----------------------------------------------------------------

    def insider_csv(self, a: date, b: date) -> bytes:
        body = self.get('Corp_Regulation_DownloadCSV_ng/w',
                        {'scripCode': '', 'Regulation': '', 'fromDT': ymd(a), 'ToDate': ymd(b), 'Isdefault': '2'},
                        'insider_csv', {'from': a.isoformat(), 'to': b.isoformat()})
        head = body.decode('utf-8-sig', errors='replace').lstrip()[:200]
        if not head.startswith(INSIDER_CSV_HEAD):
            raise Blocked(f'not the insider CSV ({body[:60]!r})')
        return body

    def _payload(self, path, params, dataset, covers):
        body = self.get(path, params, dataset, covers)
        try:
            return json.loads(body.decode('utf-8', errors='replace'))
        except ValueError:
            raise Blocked(f'not JSON from {path} ({body[:60]!r})') from None

    def _json(self, path, params, dataset, covers):
        payload = self._payload(path, params, dataset, covers)
        rows = payload.get('Table') if isinstance(payload, dict) else payload
        if not isinstance(rows, list):
            raise Blocked(f'JSON without a row list from {path}')
        return rows

    def deals(self, kind: str, a: date, b: date) -> list[dict]:
        deal_type = {'bulk': '1', 'block': '2'}[kind]
        return self._json('BulkDealData_ng/w', {'DealType': deal_type, 'sc_code': '', 'FDate': dmy(a), 'TDate': dmy(b)},
                          f'{kind}_deals_history', {'from': a.isoformat(), 'to': b.isoformat()})

    def sast(self, a: date, b: date) -> list[dict]:
        return self._json('Corporatesast/w', {'scripcode': '', 'ddlregul': 'ALL', 'fromdate': ymd(a), 'todate': ymd(b)},
                          'sast', {'from': a.isoformat(), 'to': b.isoformat()})

    def depository_trades(self, flag: str, a: date, b: date) -> list[dict]:
        """Trades the depositories report themselves, by trade date: flag 0 promoters, 1 other holders of 5% and more
        (raw copy gzip-compressed: up to 7 MB a month)."""
        body = self.fetch_url(API + 'sddsastPM/w', {'Flag': flag, 'FDate': dmy(a), 'TDate': dmy(b), 'scripcode': ''}, 'depository_trades',
                              {'from': a.isoformat(), 'to': b.isoformat(), 'flag': flag}, file=True)
        payload = json.loads(body)
        rows = payload.get('Table') if isinstance(payload, dict) else payload
        if not isinstance(rows, list):
            raise Blocked('JSON without a row list from sddsastPM')
        return rows

    def actions(self, a: date, b: date) -> list[dict]:
        return self._json('DefaultData/w', {'ddlcategorys': 'E', 'ddlindustrys': '', 'segment': '0', 'strSearch': 'S',
                                            'Fdate': ymd(a), 'TDate': ymd(b), 'Purposecode': '', 'scripcode': ''},
                          'corporate_actions', {'from': a.isoformat(), 'to': b.isoformat()})

    def announcements(self, day: date, page: int) -> tuple[list[dict], int | None]:
        """One page (50 rows, newest first) of the filings BSE disseminated on `day`, and BSE's count for the
        day (Table1 ROWCNT). Confirmed 13 Oct 2026: 12 Oct = 1,136 rows in 23 pages, no row on two pages."""
        body = self.get('AnnSubCategoryGetData/w', {'pageno': page, 'strCat': '-1', 'strPrevDate': ymd(day),
                                                    'strScrip': '', 'strSearch': 'P', 'strToDate': ymd(day),
                                                    'strType': 'C', 'subcategory': '-1'},
                        'announcements', {'day': day.isoformat(), 'page': page})
        try:
            payload = json.loads(body.decode('utf-8', errors='replace'))
        except ValueError:
            raise Blocked(f'not JSON from AnnSubCategoryGetData ({body[:60]!r})') from None
        rows = payload.get('Table') if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            raise Blocked('JSON without a row list from AnnSubCategoryGetData')
        total = (payload.get('Table1') or [{}])[0].get('ROWCNT')
        return rows, int(total) if isinstance(total, (int, float)) else None

    def board_meetings(self, a: date, b: date) -> dict:
        """{'Table': meetings in [a, b] by meeting date, 'Table1': moved-from dates}."""
        payload = self._payload('boardmeeting_fno/w', {'securityName': '', 'txtDate': dmy(a), 'txtTodate': dmy(b),
                                                       'ddlPurpose': '', 'ddlindustry': '', 'ddlsegment': 'C'},
                                'board_meetings', {'from': a.isoformat(), 'to': b.isoformat()})
        if not isinstance(payload, dict) or not isinstance(payload.get('Table'), list):
            raise Blocked('board meetings: JSON without a Table list')
        return {'Table': payload['Table'], 'Table1': payload.get('Table1') or []}

    def shareholding_filings(self, flag: int) -> list[dict]:
        """An empty object is asked for once more: BSE answered one on 27 Dec 2026 and the whole list half an hour later."""
        ask = ('Corp_Shareholding_ng/w', {'scripcode': '', 'flag': str(flag), 'indtype': ''}, 'shareholding_filings', {'flag': flag})
        payload = self._payload(*ask)
        if payload in ({}, None):
            self.sleep(20)
            return self._json(*ask)
        rows = payload.get('Table') if isinstance(payload, dict) else payload
        if not isinstance(rows, list):
            raise Blocked('JSON without a row list from Corp_Shareholding_ng/w')
        return rows

    def shareholding_xbrl(self, url: str, covers: dict | None = None) -> bytes:
        """One filing's inline XBRL, as sent (raw copy gzip-compressed)."""
        if url.startswith('/'):
            url = HOME.rstrip('/') + url
        return self.fetch_url(url, {}, 'shareholding_xbrl', covers, file=True)

    def rights_issues(self) -> list[dict]:
        """Every rights issue on BSE's Public Issues page, with the links of its two XBRL filings (in-principle, listing)."""
        payload = self._payload('Pubissues_FurtherIssuesummary_RI_isd_ng/w', {'fromdt': '', 'todt': '', 'company': ''},
                                'rights_issues', None)
        rows = payload.get('table') if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            raise Blocked('rights issues: JSON without a row list')
        return rows

    def preferential_issues(self) -> list[dict]:
        """Each company's latest preferential issue, with the links of its two XBRL filings (in-principle, listing)."""
        payload = self._payload('Pubissues_FurtherIssuesummary_Pref_isd_ng/w', {'fromdt': '', 'todt': '', 'company': ''},
                                'preferential_issues', None)
        rows = payload.get('table') if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            raise Blocked('preferential issues: JSON without a row list')
        return rows

    def buybacks(self, route: str) -> list[dict]:
        """Buyback offers with their XBRL filings before and after: `tender` or `open` (market). Latest per company."""
        path = {'tender': 'Mkt_Pubissues_FIS_BuybackTenderoffer_isd_ng/w', 'open': 'Pubissues_FIS_Buyback_Openmkt_isd_ng/w'}[route]
        payload = self._payload(path, {'fromdt': '', 'todt': '', 'company': ''}, f'buybacks_{route}', None)
        rows = payload.get('table') if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            raise Blocked(f'buybacks {route}: JSON without a row list')
        return rows

    def pledges(self, code: str) -> list[dict]:
        """Every Reg 31 event of one company, newest first."""
        return self._json('SastPledge/w', {'scripcode': code}, 'pledges', {'bse_code': code})

    def results_recent(self, flag: int) -> list[dict]:
        """Results filed lately, all companies (checked 27 Dec 2026): 1 = the last day, 2 = a week, 3 = 15 days, 4 = a
        month. Longer periods time out."""
        return self._json('Corp_FinanceResult_ng_new/w', {'SCRIP_CD': '', 'FlagDur': flag, 'HFQ': '', 'ISUBGROUP_CODE': '',
                                                          'segment': 'C'}, 'results_recent', {'flag': flag})

    def results_list(self, code: str) -> list[dict]:
        """Every results filing of one company, with its XBRL links (raw copy gzip-compressed: ~130 rows a company)."""
        body = self.fetch_url(API + 'Result_Arch_ng/w', {'scrip_cd': code}, 'results_list', {'bse_code': code}, file=True)
        try:
            payload = json.loads(body.decode('utf-8', errors='replace'))
        except ValueError:
            raise Blocked(f'not JSON from Result_Arch_ng ({body[:60]!r})') from None
        rows = payload.get('Table') if isinstance(payload, dict) else payload
        return rows if isinstance(rows, list) else []

    def filing_xml(self, url: str, dataset: str, covers: dict | None = None) -> bytes:
        """One filing's XBRL from BSE's file store, as sent (raw copy gzip-compressed)."""
        return self.fetch_url(HOME.rstrip('/') + url if url.startswith('/') else url, {}, dataset, covers, file=True)

    def close(self):
        if self.in_page is not None:
            self.in_page.close()
