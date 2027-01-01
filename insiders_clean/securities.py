"""One security per row, whatever the source called it.

Sources, in order of trust for identity (symbol/code -> ISIN, official name):

1. NSE's own equity lists (EQUITY_L.csv, SME_EQUITY_L.csv), fetched nightly.
2. BSE's own securities list, already collected nightly by
   scripts/bse_market_cap.py (code, ISIN, name) and stored with the market
   cap reference file.
3. The Value Research export in reference_data/ (01 Sep 2026). It is the
   only source of sector and industry, so it is still read for those, but it
   loses to the exchange lists on identity: it is a one-off snapshot, misses
   SME and newly listed companies, and keeps old ISINs after a face-value
   change (Anlon Healthcare: INE0Y8W01017 in the export, INE0Y8W01025 on
   NSE's list today). Sector is joined by symbol/code, not ISIN, so it
   survives such a change.

A row that no source can place is kept, with its ISIN left empty and
`match` = 'unmatched', and listed in the cleaning report.
"""
from __future__ import annotations

import re

import pandas as pd

from . import market_cap, symbols
from .missing import is_missing

_SUFFIX_RE = re.compile(r'[\s,.]*\b(limited|ltd|ltd\.)\.?\s*$', re.IGNORECASE)
_VOWELS = set('AEIOU')
# Acronyms with a vowel that title case would spoil ("Sbi Mutual Fund", "Huf" on Today, 23 Oct 2026).
_ACRONYMS = frozenset('SBI ICICI HDFC IDFC IDBI IIFL UTI LIC ITC DSP PPFAS HUF AMC AIF ETF FPI IPO OFS ESOP AU UCO IOB IFCI '
                      'ONGC GAIL BHEL BEML IRB IRCON IOC ACC ABB EIH PVR IRFC IREDA HUDCO IRCTC NALCO SAIL CESC REC PFC '
                      'HCL TCS UPL DLF JSW TVS GMR KEC KPIT NLC HAL BEL RVNL ITI'.split())


_NAME_NOISE = re.compile(r'\b(limited|ltd|the|and|co|company|corporation|corp|pvt|private)\b|[^a-z0-9]+')


def norm_name(name) -> str:
    """A company name reduced to what identifies it: lower case, "&" read as "and", corporate words and punctuation dropped.
    Empty (never matches) when fewer than six letters remain: a short name is too ambiguous."""
    if is_missing(name):
        return ''
    s = _NAME_NOISE.sub(' ', str(name).lower().replace('&', ' and '))
    s = ' '.join(s.split())
    return s if len(s.replace(' ', '')) >= 6 else ''


RIGHTS_SYMBOL = re.compile(r'-RE\d*$')
TRUST_NAME = re.compile(r'\b(invit|reit|trust)\b', re.I)


def is_rights_entitlement(symbol) -> bool:
    """A rights entitlement trades under its company's symbol with "-RE" (ADANI-RE, OLAELEC-RE1): a right to buy a share,
    at a fraction of the share's price, and never a deal in the share itself."""
    return not is_missing(symbol) and bool(RIGHTS_SYMBOL.search(str(symbol).strip().upper()))


def names_agree(a, b) -> bool:
    """Two company names open with the same two words (one, where a name has only one). A trust never agrees with a company:
    "IRB InvIT Fund" is not "IRB Infrastructure Developers"."""
    if bool(TRUST_NAME.search(str(a))) != bool(TRUST_NAME.search(str(b))):
        return False
    x, y = (_NAME_NOISE.sub(' ', str(n).lower().replace('&', ' and ')).split() for n in (a, b))
    n = min(2, len(x), len(y))
    return n > 0 and x[:n] == y[:n]


def display_name(name) -> str | None:
    """Short readable company name: corporate suffix dropped, and an
    all-capitals name put into title case. Mixed-case names from the
    exchanges are already written the company's way and are left alone."""
    if is_missing(name):
        return None
    s = re.sub(r'\s*-?\s*\$+$', '', re.sub(r'\s+', ' ', str(name)).strip())     # BSE's own mark after a name: 'Hitech Corporation Ltd-$'
    if not s:
        return None
    s = _SUFFIX_RE.sub('', s).strip() or s
    if s.upper() == s and any(ch.isalpha() for ch in s):
        s = ' '.join(_title_word(w) for w in s.split(' '))
    return s


def _title_word(w: str) -> str:
    letters = [ch for ch in w if ch.isalpha()]
    # Keep likely acronyms (NTPC, BSE, M&M) in capitals: no vowels, or a
    # one/two-letter token. Everything else is title-cased.
    if not letters or len(letters) <= 2 or not (set(letters) & _VOWELS) or ''.join(letters).upper() in _ACRONYMS:
        return w
    return w[:1].upper() + w[1:].lower()


def _clean_cols(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = [re.sub(r'[\s_]+', '_', str(c).strip()).upper() for c in df.columns]
    return df


def nse_list_frame(*frames: pd.DataFrame) -> pd.DataFrame:
    """Normalise NSE's EQUITY_L / SME_EQUITY_L CSVs (their headers differ:
    'NAME OF COMPANY' with leading spaces vs 'NAME_OF_COMPANY') to
    symbol, name, isin, series."""
    out = []
    for f in frames:
        if f is None or f.empty:
            continue
        f = _clean_cols(f)
        market = (f['SOURCE_MARKET'].astype(str).str.strip().str.lower()
                  if 'SOURCE_MARKET' in f else pd.Series('equities', index=f.index))
        out.append(pd.DataFrame({
            'nse_symbol': f['SYMBOL'].astype(str).str.strip().str.upper(),
            'name': f['NAME_OF_COMPANY'].astype(str).str.strip(),
            'isin': f['ISIN_NUMBER'].astype(str).str.strip(),
            'series': f['SERIES'].astype(str).str.strip(),
            'market': market,
        }))
    if not out:
        return pd.DataFrame(columns=['nse_symbol', 'name', 'isin', 'series', 'market'])
    return pd.concat(out, ignore_index=True).drop_duplicates('nse_symbol')


def bse_list_frame(market_cap_rows) -> pd.DataFrame:
    """BSE rows of the market-cap reference file: numeric scrip code,
    ISIN, company name, market cap (Rs.)."""
    rows = [r for r in (market_cap_rows or [])
            if str(r.get('symbol', '')).isdigit() and r.get('source') != 'cross_exchange_alias']
    if not rows:
        return pd.DataFrame(columns=['bse_code', 'name', 'isin', 'market_cap'])
    df = pd.DataFrame(rows)
    return pd.DataFrame({
        'bse_code': df['symbol'].astype(str).str.strip(),
        'name': df.get('company_name'),
        'isin': df.get('isin'),
        'market_cap': pd.to_numeric(df.get('market_cap'), errors='coerce'),
        # BSE's official security-group classification is the available segment signal
        # for BSE-only issuers. Group M is the BSE SME board; preserve it for filtering.
        'bse_group': df.get('group', pd.Series(index=df.index, dtype=object)).astype(str).str.strip().str.upper(),
    }).drop_duplicates('bse_code')


SPLIT_RATIOS = (2, 3, 4, 5, 6, 8, 10, 20)


class SecurityMaster:
    """Lookups from any identifier a source row might carry to one ISIN,
    plus the per-ISIN record (names, both exchange identifiers, sector,
    market cap) that becomes the clean `securities` table."""

    def __init__(self, vr_master: pd.DataFrame | None = None, nse_list: pd.DataFrame | None = None,
                 bse_list: pd.DataFrame | None = None, market_cap_rows=None):
        self.by_nse: dict[str, str] = {}
        self.by_bse: dict[str, str] = {}
        self.records: dict[str, dict] = {}
        self._sector_by_nse: dict[str, tuple] = {}
        self._sector_by_bse: dict[str, tuple] = {}
        self._prefix_cache: dict[str, str | None] = {}
        self._worked_cap: dict = {}          # shares in issue x the latest close (use_shares)
        self._now: dict = {}                 # isin -> the company's ISIN today (now)
        self._lines: tuple | None = None
        self.cap_from_shares: set = set()    # ISINs where neither exchange's agreed with shares x close: that is used
        self.cap_from_bse: set = set()       # ISINs whose NSE market cap was out of date
        self._name_index: dict | None = None
        self.bse_group_by_code: dict[str, str] = {}
        self.sme_isins: set[str] = set()
        self.main_board_isins: set[str] = set()
        self.symbol_days = None      # symbols.SymbolDays: who used an NSE symbol on a day (use_symbol_days)
        nse_sme_isins, main_isins, bse_sme_isins = set(), set(), set()
        if nse_list is not None and not nse_list.empty and 'market' in nse_list:
            market = nse_list['market'].astype(str).str.strip().str.casefold()
            nse_sme_isins = set(nse_list.loc[market.eq('sme'), 'isin'].astype(str).str.strip()) - {''}
            main_isins = set(nse_list.loc[market.ne('sme'), 'isin'].astype(str).str.strip()) - {''}
        if bse_list is not None and not bse_list.empty and {'bse_group', 'isin'} <= set(bse_list.columns):
            groups = bse_list['bse_group'].astype(str).str.strip().str.upper()
            bse_sme_isins = set(bse_list.loc[groups.isin({'M', 'MT', 'MS', 'TS'}), 'isin'].astype(str).str.strip()) - {''}
        # A main-board NSE listing wins when the same ISIN also appears on an SME list
        # or carries a stale BSE SME group after migration.
        self.main_board_isins = main_isins
        self.sme_isins = (nse_sme_isins | bse_sme_isins) - main_isins
        nse_mcap = {}
        for r in market_cap_rows or []:
            sym = str(r.get('symbol', '')).strip().upper()
            if sym and not sym.isdigit() and r.get('source') != 'cross_exchange_alias':
                nse_mcap[sym] = r.get('market_cap')

        # Lowest trust first, so each later source overwrites identity.
        if vr_master is not None and not vr_master.empty:
            for r in vr_master.fillna('').to_dict('records'):
                isin = str(r.get('isin', '')).strip()
                sym = str(r.get('nse_symbol', '')).strip().upper()
                code = str(r.get('bse_scrip_code', '')).strip()
                sector = (r.get('sector') or None, r.get('industry') or None, r.get('mcap_category') or None)
                if sym:
                    self._sector_by_nse[sym] = sector
                if code:
                    self._sector_by_bse[code] = sector
                if isin:
                    self._put(isin, r.get('security'), 'vr_master', nse=sym or None, bse=code or None)
        if bse_list is not None and not bse_list.empty:
            for r in bse_list.to_dict('records'):
                code = str(r.get('bse_code') or '').strip()
                group = str(r.get('bse_group') or '').strip().upper()
                if code and group and group not in {'NAN', 'NONE', '<NA>'}:
                    self.bse_group_by_code[code] = group
                if r.get('isin') and isinstance(r['isin'], str):
                    self._put(r['isin'].strip(), r.get('name'), 'bse_list', bse=r['bse_code'],
                              bse_mcap=r.get('market_cap'))
        if nse_list is not None and not nse_list.empty:
            for r in nse_list.to_dict('records'):
                if r.get('isin'):
                    self._put(r['isin'], r.get('name'), 'nse_list', nse=r['nse_symbol'],
                              nse_mcap=nse_mcap.get(r['nse_symbol']))
        for sym, isin in self.by_nse.items():
            if nse_mcap.get(sym) is not None:
                self.records[isin]['nse_market_cap'] = nse_mcap[sym]

    def _put(self, isin, name, source, nse=None, bse=None, nse_mcap=None, bse_mcap=None):
        rec = self.records.setdefault(isin, {'isin': isin, 'name': None, 'name_source': None,
                                             'nse_symbol': None, 'bse_code': None,
                                             'nse_market_cap': None, 'bse_market_cap': None})
        if name and str(name).strip():
            rec['name'], rec['name_source'] = str(name).strip(), source
        if nse:
            rec['nse_symbol'] = nse
            self.by_nse[nse] = isin
        if bse:
            rec['bse_code'] = bse
            self.by_bse[bse] = isin
        if nse_mcap is not None:
            rec['nse_market_cap'] = nse_mcap
        if bse_mcap is not None:
            rec['bse_market_cap'] = bse_mcap

    def _by_name(self) -> dict:
        """normalised company name -> ISIN, for names that belong to exactly one ISIN (built once)."""
        if self._name_index is None:
            seen: dict = {}
            for isin, rec in self.records.items():
                key = norm_name(rec.get('name'))
                if key:
                    seen.setdefault(key, set()).add(isin)
            self._name_index = {k: next(iter(v)) for k, v in seen.items() if len(v) == 1}
        return self._name_index

    def use_symbol_days(self, spans: pd.DataFrame | None) -> None:
        """NSE rows with a date are then looked up in that day's price file first (symbols.py), today's list second."""
        self.symbol_days = symbols.SymbolDays(spans) if spans is not None and len(spans) else None
        self._by_line, listed = {}, set(self.by_nse.values())
        for i in self.records:      # the present ISIN of a line: the one NSE lists, where a split left two on record
            if isinstance(i, str) and (i[:9] not in self._by_line or i in listed):
                self._by_line[i[:9]] = i

    def _on_the_day(self, symbol: str, day) -> str | None:
        line = self.symbol_days.line(symbol, day)
        if line is None:
            return None
        return self._by_line.get(line) or self.symbol_days.last_isin[line]

    def now(self, isin: str | None) -> str | None:
        """The company's ISIN today: a split gives it a new one with the same first nine characters. Moved only when the row's
        own has no market cap at either exchange and exactly one other of the same line has (JSW Dulux, Infibeam, 28 Dec 2026)."""
        if not isin or isin in self._now:
            return self._now.get(isin) if isin else isin
        live = lambda i: any((self.records.get(i) or {}).get(c) for c in ('nse_market_cap', 'bse_market_cap'))     # noqa: E731
        if self._lines is None or self._lines[0] != len(self.records):
            lines: dict = {}
            for i in self.records:
                lines.setdefault(str(i)[:9], []).append(i)
            self._lines = (len(self.records), lines)
        others = [] if live(isin) else [i for i in self._lines[1].get(str(isin)[:9], []) if i != isin and live(i)]
        self._now[isin] = others[0] if len(others) == 1 else isin
        return self._now[isin]

    def resolve(self, exchange: str, symbol=None, isin=None, name=None, day=None) -> tuple[str | None, str]:
        """`_resolve`, and the ISIN the company has today where a split has changed it."""
        got, how = self._resolve(exchange, symbol, isin, name, day)
        return self.now(got), how

    def _resolve(self, exchange: str, symbol=None, isin=None, name=None, day=None) -> tuple[str | None, str]:
        """(isin, how). `how` is one of: native_isin, symbol, symbol_on_the_day, code, prefix, name, rights_entitlement (no ISIN: not the share), unmatched. `day`: the trade's day. `name` (the filing's company name) is
        the last resort, taken only when it equals exactly one listed company's name once "Limited", "Ltd" and punctuation are
        set aside (owner, 28 Nov 2026: holds are to be solved, not left); never a guess between several."""
        if isin and isinstance(isin, str) and isin.strip():
            return isin.strip(), 'native_isin'
        hit_name = self._by_name().get(norm_name(name)) if not is_missing(name) else None
        if is_missing(symbol):
            return (hit_name, 'name') if hit_name else (None, 'unmatched')
        if is_rights_entitlement(symbol):
            return None, 'rights_entitlement'
        key = str(symbol).strip()
        if key.endswith('.0') and key[:-2].isdigit():
            key = key[:-2]
        if exchange == 'bse' or key.isdigit():
            hit = self.by_bse.get(key)
            if hit:
                return hit, 'code'
            # BSE rows sometimes carry the alpha scrip ID; it may also be an
            # NSE symbol for a cross-listed company.
        hit = self.by_nse.get(key.upper())
        if exchange == 'nse' and self.symbol_days is not None and day is not None and not pd.isna(day):
            then = self._on_the_day(key, day)
            if then and (not hit or then[:9] != hit[:9]):      # renamed since, reused by another company, or gone from today's list
                return then, 'symbol_on_the_day'
        if hit:
            return hit, 'symbol'
        prefix = self._unique_prefix(key.upper())
        # the name printed beside the symbol must be the company's (27 Dec 2026: NHIT, a highway trust, was read as Narayana
        # Hrudayalaya by its NH, and Rs 7,319 cr of the trust's deals went to the hospital)
        if prefix and (is_missing(name) or names_agree(name, (self.records.get(prefix) or {}).get('name'))):
            return prefix, 'prefix'
        return (hit_name, 'name') if hit_name else (None, 'unmatched')

    def writer_isin(self, isin, symbol=None, name=None) -> str | None:
        """The ISIN the nightly writer put on a row, for a row nothing here resolves. Its own symbol lookup also takes a
        prefix, so it is refused under the same test: not for a rights entitlement, nor where the ISIN's symbol only opens
        like the row's and the company named is another."""
        if is_missing(isin) or is_rights_entitlement(symbol):
            return None
        rec = self.records.get(str(isin).strip()) or {}
        theirs, ours = str(rec.get('nse_symbol') or '').upper(), str(symbol or '').strip().upper()
        opens_alike = theirs and ours and theirs != ours and (theirs.startswith(ours) or ours.startswith(theirs))
        if opens_alike and not is_missing(name) and not names_agree(name, rec.get('name')):
            return None
        return isin

    def _unique_prefix(self, sym: str) -> str | None:
        """NSE disclosure feeds sometimes use an older or longer symbol
        (ATHERENERG vs ATHER). Accept only a unique prefix match, never a
        guess between several (TATA would match nine tickers)."""
        if len(sym) < 4 or sym.isdigit():
            return None
        if sym not in self._prefix_cache:  # one scan per symbol, not per row
            cands = {s for s in self.by_nse if s.startswith(sym) or sym.startswith(s)}
            self._prefix_cache[sym] = self.by_nse[next(iter(cands))] if len(cands) == 1 else None
        return self._prefix_cache[sym]

    def use_shares(self, shares: pd.DataFrame | None, closes: pd.DataFrame | None, steps: pd.DataFrame | None = None) -> None:
        """Shares in issue x the latest BSE close per ISIN: the judge where the two exchanges' market caps disagree."""
        if shares is None or shares.empty or closes is None or closes.empty:
            return
        last = closes.sort_values('date').drop_duplicates('isin', keep='last')
        last = last[last['date'] >= last['date'].max() - pd.Timedelta(days=10)].set_index('isin')['close']
        n = shares.sort_values('quarter_end').drop_duplicates('isin', keep='last').reset_index(drop=True)
        if steps is not None and len(steps):     # a split or bonus since the filing (Bosch, 20 for 1 after September)
            n['total_shares'] = n['total_shares'] * market_cap.grown(n['isin'], n['quarter_end'], pd.Series(closes['date'].max(), index=n.index), steps)
        n = n.set_index('isin')['total_shares']
        self._worked_cap = (n * last).dropna().to_dict()

    def _market_cap(self, isin, rec):
        """NSE's figure, BSE's where NSE has none. Where they are over 15% apart one of them is out of date (HMT: NSE 2,360
        cr, BSE 7,602 cr): BSE's is taken only when it agrees with shares x close and NSE's does not. Where neither agrees, shares
        x close itself is used (HMT: NSE 2,379, BSE 7,617; right is about 1,797 on the count its results give, `market_cap.counted_by_results`), unless it is off by a bonus
        or split ratio, when the shares filing is the one behind (Bosch, 20 for 1 after September)."""
        nse, bse = rec['nse_market_cap'], rec['bse_market_cap']
        worked = self._worked_cap.get(isin)
        ratio = lambda v: any(abs(max(v, worked) / min(v, worked) / k - 1) <= .01 for k in SPLIT_RATIOS)     # noqa: E731
        if nse is None:
            # BSE alone: its figure leaves out shares allotted and not yet listed (Advance Multitech: 304 cr against 1,029 cr).
            # Beyond five times, nearly all the shares are outside the market and its price says little (Integra Switchgear: 36 against 2,286)
            if bse and worked and 1.15 * bse < worked <= market_cap.FILED_AHEAD[1] * bse and not ratio(bse):
                self.cap_from_shares.add(isin)
                return worked
            return bse
        if not bse or not nse or not worked or max(nse, bse) <= 1.15 * min(nse, bse):
            return nse
        off = lambda v: max(v, worked) / min(v, worked)     # noqa: E731
        if off(bse) <= 1.15 < off(nse):
            self.cap_from_bse.add(isin)
            return bse
        if off(nse) > 1.15 and off(bse) > 1.15 and not ratio(nse) and not ratio(bse):
            self.cap_from_shares.add(isin)
            return worked
        return nse

    def record(self, isin) -> dict | None:
        rec = self.records.get(isin)
        if rec is None:
            return None
        sector = (self._sector_by_nse.get(rec['nse_symbol'] or '')
                  or self._sector_by_bse.get(rec['bse_code'] or '') or (None, None, None))
        mcap = self._market_cap(isin, rec)
        bse_group = self.bse_group_by_code.get(str(rec.get('bse_code') or '').strip())
        bse_sme_group = bse_group in {'M', 'MT', 'MS', 'TS', 'SME', 'BSE SME'}
        is_sme = isin in self.sme_isins or (bse_sme_group and isin not in self.main_board_isins)
        return {**rec, 'display_name': display_name(rec['name']), 'sector': sector[0],
                'industry': sector[1], 'mcap_category': sector[2], 'market_cap': mcap,
                'bse_group': bse_group, 'is_sme': is_sme, 'is_sme_listing': is_sme}

    def frame(self, isins=None) -> pd.DataFrame:
        keys = self.records if isins is None else [i for i in dict.fromkeys(isins) if i in self.records]
        return pd.DataFrame([self.record(i) for i in keys])
