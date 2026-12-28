"""Mutual fund month-end portfolios: what each fund house held, stock by stock, and what changed in the month.

Source: every fund house publishes its schemes' portfolios as on the last day of each month, by the 10th of the next
(SEBI Master Circular for Mutual Funds; AMFI's Portfolio Disclosure page links each house's page). The file is a
workbook, one sheet per scheme, with a header row holding "ISIN" and "Quantity" (the SEBI format), sometimes zipped,
sometimes the old .xls format. This module reads any of them the same way and never guesses a column:

    parse_workbook(body, filename) -> one row per holding line: sheet, scheme, isin, name, quantity, value_lakh,
                                      pct_aum (as filed: a fraction or a percent, see `pct_scale`)

NPS pension fund managers file the PFRDA form the same way (a sheet per scheme: Particulars, ISIN No., Industry,
Quantity or No of Units, Market Value, % of Portfolio), with the value in rupees, not lakh: the house says which
(`value_unit`), and `value_lakh` is always lakh.

A sheet without such a header row is skipped and counted (index sheets, notes). Only equity shares are kept for the
stock tables (`is_equity`: an INE ISIN whose security code is 01, the depositories' code for equity shares); every
other line is counted, not dropped silently, and kept: `parse_workbook_lines` gives every filled row of every sheet
read, with its kind (equity, debt, money market, cash, derivative, other), and every sheet skipped with its reason
(archive/mf_lines/ and archive/mf_sheets_skipped/, scripts/mf_portfolios.py).

    holdings(rows, amc, month)       -> one row per fund house, month and ISIN: shares, value, schemes
    changes(cur, prev, factors)      -> shares added or cut in the month per fund house and ISIN, a split or bonus
                                        between the two month-ends applied to the earlier count first
    by_stock(changes)                -> per ISIN: fund houses adding, cutting, starting, exiting, net shares

Coverage is never claimed: `coverage()` compares the shares the collected houses hold with the mutual-fund holding the
company itself filed in its shareholding pattern (a quarter end), so the page can say how much of the industry the
month's figures cover.
"""
from __future__ import annotations

import io
import json
import difflib
import re
from fractions import Fraction
import zipfile

import numpy as np
import pandas as pd

ISIN = re.compile(r'^IN[A-Z0-9]{9}[0-9]$')
# Index funds, ETFs and funds of funds buy by rule, not by choice (a new total-market index fund buys 500 stocks in
# its first month): their shares are kept apart so "funds adding" means a fund manager's decision.
PASSIVE = re.compile(r'\betf\b|exchange traded|index fund|\bindex\b|\bnifty\b|\bsensex\b|\bbse \d|\bbse (?:total|sensex|midcap|smallcap|'
                     r'bharat|india|psu|healthcare|it|power|capital|select)|\bidx\b|\bindx\b|fund of funds?|\bfof\b|arbitrage', re.I)
HEADER_SCAN = 40      # rows from the top of a sheet searched for the header row
BLOCK = re.compile(r'^scheme\s*:\s*', re.I)   # 'SCHEME: UTI - Large Cap Fund', a scheme's title row
SCHEME_SCAN = 12      # rows from the top searched for the scheme name
SCHEME_TITLE_MAX = 400   # a title cell this long or longer is a note, not the scheme's name (HDFC Multi Asset, Nov 2026:
                         # 202 characters with its '(Formerly known as ...)'; under 200 the sheet's code MY2005 was used)
VALUE_UNIT = {'lakh': 1.0, 'rupee': 1e5}   # the filed market value / this = Rs lakh


def is_equity(isin: pd.Series) -> pd.Series:
    s = isin.astype(str)
    return s.str.startswith('INE') & s.str[7:9].eq('01')


def held_shares(rows: pd.DataFrame) -> pd.DataFrame:
    """The lines that are shares a scheme holds: an equity ISIN and a quantity, and not a future filed under the company's ISIN (`_is_future`).
    The futures stay in the rows (`future`) and in the line and hedge archives; they are never counted as shares, long or short."""
    if not len(rows):
        return rows
    eq = is_equity(rows['isin']) & rows['quantity'].notna()
    return rows[eq & ~rows['future'].fillna(False).astype(bool)] if 'future' in rows else rows[eq]


def _is_future(section: str | None, section_kind: str | None, quantity) -> bool:
    """A stock future filed with the company's own ISIN: a line under a derivatives heading ('(a) Index / Stock Futures', 'Futures'), or one
    of fewer than no shares (Tata files its short futures among the shares). Told by the heading, never by the ISIN: Quant put a futures code
    there until August 2026 and the company's ISIN from September, and Rs 6,277 Cr of long futures read as shares bought that month."""
    under = section_kind == 'derivative' and not re.search(r'equity related', section or '', re.I)
    return bool(under or (pd.notna(quantity) and quantity < 0))


_MARK = re.compile(r'[^\w\s.,()&\'"/-]+\s*$')      # a footnote mark at the end of a name: 'SHRIRAM FINANCE LTD.^'


def _marked_futures(name: pd.Series, quantity: pd.Series, future: pd.Series) -> pd.Series:
    """`future` with the long futures one file lists among its shares, told by the mark all its short ones carry. Tata puts '^' on every future
    (November 2025, Shriram Finance: 557,500 shares and a second line of 1,072,500 marked '^' in one fund). The mark alone says nothing:
    Invesco, Franklin and DSP put '^' on ordinary shares, so it counts only in a file whose lines of fewer than no shares all carry it."""
    q = pd.to_numeric(quantity, errors='coerce')
    mark = name.fillna('').astype(str).str.extract(f'({_MARK.pattern})', expand=False).fillna('').str.strip()
    short = set(mark[q.lt(0)])
    return future | mark.isin(short) if len(short) == 1 and '' not in short and int(q.lt(0).sum()) >= 5 else future


def _norm(v) -> str:
    return re.sub(r'\s+', ' ', str(v)).strip().lower() if v is not None and not (isinstance(v, float) and pd.isna(v)) else ''


# A title naming the whole house, not a scheme: 'ITI Mutual Fund', 'ITI MUTUAL FUND (LIVE SCHEMES)' (ITI's every sheet
# from August 2026, above the scheme's own name; read as the scheme until 13 Dec 2026, so all ITI's schemes were one).
_HOUSE_TITLE = re.compile(r' mutual fund\W*(?:\([^()]*\)\W*)?$')
# The rule a file is made under, printed above the scheme's name: '( Pursuant to Regulation 59A of Securities and Exchange Board of India
# (Mutual Funds) Regulations ...' (Motilal Oswal, April 2026: its 66 schemes read as one of that name until 27 Dec 2026).
_RULE_TITLE = re.compile(r'^\W*(?:pursuant to|as per|in terms of|under)\b.*\bregulations?\b')


# The scheme's name inside the statement's own title: 'PORTFOLIO STATEMENT OF EDELWEISS BSE TOP 10 BANK ETF AS ON NOVEMBER 30, 2026',
# 'MONTHLY PORTFOLIO STATEMENT OF ZERODHA CASE NIFTY 50 INDEX FUND FOR OCTOBER 2026'. Until 28 Dec 2026 those houses' schemes went by
# the sheet's code (EEBTBE, ZNFTY), so index funds and ETFs read as a manager's choice.
_STATEMENT_OF = re.compile(r'^\W*(?:monthly |fortnightly |half[- ]yearly )?portfolio (?:statement )?of (?:the )?(.{6,}?)\s*'
                           r'(?:\bas (?:on|at|of)\b|\bfor (?:the )?(?:month|period|fortnight)\b|(?:\bfor )?\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*,? ?20\d\d\b)', re.I)


# 'DETAILS OF PORTFOLIO FOR - SCHEME E- TIER I' (HDFC Pension). Its first line names the manager, so all its schemes read as one; and this
# title is left over from another sheet in some months ('SCHEME NPS VATSALYA' on the Sanchay sheet, June to October 2026), while the tab is
# right in every month. So the sheet's own name is the scheme (28 Dec 2026).
_NPS_TITLE = re.compile(r'^\W*details of portfolio for\W*scheme\b', re.I)


# A house's own number in front of the name: 'IB71-Groww Nifty Smallcap 250Mom Qlty100 Indx' (Groww), 'WCFL-THE WEALTH COMPANY FLEXI CAP FUND'.
_CODED = re.compile(r'^((?:ib\d\d|wc[a-z]{2}))\s*-\s*(?=\S)', re.I)
# A specialised investment fund (SEBI, 2025): a house's long-short product, in its fund file some months and in a file of its own in others.
SIF = re.compile(r'\blong[ -]short\b|\bsif\b', re.I)


def _scheme(rows: list) -> str | None:
    """The scheme's name from the top of the sheet: the cell after 'Scheme name', or the first cell naming a fund
    (under 200 characters; a longer one, up to SCHEME_TITLE_MAX, only when the sheet has no shorter one)."""
    first, long_first, stated, index, house = None, None, None, None, None
    for r in rows[:SCHEME_SCAN]:
        cells = [c for c in r if _norm(c)]
        for i, c in enumerate(cells):
            t = _norm(c)
            if 'scheme name' in t or re.match(r'name of (?:the )?scheme', t):   # 'Name Of Scheme :' (NPS, SBI)
                rest = cells[i + 1:]
                if rest:
                    return str(rest[0]).strip()
                tail = str(c).split(':', 1)[-1].strip()
                if tail and _norm(tail) != t:
                    return tail
            if 'fund manager name' in t:       # HDFC Pension's first line names the manager; the scheme is two lines below
                continue
            if _NPS_TITLE.match(re.sub(r'\s+', ' ', str(c))):
                return None
            of = _STATEMENT_OF.match(re.sub(r'\s+', ' ', str(c)))
            if of and not _HOUSE_TITLE.search(_norm(of[1])) and _norm(of[1]) not in ('scheme', 'schemes'):
                stated = stated or of[1].strip()
            if re.search(r'\bindex$', t) and re.search(r'nifty|sensex|\bbse\b', t) and 'benchmark' not in t:   # 'Groww Nifty India Railways PSU Index'
                index = index or str(c).strip()
            # a scheme whose title has none of those words: 'LIC MF Unit Linked Insurance Scheme', 'HDFC ELSS TaxSaver' (sheet codes until 28 Dec 2026)
            if (_CODED.match(t) or SIF.search(t) or re.search(r'\belss\b|insurance scheme\b|\binfrastructure$', t)) and 'portfolio' not in t and 10 < len(t) < 200:
                index = index or str(c).strip()
            if t.endswith(' mutual fund'):
                house = house or t.split()[0]
            elif house and re.match(re.escape(house) + r' (?:nifty|sensex|bse)\b', t):   # 'Navi Nifty SmallCap250 Momentum Qlty 100' under 'NAVI MUTUAL FUND'
                index = index or str(c).strip()
            if ('fund' in t or 'plan' in t or 'etf' in t) and 10 < len(t) < SCHEME_TITLE_MAX and t not in (
                    'mutual fund',) and not _HOUSE_TITLE.search(t) and not _RULE_TITLE.search(t) and 'portfolio' not in t \
                    and 'investment manager' not in t:
                if len(t) < 200:
                    first = first or str(c).strip()
                else:
                    long_first = long_first or str(c).strip()
    if stated and (first is None or re.match(r'\W*an? open', first, re.I)):   # a description under the title is not the name
        return stated
    if not (first or long_first or index):   # one cell of several lines: 'HSBC Mutual Fund\nHSBC Nifty 50 Index Fund\n...(An open-ended ...' (June 2026 on)
        lined = [[x] for r in rows[:SCHEME_SCAN] for c in r if isinstance(c, str) and '\n' in c.strip() for x in c.splitlines()]
        return _scheme(lined) if lined else None
    return first or long_first or index


def _is_qty(x: str) -> bool:
    """A quantity column: 'Quantity', 'Qty', 'No. of shares', or 'No of Units' (ICICI Pension Fund's Tier II sheets)."""
    return 'quantity' in x or x == 'qty' or bool(re.match(r'no\.? ?of (?:shares|units)$', x))


def _header(rows: list) -> tuple[int, dict] | None:
    for k, r in enumerate(rows[:HEADER_SCAN]):
        n = [_norm(c) for c in r]
        if not any(x.startswith('isin') for x in n) or not any(_is_qty(x) for x in n):
            continue
        col: dict = {}
        for j, x in enumerate(n):
            if x.startswith('isin') and 'isin' not in col:
                col['isin'] = j
            elif _is_qty(x) and 'qty' not in col:
                col['qty'] = j
            elif ('market' in x or 'fair value' in x or x.replace('_', ' ').startswith(('value', 'mkt'))) and 'val' not in col:
                col['val'] = j   # 'Mkt_Value' (NPS, SBI Pension Funds), 'Mkt Value Rs. in Lacs' (Sundaram)
            elif ('% to' in x or '% of' in x or 'to net assets' in x or x in ('%', '% aum')) and 'pct' not in col:
                col['pct'] = j
            elif ('name of' in x or 'instrument' in x or 'issuer' in x or x in ('company', 'security', 'particulars')) \
                    and 'name' not in col:   # 'Particulars': the PFRDA form's name column
                col['name'] = j
        return k, _where_filed(rows[k + 1:], col)
    return None


def _where_filed(rows: list, col: dict) -> dict:
    """The columns the lines are in: a sheet whose lines all sit a column or two to one side of the header (Groww's Smallcap 250 index
    fund, November 2026: 251 lines, none read, so its Rs 137 Cr showed as sold out). Moved only when no ISIN stands under the header."""
    at: dict = {}
    for r in rows:
        for j, c in enumerate(r):
            if isinstance(c, str) and ISIN.match(c.strip().upper()):
                at[j] = at.get(j, 0) + 1
                break
    if not at or col['isin'] in at:
        return col
    by = max(at, key=at.get) - col['isin']
    return {k: j + by for k, j in col.items()} if min(col.values()) + by >= 0 else col


def parse_rows(sheet: str, rows: list) -> tuple[list[dict], str | None]:
    """Holding lines of one sheet, and why the sheet was skipped (None when read)."""
    h = _header(rows)
    if h is None:
        return [], 'no ISIN and Quantity header'
    k, col = h
    scheme = BLOCK.sub('', _scheme(rows[:k + 1]) or sheet).strip() or sheet
    out = []
    section, kind = None, None
    for r in rows[k + 1:]:
        r = list(r)
        # One sheet holding every scheme, each block opened by a 'SCHEME: name' row (UTI): the block's name
        # applies to the lines under it.
        title = next((str(c) for c in r if isinstance(c, str) and BLOCK.match(c.strip())), None)
        if title is not None and BLOCK.sub('', title.strip()).strip():
            scheme = BLOCK.sub('', title.strip()).strip()
            section, kind = None, None
            continue
        isin = str(r[col['isin']] or '').strip().upper() if col['isin'] < len(r) else ''
        if not ISIN.match(isin):
            if _filled(r) and not _is_header_row(r) and not _has_numbers(r, col):
                section, kind = _section_after(section, kind, _row_text(r))
            continue
        g = lambda key: r[col[key]] if key in col and col[key] < len(r) else None  # noqa: E731
        qty = pd.to_numeric(g('qty'), errors='coerce')
        out.append({'sheet': sheet, 'scheme': scheme, 'isin': isin, 'name': (str(g('name')).strip() if g('name') is not None else None),
                    'quantity': qty, 'value_lakh': pd.to_numeric(g('val'), errors='coerce'),
                    'pct_aum': pd.to_numeric(g('pct'), errors='coerce'), 'future': _is_future(section, kind, qty)})
    return out, None


def _books(body: bytes, filename: str):
    """(inner name, bytes) for each workbook in the body: the body itself, or each workbook inside a zip."""
    if body[:2] == b'PK' and not re.search(r'\.xlsx?$', filename, re.I) or filename.lower().endswith('.zip'):
        with zipfile.ZipFile(io.BytesIO(body)) as z:
            if 'xl/workbook.xml' in z.namelist():
                # an .xlsx itself, read whole: a workbook embedded in it (xl/embeddings/..., HSBC November 2026) is an
                # object on a sheet, not the portfolio (it was read instead of the file's own sheets until 12 Dec 2026)
                yield filename, body
                return
            inner = [n for n in z.namelist() if re.search(r'\.(xlsx|xlsm|xls)$', n, re.I) and not n.startswith('__MACOSX')]
            if inner:
                for n in inner:
                    yield n, z.read(n)
                return
            if '[Content_Types].xml' in z.namelist():   # an .xlsx itself (a zip by format)
                yield filename, body
                return
        return
    yield filename, body


def _to_last_filled(rows) -> list:
    """The rows up to the last one that holds anything: HDFC Arbitrage's January 2026 sheet runs on for 10,48,270 rows, all but about 200 empty.
    Empty rows between filled ones stay, so every row keeps its place."""
    out, empty = [], []
    for r in rows:
        if any(c is not None for c in r):
            if empty:
                out += empty
                empty = []
            out.append(r)
        else:
            empty.append(empty[-1] if empty and len(empty[-1]) == len(r) else tuple(r))   # one shared empty row, not a million
    return out


def _sheets(name: str, data: bytes):
    """(sheet name, list of row tuples) for each sheet, whatever the format."""
    if data[:2] == b'PK':
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        for s in wb.sheetnames:
            yield s, _to_last_filled(wb[s].iter_rows(values_only=True))
        return
    if data[:8] == b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1':   # the old .xls (OLE2) format
        frames = pd.read_excel(io.BytesIO(data), sheet_name=None, header=None, engine='xlrd')
        for s, df in frames.items():
            yield s, [tuple(None if pd.isna(c) else c for c in row) for row in df.itertuples(index=False)]
        return
    raise ValueError(f'{name}: not a workbook (first bytes {data[:8]!r})')


def parse_workbook(body: bytes, filename: str, value_unit: str = 'lakh') -> tuple[pd.DataFrame, dict]:
    """Every holding line in the file, and a count of what was read and skipped. `value_unit` is the unit the file's
    market value is in, as the filer states it: 'lakh' (the SEBI format, "Rs. in Lakhs") or 'rupee' (the PFRDA form
    NPS pension funds file, "Amount in Rs."); `value_lakh` is always in lakh."""
    df, report, _, _ = _parse(body, filename, value_unit, lines=False)
    return df, report


def _parse(body: bytes, filename: str, value_unit: str, lines: bool):
    """One pass over the file's sheets: `parse_workbook`'s rows and report and, with `lines`, every line of every sheet
    read (`line_rows`) and every sheet skipped (`parse_workbook_lines`)."""
    if value_unit not in VALUE_UNIT:
        raise ValueError(f'value_unit {value_unit!r}: one of {sorted(VALUE_UNIT)}')
    rows, report = [], {'workbooks': 0, 'sheets': 0, 'sheets_read': 0, 'skipped': {}, 'value_unit': value_unit}
    all_lines, skipped = [], []
    for name, data in _books(body, filename):
        report['workbooks'] += 1
        wb = '' if name == filename else name     # the file's name inside a zip; blank for a plain workbook
        for sheet, srows in _sheets(name, data):
            report['sheets'] += 1
            got, why = parse_rows(sheet, srows)
            if why:
                report['skipped'][why] = report['skipped'].get(why, 0) + 1
                if lines:
                    skipped.append({'workbook': wb, 'sheet': sheet, 'reason': why, 'rows': len(srows),
                                    'filled_rows': sum(1 for r in srows if _filled(r))})
                continue
            report['sheets_read'] += 1
            rows += got
            if lines:
                # A failure here must never cost the equity rows above: the sheet is listed as not read line by line.
                try:
                    all_lines += [dict(x, workbook=wb) for x in line_rows(sheet, srows, value_unit)[0]]
                except Exception as exc:  # noqa: BLE001
                    skipped.append({'workbook': wb, 'sheet': sheet, 'reason': f'lines not read ({type(exc).__name__}: {exc})'[:300],
                                    'rows': len(srows), 'filled_rows': sum(1 for r in srows if _filled(r))})
    df = pd.DataFrame(rows, columns=['sheet', 'scheme', 'isin', 'name', 'quantity', 'value_lakh', 'pct_aum', 'future'])
    eq = is_equity(df['isin'])
    df['future'] = df['future'].fillna(False).astype(bool)
    df.loc[eq, 'future'] = _marked_futures(df.loc[eq, 'name'], df.loc[eq, 'quantity'], df.loc[eq, 'future'])
    fut = df['future'] & eq
    if fut.any():     # counted, with their value: what the share tables leave out
        report['futures_filed_with_isin'] = {'long': int((fut & df['quantity'].gt(0)).sum()), 'short': int((fut & df['quantity'].lt(0)).sum()),
                                             'long_lakh': float(pd.to_numeric(df.loc[fut & df['quantity'].gt(0), 'value_lakh'], errors='coerce').sum() / VALUE_UNIT[value_unit])}
    else:
        df = df.drop(columns='future')
    df['value_lakh'] = pd.to_numeric(df['value_lakh'], errors='coerce') / VALUE_UNIT[value_unit]
    report['lines'] = int(len(df))
    report['equity_lines'] = int(is_equity(df['isin']).sum()) if len(df) else 0
    report['equity_lines_no_quantity'] = int((is_equity(df['isin']) & df['quantity'].isna()).sum()) if len(df) else 0
    return df, report, all_lines, skipped


# --- every line, not only equity (owner, 21 Nov 2026: nothing may exist only in raw) ------------------------------------
#
# `parse_workbook` above gives what it always gave (the equity tables read it). `parse_workbook_lines` reads, in the same
# pass and with the same header finder, EVERY filled row of every sheet read: the title rows above
# the header, the header, section headings, holdings with or without an ISIN (TREPS, net receivables, cash), totals and
# notes. Each line carries its kind as the workbook says it: the section heading above it ('EQUITY & EQUITY RELATED',
# 'Debt Instruments', 'Money Market Instruments', 'Derivatives', 'Others' ...), else for a line without such a heading
# an equity share by its ISIN code (`is_equity`), else its own name; nothing matched is 'other', never guessed.
# Sheets without the header are listed with their reason (`skipped`), and no row is made up from them.

LINE_KINDS = ('equity', 'debt', 'money market', 'cash', 'derivative', 'other')
# Words on a heading (or a line's own name) and the kind they name, tried in this order (so 'Equity Derivatives' is a
# derivative and 'Debt - Money Market' money market). 'other' here is a heading that names a kind outside the five
# ('Others', 'Units of REITs', 'Gold'), so the lines under it are not left in the section above.
KIND_WORDS = [
    ('derivative', re.compile(r'derivative|\bfutures?\b|\bswaps?\b|options? contracts?|index options?', re.I)),
    ('money market', re.compile(r'money market|commercial papers?|certificates? of deposit|treasury bills?|\bt-?bills?\b|'
                                r'\btreps\b|tri-?party repo|reverse repo|\bcblo\b', re.I)),
    ('cash', re.compile(r'\bcash\b|net receivables?|net payables?|net current assets?|margin money', re.I)),
    ('debt', re.compile(r'\bdebt\b|\bbonds?\b|debentures?|\bncds?\b|government securit|\bg-?secs?\b|\bgilts?\b|'
                        r'state development loans?|\bsdls?\b|sovereign|securiti[sz]ed|pass through|\bptcs?\b|zero coupon', re.I)),
    ('equity', re.compile(r'\bequit(?:y|ies)\b', re.I)),
    ('other', re.compile(r'^\W*others?\b|\breits?\b|\binvits?\b|mutual fund units|units of (?:mutual )?funds?|\bgold\b|'
                         r'\bsilver\b|alternative investment|\baifs?\b|fixed deposits?|term deposits?', re.I)),
]
TOTAL = re.compile(r'^\W*(?:sub[\s-]*total|grand total|total)\b', re.I)
# A heading under a section that does not change its kind: '(a) Listed / awaiting listing on Stock Exchanges', 'Unlisted'.
SUB_HEADING = re.compile(r'listed|awaiting listing|privately placed|non[\s-]*traded|thinly traded|\brated\b|unrated|'
                         r'^\W*nil\W*$|^\W*$', re.I)
HEADING_MAX = 120     # a text row longer than this is a note, not a heading (it changes no section)
LINE_COLS = ['workbook', 'sheet', 'row', 'row_type', 'scheme', 'isin', 'name', 'line_kind', 'kind_from', 'section',
             'quantity', 'value_lakh', 'pct_aum', 'rating', 'industry', 'in_equity_tables', 'cells']
SKIPPED_COLS = ['workbook', 'sheet', 'reason', 'rows', 'filled_rows']


def _words_kind(text: str) -> str | None:
    for kind, rx in KIND_WORDS:
        if rx.search(text or ''):
            return kind
    return None


def _cell_text(c):
    if c is None or (isinstance(c, float) and pd.isna(c)):
        return None
    if hasattr(c, 'isoformat'):
        return c.isoformat()
    return str(c)


def _row_text(r) -> str:
    return ' '.join(str(c).strip() for c in r if isinstance(c, str) and c.strip())


def _has_numbers(r, col: dict) -> bool:
    return any(pd.notna(pd.to_numeric(r[col[c]], errors='coerce')) for c in ('qty', 'val', 'pct') if c in col and col[c] < len(r))


def _section_after(section: str | None, kind: str | None, text: str) -> tuple[str | None, str | None]:
    """The section and its kind after a row of text only: a heading may open one; a note, a total or a sub-heading changes none."""
    if len(text) > HEADING_MAX or TOTAL.match(text):
        return section, kind
    own = _words_kind(text)
    if own is not None:
        return text, own
    return (section, kind) if SUB_HEADING.search(text) else (text, 'other')   # a heading naming none of the kinds: what follows is not the above


def _filled(r) -> bool:
    return any(_norm(c) for c in r)


def _is_header_row(r) -> bool:
    n = [_norm(c) for c in r]
    return any(x.startswith('isin') for x in n) and any(_is_qty(x) for x in n)


def _extra_cols(header_row) -> dict:
    """Rating and industry columns of the header row (not used by the equity tables): 'Rating / Industry^' is both."""
    out: dict = {}
    for j, x in enumerate(_norm(c) for c in header_row):
        if 'rating' in x and 'rating' not in out:
            out['rating'] = j
        if 'industry' in x and 'industry' not in out:
            out['industry'] = j
    return out


def line_rows(sheet: str, rows: list, value_unit: str = 'lakh') -> tuple[list[dict], str | None]:
    """Every filled row of one sheet as a line, and why the sheet was skipped (then no lines). Uses the same header
    finder as `parse_rows`, so the 'holding' lines here are its lines exactly (same scheme, ISIN, quantity, value)."""
    h = _header(rows)
    if h is None:
        return [], 'no ISIN and Quantity header'
    k, col = h
    col = dict(col, **{key: j for key, j in _extra_cols(rows[k]).items()})
    scheme = BLOCK.sub('', _scheme(rows[:k + 1]) or sheet).strip() or sheet
    unit = VALUE_UNIT[value_unit]
    out = []
    section, section_kind = None, None

    def line(i, r, row_type, kind='other', kind_from='none', isin=None, **kw):
        cells = [_cell_text(c) for c in r]
        while cells and cells[-1] is None:
            cells.pop()
        g = lambda key: r[col[key]] if key in col and col[key] < len(r) else None  # noqa: E731
        name = g('name')
        val = pd.to_numeric(g('val'), errors='coerce')
        return {'sheet': sheet, 'row': i, 'row_type': row_type, 'scheme': scheme, 'isin': isin,
                'name': str(name).strip() if name is not None else None, 'line_kind': kind, 'kind_from': kind_from,
                'section': section, 'quantity': pd.to_numeric(g('qty'), errors='coerce'),
                'value_lakh': val / unit if pd.notna(val) else float('nan'), 'pct_aum': pd.to_numeric(g('pct'), errors='coerce'),
                'rating': _cell_text(g('rating')), 'industry': _cell_text(g('industry')),
                'cells': json.dumps(cells, ensure_ascii=False), **kw}

    for i, r in enumerate(rows, 1):
        r = list(r)
        if not _filled(r):
            continue
        if i <= k:
            out.append(line(i, r, 'title'))
            continue
        if i == k + 1 or _is_header_row(r):
            out.append(line(i, r, 'header'))
            continue
        title = next((str(c) for c in r if isinstance(c, str) and BLOCK.match(c.strip())), None)
        if title is not None and BLOCK.sub('', title.strip()).strip():
            scheme = BLOCK.sub('', title.strip()).strip()   # a new scheme's block: its own sections follow
            section, section_kind = None, None
            out.append(line(i, r, 'scheme_title'))
            continue
        isin = str(r[col['isin']] or '').strip().upper() if col['isin'] < len(r) else ''
        text = _row_text(r)
        g = lambda key: r[col[key]] if key in col and col[key] < len(r) else None  # noqa: E731
        numbers = _has_numbers(r, col)
        if ISIN.match(isin):
            # its own words: the name, then the industry / rating cell ('GOVERNMENT SECURITIES' on the PFRDA form)
            own = _words_kind(str(g('name') or '')) or _words_kind(str(g('industry') or '')) or _words_kind(str(g('rating') or ''))
            if section_kind is not None:
                kind, how = section_kind, 'heading'
            elif is_equity(pd.Series([isin])).iloc[0]:
                kind, how = 'equity', 'isin'
            elif own:
                kind, how = own, 'name'
            else:
                kind, how = 'other', 'none'
            out.append(line(i, r, 'holding', kind, how, isin))
            continue
        if numbers:   # a line with a value and no ISIN: TREPS, net receivables, cash, a total
            own = _words_kind(text) if not TOTAL.match(text) else None
            if own is not None:
                kind, how = own, 'name'
            elif section_kind is not None:
                kind, how = section_kind, 'heading'
            else:
                kind, how = 'other', 'none'
            out.append(line(i, r, 'total' if TOTAL.match(text) else 'value', kind, how, isin or None))
            continue
        # text only: a heading (it may open a section), a total's label, or a note
        if len(text) > HEADING_MAX or TOTAL.match(text):
            out.append(line(i, r, 'note' if len(text) > HEADING_MAX else 'total', section_kind or 'other',
                            'heading' if section_kind else 'none', isin or None))
            continue
        section, section_kind = _section_after(section, section_kind, text)
        out.append(line(i, r, 'heading', section_kind or 'other', 'heading' if section_kind else 'none', isin or None))
    return out, None


def parse_workbook_lines(body: bytes, filename: str, value_unit: str = 'lakh'):
    """`parse_workbook`'s rows and report, unchanged, plus every line of every sheet read (`LINE_COLS`) and every sheet
    skipped with its reason (`SKIPPED_COLS`): (rows, report, lines, skipped). `workbook` is the file's name inside a zip,
    blank for a plain workbook."""
    df, report, lines, skipped = _parse(body, filename, value_unit, lines=True)
    ln = pd.DataFrame(lines, columns=LINE_COLS)
    ln['in_equity_tables'] = (ln['row_type'].eq('holding') & is_equity(ln['isin'].fillna('')) & ln['quantity'].notna()
                              & ~future_lines(ln)).astype(bool) if len(ln) else pd.Series(dtype=bool)
    for c in ('quantity', 'value_lakh', 'pct_aum'):
        ln[c] = pd.to_numeric(ln[c], errors='coerce').astype(float)
    ln['row'] = ln['row'].astype('int64')
    return df, report, ln, pd.DataFrame(skipped, columns=SKIPPED_COLS)


def future_lines(ln: pd.DataFrame) -> pd.Series:
    """`_is_future` and `_marked_futures` on lines (`LINE_COLS`; several files when they carry `blob_sha256`)."""
    out = pd.Series([_is_future(s if isinstance(s, str) else '', k if h == 'heading' else None, q)
                      for s, k, h, q in zip(ln['section'], ln['line_kind'], ln['kind_from'], pd.to_numeric(ln['quantity'], errors='coerce'))], index=ln.index, dtype=bool)
    eq = ln[ln['row_type'].eq('holding') & is_equity(ln['isin'].fillna(''))]
    for _, x in eq.groupby('blob_sha256') if 'blob_sha256' in eq else [('', eq)]:
        out[x.index] = _marked_futures(x['name'], x['quantity'], out[x.index])
    return out


def holdings(rows: pd.DataFrame, amc: str, month: str) -> pd.DataFrame:
    """One row per ISIN for one fund house's month-end: shares held across its schemes, value, scheme count.
    Equity shares only; a line with no quantity, or a future filed with the company's ISIN, is left out and counted by `parse_workbook`."""
    eq = held_shares(rows)
    if eq.empty:
        return pd.DataFrame(columns=['amc', 'month', 'isin', 'name', 'shares', 'active_shares', 'value_lakh', 'schemes',
                                     'active_schemes'])
    passive = is_passive(eq['scheme'])
    eq = eq.assign(_active=eq['quantity'].where(~passive, 0.0), _act_scheme=eq['scheme'].where(~passive))
    g = eq.groupby('isin', sort=False)
    out = g.agg(name=('name', 'first'), shares=('quantity', 'sum'), active_shares=('_active', 'sum'),
                value_lakh=('value_lakh', 'sum'), schemes=('scheme', 'nunique'), active_schemes=('_act_scheme', 'nunique')).reset_index()
    out.insert(0, 'month', month)
    out.insert(0, 'amc', amc)
    return out


def _key(name) -> str:
    n = re.sub(r'[^a-z0-9 ]', ' ', str(name or '').lower())
    n = re.sub(r'\b(limited|ltd|the|co|company|corporation|corp|india|inc)\b', ' ', n)
    return re.sub(r'\s+', ' ', n).strip()


def bridge_isins(cur: pd.DataFrame, prev: pd.DataFrame) -> dict:
    """{old ISIN: new ISIN} where one company's ISIN changed between the two month-ends (a merger into a renamed
    company, a split with a new ISIN): within one house an ISIN held before and not now, and an ISIN held now and not
    before, under the same company name. Only a one-to-one match counts; anything ambiguous is left as an exit and a
    new holding. (Oct 2026: JSW Dulux read as two houses starting it and two selling out.)"""
    out: dict = {}
    for amc in set(cur['amc']) & set(prev['amc']):
        c, p = cur[cur['amc'] == amc], prev[prev['amc'] == amc]
        gone = p[~p['isin'].isin(c['isin'])]
        new = c[~c['isin'].isin(p['isin'])]
        if gone.empty or new.empty:
            continue
        gk = gone.assign(_k=gone['name'].map(_key)).query('_k != ""')
        nk = new.assign(_k=new['name'].map(_key)).query('_k != ""')
        gk = gk[~gk['_k'].duplicated(keep=False)]
        nk = nk[~nk['_k'].duplicated(keep=False)]
        for k, old in zip(gk['_k'], gk['isin']):
            hit = nk.loc[nk['_k'] == k, 'isin']
            if len(hit) == 1 and out.get(old, hit.iloc[0]) == hit.iloc[0]:
                out[old] = hit.iloc[0]
    return out


def carry_isins(prev: pd.DataFrame, cur: pd.DataFrame, bridge: dict) -> pd.Series:
    """The earlier month's ISINs with `bridge` applied, except in a house that still files the old one at the later month-end: its holding did
    not move (MCX, Dec 2025: one house had the new ISIN a month early, and 30 others read as selling out of it and starting again)."""
    still = pd.MultiIndex.from_frame(prev[['amc', 'isin']]).isin(pd.MultiIndex.from_frame(cur[['amc', 'isin']]))
    return prev['isin'].where(still, prev['isin'].replace(bridge))


HEDGE_GAP_CR = 1000.0   # a house hedging this much at a month-end and under HEDGE_GAP_SHARE of it at the next one, or the one before,
HEDGE_GAP_SHARE = 0.2   # ... had its futures not read that month (HDFC Jan 2026: 1,009 Cr between 25,732 and 18,931; ABSL Apr 2026: 0 after 10,242)


def hedge_gaps(h: pd.DataFrame) -> set:
    """{(amc, month)} whose hedged value falls to almost nothing beside a neighbouring month: read as not read. Between such a month and its
    neighbours the house's shares are compared as filed (`as_filed`), or the whole hedge would show as bought, then as sold."""
    if h.empty or not {'hedged', 'shares_gross', 'value_lakh'} <= set(h.columns):
        return set()
    other = h['hedged'] - h['hedged_arb'] if 'hedged_arb' in h else h['hedged']   # an arbitrage scheme's hedge is never missing
    v = (h['value_lakh'] * other / h['shares_gross'].where(h['shares_gross'].gt(0)) / 100).fillna(0.0)
    t = v.groupby([h['amc'], h['month']]).sum().unstack()
    near = pd.concat([t.shift(1, axis=1).stack(), t.shift(-1, axis=1).stack()], axis=1).max(axis=1)
    x = pd.DataFrame({'v': t.stack(), 'near': near}).dropna()
    return set(x.index[x['near'].ge(HEDGE_GAP_CR) & x['v'].lt(HEDGE_GAP_SHARE * x['near'])])


def as_filed(x: pd.DataFrame, houses) -> pd.DataFrame:
    """`x` (house or scheme rows) with these houses' shares as filed, hedges not taken off but an arbitrage scheme's (known in every month)."""
    m = x['amc'].isin(list(houses)) if len(x) and 'shares_gross' in x else pd.Series(False, index=x.index)
    if not m.any():
        return x
    arb = x['hedged_arb'] if 'hedged_arb' in x else 0.0
    x = x.assign(shares=x['shares'].where(~m, x['shares_gross'] - arb))
    return x.assign(active_shares=x['active_shares'].where(~m, x['active_gross'] - arb)) if {'active_shares', 'active_gross'} <= set(x.columns) else x


def unmoved_actions(actions: pd.DataFrame | None, h: pd.DataFrame) -> tuple[pd.DataFrame | None, list]:
    """The filed actions without the bonuses and splits the houses' own month-end prices contradict, and those (isin, month, factor). A bonus of
    preference shares is filed like any other: TVS Holdings, Sep 2026, read as 47 shares for one and Rs 73,202 Cr of selling, while its price
    did not move. Left out only from FACTOR_CHECK up, when the price is nearer to unchanged than to divided by the factor."""
    if actions is None or actions.empty or h.empty:
        return actions, []
    gross = 'shares_gross' if 'shares_gross' in h else 'shares'
    t = h.groupby(['month', 'isin'])[['value_lakh', gross]].sum()
    px = (t['value_lakh'] / t[gross].where(t[gross].gt(0)))
    months, bad, drop = sorted(h['month'].unique()), [], pd.Series(False, index=actions.index)
    ex = pd.to_datetime(actions['ex_date'], errors='coerce').dt.normalize()
    for prev, cur in zip(months, months[1:]):
        for i, f in share_factors(actions, prev, cur).itertuples(index=False):
            a, b = px.get((prev, i)), px.get((cur, i))
            if max(f, 1 / f) < FACTOR_CHECK or a is None or b is None or not (a > 0 and b > 0):
                continue
            if abs(np.log(b / a)) < abs(np.log(b * f / a)):
                bad.append((i, cur, round(float(f), 4)))
                drop |= actions['isin'].eq(i) & ex.gt(month_end(prev)) & ex.le(month_end(cur))
    return actions[~drop], bad


FACTOR_CHECK = 1.5


ISSUE_DAYS = 10         # a share allotted in an issue trades within this many days (Lenskart, 31 Oct to 10 Nov 2025, the longest seen)


def not_yet_traded(h: pd.DataFrame, traded: pd.DataFrame | None, swaps: dict | None = None) -> dict:
    """{month: ISINs} no one could have bought or sold by that month-end: the company had not traded yet, on either exchange. The shares were
    handed out (a demerger) or held already, so a change in them is neither a purchase nor a sale (HEG Graphite, September 2026: Rs 612 Cr read
    as bought by 17 houses, first traded on 27 November). An allotment in a public issue is left out of this: it is paid for, new to every
    house, and trades within ISSUE_DAYS (`new_issues` marks it)."""
    if traded is None or not len(traded) or h.empty:
        return {}
    first = traded['first'].groupby(_issuer(pd.Series(traded.index, index=traded.index))).min()
    upto, months = traded['last'].max(), sorted(h['month'].unique())
    held = h[(h['shares_gross'] if 'shares_gross' in h else h['shares']).gt(0)].groupby('month')['isin'].agg(set).to_dict()
    out = {}
    for prev, m in zip(months, months[1:]):
        end, had, given = month_end(m), held.get(prev, set()), set()
        t = (swaps or {}).get(m)
        if t is not None and len(t):
            given = set(t['new'])
        hit = set()
        for i in held.get(m, set()) | had:
            f = first.get(str(i)[3:7])
            if (f is None or pd.isna(f) or f > end) and (i in had or i in given or ((upto if f is None or pd.isna(f) else f) - end).days > ISSUE_DAYS):
                hit.add(i)
        out[m] = hit
    return out


def _untraded(before: pd.Series, now: pd.Series, isin: pd.Series, untraded) -> pd.Series:
    return before.where(~isin.isin(untraded), now) if untraded else before


SWAP_HOUSES = 5         # a swap is read from at least this many houses...
SWAP_AGREE = 0.6        # ...and, for a demerger, this share of those that have both, all with the same ratio
SWAP_NEAR = 0.01        # the same ratio, to within this
SWAP_LEFT = 0.1         # a merger's old share: houses still showing it, at most this share of those that held it
SWAP_MERGER = 0.3       # ...and this share of them with one ratio
SWAP_SURE = 8           # houses with one ratio when no demerger is filed; schemes, when a merger is read from them
SWAP_BACK = 120         # days back from the later month-end a demerger's ex-date is looked for (the new share is credited weeks later)
SWAP_PRICE = 0.15       # a merger read from few schemes: what the old share was worth and what was given for it, at the month-end before, to within this
SWAP_CHANCE = 0.02      # ...and one scheme alone shows it only when a whole-number ratio would fit by chance less often than this
SWAP_COLS = ['month', 'old', 'new', 'ratio', 'kind', 'houses', 'agree', 'basis']   # basis: a demerger's shares counted on the old share at the month-end 'before' or 'after'


def _one_ratio(old: pd.Series, got: pd.Series) -> tuple[float, int]:
    """The ratio most houses share between what they held and what they got, and how many share it."""
    r = (got / old).replace([np.inf, -np.inf], np.nan).dropna()
    r = r[r.gt(0)]
    if r.empty:
        return 0.0, 0
    near = [(int(((r / x - 1).abs() < SWAP_NEAR).sum()), x) for x in r]
    n, x = max(near, key=lambda t: t[0])
    k = r.index[(r / x - 1).abs() < SWAP_NEAR]
    x = float(got[k].sum() / old[k].sum())      # the large holders decide: a small one's dropped fraction bends its ratio
    f = Fraction(x).limit_denominator(1000)     # filed ratios are small whole numbers: 1 for 1, 51 for 100
    return (float(f) if f and abs(float(f) / x - 1) < 1e-3 else x), n


def _merger_by_scheme(old: str, targets, cur: pd.DataFrame, prev: pd.DataFrame, month: str) -> dict | None:
    """A merger's new share and ratio from the schemes that held the old one (see `share_swaps`); None when they do not show one."""
    if not len(targets) or cur.empty or prev.empty:
        return None
    q = 'shares_gross' if 'shares_gross' in cur and 'shares_gross' in prev else 'shares'
    by = ['isin', 'amc', 'scheme_key']
    had = prev[prev['isin'].eq(old) & prev[q].gt(0)].groupby(by[1:])[q].sum()
    keep = set(targets)
    up = cur[cur['isin'].isin(keep)].groupby(by)[q].sum().sub(prev[prev['isin'].isin(keep)].groupby(by)[q].sum(), fill_value=0)
    best = None
    for new in targets:
        got = up.loc[new] if new in up.index.get_level_values(0) else pd.Series(dtype=float)
        held = had.reindex(got.index)
        ratio, k = _one_ratio(held, got[got > 0])
        f = Fraction(ratio).limit_denominator(100)
        same = held.index[((got / held / ratio - 1).abs() < SWAP_NEAR)] if ratio else held.index[:0]
        if k >= SWAP_SURE and f and abs(float(f) / ratio - 1) < 1e-3 and same.get_level_values('amc').nunique() >= SWAP_HOUSES and (best is None or k > best['agree']):
            best = {'month': month, 'old': old, 'new': new, 'ratio': float(f), 'kind': 'merger', 'houses': len(had), 'agree': k}
    return best


def _merger_of_few(old: str, cur: pd.DataFrame, prev: pd.DataFrame, month: str) -> dict | None:
    """A merger too few houses held for `share_swaps` (Cigniti into Coforge, Sanghi into Ambuja, Wim Plast into Cello), for an old share that
    has stopped trading and that no scheme holds any more. A scheme shows it when its count of another share rose by its old count times a ratio
    of whole numbers up to 100, to within one share, and the two were worth the same at the month-end before (SWAP_PRICE): two schemes with one
    ratio, or a lone holder whose count is too large for the fit to be chance (SWAP_CHANCE). Two answers as good as each other are none."""
    q = 'shares_gross' if 'shares_gross' in cur and 'shares_gross' in prev else 'shares'
    by = ['amc', 'scheme_key']
    had = prev[prev['isin'].eq(old) & prev[q].gt(0)].groupby(by)[q].sum()
    had = had[had.index.get_level_values('amc').isin(set(cur['amc']))]
    if had.empty or cur.loc[cur['isin'].eq(old), q].gt(0).any():
        return None
    px = lambda d: (lambda g: g['value_lakh'] / g[q])(d[d['value_lakh'].gt(0) & d[q].gt(0)].groupby('isin')[['value_lakh', q]].sum())  # noqa: E731
    p0, p1 = px(prev), px(cur)
    key = lambda d: pd.MultiIndex.from_frame(d[by]).isin(had.index)  # noqa: E731
    up = cur[key(cur)].groupby([*by, 'isin'])[q].sum().sub(prev[key(prev)].groupby([*by, 'isin'])[q].sum(), fill_value=0)
    seen: dict = {}
    for (a, k, new), got in up[up.gt(0)].items():
        n, worth = had[(a, k)], p0.get(new, p1.get(new))
        f = Fraction(float(got / n)).limit_denominator(100)
        if new == old or not f or f.numerator > 100 or abs(got - n * float(f)) > 1 or worth is None or old not in p0 or abs(float(f) * worth / p0[old] - 1) > SWAP_PRICE:
            continue
        seen.setdefault((new, f), []).append(3 * .6 * max(f.numerator, f.denominator) ** 2 / max(got, n))
    if not seen:
        return None
    rank = sorted(seen.items(), key=lambda t: -len(t[1]))
    (new, f), odds = rank[0]
    if len(rank) > 1 and len(rank[1][1]) == len(odds) or not (len(odds) >= 2 and min(odds) < .5 or len(had) == 1 and odds[0] < SWAP_CHANCE):
        return None
    return {'month': month, 'old': old, 'new': new, 'ratio': float(f), 'kind': 'merger', 'houses': had.index.get_level_values('amc').nunique(), 'agree': len(odds)}


def _handed_out(new: str, got: pd.Series, parents: set, wides: tuple, month: str) -> dict | None:
    """The filed demerger a share that has not traded yet came from: it was handed out, so the houses need not agree as closely as SWAP_AGREE
    asks (index funds trade the old share every day around the record date). One ratio of small whole numbers, near the middle of the houses'
    own ratios and close to at least half of them; under SWAP_HOUSES houses, two of them exactly on it."""
    best = None
    for basis, wide in zip(('before', 'after'), wides):
        for old in parents & set(wide.columns):
            r = (got / wide[old].reindex(got.index)).replace([np.inf, -np.inf], np.nan).dropna()
            r = r[r.gt(0)]
            if len(r) < 2:
                continue
            f = Fraction(float(r.median())).limit_denominator(10)
            if not f or abs(float(f) / r.median() - 1) > 3 * SWAP_NEAR:
                continue
            off = (r / float(f) - 1).abs()
            k = int(off.lt(SWAP_NEAR).sum())
            if off.lt(.1).mean() < .5 or k < (2 if len(r) < SWAP_HOUSES else 1):
                continue
            if best is None or k > best['agree']:
                best = {'month': month, 'old': old, 'new': new, 'ratio': float(f), 'kind': 'demerger', 'houses': len(r), 'agree': k, 'basis': basis}
    return best


def share_swaps(cur: pd.DataFrame, prev: pd.DataFrame, actions: pd.DataFrame | None, schemes: tuple | None = None, traded: pd.DataFrame | None = None) -> pd.DataFrame:
    """Shares the houses were given for shares they held, between two month-ends (`SWAP_COLS`): `ratio` new shares for one old. Two kinds:
    'merger' (nearly every house's old share is gone: J.B. Chemicals into Torrent Pharma, Jul 2026) and 'demerger' (the old share kept and one
    no house had before is there: Vedanta's four, Apr 2026). Not bought and not sold: no trade, so SEBI's figure has none of it. Read from the
    houses' own counts, only when enough of them show one ratio (to SWAP_NEAR); else left as it is.
    Merger: SWAP_MERGER of the houses that held the old share, SWAP_HOUSES at least; the others traded one of the two that month, and what they
    traded stays a trade. A house's total hides the ratio when one of its schemes traded, so with `schemes` (this month's scheme rows, the
    earlier month's) a merger too few houses show is read from the schemes: SWAP_SURE of them, in SWAP_HOUSES houses, on a ratio of whole
    numbers up to 100 (J.B. Chemicals: 4 houses of 27 showed 51 for 100). Demerger: SWAP_AGREE of the houses that have both, counted against the old share at either month-end (a house that
    traded it before the record date matches the later one); with no demerger filed, only SWAP_SURE houses on a ratio of small whole numbers,
    since index funds hold every index share in one proportion. With `traded` (first and last day traded), two more: a merger few houses held
    (`_merger_of_few`) and a filed demerger's share that has not traded yet (`_handed_out`)."""
    q = 'shares_gross' if 'shares_gross' in cur and 'shares_gross' in prev else 'shares'
    both = set(cur['amc']) & set(prev['amc'])
    a = prev[prev['amc'].isin(both)].groupby(['isin', 'amc'])[q].sum()
    b = cur[cur['amc'].isin(both)].groupby(['isin', 'amc'])[q].sum()
    a, b = a[a > 0], b[b > 0]
    if a.empty or b.empty:
        return pd.DataFrame(columns=SWAP_COLS)
    month, end = cur['month'].iloc[0], month_end(cur['month'].iloc[0])
    na, nb = a.groupby(level=0).size(), b.groupby(level=0).size()
    sold = set(bridge_isins(cur, prev))
    par = set()
    if actions is not None and len(actions) and {'isin', 'ex_date', 'purpose'} <= set(actions.columns):
        ex = pd.to_datetime(actions['ex_date'], errors='coerce')
        par = set(actions.loc[actions['purpose'].astype(str).str.lower().str.contains('demerg') & ex.gt(end - pd.Timedelta(days=SWAP_BACK)) & ex.le(end), 'isin'])
    first = last = pd.Series(dtype='datetime64[ns]')
    if traded is not None and len(traded):
        co = _issuer(pd.Series(traded.index, index=traded.index))
        first, last = traded['first'].groupby(co).min(), traded['last'].groupby(co).max()
    gone = {i for i in na.index if i[3:7] in last.index and last[i[3:7]] <= end and (last.max() - last[i[3:7]]).days > STOPPED_DAYS}
    out = []
    # mergers: the old share all but gone, one other share up by one ratio
    left = nb.reindex(na.index).fillna(0) / na
    up = b.sub(a, fill_value=0)
    up = up[up > 0]
    for old in na.index[na.ge(SWAP_HOUSES) & left.le(SWAP_LEFT)]:
        if old in sold:
            continue
        held = a.loc[old]
        x = up[up.index.get_level_values('amc').isin(held.index) & (up.index.get_level_values(0) != old)]
        n, best = x.groupby(level=0).size().sort_values(ascending=False), None
        need = max(SWAP_HOUSES, SWAP_MERGER * len(held))
        for new in n.index[n.ge(need)]:
            got = x.loc[new]
            r, k = _one_ratio(held.reindex(got.index), got)
            if k >= need and (best is None or k > best['agree']):
                best = {'month': month, 'old': old, 'new': new, 'ratio': r, 'kind': 'merger', 'houses': len(held), 'agree': k}
        if best is None and schemes is not None:
            best = _merger_by_scheme(old, n.index[n.ge(SWAP_HOUSES)], *schemes, month)
        if best:
            out.append(best)
    if schemes is not None:
        for old in sorted(gone - sold - {x['old'] for x in out}):
            best = _merger_of_few(old, *schemes, month)
            if best:
                out.append(best)
    # demergers: a share no house had before, held in one proportion to a share kept
    kept = na.index.intersection(nb.index)
    wide_a, wide_b = a[a.index.get_level_values(0).isin(kept)].unstack('isin'), b[b.index.get_level_values(0).isin(kept)].unstack('isin')
    fresh = {i for i in nb.index if len(first) and not first.get(i[3:7], pd.Timestamp.max) <= end}
    for new in nb.index[(nb.ge(SWAP_HOUSES) | nb.index.isin(fresh)) & ~nb.index.isin(na.index)] if len(kept) else []:
        got, best = b.loc[new], None
        for basis, wide in (('before', wide_a), ('after', wide_b)) if len(got) >= SWAP_HOUSES else ():
            w = wide.reindex(got.index)
            r = w.rdiv(got, axis=0)
            near = (r / r.median() - 1).abs().lt(SWAP_NEAR).sum()
            have = r.notna().sum()
            for old in near.index[near.ge(SWAP_HOUSES) & near.ge(SWAP_AGREE * have) & near.ge(SWAP_AGREE * len(got))]:
                ratio, k = _one_ratio(w[old].dropna(), got[w[old].notna()])
                small = Fraction(ratio).limit_denominator(10)
                if small and abs(float(small) / ratio - 1) < SWAP_NEAR / 2:      # 1 for 3 (GSPL into Gujarat Gas read 0.3323 from dropped fractions)
                    ratio = float(small)
                if old not in par and not (k >= SWAP_SURE and small and abs(float(small) / ratio - 1) < 1e-3):
                    continue
                if best is None or (old in par, k) > (best['old'] in par, best['agree']):
                    best = {'month': month, 'old': old, 'new': new, 'ratio': ratio, 'kind': 'demerger', 'houses': int(have[old]), 'agree': k, 'basis': basis}
        if best is None and new in fresh:
            best = _handed_out(new, got, par, (wide_a, wide_b), month)
        if best:
            out.append(best)
    return pd.DataFrame(out, columns=SWAP_COLS)


def with_swaps(prev: pd.DataFrame, swaps: pd.DataFrame | None, by: list) -> pd.DataFrame:
    """The earlier month's rows (one per `by`) on the later month's shares: what a house held of the old share, times the ratio, is held of the
    new one; after a merger the old share is no longer there."""
    if swaps is None or swaps.empty:
        return prev
    qty = [c for c in ('shares', 'active_shares', 'shares_gross', 'active_gross', 'hedged', 'hedged_arb') if c in prev]
    add = []
    for s in swaps.itertuples():
        x = prev[prev['isin'].eq(s.old)]
        add.append(x.assign(isin=s.new, **{c: (x[c] * s.ratio) for c in qty}))
    gone = set(swaps.loc[swaps['kind'].eq('merger'), 'old'])
    y = pd.concat([prev[~prev['isin'].isin(gone)], *add], ignore_index=True)
    rest = {c: 'first' for c in y.columns if c not in by and c not in qty}
    return y.groupby(by, as_index=False, sort=False).agg({**{c: 'sum' for c in qty}, **rest})


def _settle(before: pd.Series, now: pd.Series, isin: pd.Series, swaps: pd.DataFrame | None) -> pd.Series:
    """The earlier count set to the later one where they differ only by a swap's rounding (a fraction of a share per scheme)."""
    if swaps is None or swaps.empty:
        return before
    close = isin.isin(set(swaps['new'])) & (before - now).abs().le((now * 5e-4).clip(lower=20)) & now.gt(0)
    return before.where(~close, now)


def changes(cur: pd.DataFrame, prev: pd.DataFrame, factors: pd.DataFrame | None = None, swaps: pd.DataFrame | None = None, untraded=frozenset()) -> pd.DataFrame:
    """Shares added or cut between two month-ends, per fund house and ISIN, for all schemes (`change`) and for active
    schemes only (`active_change`, what `kind` reads). `factors` (isin, factor): a split or bonus between the two dates
    multiplies the earlier counts (a 1:1 bonus is factor 2), so it is not read as buying. Only fund houses present in
    both months are compared (a house collected for one month only says nothing). `kind`: new, added, cut, exit, held,
    or passive (held only by index funds and ETFs in both months). `untraded`: this month's `not_yet_traded`, held as they are now at both ends."""
    both = set(cur['amc']) & set(prev['amc'])
    bridge = bridge_isins(cur, prev)
    if bridge:
        prev = prev.assign(isin=carry_isins(prev, cur, bridge))
        q = [c for c in ('shares', 'active_shares', 'shares_gross', 'value_lakh') if c in prev]
        prev = prev.groupby(['amc', 'isin'], as_index=False).agg({'name': 'first', **{c: 'sum' for c in q}})
    was = prev.groupby(['amc', 'isin'])[['value_lakh', 'shares_gross' if 'shares_gross' in prev else 'shares']].sum() if 'value_lakh' in prev else None
    prev = with_swaps(prev, swaps, ['amc', 'isin'])
    if 'shares_gross' not in prev:
        prev = prev.assign(shares_gross=prev['shares'])
    if 'shares_gross' not in cur:   # filed shares: what the price is worked out from (`net_hedges`)
        cur = cur.assign(shares_gross=cur['shares'])
    c = cur[cur['amc'].isin(both)][['amc', 'month', 'isin', 'name', 'shares', 'active_shares', 'value_lakh', 'shares_gross']]
    p = prev[prev['amc'].isin(both)][['amc', 'isin', 'name', 'shares', 'active_shares', 'shares_gross']].rename(
        columns={'shares': 'shares_before', 'active_shares': 'active_before', 'shares_gross': 'gross_before', 'name': '_name_before'})
    m = c.merge(p, on=['amc', 'isin'], how='outer')
    m['name'] = m['name'].fillna(m.pop('_name_before'))
    if factors is not None and len(factors):
        f = factors.drop_duplicates('isin').set_index('isin')['factor']
        m['factor'] = m['isin'].map(f).fillna(1.0)
    else:
        m['factor'] = 1.0
    m['month'] = m['month'].fillna(cur['month'].iloc[0] if len(cur) else None)
    for col in ('shares', 'active_shares', 'shares_before', 'active_before', 'shares_gross', 'gross_before'):
        m[col] = m[col].fillna(0.0)
    # what the house valued a share at the month-end before, on this month's share count: the price when no house holds it any more (`by_stock`)
    m['price_before'] = np.nan
    if was is not None and len(was):
        at = (was['value_lakh'] * 1e5 / was.iloc[:, 1]).where(was['value_lakh'].gt(0) & was.iloc[:, 1].gt(0))
        m['price_before'] = at.reindex(pd.MultiIndex.from_frame(m[['amc', 'isin']])).to_numpy(dtype=float) / m['factor']
    for old, now in (('shares_before', 'shares'), ('active_before', 'active_shares'), ('gross_before', 'shares_gross')):
        m[old] = _untraded(_settle(m[old] * m['factor'], m[now], m['isin'], swaps), m[now], m['isin'], untraded)
    m['change'] = m['shares'] - m['shares_before']
    m['active_change'] = m['active_shares'] - m['active_before']
    a, b = m['active_shares'], m['active_before']
    m['kind'] = 'held'
    m.loc[a.gt(0) & b.eq(0), 'kind'] = 'new'
    m.loc[a.eq(0) & b.gt(0), 'kind'] = 'exit'
    m.loc[a.gt(0) & b.gt(0) & m['active_change'].gt(0), 'kind'] = 'added'
    m.loc[a.gt(0) & b.gt(0) & m['active_change'].lt(0), 'kind'] = 'cut'
    m.loc[a.eq(0) & b.eq(0), 'kind'] = 'passive'
    m['isin_before'] = m['isin'].map({v: k for k, v in bridge.items()})
    # not traded yet and not in this month's file: no holding, no trade, nothing to say
    return m[~(m['isin'].isin(untraded) & m['shares_gross'].eq(0) & m['shares'].eq(0))].reset_index(drop=True) if untraded else m


def by_stock(ch: pd.DataFrame) -> pd.DataFrame:
    """Per ISIN (active schemes): houses adding (incl. new), cutting (incl. exits), starting, exiting, net shares
    bought by active schemes, by all schemes, and active shares held at the two month-ends. The `all_*` columns count
    every scheme, index funds and ETFs too: houses whose holding went up, down, held at the end, and the rupees."""
    cols = ['isin', 'name', 'houses_adding', 'houses_cutting', 'houses_new', 'houses_exit', 'active_net', 'all_net',
            'active_shares', 'active_before', 'price', 'active_net_cr', 'houses_holding',
            'all_houses_adding', 'all_houses_cutting', 'all_houses_new', 'all_houses_exit', 'all_houses_holding', 'all_net_cr', 'filed_net_cr', 'price_basis']
    if ch.empty:
        return pd.DataFrame(columns=cols)
    filed = ch['shares_gross'] if 'shares_gross' in ch else ch['shares']   # the filed value is for the filed shares
    held = filed.gt(0)
    before = ch['gross_before'] if 'gross_before' in ch else ch['shares_before']
    g = ch.assign(_fnet=filed - before, _add=ch['kind'].isin(['added', 'new']), _cut=ch['kind'].isin(['cut', 'exit']),
                  _new=ch['kind'].eq('new'), _exit=ch['kind'].eq('exit'), _hold=ch['active_shares'].gt(0),
                  _v=ch['value_lakh'].where(held), _s=filed.where(held),
                  _pv=(ch['price_before'] if 'price_before' in ch else np.nan) * before, _ps=before.where(ch['price_before'].notna()) if 'price_before' in ch else 0.0,
                  # every scheme, index funds and ETFs too (owner, 13 Dec 2026: the site's default view)
                  _aadd=ch['change'].gt(0), _acut=ch['change'].lt(0), _ahold=ch['shares'].gt(0),
                  _anew=ch['shares_before'].eq(0) & ch['shares'].gt(0),
                  _aexit=ch['shares_before'].gt(0) & ch['shares'].eq(0)).groupby('isin', sort=False)
    out = g.agg(name=('name', 'first'), houses_adding=('_add', 'sum'), houses_cutting=('_cut', 'sum'),
                houses_new=('_new', 'sum'), houses_exit=('_exit', 'sum'), active_net=('active_change', 'sum'),
                all_net=('change', 'sum'), _fnet=('_fnet', 'sum'), active_shares=('active_shares', 'sum'),
                active_before=('active_before', 'sum'), houses_holding=('_hold', 'sum'), _v=('_v', 'sum'), _s=('_s', 'sum'), _pv=('_pv', 'sum'), _ps=('_ps', 'sum'),
                all_houses_adding=('_aadd', 'sum'), all_houses_cutting=('_acut', 'sum'),
                all_houses_new=('_anew', 'sum'), all_houses_exit=('_aexit', 'sum'),
                all_houses_holding=('_ahold', 'sum')).reset_index()
    # The month-end price the houses valued it at (their filed market value over their shares). When no collected house holds it any more there is
    # none, so what they sold is at the month-end before's (GANDHAR, November 2026: the only house sold 283,909 shares, Rs 7.1 Cr, and a blank
    # read as nothing sold until 29 Dec 2026). `price_basis` says which; both blank when neither is there, never filled from elsewhere.
    own, late = out['_s'].gt(0), out['_ps'].gt(0)
    out['price'] = (out['_v'] * 1e5 / out['_s']).where(own, (out['_pv'] / out['_ps']).where(late))
    out['price_basis'] = np.select([own, late], ['month-end', 'month before'], default='')
    out['active_net_cr'] = out['active_net'] * out['price'] / 1e7
    out['all_net_cr'] = out['all_net'] * out['price'] / 1e7
    out['filed_net_cr'] = out['_fnet'] * out['price'] / 1e7   # hedges not taken off: what was traded, SEBI's basis
    return out[cols]


def tag_house_kind(ch: pd.DataFrame, h: pd.DataFrame) -> pd.DataFrame:
    """`house_kind` on each change row: 'mf' or 'pension', the house's `kind` in the holdings (a house archived before
    the column existed is a mutual fund). Named apart from `kind`, which on a change row is new / added / cut ..."""
    kinds = h.drop_duplicates('amc').set_index('amc')['kind'] if 'kind' in h else pd.Series(dtype=object)
    return ch.assign(house_kind=ch['amc'].map(kinds).fillna('mf'))


def stock_months(ch: pd.DataFrame) -> pd.DataFrame:
    """`by_stock` for every month and house kind: mutual funds and NPS pension funds counted apart, never mixed."""
    if 'house_kind' not in ch:
        ch = ch.assign(house_kind='mf')
    parts = [by_stock(g).assign(month=m, house_kind=k) for (m, k), g in ch.groupby(['month', 'house_kind'], sort=True)]
    return pd.concat(parts, ignore_index=True) if parts else by_stock(ch.iloc[:0]).assign(month=None, house_kind=None)


def new_issues(stock: pd.DataFrame, h: pd.DataFrame, first_traded: pd.Series, swaps: pd.DataFrame | None = None, untraded: dict | None = None) -> pd.Series:
    """True on a stock-month whose share no house held at the month-end before and that had not traded before the month: allotted in a public
    offer. SEBI's fund figure is trades on the exchange, so an allotment is not in it (its bulletin: "in secondary market")."""
    months = sorted(h['month'].unique())
    before = dict(zip(months[1:], months))
    held = set(zip(h['month'], h['isin']))
    given = set(zip(swaps['month'], swaps['new'])) if swaps is not None and len(swaps) else set()
    given |= {(m, i) for m, x in (untraded or {}).items() for i in x}      # handed out, not issued for money
    first = pd.to_datetime(stock['isin'].map(first_traded))
    start = pd.to_datetime(stock['month'] + '-01')
    late = first.isna() | first.ge(start)
    return pd.Series([bool(l) and (before.get(m), i) not in held and (m, i) not in given and m in before
                      for l, m, i in zip(late, stock['month'], stock['isin'])], index=stock.index, dtype=bool)


def placed_with_funds(stock: pd.DataFrame, allottees: pd.DataFrame | None) -> pd.Series:
    """Rs Cr, at the month's price, of the shares a listed company gave mutual funds in a placement (QIP) that month: the listing filing names
    each buyer, its kind and its shares (`qip_allottees`). They reach a portfolio without a trade on the exchange, so SEBI's fund figure
    leaves them out (July 2026: 11,952 Cr at the issue prices, Adani Enterprises alone 7,020). 0 where no filing names a fund; pension funds'
    rows are 0, their kind is filed apart. A new issue is out already (`new_issue`)."""
    none = pd.Series(0.0, index=stock.index)
    if allottees is None or allottees.empty or stock.empty:
        return none
    a = allottees[allottees['category'].astype('string').str.contains('mutual', case=False).fillna(False).astype(bool)]
    a = a.assign(_m=pd.to_datetime(a['allotment_date'], errors='coerce').dt.strftime('%Y-%m'), _s=pd.to_numeric(a['shares'], errors='coerce'))
    n = {}
    for c in [c for c in ('isin_filed', 'isin') if c in a]:      # the funds' month-end may carry the company's ISIN of that day
        n |= a.dropna(subset=[c, '_m']).groupby(['_m', c])['_s'].sum().to_dict()
    got = pd.Series([n.get(k, 0.0) for k in zip(stock['month'], stock['isin'])], index=stock.index, dtype=float)
    return (got * pd.to_numeric(stock['price'], errors='coerce') / 1e7).where(stock['house_kind'].eq('mf'), 0.0).fillna(0.0)


def month_end(month: str) -> pd.Timestamp:
    return (pd.Period(month, 'M').end_time).normalize()


def share_factors(actions: pd.DataFrame | None, prev_month: str, cur_month: str) -> pd.DataFrame:
    """(isin, factor) for bonuses and splits with an ex-date after the earlier month-end and on or before the later
    one: shares held before are multiplied by `factor` (a 1:1 bonus or a split of 10 into 5 doubles them). Built from
    the filed actions (`adjust.expected_factors`, a price factor: shares move by its inverse). A split that comes with
    a new ISIN shows as an exit from the old ISIN and a new holding of the new one; it is not bridged here."""
    from insiders_clean.adjust import expected_factors
    e = expected_factors(actions)
    if e.empty:
        return pd.DataFrame(columns=['isin', 'factor'])
    e = e[e['split_bonus'] & e['expected'].gt(0) & (e['ex_date'] > month_end(prev_month)) & (e['ex_date'] <= month_end(cur_month))]
    if e.empty:
        return pd.DataFrame(columns=['isin', 'factor'])
    return (1 / e.groupby('isin')['expected'].prod()).rename('factor').reset_index()


def company_shares(shareholding: pd.DataFrame | None, actions: pd.DataFrame | None, months: list[str],
                   renamed: pd.DataFrame | None = None, held=()) -> pd.DataFrame:
    """(month, isin, total_shares, total_shares_quarter, total_shares_factor): the company's shares in issue on the
    same basis as the houses' month-end counts. The latest shareholding filing at or before the month-end gives the
    count; a bonus or split with an ex-date after that quarter end and on or before the month-end multiplies it, as
    `share_factors` multiplies the houses' earlier counts. Without it a split read wrong (Nov 2026, JSW Dulux: Rs 10
    shares split into Re 1 on 22 Oct 2026, the Sep quarter's 45.5m shares against the houses' post-split counts) shows
    "+3.16% of the company bought" where 0.316% was bought. A company with no filing at or before the month-end has no
    row: no share is stated, rather than one from a later count.

    `renamed` (isin_before, isin): a share whose ISIN changed. Filings are keyed to today's ISIN and the funds' earlier
    month-ends to the one before, so those months had no count (Kotak Bank before its split of January 2026):
    the filings are read under the earlier ISIN too.

    `held`: the ISINs the houses hold. One with no filing of its own by the month-end takes the filing of the same share under another ISIN
    (the first nine characters: company and class), for an ISIN changed after the last month-end, which no house's file shows yet (Bosch,
    split in December 2026: 14 of its rows had no % of the company)."""
    cols = ['month', 'isin', 'total_shares', 'total_shares_quarter', 'total_shares_factor']
    if shareholding is None or shareholding.empty or not {'isin', 'quarter_end', 'total_shares'} <= set(shareholding.columns):
        return pd.DataFrame(columns=cols)
    from insiders_clean.adjust import expected_factors
    sh = shareholding.assign(_q=pd.to_datetime(shareholding['quarter_end'], errors='coerce').dt.normalize(),
                             _t=pd.to_numeric(shareholding['total_shares'], errors='coerce'))
    sh = sh.dropna(subset=['isin', '_q', '_t'])
    if renamed is not None and len(renamed):
        r = renamed[['isin_before', 'isin']].dropna().drop_duplicates('isin_before')
        r = r[~r['isin_before'].isin(sh['isin'])]
        sh = pd.concat([sh, r.merge(sh[['isin', '_q', '_t']], on='isin').drop(columns='isin').rename(columns={'isin_before': 'isin'})],
                       ignore_index=True)
    sh = sh[sh['_t'].gt(0)].sort_values('_q').drop_duplicates(['isin', '_q'], keep='last')[['isin', '_q', '_t']]
    e = expected_factors(actions)
    e = e[e['split_bonus'] & e['expected'].gt(0)] if len(e) else e
    out = []
    for mth in months:
        end = month_end(mth)
        last = sh[sh['_q'] <= end].drop_duplicates('isin', keep='last')
        if last.empty:
            continue
        lack = pd.DataFrame({'isin': [i for i in set(held) - set(last['isin']) if isinstance(i, str) and i.startswith('INE')]}, dtype=object)
        if len(lack):
            line = last.assign(line=last['isin'].str[:9]).sort_values('_q').drop_duplicates('line', keep='last')
            got = lack.assign(line=lack['isin'].str[:9]).merge(line[['line', '_q', '_t']], on='line')
            last = pd.concat([last.assign(line=''), got], ignore_index=True)
        else:
            last = last.assign(line='')
        f = pd.Series(1.0, index=last.index)
        if len(e):
            x = pd.concat([last.merge(e, on='isin', how='inner'), last[last['line'].ne('')].merge(
                e.assign(line=e['isin'].str[:9]).drop_duplicates(['line', 'ex_date', 'expected']).drop(columns='isin'), on='line')], ignore_index=True)
            x = x[(x['ex_date'] > x['_q']) & (x['ex_date'] <= end)].drop_duplicates(['isin', 'ex_date', 'expected'])
            if len(x):
                fx = (1 / x.groupby('isin')['expected'].prod())
                f = last['isin'].map(fx).fillna(1.0)
        out.append(pd.DataFrame({'month': mth, 'isin': last['isin'].to_numpy(), 'total_shares': (last['_t'] * f).to_numpy(),
                                 'total_shares_quarter': last['_q'].dt.strftime('%Y-%m-%d').to_numpy(),
                                 'total_shares_factor': f.to_numpy()}))
    return pd.concat(out, ignore_index=True)[cols] if out else pd.DataFrame(columns=cols)


def coverage(month_holdings: pd.DataFrame, filed: pd.DataFrame) -> dict:
    """Shares held by the collected houses against the mutual-fund shares each company filed (`filed`: isin,
    mf_shares, for a quarter end the same as the month). Median and share-weighted ratio over companies in both."""
    h = month_holdings.groupby('isin')['shares_gross' if 'shares_gross' in month_holdings else 'shares'].sum()   # as filed
    f = filed.dropna(subset=['mf_shares']).set_index('isin')['mf_shares']
    both = h.index.intersection(f[f > 0].index)
    if not len(both):
        return {'companies': 0}
    r = (h[both] / f[both]).clip(upper=5)
    return {'companies': int(len(both)), 'median_ratio': float(r.median()), 'weighted_ratio': float(h[both].sum() / f[both].sum())}


# ---- Scheme by scheme -------------------------------------------------------------------------------------------
# Owner, 19 Nov 2026: "Each fund house has multiple equity schemes; are we covering buying and selling of all schemes
# or only a few?" A house's figures above net its schemes against each other (one scheme's buying hides another's
# selling). The same lines, kept per scheme, say which scheme moved; the scheme count check says how many of the
# house's schemes were read.

# Words that name a plan or an option of a scheme, not the scheme: a portfolio is filed per scheme, AMFI's NAV list per
# plan and option, and the same scheme is spelt differently from month to month and file to file.
_PLAN_WORDS = re.compile(
    r'\b(?:direct|regular|retail|institutional|plan|plans|option|options|growth|idcw|dividend (?:option|payout|pay out|reinvestment|re investment|plan|sweep)|payout|pay out|'
    r're ?investment|reinvest|bonus|daily|weekly|fortnightly|monthly|quarterly|half yearly|annual|yearly|'
    r'income distribution cum capital withdrawal|income distribution|capital withdrawal|segregated portfolio(?: \d+)?|'
    r'fund|funds|scheme|the|of|an|a|mf|mutual)\b')
_DESCRIPTION = re.compile(r'\(?\s*\ban?\s+open[ -]?ended\b.*$|\(?\s*\ba\s+close[ -]?ended\b.*$')   # 'X Fund (An open ended ...'
_FORMERLY = re.compile(r'\((?:\s*(?:formerly|erstwhile|earlier)[^)]*)\)|\b(?:formerly|erstwhile)(?: known as)?\b.*$')
_AS_ON = re.compile(r'\b(?:portfolio|statement|monthly|half yearly)?\s*(?:as (?:on|at)|for the month)\b.*$')


# What SEBI's one-line description says of an index fund, ETF, fund of funds or arbitrage fund itself, not of what a hybrid may hold.
PASSIVE_DESCRIPTION = re.compile(r'\bopen[ -]?ended\s+(?:[\w-]+\s+){0,3}(?:index|exchange traded|etf|fund of funds?)\b|replicating|\btracking\b'
                                 r'|investing in arbitrage opportunit', re.I)


def _named(schemes: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Each scheme's name without its description and former names, and the text whole; both in lower case, on one line."""
    t = schemes.astype(str).str.replace(r'\s+', ' ', regex=True).str.lower()
    return t.str.replace(_FORMERLY, ' ', regex=True).str.replace(_DESCRIPTION, ' ', regex=True), t


def is_passive(schemes: pd.Series) -> pd.Series:
    """Index funds, ETFs, funds of funds and arbitrage funds, by name; by description only where it names that kind. Until 28 Dec 2026 a word
    anywhere counted: 'HDFC Equity Savings Fund (An open ended scheme investing in equity, arbitrage and debt)' read as passive."""
    name, whole = _named(schemes)
    return name.str.contains(PASSIVE) | whole.str.contains(PASSIVE_DESCRIPTION)


def is_arbitrage(schemes: pd.Series) -> pd.Series:
    name, whole = _named(schemes)
    return name.str.contains(ARBITRAGE) | whole.str.contains(r'open[ -]?ended scheme investing in arbitrage opportunit')


def _brand(house_name: str | None) -> str:
    """'SBI Mutual Fund' -> 'sbi', 'quant Mutual Fund' -> 'quant', 'Aditya Birla Sun Life Pension Fund' -> 'aditya birla
    sun life': the words every scheme name of the house starts with."""
    b = re.sub(r'[^a-z0-9 ]', ' ', str(house_name or '').lower().replace('&', ' and '))
    b = re.sub(r'\b(?:mutual fund|pension funds?|pension fund managers?|mf)\b', ' ', b)
    return re.sub(r'\s+', ' ', b).strip()


def scheme_key(name, house_name: str | None = None) -> str:
    """The same scheme across months and sources: lower case, the house's name in front taken off, plan and option words
    (Direct, Regular, Growth, IDCW ...), 'fund', descriptions ('An open ended ...') and former names taken off.
    'SBI Large Cap Fund - Direct Plan - Growth' and 'SBI LARGE CAP FUND (An open-ended equity scheme ...)' -> 'largecap'.
    Index funds and ETFs keep the words that make them passive (`PASSIVE` still reads them)."""
    code = _CODED.match(str(name or '').strip())
    if code:                                    # Groww rewords its names, not its numbers; the Wealth Company files a name with and without
        if code[1].lower().startswith('ib'):
            return code[1].lower()
        name = str(name).strip()[code.end():]
    t = str(name or '').lower().replace('&', ' and ').replace('–', '-').replace('’', "'")
    t = _FORMERLY.sub(' ', t)
    t = _DESCRIPTION.sub(' ', t)
    t = _AS_ON.sub(' ', t)
    t = re.sub(r'\(\s*\d+(?:\.\d+)?\s*%\s*\)|\boption\s*[a-z]\b|\bplan\s*[a-z]\b', ' ', t)   # Tata Value Fund 'Option A(5%)'
    t = re.sub(r'\bhealth care\b', 'healthcare', t)
    t = re.sub(r"[^a-z0-9 ]", ' ', t.replace("'", ''))
    t = re.sub(r'\s+', ' ', t).strip()
    brand = _brand(house_name)
    if brand and (t == brand or t.startswith(brand + ' ')):
        t = t[len(brand):]
    t = _PLAN_WORDS.sub(' ', t)
    t = re.sub(r'\b(large|mid|small|micro|multi|flexi)\s?cap\b', r'\1cap', t)   # 'Multicap' and 'Multi Cap' alike
    t = re.sub(r'\s+', ' ', t).strip()
    return t or re.sub(r'\s+', ' ', str(name or '').lower()).strip()


SCHEME_COLS = ['amc', 'month', 'scheme_key', 'scheme', 'isin', 'name', 'shares', 'value_lakh', 'passive']


def scheme_holdings(rows: pd.DataFrame, amc: str, month: str, house_name: str | None = None) -> pd.DataFrame:
    """One row per scheme and ISIN for one house's month-end, equity shares only (a line with no quantity left out, as in
    `holdings`): the scheme as filed and its key (`scheme_key`), shares, value, and whether the scheme is passive (index
    fund, ETF, fund of funds: `PASSIVE`). Summed over the schemes these rows are `holdings` exactly."""
    eq = held_shares(rows)
    if eq is None or eq.empty:
        return pd.DataFrame(columns=SCHEME_COLS)
    eq = eq.assign(scheme_key=eq['scheme'].map(lambda s: scheme_key(s, house_name)),
                   _p=is_passive(eq['scheme']))
    out = eq.groupby(['scheme_key', 'isin'], sort=False).agg(
        scheme=('scheme', 'first'), name=('name', 'first'), shares=('quantity', 'sum'), value_lakh=('value_lakh', 'sum'),
        passive=('_p', 'max')).reset_index()
    out.insert(0, 'month', month)
    out.insert(0, 'amc', amc)
    return out[SCHEME_COLS]


def scheme_list(rows: pd.DataFrame, amc: str, month: str, house_name: str | None = None) -> pd.DataFrame:
    """Every scheme read in a house's month-end file(s), equity or not: key, name as filed, holding lines, equity lines,
    passive. The scheme count check (`scheme_coverage`) reads it; schemes holding no equity (debt, liquid) are in it
    too, so 'schemes read' is every scheme the file has."""
    cols = ['amc', 'month', 'scheme_key', 'scheme', 'lines', 'equity_lines', 'passive']
    if rows is None or rows.empty:
        return pd.DataFrame(columns=cols)
    r = rows.assign(scheme_key=rows['scheme'].map(lambda s: scheme_key(s, house_name)),
                    _eq=rows.index.isin(held_shares(rows).index),
                    _p=is_passive(rows['scheme']))
    out = r.groupby('scheme_key', sort=False).agg(scheme=('scheme', 'first'), lines=('isin', 'size'),
                                                  equity_lines=('_eq', 'sum'), passive=('_p', 'max')).reset_index()
    out.insert(0, 'month', month)
    out.insert(0, 'amc', amc)
    out['equity_lines'] = out['equity_lines'].astype(int)
    return out[cols]


def house_from_schemes(sc: pd.DataFrame) -> pd.DataFrame:
    """`holdings`-shaped rows (amc, month, isin, name, shares, active_shares) from scheme rows: the check that the scheme
    table adds up to the house table, and the input `bridge_isins` takes."""
    if sc is None or sc.empty:
        return pd.DataFrame(columns=['amc', 'month', 'isin', 'name', 'shares', 'active_shares'])
    x = sc.assign(_a=sc['shares'].where(~sc['passive'].astype(bool), 0.0))
    return x.groupby(['amc', 'month', 'isin'], sort=False).agg(name=('name', 'first'), shares=('shares', 'sum'),
                                                               active_shares=('_a', 'sum')).reset_index()


SCHEME_CHANGE_COLS = ['amc', 'month', 'scheme_key', 'scheme', 'isin', 'isin_before', 'name', 'passive', 'scheme_seen',
                      'factor', 'shares_start', 'shares_end', 'change', 'value_lakh', 'status']


RENAME_OVERLAP = 0.6    # a vanished and a new scheme of one house holding this share of the same rupees are one scheme
RENAME_MIN_STOCKS = 5   # ...with at least this many stocks in common


def renamed_schemes(sc: pd.DataFrame, factors: dict | None = None) -> dict:
    """(house, scheme_key) -> the key the scheme has in its latest month, for schemes whose name changed between files.

    Houses change how they name schemes: HSBC's sheets were codes ('HEMIDF') from June to October 2026 and full names in
    November, and HDFC, ICICI, Nippon, SBI, Tata and others did the same in other months, so every stock of those schemes
    read as sold out in one and new in the other (27 Dec 2026). The names cannot be matched, the holdings can: between two
    month-ends in a row of a house, a scheme only in the first and one only in the second are the same scheme when the
    rupees they hold in common (shares, a split applied, at the filed price) are RENAME_OVERLAP of the rupees either
    holds, each is the other's best match, and they share RENAME_MIN_STOCKS stocks. Two names both present in one month
    are never joined."""
    if sc is None or sc.empty:
        return {}
    out = {}
    factors = factors or {}
    for amc, g in sc.groupby('amc', sort=False):
        months = sorted(g['month'].unique())
        seen = g.groupby('scheme_key')['month'].agg(set).to_dict()
        if len(months) < 2 or all(len(v) == len(months) for v in seen.values()):
            continue
        group = {k: k for k in seen}                       # key -> its group's name
        members = {k: {k} for k in seen}
        held = {m: x for m, x in g.groupby('month', sort=False)}
        for a, b in zip(months, months[1:]):
            gone = [k for k, v in seen.items() if a in v and b not in v]
            new = [k for k, v in seen.items() if b in v and a not in v]
            if not gone or not new:
                continue
            x, y = held[a], held[b]
            x, y = x[x['scheme_key'].isin(gone)], y[y['scheme_key'].isin(new)]
            f = pd.Series(1.0, index=pd.Index(x['isin'].unique()))
            for m, t in factors.items():
                if a < m <= b and t is not None and len(t):
                    f = f * f.index.map(t.drop_duplicates('isin').set_index('isin')['factor']).to_series(index=f.index).fillna(1.0)
            x = x.assign(shares=x['shares'] * x['isin'].map(f))
            both = pd.concat([x, y])
            both = both[both['shares'].gt(0) & both['value_lakh'].gt(0)]
            price = (both['value_lakh'] / both['shares']).groupby(both['isin']).median()
            sx = x.pivot_table(index='isin', columns='scheme_key', values='shares', aggfunc='sum').reindex(price.index).fillna(0.0)
            sy = y.pivot_table(index='isin', columns='scheme_key', values='shares', aggfunc='sum').reindex(price.index).fillna(0.0)
            if sx.empty or sy.empty:
                continue
            X, Y, w = sx.to_numpy(float), sy.to_numpy(float), price.to_numpy(float)
            score = np.zeros((X.shape[1], Y.shape[1]))
            for i in range(X.shape[1]):
                lo, hi = np.minimum(X[:, [i]], Y), np.maximum(X[:, [i]], Y)
                total = w @ hi
                common = (lo > 0).sum(axis=0)
                score[i] = np.where((common >= RENAME_MIN_STOCKS) & (total > 0), (w @ lo) / np.where(total > 0, total, 1), 0)
            for i, j in enumerate(score.argmax(axis=1)):
                if score[i, j] < RENAME_OVERLAP or score[:, j].argmax() != i:
                    continue
                p, q = group[sx.columns[i]], group[sy.columns[j]]
                if p == q or set().union(*(seen[k] for k in members[p])) & set().union(*(seen[k] for k in members[q])):
                    continue
                members[q] |= members.pop(p)
                for k in members[q]:
                    group[k] = q
        for ks in members.values():
            if len(ks) > 1:
                last = max(ks, key=lambda k: max(seen[k]))
                out.update({(amc, k): last for k in ks if k != last})
    return out


def join_renamed(sc: pd.DataFrame, factors: dict | None = None) -> tuple[pd.DataFrame, dict]:
    """The scheme archive with each renamed scheme under one key and its latest name (`renamed_schemes`), and the map.
    A scheme passive under any of its names is passive under all (a code such as 'HNIFTY' does not say so)."""
    names = renamed_schemes(sc, factors)
    if not names:
        return sc, names
    x = sc.copy()
    x['scheme_key'] = [names.get(k, k[1]) for k in zip(x['amc'], x['scheme_key'])]
    hit = pd.Series(list(zip(x['amc'], x['scheme_key'])), index=x.index).isin({(a, k) for (a, _), k in names.items()})
    y = x[hit].sort_values('month', kind='stable')
    by = y.groupby(['amc', 'scheme_key'])
    x.loc[y.index, 'scheme'] = by['scheme'].transform('last')
    x.loc[y.index, 'passive'] = by['passive'].transform('max')
    return x, names


CARRY_MONTHS = 3      # a scheme's file missing for at most this many month-ends in a row is carried
CARRY_UNKNOWN = 0.3   # not carried when schemes seen in that month alone hold this share of its rupees: it may be there under another name


def carry_missing(h: pd.DataFrame, sc: pd.DataFrame | None, lists: pd.DataFrame | None = None, factors: dict | None = None,
                  swaps: dict | None = None) -> tuple[pd.DataFrame, pd.DataFrame | None, list, list]:
    """A scheme whose file the house did not post for a month-end, with a file before and after: its last filed shares stand in for that month
    (a split or merger since applied), in the house's and the scheme's rows, with `carried` the shares so filled. Left out, its whole book read
    as sold in one month and bought back in the next (Invesco Midcap, March 2026: Rs 9,445 Cr sold, Rs 11,750 Cr bought; neither happened).
    Its real changes over the gap all show in the month its file is back. The latest month is never filled: nothing after it says the scheme
    is still there. Not filled when the scheme was read that month with no equity (`lists`), or when a scheme seen in that month alone may be
    it under another name (April 2026: Motilal's 66 schemes under one wrong name). Returns h, sc, what was carried and what was not."""
    h = h.assign(carried=0.0)
    if sc is None or sc.empty:
        return h, sc, [], []
    sc = sc.assign(carried=0.0)
    joined, names = join_renamed(sc, factors)
    read = {(r.amc, r.month, names.get((r.amc, r.scheme_key), r.scheme_key)) for r in lists.itertuples()} if lists is not None and len(lists) else set()
    qty = [c for c in ('shares', 'shares_gross', 'hedged', 'hedged_arb') if c in sc]
    gross = 'shares_gross' if 'shares_gross' in sc else 'shares'
    price = h[h['value_lakh'].gt(0) & h[gross].gt(0)].groupby(['month', 'isin'])[['value_lakh', gross]].sum()
    price = price['value_lakh'] / price[gross]
    rows, done, left = [], [], []
    every, listed, bridges = sorted(h['month'].unique()), set(zip(h['amc'], h['month'], h['isin'])), {}

    def bridge(step: str) -> dict:
        if step not in bridges:
            i = every.index(step) if step in every else 0
            bridges[step] = bridge_isins(h[h['month'].eq(step)], h[h['month'].eq(every[i - 1])]) if i else {}
        return bridges[step]

    for amc, g in joined.groupby('amc', sort=False):
        months = sorted(g['month'].unique())
        seen = g.groupby('scheme_key')['month'].agg(set).to_dict()
        worth = g.groupby(['month', 'scheme_key'])['value_lakh'].sum()
        for key, have in seen.items():
            for i, m in enumerate(months):
                before = [x for x in months[:i] if x in have]
                if m in have or not before or not any(x > m for x in have) or (amc, m, key) in read:
                    continue
                last = before[-1]
                if i - months.index(last) > CARRY_MONTHS or (pd.Period(m, 'M') - pd.Period(last, 'M')).n > CARRY_MONTHS:
                    continue
                w = float(worth.get((last, key), 0.0))
                alone = sum(float(worth.get((m, k), 0.0)) for k, v in seen.items() if m in v and months[i - 1] not in v and
                            not (i + 1 < len(months) and months[i + 1] in v))
                x = g[g['scheme_key'].eq(key) & g['month'].eq(last)]
                note = {'amc': amc, 'month': m, 'scheme': str(x['scheme'].iloc[0])[:80], 'from': last, 'cr': round(w / 100)}
                if alone >= CARRY_UNKNOWN * w:
                    left.append(note)
                    continue
                for step in [s for s in sorted(factors or {}) if last < s <= m]:
                    x = with_swaps(x, (swaps or {}).get(step), ['amc', 'scheme_key', 'isin'])
                    renamed = bridge(step)          # the share's ISIN of that month: a split often brings a new one (MCX, January 2026)
                    x = x.assign(isin=[renamed.get(s, s) if (amc, step, s) not in listed else s for s in x['isin']])
                    f = (factors or {}).get(step)
                    if f is not None and len(f):
                        f = f.drop_duplicates('isin').set_index('isin')['factor']
                        by_line = f.groupby(f.index.str[:9]).first()     # a split may be filed under the ISIN of before
                        k = x['isin'].map(f)
                        k = k.fillna(x['isin'].where(x['isin'].isin(set(renamed.values()))).str[:9].map(by_line)).fillna(1.0)
                        x = x.assign(**{c: x[c] * k for c in qty}, value_lakh=x['value_lakh'])
                at = pd.Series([price.get((m, s)) for s in x['isin']], index=x.index, dtype='float64')
                rows.append(x.assign(month=m, carried=x[gross], value_lakh=(at * x[gross]).fillna(x['value_lakh'])))
                done.append(note)
    if not rows:
        return h, sc, done, left
    return *_with_rows(h, sc, pd.concat(rows, ignore_index=True)), done, left


def _with_rows(h: pd.DataFrame, sc: pd.DataFrame, add: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """The house rows and the scheme rows with the carried scheme rows `add` in both."""
    gross = 'shares_gross' if 'shares_gross' in sc else 'shares'
    active = ~add['passive'].astype(bool)
    y = add.assign(active_shares=add['shares'].where(active, 0.0), schemes=1, active_schemes=active.astype(int),
                   active_gross=add[gross].where(active, 0.0), kind=add['amc'].map(h.drop_duplicates('amc').set_index('amc')['kind']) if 'kind' in h else None)
    y = y[[c for c in h.columns if c in y]]
    key = ['amc', 'month', 'isin']
    hit = pd.MultiIndex.from_frame(h[key]).isin(pd.MultiIndex.from_frame(y[key]))
    both = pd.concat([h[hit], y], ignore_index=True)
    nums = [c for c in both.columns if c not in key and pd.api.types.is_numeric_dtype(both[c])]
    both = both.groupby(key, as_index=False, sort=False).agg({**{c: 'sum' for c in nums}, **{c: 'first' for c in both.columns if c not in key + nums}})
    return pd.concat([h[~hit], both[h.columns]], ignore_index=True), pd.concat([sc, add[sc.columns]], ignore_index=True)


CARRY_KEPT = 0.5   # the first list must show at least this share of what the house was given


def carry_demerged(h: pd.DataFrame, sc: pd.DataFrame | None, factors: dict | None, swaps: dict | None,
                   traded: pd.DataFrame | None = None) -> tuple[pd.DataFrame, pd.DataFrame | None, list]:
    """A demerger's new shares a house was given but did not list until they traded: its holding of the old share times the ratio stands in,
    marked `carried`, for the month-ends before the house's first list with them (the holding at the month-end the houses' own counts match). Vedanta, April 2026: HDFC, Tata, UTI, Kotak and JM listed the
    four new companies only from June, so about Rs 1,100 Cr read as sold in April and Rs 1,470 Cr as bought in June; neither happened. Only for
    a house that lists the new share within CARRY_MONTHS of the month other houses did; one that never lists it may have sold it. One that lists far
    fewer than it was given sold some, when is not known, and is left as filed; but with `traded`, a share that had not traded by the month-end
    before that first list was all still held then (Vedanta's four, first traded on 15 June 2026)."""
    if sc is None or sc.empty or not swaps:
        return h, sc, []
    start = traded['first'].groupby(_issuer(pd.Series(traded.index, index=traded.index))).min() if traded is not None and len(traded) else {}
    h, sc = (d if 'carried' in d else d.assign(carried=0.0) for d in (h, sc))
    gross = 'shares_gross' if 'shares_gross' in sc else 'shares'
    qty = [c for c in ('shares', 'shares_gross', 'hedged', 'hedged_arb') if c in sc]
    p = h[h['value_lakh'].gt(0) & h[gross].gt(0)].groupby(['month', 'isin'])[['value_lakh', gross]].sum()
    price = p['value_lakh'] / p[gross]
    months, names = sorted(h['month'].unique()), h.drop_duplicates('isin').set_index('isin')['name']
    rows, done, first_list = [], [], sc.groupby(['amc', 'month', 'isin'])[gross].sum().to_dict()
    filed = set(zip(sc['amc'], sc['month']))
    for m, table in swaps.items():
        i = months.index(m) if m in months else 0
        for s in table[table['kind'].eq('demerger')].itertuples() if i and len(table) else []:
            on = months[i] if getattr(s, 'basis', 'before') == 'after' else months[i - 1]    # the month-end nearer the record date (Vedanta: 30 April itself)
            old = sc[sc['month'].eq(on) & sc['isin'].eq(s.old) & sc[gross].gt(0)]
            listed = sc[sc['isin'].eq(s.new) & sc[gross].gt(0)].groupby('amc')['month'].agg(set).to_dict()
            for amc, x in old.groupby('amc', sort=False):
                first = min((v for v in listed.get(amc, ()) if v >= m), default=None)
                if first is None or first == m or months.index(first) - i > CARRY_MONTHS:
                    continue
                x = x.assign(isin=s.new, name=names.get(s.new), **{c: x[c] * s.ratio for c in qty})
                opened = start.get(s.new[3:7])
                locked = opened is not None and opened > month_end(months[months.index(first) - 1])
                if not locked and first_list.get((amc, first, s.new), 0.0) < CARRY_KEPT * x[gross].sum():   # far fewer than it was given: some were sold, when is not known
                    continue
                for step in months[i:months.index(first)]:
                    f = (factors or {}).get(step)
                    if step != m and f is not None and len(f):
                        k = f.drop_duplicates('isin').set_index('isin')['factor'].get(s.new, 1.0)
                        x = x.assign(**{c: x[c] * k for c in qty})
                    at = price.get((step, s.new))
                    if at is None or (amc, step) not in filed:   # no file of the house that month: a lone carried line would read as all else sold (Edelweiss, May 2026)
                        continue
                    rows.append(x.assign(month=step, carried=x[gross], value_lakh=x[gross] * at))
                    done.append({'amc': amc, 'month': step, 'isin': s.new, 'from': s.old, 'until': first, 'cr': round(float(x[gross].sum() * at) / 100)})
    return (*_with_rows(h, sc, pd.concat(rows, ignore_index=True)), done) if rows else (h, sc, done)


def misfiled_children(h: pd.DataFrame, sc: pd.DataFrame | None, swaps: dict | None) -> tuple[pd.DataFrame, pd.DataFrame | None, list]:
    """A demerged company's shares filed under the old company's ISIN, taken to their own: Tata Small Cap listed Allcargo Global and Allcargo
    Logistics both as INE418H01029 in February, March and May 2026, so its 17,112,968 shares read as doubled, cut, doubled and cut. Only where
    the pair is a demerger read from the houses (`swaps`), the line carries the new company's name, the scheme has no line of the new share, and its
    count is exactly the old holding plus what the demerger gave for it, by another month of the same scheme. The value of the old share is its
    price at the other houses that month; the rest is the new one's."""
    if sc is None or sc.empty or not swaps:
        return h, sc, []
    gross = 'shares_gross' if 'shares_gross' in sc else 'shares'
    qty = [c for c in ('shares', 'shares_gross', 'hedged', 'hedged_arb') if c in sc]
    usual = lambda i: h.loc[h['isin'].eq(i) & h['name'].notna(), 'name']  # noqa: E731
    done, add = [], []
    sc = sc.reset_index(drop=True)
    for m0, table in swaps.items():
        for s in table[table['kind'].eq('demerger')].itertuples() if table is not None and len(table) else []:
            child, parent = usual(s.new), usual(s.old)
            if child.empty:
                continue
            key = child.map(name_key).mode().iat[0]
            x = sc[sc['isin'].eq(s.old) & sc[gross].gt(0)]
            have = set(zip(*(sc.loc[sc['isin'].eq(s.new), c] for c in ('amc', 'month', 'scheme_key'))))
            for i, r in x[x['month'].ge(m0) & x['name'].map(name_key).eq(key)].iterrows():
                rest = x[x['amc'].eq(r['amc']) & x['scheme_key'].eq(r['scheme_key']) & x['month'].ne(r['month'])][gross]
                if (r['amc'], r['month'], r['scheme_key']) in have or not (rest * (1 + s.ratio) - r[gross]).abs().le(1).any():
                    continue
                o = h[h['isin'].eq(s.old) & h['month'].eq(r['month']) & h['amc'].ne(r['amc']) & h['value_lakh'].gt(0)]
                g = 'shares_gross' if 'shares_gross' in o else 'shares'
                part = 1 / (1 + s.ratio)
                worth = min(o['value_lakh'].sum() / o[g].sum() * r[gross] * part, r['value_lakh']) if len(o) and o[g].sum() > 0 else r['value_lakh'] * part
                new = r.copy()
                new['isin'], new['name'], new['value_lakh'] = s.new, child.iat[0], r['value_lakh'] - worth
                new[qty] = [r[c] * (1 - part) for c in qty]
                add.append(new)
                sc.loc[i, qty] = [r[c] * part for c in qty]
                sc.loc[i, ['name', 'value_lakh']] = [parent[parent.map(name_key).ne(key)].iat[0] if parent.map(name_key).ne(key).any() else r['name'], worth]
                hit = h['amc'].eq(r['amc']) & h['month'].eq(r['month']) & h['isin'].eq(s.old)
                off = {'value_lakh': new['value_lakh'], **{c: new[c] for c in qty if c in h}}
                if not r['passive']:
                    off |= {'active_shares': new['shares'], 'active_gross': new[gross]}
                h = h.assign(**{c: h[c].where(~hit, h[c] - v) for c, v in off.items() if c in h})
                h.loc[hit, 'name'] = sc.at[i, 'name']
                done.append({'amc': r['amc'], 'month': r['month'], 'filed_as': s.old, 'is': s.new, 'shares': float(new[gross])})
    if not add:
        return h, sc, done
    return *_with_rows(h, sc, pd.DataFrame(add)), done


def gone_sifs(sc: pd.DataFrame | None) -> set:
    """(house, month, scheme_key) of every specialised investment fund in a house's file that month and not in its next one. The house has
    moved it to a file of its own; it has not sold it (Edelweiss' Altiva, April 2026: Rs 1,187 Cr read as sold)."""
    if sc is None or sc.empty:
        return set()
    out = set()
    for amc, g in sc.groupby('amc', sort=False):
        months = sorted(g['month'].unique())
        keys = {m: set(x['scheme_key']) for m, x in g.groupby('month')}
        sif = set(g.loc[g['scheme'].astype(str).str.contains(SIF), 'scheme_key'])
        out |= {(amc, a, k) for a, b in zip(months, months[1:]) for k in sif & keys[a] - keys[b]}
    return out


def less_schemes(h: pd.DataFrame, sc: pd.DataFrame, gone: set) -> tuple[pd.DataFrame, pd.DataFrame]:
    """One month's house rows and scheme rows without the schemes in `gone`, for the comparison with the next month only."""
    if sc is None or sc.empty or not gone:
        return h, sc
    hit = pd.Series([k in gone for k in zip(sc['amc'], sc['month'], sc['scheme_key'])], index=sc.index)
    if not hit.any():
        return h, sc
    off, active = sc[hit], ~sc.loc[hit, 'passive'].astype(bool)
    cols = {'shares': off['shares'], 'active_shares': off['shares'].where(active, 0.0), 'value_lakh': off['value_lakh'],
            'schemes': pd.Series(1, index=off.index), 'active_schemes': active.astype(int)}
    if 'shares_gross' in off:
        cols.update(shares_gross=off['shares_gross'], active_gross=off['shares_gross'].where(active, 0.0))
    for c in ('hedged', 'hedged_arb', 'carried'):
        if c in off:
            cols[c] = off[c]
    cols = {c: v for c, v in cols.items() if c in h}
    key = ['amc', 'month', 'isin']
    t = pd.DataFrame(cols).assign(**{k: off[k] for k in key}).groupby(key).sum()
    less = t.reindex(pd.MultiIndex.from_frame(h[key])).fillna(0)
    out = h.copy()
    for c in cols:
        left = pd.to_numeric(out[c], errors='coerce') - less[c].to_numpy()
        out[c] = left.where(left.abs() > 1e-6, 0.0)
    return out[~(less['shares'].to_numpy() > 0) | out['shares'].gt(0) | (out['shares_gross'].gt(0) if 'shares_gross' in out else False)], sc[~hit]


def scheme_changes(cur: pd.DataFrame, prev: pd.DataFrame, factors: pd.DataFrame | None = None, swaps: pd.DataFrame | None = None, untraded=frozenset()) -> pd.DataFrame:
    """Per house, scheme and ISIN between two month-ends: shares at the start (a split or bonus in between applied, as in
    `changes`) and at the end, the change, the value at the end (Rs lakh, as filed), and `status`: new, added, cut, exit
    or held. An ISIN change is bridged per house exactly as `changes` bridges it (the same `bridge_isins` on the house's
    totals), so the scheme rows add up to the house rows. Only houses in both months are compared.

    `scheme_seen`: 'both' (the scheme is in the house's files at both month-ends), 'end_only' (not in the earlier file:
    a new scheme, or one whose name changed beyond what `scheme_key` matches) or 'start_only' (gone: merged, closed or
    renamed). A scheme seen at one end only has every line new or sold out; the page keeps such schemes apart."""
    if cur is None or prev is None or cur.empty or prev.empty:
        return pd.DataFrame(columns=SCHEME_CHANGE_COLS)
    both = set(cur['amc']) & set(prev['amc'])
    cur, prev = cur[cur['amc'].isin(both)], prev[prev['amc'].isin(both)]
    if cur.empty:
        return pd.DataFrame(columns=SCHEME_CHANGE_COLS)
    bridge = bridge_isins(house_from_schemes(cur), house_from_schemes(prev))
    if bridge:
        prev = prev.assign(isin=carry_isins(prev, cur, bridge))
        prev = prev.groupby(['amc', 'scheme_key', 'isin'], as_index=False, sort=False).agg(
            scheme=('scheme', 'first'), name=('name', 'first'), shares=('shares', 'sum'), passive=('passive', 'max'))
    prev = with_swaps(prev, swaps, ['amc', 'scheme_key', 'isin'])
    c = cur[['amc', 'month', 'scheme_key', 'scheme', 'isin', 'name', 'shares', 'value_lakh', 'passive']].rename(
        columns={'shares': 'shares_end'})
    p = prev[['amc', 'scheme_key', 'isin', 'scheme', 'name', 'shares', 'passive']].rename(
        columns={'shares': 'shares_start', 'scheme': '_scheme0', 'name': '_name0', 'passive': '_passive0'})
    m = c.merge(p, on=['amc', 'scheme_key', 'isin'], how='outer')
    m['scheme'] = m['scheme'].fillna(m.pop('_scheme0'))
    m['name'] = m['name'].fillna(m.pop('_name0'))
    p0 = m.pop('_passive0')
    m['passive'] = [bool(v) if pd.notna(v) else False for v in m['passive'].combine_first(p0)]
    m['month'] = cur['month'].iloc[0]
    keys_c = set(zip(cur['amc'], cur['scheme_key']))
    keys_p = set(zip(prev['amc'], prev['scheme_key']))
    k = list(zip(m['amc'], m['scheme_key']))
    m['scheme_seen'] = ['both' if x in keys_c and x in keys_p else 'end_only' if x in keys_c else 'start_only' for x in k]
    f = factors.drop_duplicates('isin').set_index('isin')['factor'] if factors is not None and len(factors) else pd.Series(dtype=float)
    m['factor'] = m['isin'].map(f).fillna(1.0)
    m['shares_end'] = m['shares_end'].fillna(0.0)
    m['shares_start'] = _untraded(_settle(m['shares_start'].fillna(0.0) * m['factor'], m['shares_end'], m['isin'], swaps), m['shares_end'], m['isin'], untraded)
    m['change'] = m['shares_end'] - m['shares_start']
    s, e = m['shares_start'], m['shares_end']
    m['status'] = 'held'
    m.loc[s.eq(0) & e.gt(0), 'status'] = 'new'
    m.loc[s.gt(0) & e.eq(0), 'status'] = 'exit'
    m.loc[s.gt(0) & e.gt(0) & m['change'].gt(0), 'status'] = 'added'
    m.loc[s.gt(0) & e.gt(0) & m['change'].lt(0), 'status'] = 'cut'
    m['isin_before'] = m['isin'].map({v: k for k, v in bridge.items()})
    if untraded:
        m = m[~(m['isin'].isin(untraded) & m['shares_end'].eq(0))].reset_index(drop=True)
    return m[SCHEME_CHANGE_COLS]


def month_prices(stock: pd.DataFrame | None) -> pd.DataFrame:
    """(month, house_kind, isin) -> price: the houses' filed value over their shares that month-end (`by_stock`), and the
    month-end before's where no collected house holds it any more (an exit by all), never a price from elsewhere."""
    if stock is None or stock.empty or 'price' not in stock:
        return pd.DataFrame(columns=['month', 'house_kind', 'isin', 'price'])
    s = stock if 'house_kind' in stock else stock.assign(house_kind='mf')
    p = s[['month', 'house_kind', 'isin', 'price']].drop_duplicates(['month', 'house_kind', 'isin'])
    p = p.sort_values(['house_kind', 'isin', 'month'])
    return p.assign(price=p['price'].fillna(p.groupby(['house_kind', 'isin'])['price'].shift(1)))


def value_scheme_changes(sc: pd.DataFrame, stock: pd.DataFrame | None) -> pd.DataFrame:
    """`change_cr` on each scheme change row: the change at the month's price (`month_prices`), the same price the house
    and stock figures use, so a house's schemes add up to the house's rupees. Blank where no price was filed."""
    if sc is None or sc.empty:
        return (sc if sc is not None else pd.DataFrame()).assign(change_cr=pd.Series(dtype=float))
    x = sc if 'house_kind' in sc else sc.assign(house_kind='mf')
    x = x.merge(month_prices(stock), on=['month', 'house_kind', 'isin'], how='left')
    return x.assign(change_cr=x['change'] * x.pop('price') / 1e7)


def scheme_month(sc: pd.DataFrame) -> pd.DataFrame:
    """Per month, house and scheme (from valued `scheme_changes`): net rupees (crore), bought and sold rupees, stocks
    added (new ones too), cut (exits too), new, sold out, held at the end. Small: what the site reads to rank schemes."""
    cols = ['month', 'amc', 'house_kind', 'scheme_key', 'scheme', 'passive', 'scheme_seen', 'net_cr', 'bought_cr', 'sold_cr',
            'adding', 'cutting', 'new', 'exits', 'holdings', 'unvalued']
    if sc is None or sc.empty:
        return pd.DataFrame(columns=cols)
    x = sc if 'house_kind' in sc else sc.assign(house_kind='mf')
    v = x['change_cr']
    x = x.assign(_b=v.clip(lower=0), _s=v.clip(upper=0), _add=x['change'].gt(0), _cut=x['change'].lt(0),
                 _new=x['status'].eq('new'), _exit=x['status'].eq('exit'), _hold=x['shares_end'].gt(0),
                 _unv=v.isna() & x['change'].ne(0))
    out = x.groupby(['month', 'amc', 'house_kind', 'scheme_key'], sort=False).agg(
        scheme=('scheme', 'first'), passive=('passive', 'max'), scheme_seen=('scheme_seen', 'first'),
        net_cr=('change_cr', 'sum'), bought_cr=('_b', 'sum'), sold_cr=('_s', 'sum'), adding=('_add', 'sum'),
        cutting=('_cut', 'sum'), new=('_new', 'sum'), exits=('_exit', 'sum'), holdings=('_hold', 'sum'),
        unvalued=('_unv', 'sum')).reset_index()
    for c in ('adding', 'cutting', 'new', 'exits', 'holdings', 'unvalued'):
        out[c] = out[c].astype(int)
    return out[cols]


SITE_MOVE_COLS = ['month', 'amc', 'house_kind', 'scheme_key', 'isin', 'shares_start', 'shares_end', 'change_cr', 'scheme_seen']


def scheme_moves(sc: pd.DataFrame, months: int = 12) -> pd.DataFrame:
    """The site's slim scheme table: active schemes only, rows that moved (change not zero), the last `months`
    month-ends, the columns the Funds page reads, as categories. A row that did not move says nothing a window needs:
    the shares at a window's start are the start of the first row that moved in it, and at its end the end of the last
    one. Index funds and ETFs stay in the full table (`mf_scheme_changes`)."""
    if sc is None or sc.empty:
        return pd.DataFrame(columns=SITE_MOVE_COLS)
    x = sc if 'house_kind' in sc else sc.assign(house_kind='mf')
    keep = sorted(x['month'].unique())[-months:]
    x = x[x['month'].isin(keep) & ~x['passive'].astype(bool) & x['change'].ne(0)][SITE_MOVE_COLS].copy()
    for c in ('month', 'amc', 'house_kind', 'scheme_key', 'isin', 'scheme_seen'):
        x[c] = x[c].astype(str).astype('category')
    x['change_cr'] = x['change_cr'].astype('float32')
    return x.reset_index(drop=True)


# ---- The scheme count check against AMFI ---------------------------------------------------------------------------
# AMFI publishes every scheme's NAV for a day (portal.amfiindia.com/DownloadNAVHistoryReport_Po.aspx?frmdt=30-Oct-2026),
# grouped under 'Open Ended Schemes ( Equity Scheme - Large Cap Fund )' and the fund house's name, one line per plan and
# option. The open-ended 'Equity Scheme' groups are the house's equity schemes that day (index funds, ETFs, hybrids and
# funds of funds have their own groups). Read on the month-end's last working day, it says how many equity schemes the
# house had, so a house whose file we read short of them shows.

AMFI_NAV_URL = 'https://portal.amfiindia.com/DownloadNAVHistoryReport_Po.aspx?frmdt={day}'
SHORT_SHARE = 0.8   # a house where we read fewer active equity schemes than this share of AMFI's count is flagged


def amfi_category(cat: str) -> str:
    """'equity', 'hybrid', 'index', 'etf', 'fof', 'debt', 'solution' or 'other' from an AMFI group heading."""
    c = str(cat or '').lower()
    for word, kind in (('exchange traded', 'etf'), ('etf', 'etf'), ('index fund', 'index'), ('fund of funds', 'fof'),
                       ('fof', 'fof'), ('equity scheme', 'equity'), ('elss', 'equity'), ('hybrid', 'hybrid'),
                       ('solution oriented', 'solution'), ('children', 'solution'), ('retirement', 'solution'),
                       ('debt', 'debt'), ('income', 'debt'), ('liquid', 'debt'), ('gilt', 'debt'), ('money market', 'debt')):
        if word in c:
            return kind
    return 'other'


def parse_amfi_nav(text: str) -> pd.DataFrame:
    """AMFI's NAV report (the day's file or NAVAll.txt) -> one row per plan: house (as AMFI names it), group heading,
    open_ended, category (`amfi_category`), scheme code, NAV name, date. The header row names the columns; a line that is
    not a heading, a house or a NAV row is skipped."""
    cols = ['house', 'group', 'open_ended', 'category', 'code', 'nav_name', 'date']
    rows, head, group, house = [], None, None, None
    for line in str(text).splitlines():
        t = line.strip()
        if not t:
            continue
        if ';' in t and head is None and t.lower().startswith('scheme code'):
            head = [h.strip().lower() for h in t.split(';')]
            continue
        if ';' not in t:
            if re.match(r'^(?:open|close|interval)[ -]?ended schemes', t, re.I) or t.lower().startswith('interval fund'):
                group, house = re.sub(r'\s+', ' ', t), None
            else:
                house = t
            continue
        if head is None or group is None or house is None:
            continue
        f = [x.strip() for x in t.split(';')]
        d = dict(zip(head, f))
        name = d.get('nav name') or d.get('scheme name')
        if not name or not f[0].isdigit():
            continue
        rows.append({'house': house, 'group': group, 'open_ended': group.lower().startswith('open'),
                     'category': amfi_category(group), 'code': f[0], 'nav_name': name, 'date': d.get('date')})
    return pd.DataFrame(rows, columns=cols)


def _hkey(name) -> str:
    return re.sub(r'\s+', ' ', re.sub(r'[^a-z0-9 ]', ' ', str(name or '').lower())).strip()


def amfi_schemes(nav: pd.DataFrame, houses: dict) -> pd.DataFrame:
    """One row per house and scheme from `parse_amfi_nav`: our house key (`houses`: key -> name as AMFI lists it,
    compared without case and punctuation), the scheme key (`scheme_key` with AMFI's house name), category, open_ended,
    plans listed. AMFI houses we do not collect are kept with a blank key."""
    cols = ['amc', 'house', 'scheme_key', 'scheme', 'category', 'open_ended', 'plans', 'date']
    if nav is None or nav.empty:
        return pd.DataFrame(columns=cols)
    by_name = {_hkey(v): k for k, v in houses.items()}
    x = nav.assign(amc=nav['house'].map(lambda h: by_name.get(_hkey(h))),
                   scheme_key=[scheme_key(n, h) for n, h in zip(nav['nav_name'], nav['house'])])
    out = x.groupby(['house', 'scheme_key', 'open_ended'], sort=False, dropna=False).agg(
        amc=('amc', 'first'), scheme=('nav_name', 'first'), category=('category', 'first'), plans=('code', 'nunique'),
        date=('date', 'first')).reset_index()
    return out[cols]


def scheme_coverage(lists: pd.DataFrame, amfi: pd.DataFrame | None, kinds: dict | None = None) -> pd.DataFrame:
    """Per house and month: schemes read in its file(s) (`scheme_list` rows), those holding equity, those holding equity
    and not index funds or ETFs (`active_equity_read`); and where AMFI's list for that month-end was read, the house's
    open-ended equity schemes on it (`amfi_equity`), how many of them we matched by name (`amfi_matched`), the names not
    matched, and `flag`: 'fewer schemes read' when we read under SHORT_SHARE of AMFI's count (counted, so a name we
    failed to match does not raise it), else blank. `amfi_equity` is blank where AMFI's list was not read or the house is
    not on it (pension funds are not); then only what we read is stated. Hybrid funds hold equity too and are in
    `active_equity_read`, not in AMFI's equity count, so a complete house reads at or above it."""
    cols = ['month', 'amc', 'house_kind', 'schemes_read', 'equity_schemes_read', 'active_equity_read', 'amfi_date',
            'amfi_equity', 'amfi_matched', 'amfi_not_matched', 'flag']
    if lists is None or lists.empty:
        return pd.DataFrame(columns=cols)
    kinds = kinds or {}
    rows = []
    for (mth, amc), g in lists.groupby(['month', 'amc'], sort=True):
        eq = g[g['equity_lines'].gt(0)]
        act = eq[~eq['passive'].astype(bool)]
        r = {'month': mth, 'amc': amc, 'house_kind': kinds.get(amc, 'mf'), 'schemes_read': int(g['scheme_key'].nunique()),
             'equity_schemes_read': int(eq['scheme_key'].nunique()), 'active_equity_read': int(act['scheme_key'].nunique()),
             'amfi_date': None, 'amfi_equity': None, 'amfi_matched': None, 'amfi_not_matched': None, 'flag': ''}
        a = amfi[(amfi['month'] == mth) & (amfi['amc'] == amc) & amfi['open_ended'] & amfi['category'].eq('equity')] \
            if amfi is not None and not amfi.empty else None
        if a is not None and len(a):
            ours = set(g['scheme_key'])
            hit = a['scheme_key'].isin(ours)
            r.update(amfi_date=a['date'].iloc[0], amfi_equity=int(a['scheme_key'].nunique()),
                     amfi_matched=int(a.loc[hit, 'scheme_key'].nunique()),
                     amfi_not_matched='; '.join(sorted(a.loc[~hit, 'scheme'].astype(str).unique()))[:2000])
            if r['active_equity_read'] < SHORT_SHARE * r['amfi_equity']:
                r['flag'] = 'fewer schemes read'
        rows.append(r)
    return pd.DataFrame(rows, columns=cols)


# --- hedges: short stock futures against the shares a scheme holds (owner, 12 Dec 2026: "net out hedged shares") -----
#
# A hybrid, equity savings or arbitrage scheme can hold a share and sell its future at once: the pair is a locked-in
# spread, not a view on the stock, and when it is unwound the shares leave the portfolio though the scheme sold nothing
# it believed in. Each scheme's short stock futures are read from its own file and taken off the shares it holds in the
# same company (never below zero; a long future adds nothing). Two ways a file shows them, read in this order:
#   1. future lines in the portfolio sheet itself, with a quantity and no ISIN (ICICI: 'Bharti Airtel Ltd. $$' under
#      'Stock / Index Futures', -123500);
#   2. when the sheet has none, the derivative disclosure sheet SEBI asks for ('Hedging Positions through Futures':
#      Underlying, Long / (Short), ... ; HDFC: 'Reliance Industries Ltd.', -592000), for a workbook of one scheme only.
# Index, currency, commodity and interest rate futures, options and swaps hedge no one company: they are left out.
# A future is matched to the scheme's own equity lines by name; one that matches none is kept with no ISIN and counted.

# Futures that hedge no one company, and the lines around them that are not futures. Words that also start company
# names are tied to what follows: 'commodity' but not 'Multi Commodity Exchange', gold or silver only as a contract
# ('Gold (1 KG-1000 GMS) Commodity ...'); 'total' is left to the row type ('Adani Total Gas' is a company).
NOT_STOCK_FUTURE = re.compile(r'\bindex\b|nifty|sensex|bankex|\bbank ?nifty|fin ?nifty|midcp|\boptions?\b|\bcall\b|'
                              r'\bput\b|\bswaps?\b|\birs\b|interest rate|\bcommodity\b(?! exchange)|'
                              r'\b(?:gold|silver|crude)\b(?=.*\b(?:kgs?|gms|grams|barrels?|bbl|commodity|mcx)\b)|'
                              r'currency (?:futures?|derivatives?)|\b(?:usd|eur|gbp|jpy) ?inr\b|margin|\bbonds?\b|'
                              r'government securit|treasury|notional|profit|\bloss\b|contracts?\b|squared off', re.I)
DIRECTION = re.compile(r'^\W*\(?\s*(long|short)\s*\)?\W*$', re.I)   # a cell that is only 'Short' / '(Short)' / 'Long'
DISCLOSURE = re.compile(r'hedging positions?|hedged through|disclosure|other than hedging|\bunderlying\b', re.I)   # the derivative disclosure's tables
FUTURE_WORDS = re.compile(r'\$\$|\bfutures?\b|\bfut\b', re.I)
HEDGE_COLS = ['scheme', 'isin', 'name', 'future', 'futures_qty', 'scheme_shares', 'hedged_shares', 'source']
_MONTHS = r'jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec'


def name_key(name) -> str:
    """A company's name with the words that differ between an equity line and its future taken off, for matching:
    '$$', '(Covered Call)', a contract month ('30-DEC-26', 'Dec 2026'), 'Future(s)', 'Ltd' / 'Limited' ..."""
    s = str(name or '').lower()
    s = re.sub(r'\$+|\(.*?\)|\[.*?\]|_', ' ', s)
    s = re.sub(r'\b\d{1,2}[./-]\d{1,2}[./-]\d{2,4}\b', ' ', s)   # '29.12.2026', '29/12/2026' (SBI, Nippon)
    s = re.sub(rf'\b\d{{1,2}}[-/ ]?(?:{_MONTHS})[a-z]*[-/ ]?\d{{2,4}}\b|\b(?:{_MONTHS})[a-z]*[-/ ]?\d{{2,4}}\b', ' ', s)
    s = re.sub(r'\b(?:stock|equity)?\s*futures?\b|\bfut\b|\bnear month\b|\bshort\b|\blong\b', ' ', s)
    s = s.replace('&', ' and ')
    s = re.sub(r'\b(?:ltd|limited|the|co|company|corporation|corpn|corp|inc|india|pvt|private)\b\.?', ' ', s)
    return re.sub(r'[^a-z0-9]+', '', s)


_CONTRACT = re.compile(rf'nse(?:{_MONTHS})\d{{4}}fut\b|_?\(?\b\d{{1,2}}[-./ ]?(?:\d{{1,2}}|(?:{_MONTHS})[a-z]*)[-./ ]?\d{{2,4}}\b\)?|\bfut(?:ure)?s?\b|\$+', re.I)


def _words(name) -> list[str]:
    return re.findall(r'[a-z0-9]+', _CONTRACT.sub(' ', str(name or '')).lower().replace('&', ' and '))


def _shortened(a: list[str], b: list[str]) -> bool:
    """Is `a` the name `b` with its words cut short, word for word ('CROMPT GREA CON ELEC LTD' for Crompton Greaves Consumer Electricals
    Limited, 'M&M')? Every word of `a` starts the word of `b` in its place; `b` may only go on where the last word of `a` is itself cut
    ('LIFE INSURANCE CORPORA'), so 'Tata Motors' is not read as Tata Motors Passenger Vehicles."""
    end = {'ltd', 'limited'}
    a, b = [w for w in a if w not in end], [w for w in b if w not in end]
    if len(a) < 2 or len(a) > len(b) or not all(y.startswith(x) for x, y in zip(a, b)):
        return False
    return len(a) == len(b) or len(a[-1]) < len(b[len(a) - 1])


# One company under its old and new name, the share by one and its future by the other (keys of `name_key`; Sundaram, JM and
# ICICI files, 28 Dec 2026). Each is an official change of name of the same listed company.
RENAMED = {'zomato': 'eternal', 'gujaratambujacement': 'ambujacements', 'nationalbuildingconstruction': 'nbcc', 'ruralelectrification': 'rec',
           'ltimindtree': 'ltm', 'vedantapresesasterlite': 'vedanta'}


def _match_key(name) -> str:
    k = name_key(name)
    return next((new for old, new in RENAMED.items() if k == old or (len(old) > 14 and k.startswith(old))), k)   # a long name is often cut mid-date


def _match(futures: pd.DataFrame, equity: pd.DataFrame, symbols: dict | None = None) -> pd.DataFrame:
    """ISIN and the scheme's shares for each future, by `name_key` against the same scheme's equity lines; then by the exchange's ticker
    (`symbols`: ticker -> its ISINs; Aditya Birla files 'M&M_(27/01/2026)'), then by a name cut short (`_shortened`)."""
    eq = equity.assign(_k=equity['name'].map(_match_key))
    by = eq.groupby(['scheme', '_k']).agg(isin=('isin', 'first'), scheme_shares=('quantity', 'sum')).reset_index()
    f = futures.assign(_k=futures['future'].map(_match_key)).merge(by, on=['scheme', '_k'], how='left')
    # a misspelt or shortened name ('Divis Labarotories', 'Eicher Motor'): one equity line in the same scheme only
    for i in f.index[f['isin'].isna()]:
        hit = by[(by['scheme'] == f.at[i, 'scheme']) & by['_k'].map(lambda k: _close_key(f.at[i, '_k'], k))]
        if len(hit) == 1:
            f.at[i, 'isin'], f.at[i, 'scheme_shares'] = hit['isin'].iat[0], hit['scheme_shares'].iat[0]
    lines = {s: g for s, g in equity.groupby('scheme')}
    for i in f.index[f['isin'].isna()]:
        g = lines.get(f.at[i, 'scheme'])
        if g is None:
            continue
        ticker = re.sub(r'\s+(?:ltd|limited)\W*$', '', _CONTRACT.sub(' ', str(f.at[i, 'future'])).strip(' ._'), flags=re.I).strip().upper()
        own = (symbols or {}).get(ticker) or ()   # a split gives a company a new ISIN: every one it has had
        hit = g[g['isin'].isin([own] if isinstance(own, str) else list(own))]
        if hit.empty:
            w = _words(f.at[i, 'future'])
            hit = g[g['name'].map(lambda n: _shortened(w, _words(n)))]
        if hit['isin'].nunique() == 1:
            f.at[i, 'isin'], f.at[i, 'scheme_shares'] = hit['isin'].iat[0], hit['quantity'].sum()
    return f.drop(columns='_k')


def _close_key(a: str, b: str) -> bool:
    """Two name keys for the same company: one the other's start (8 letters at least) or 85% alike, same first 4."""
    if not a or not b or a[:4] != b[:4]:
        return False
    short, long_ = sorted((a, b), key=len)
    return (len(short) >= 8 and long_.startswith(short)) or difflib.SequenceMatcher(None, a, b).ratio() >= 0.85


def _sheet_futures(ln: pd.DataFrame) -> pd.DataFrame:
    """Way 1: future lines in the portfolio sheets read (`line_rows`): a quantity and no ISIN, named a future ('...
    December 2026 Future', '... $$') or under a futures heading. A cell that is only 'Short' or 'Long' (SBI, Nippon: the
    column the ISIN header stands over) gives the direction when the quantity is filed unsigned. The disclosure tables
    ('Hedging positions through futures ...') are not read here: their numbers are prices, not quantities."""
    if ln is None or ln.empty:
        return pd.DataFrame(columns=['scheme', 'future', 'futures_qty'])
    nm = ln['name'].fillna('').astype(str)
    sec = ln['section'].fillna('').astype(str)
    cells = ln['cells'].fillna('[]').map(json.loads) if 'cells' in ln else pd.Series([[]] * len(ln), index=ln.index)
    side = cells.map(lambda cs: next((DIRECTION.match(str(c)).group(1).lower() for c in cs
                                      if c is not None and DIRECTION.match(str(c))), None))
    # 'Short' stands where the name should and the company in the next column (WhiteOak, 28 Dec 2026)
    beside = cells.map(lambda cs: next((str(c).strip() for c in cs if isinstance(c, str) and re.search('[A-Za-z]{3}', c) and not DIRECTION.match(c)), None))
    nm = nm.where(~nm.str.match(DIRECTION) | beside.isna(), beside)
    text = cells.map(lambda cs: ' '.join(str(c) for c in cs if isinstance(c, str)))   # every word on the line
    no_isin = ~ln['isin'].fillna('').astype(str).str.match(ISIN.pattern)
    # named a future, under a futures heading, a 'Short' / 'Long' cell, or 'Stock Futures' in another column (DSP)
    futureish = text.str.contains(FUTURE_WORDS) | sec.str.contains(FUTURE_WORDS) | side.notna()
    fut = ln[ln['row_type'].eq('value') & no_isin & ln['quantity'].notna() & ln['quantity'].ne(0) & futureish
             & nm.str.strip().ne('') & ~text.str.contains(NOT_STOCK_FUTURE) & ~sec.str.contains(DISCLOSURE)]
    q = fut['quantity'].astype(float)
    sd = side[fut.index]
    q = q.where(sd.isna(), q.abs().where(sd.eq('long'), -q.abs()))
    return pd.DataFrame({'scheme': fut['scheme'], 'future': nm[fut.index], 'futures_qty': q})


def _disclosure_futures(sheets: list, value_unit: str = 'lakh') -> pd.DataFrame:
    """Way 2: the derivative disclosure's hedging futures table ('Underlying' and 'Long / (Short)' columns), part A only
    (hedging positions); the table ends at a blank row or a total. The quantity is a 'Quantity' column when the table
    has one (Mirae: its sign from Long / Short), else the Long / (Short) column itself when it holds a number (HDFC).
    With neither, but with the contract's price and its share of net assets (ABSL from April 2026), the quantity follows from the filed
    figures: share of net assets x net assets / price (`_net_assets`). It comes out in whole shares and equals the shares held, company
    by company, in the arbitrage scheme (176 of 176 in May 2026, 203 of 203 in November); a line that is not a whole number is left out.
    A table with prices and margin only gives nothing: no quantity is made up."""
    out = []
    for sheet, rows in sheets:
        start, na = None, None
        for i, r in enumerate(rows):
            n = [_norm(c) for c in r]
            if any('hedging position' in x and 'futures' in x for x in n):
                start = None if any('other than hedging' in x for x in n) else i   # part A only
                continue
            if start is None:
                continue
            if any('underlying' in x for x in n) and any('long' in x and 'short' in x for x in n):
                ci = next(j for j, x in enumerate(n) if 'underlying' in x)
                cs = next(j for j, x in enumerate(n) if 'long' in x and 'short' in x)
                cq = next((j for j, x in enumerate(n) if _is_qty(x) or x.startswith('quantity')), None)
                cp = next((j for j, x in enumerate(n) if 'current price' in x), None)
                cw = next((j for j, x in enumerate(n) if x.startswith('%') and ('net asset' in x or 'nav' in x)), None)
                for r2 in rows[i + 1:]:
                    name = r2[ci] if ci < len(r2) else None
                    if not _norm(name) or TOTAL.match(_norm(name)):
                        break
                    side = DIRECTION.match(str(r2[cs])) if cs < len(r2) and r2[cs] is not None else None
                    if cq is not None:
                        q = pd.to_numeric(r2[cq] if cq < len(r2) else None, errors='coerce')
                        if pd.notna(q) and side is not None:
                            q = abs(q) if side.group(1).lower() == 'long' else -abs(q)
                    else:
                        q = pd.to_numeric(r2[cs] if cs < len(r2) else None, errors='coerce')
                        if pd.isna(q) and side is not None and cp is not None and cw is not None:
                            na = _net_assets(sheet, rows, 1e5 / VALUE_UNIT[value_unit]) if na is None else na
                            px, w = (pd.to_numeric(r2[c] if c < len(r2) else None, errors='coerce') for c in (cp, cw))
                            if na and pd.notna(px) and pd.notna(w) and px > 0:
                                q = abs(w) * na / px
                                q = float('nan') if abs(q - round(q)) > max(0.05, 1e-5 * q) or not round(q) else round(q)
                                q = q if side.group(1).lower() == 'long' else -q
                    if pd.notna(q) and not NOT_STOCK_FUTURE.search(str(name)):
                        out.append({'future': str(name).strip(), 'futures_qty': float(q), 'sheet': sheet})
                break
    return pd.DataFrame(out, columns=['future', 'futures_qty', 'sheet'])


def _net_assets(sheet: str, rows: list, unit: float = 1e5) -> float:
    """A scheme's net assets in the unit of its filed shares of net assets: each large equity line's value over its own share, in rupees
    (`unit`: rupees in one unit of the filed value). 0.0 when the lines do not agree to one part in 10,000, or there are none."""
    e = pd.DataFrame(parse_rows(sheet, rows)[0])
    if e.empty:
        return 0.0
    v, w = pd.to_numeric(e['value_lakh'], errors='coerce'), pd.to_numeric(e['pct_aum'], errors='coerce')
    ok = is_equity(e['isin']) & v.gt(0) & w.gt(0)
    x = (v / w)[ok & v.ge(0.05 * v[ok].max())] if ok.any() else v[:0]
    return float(x.median() * unit) if len(x) and (x / x.median() - 1).abs().max() < 1e-4 else 0.0


def hedges(body: bytes, filename: str, value_unit: str = 'lakh', symbols: dict | None = None) -> tuple[pd.DataFrame, dict]:
    """Each scheme's stock futures in one file, matched to its equity lines (`HEDGE_COLS`), and a count. `hedged_shares`
    is what is taken off the scheme's shares in that company: a short future up to the shares held, else 0."""
    rows, _, lines, _ = _parse(body, filename, value_unit, lines=True)
    ln = pd.DataFrame(lines, columns=LINE_COLS)
    if len(ln):
        ln['quantity'] = pd.to_numeric(ln['quantity'], errors='coerce')
    return _hedges(rows, ln, symbols, lambda: [(s, r) for name, data in _books(body, filename) for s, r in _sheets(name, data)], value_unit)


def _hedges(rows: pd.DataFrame, ln: pd.DataFrame, symbols: dict | None, all_sheets, value_unit: str) -> tuple[pd.DataFrame, dict]:
    """`hedges` from a file's parsed rows and lines; `all_sheets()` gives its sheets when the disclosure has to be read."""
    equity = held_shares(rows)
    report = {'futures_lines': 0, 'from_disclosure': 0, 'matched': 0, 'not_matched': 0, 'short': 0, 'long': 0,
              'disclosure_not_read': None, 'futures_in_equity_rows': 0}
    # futures filed with the company's own ISIN (Kotak, UTI, Tata; Quant from September 2026): matched by it. Until 29 Dec 2026 they were
    # netted inside the equity rows, a long one as shares held.
    own = rows[rows['future'].fillna(False).astype(bool) & is_equity(rows['isin']) & rows['quantity'].fillna(0).ne(0)] if 'future' in rows else rows[:0]
    own = pd.DataFrame({'scheme': own['scheme'], 'future': own['name'].fillna(own['isin']), 'futures_qty': own['quantity'].astype(float), 'isin': own['isin']}) if len(own) else None
    report['futures_in_equity_rows'] = 0 if own is None else int(len(own))
    f = _sheet_futures(ln)
    source = 'portfolio sheet'
    if f.empty and own is None and len(equity):
        schemes = equity['scheme'].unique()
        d = _disclosure_futures(all_sheets(), value_unit)
        by_sheet = equity.groupby('sheet')['scheme'].agg(lambda s: s.iat[0] if s.nunique() == 1 else None)
        d['scheme'] = d['sheet'].map(by_sheet)   # the table stands on the scheme's own sheet (ABSL)
        if len(d) and d['scheme'].notna().all():
            f, source = d[['scheme', 'future', 'futures_qty']], 'derivative disclosure'
            report['from_disclosure'] = int(len(f))
        elif len(d) and len(schemes) == 1:
            f = d.assign(scheme=schemes[0])[['scheme', 'future', 'futures_qty']]
            source = 'derivative disclosure'
            report['from_disclosure'] = int(len(f))
        elif len(d):
            report['disclosure_not_read'] = f'{len(d)} futures in a workbook of {len(schemes)} schemes: scheme not named'
    if f.empty and own is None:
        return pd.DataFrame(columns=HEDGE_COLS), report
    eq = equity if len(equity) else pd.DataFrame(columns=['scheme', 'isin', 'name', 'quantity'])
    parts = [_match(f, eq, symbols)] if len(f) else []
    if own is not None:
        n = eq.groupby(['scheme', 'isin'])['quantity'].sum()
        own['scheme_shares'] = [n.get(k) for k in zip(own['scheme'], own['isin'])]
        lack = own['scheme_shares'].isna()     # no share under that ISIN in the scheme: the share may still carry the one from before a split
        if lack.any():
            named = _match(own.loc[lack, ['scheme', 'future', 'futures_qty']], eq, symbols)
            named['isin'] = named['isin'].where(named['isin'].notna(), own.loc[lack, 'isin'].to_numpy())
            own = pd.concat([own[~lack], named], ignore_index=True)
        parts.append(own)
    m = pd.concat(parts, ignore_index=True)
    m['scheme_shares'] = m['scheme_shares'].fillna(0.0)
    short = m['futures_qty'].lt(0) & m['isin'].notna()
    sold = (-m['futures_qty']).where(short, 0.0)   # capped over a company's contracts together: two months' futures on 100 shares hedge 100
    upto = sold.groupby([m['scheme'], m['isin']]).cumsum().fillna(0.0)
    m['hedged_shares'] = (upto.clip(upper=m['scheme_shares']) - (upto - sold).clip(upper=m['scheme_shares'])).where(short, 0.0)
    m['name'] = m['future']
    m['source'] = source
    report.update(futures_lines=int(len(m)) if source == 'portfolio sheet' else 0, matched=int(m['isin'].notna().sum()),
                  not_matched=int(m['isin'].isna().sum()), short=int(m['futures_qty'].lt(0).sum()),
                  long=int(m['futures_qty'].gt(0).sum()))
    return m[HEDGE_COLS].reset_index(drop=True), report


HEDGE_ARCHIVE_COLS = ['amc', 'month', 'scheme_key', 'scheme', 'isin', 'name', 'futures_qty', 'scheme_shares',
                      'hedged_shares', 'passive', 'source']


def hedge_rows(hg: pd.DataFrame, amc: str, month: str, house_name: str | None = None) -> pd.DataFrame:
    """`hedges` rows of one house-month for the archive: the scheme's key (as `scheme_holdings` makes it, so the two
    join) and whether the scheme is passive."""
    if hg is None or hg.empty:
        return pd.DataFrame(columns=HEDGE_ARCHIVE_COLS)
    out = hg.assign(amc=amc, month=month, scheme_key=hg['scheme'].map(lambda s: scheme_key(s, house_name)),
                    passive=is_passive(hg['scheme']))
    return out[HEDGE_ARCHIVE_COLS].reset_index(drop=True)


def hedge_houses(h: pd.DataFrame, read: set) -> tuple[set, dict]:
    """The houses whose hedges can be netted: every month archived for the house has been read for futures (`read`:
    (amc, month) with a file in archive/mf_hedges/, empty when the house had none). A house netted in some months and
    not others would show the hedged shares as bought or sold between them, so it stays as filed in every month until
    its missing months are read; those are returned by house."""
    have = h[['amc', 'month']].drop_duplicates()
    missing = {}
    for amc, g in have.groupby('amc'):
        gap = sorted(m for m in g['month'] if (amc, m) not in read)
        if gap:
            missing[amc] = gap
    return set(have['amc']) - set(missing), missing


ARBITRAGE = re.compile(r'\barbitrage\b', re.I)


def arbitrage_hedges(h: pd.DataFrame, sc: pd.DataFrame | None) -> pd.DataFrame:
    """An arbitrage scheme's shares in the archive's hedge columns, every one of them hedged. Such a scheme buys the share and sells its
    future: at the 18 houses whose futures are read with a quantity, those futures cover 98-100% of the scheme's shares at almost every
    month-end from Oct 2025 (27 Dec 2026, `scripts/mf_hedges_peek.py`). Some houses file no quantity (Aditya Birla from April 2026: prices and
    margin only) or were not read (HDFC, January 2026: Rs 21,800 Cr), and there the shares showed as owned for good. Only for a house whose
    schemes are archived for every month it has, so no month is netted beside one that is not."""
    if sc is None or sc.empty or h.empty:
        return pd.DataFrame(columns=HEDGE_ARCHIVE_COLS)
    have = set(zip(sc['amc'], sc['month']))
    part = {a for a, m in set(zip(h['amc'], h['month'])) if (a, m) not in have}
    x = sc[is_arbitrage(sc['scheme']) & sc['shares'].gt(0) & ~sc['amc'].isin(part)]
    return x.assign(futures_qty=-x['shares'], scheme_shares=x['shares'], hedged_shares=x['shares'], passive=x['passive'].astype(bool),
                    source='arbitrage scheme')[HEDGE_ARCHIVE_COLS]


def shorts_apart(h: pd.DataFrame, sc: pd.DataFrame | None) -> tuple[pd.DataFrame, pd.DataFrame | None]:
    """A scheme below zero in a share holds none of it: it is short the future against something else (Tata's and Kotak's arbitrage
    funds, short Bharti Airtel and Adani Enterprises against the partly paid shares, Nov 2025 to Jan 2026). In the house's total
    that short was taken off what the house's other schemes hold: Tata's Airtel read 81,97,561 shares where its schemes held
    95,08,561, and the day the partly paid shares were converted would have read as a purchase (28 Dec 2026)."""
    if sc is None or not len(sc) or not pd.to_numeric(sc['shares'], errors='coerce').lt(0).any():
        return h, sc
    short = pd.to_numeric(sc['shares'], errors='coerce').lt(0)
    k = ['amc', 'month', 'isin']
    at = pd.MultiIndex.from_frame(h[k])
    off = lambda rows, c: -rows.groupby(k)[c].sum().reindex(at).fillna(0.0).to_numpy()  # noqa: E731
    s = sc[short]
    h = h.assign(shares=h['shares'] + off(s, 'shares'), active_shares=h['active_shares'] + off(s[~s['passive'].astype(bool)], 'shares'))
    if 'value_lakh' in h and 'value_lakh' in s:
        h['value_lakh'] = h['value_lakh'] + off(s, 'value_lakh')
    zero = {c: sc[c].mask(short, 0.0) for c in ('shares', 'value_lakh') if c in sc}
    return h, sc.assign(**zero)


def net_only_houses(sc: pd.DataFrame | None, unread: dict) -> set:
    """Houses archived with their futures netted inside the shares in months whose files are not stored (UTI to October 2026, Tata from January
    2026): a scheme below zero in a month never read for futures. Their other months are netted beside those, so `shares` is on one basis."""
    if sc is None or not len(sc) or not unread:
        return set()
    x = sc[pd.to_numeric(sc['shares'], errors='coerce').lt(0)]
    return {a for a, m in set(zip(x['amc'], x['month'])) if m in unread.get(a, ())}


def one_basis(h: pd.DataFrame, sc: pd.DataFrame | None, houses: set) -> tuple[pd.DataFrame, pd.DataFrame | None]:
    """After `net_hedges`, those houses' filed figures set to the net ones in every month: in some months only the net is known, and the whole
    hedge would read as bought in the first month it is not. The value goes with the shares, so the price stays what the house filed."""
    out = []
    for d in (h, sc):
        if d is not None and len(d) and houses:
            m, gross = d['amc'].isin(houses), d['shares_gross']
            d = d.assign(value_lakh=d['value_lakh'].where(~m | gross.eq(0), d['value_lakh'] * d['shares'] / gross.where(gross.ne(0))), shares_gross=gross.where(~m, d['shares']),
                         hedged=d['hedged'].where(~m, 0.0), hedged_arb=d['hedged_arb'].where(~m, 0.0))
            if 'active_gross' in d:
                d['active_gross'] = d['active_gross'].where(~m, d['active_shares'])
        out.append(d)
    return out[0], out[1]


def net_hedges(h: pd.DataFrame, sc: pd.DataFrame | None, hg: pd.DataFrame | None) -> tuple[pd.DataFrame, pd.DataFrame | None]:
    """Holdings and scheme rows with each scheme's short futures taken off (`hedge_rows`): `shares` and `active_shares`
    (active schemes' hedges only) net, the filed figures kept as `shares_gross` and `active_gross`, and `hedged`
    the shares taken off; scheme rows likewise (`shares_gross`, `hedged`). A hedge was already capped at the scheme's
    own shares when it was read, so nothing goes below zero and the schemes still add up to the house. House-months
    with no hedge rows (not read yet) are left as filed. An arbitrage scheme is wholly hedged (`arbitrage_hedges`), whatever
    futures were read; `hedged_arb` is that part, so a house's other hedges can be compared as filed where they were not read."""
    h, sc = shorts_apart(h, sc)
    h = h.assign(shares_gross=h['shares'], active_gross=h['active_shares'], hedged=0.0, hedged_arb=0.0)
    if sc is not None:
        sc = sc.assign(shares_gross=sc['shares'], hedged=0.0, hedged_arb=0.0)
    arb = arbitrage_hedges(h, sc)
    if hg is not None and len(hg) and len(arb):
        pairs = pd.MultiIndex.from_frame(arb[['amc', 'month', 'scheme_key']].drop_duplicates())
        hg = hg[~pd.MultiIndex.from_frame(hg[['amc', 'month', 'scheme_key']]).isin(pairs)]
    hg = pd.concat([x for x in (hg, arb) if x is not None and len(x)], ignore_index=True) if len(arb) or (hg is not None and len(hg)) else None
    if hg is None or hg.empty:
        return h, sc
    hg = hg[hg['isin'].notna() & hg['hedged_shares'].gt(0)]
    allh = hg.groupby(['amc', 'month', 'isin'])['hedged_shares'].sum()
    act = hg[~hg['passive'].astype(bool)].groupby(['amc', 'month', 'isin'])['hedged_shares'].sum()
    k = pd.MultiIndex.from_frame(h[['amc', 'month', 'isin']])
    a, b = allh.reindex(k).fillna(0.0).to_numpy(), act.reindex(k).fillna(0.0).to_numpy()
    h['hedged'] = a
    if len(arb):
        h['hedged_arb'] = arb.groupby(['amc', 'month', 'isin'])['hedged_shares'].sum().reindex(k).fillna(0.0).to_numpy()
    h['shares'] = (h['shares_gross'] - a).clip(lower=0.0)
    h['active_shares'] = (h['active_gross'] - b).clip(lower=0.0)
    if sc is not None and len(sc):
        per = hg.groupby(['amc', 'month', 'scheme_key', 'isin'])['hedged_shares'].sum()
        s = per.reindex(pd.MultiIndex.from_frame(sc[['amc', 'month', 'scheme_key', 'isin']])).fillna(0.0).to_numpy()
        sc['hedged'] = s
        if len(arb):
            sc['hedged_arb'] = arb.groupby(['amc', 'month', 'scheme_key', 'isin'])['hedged_shares'].sum().reindex(
                pd.MultiIndex.from_frame(sc[['amc', 'month', 'scheme_key', 'isin']])).fillna(0.0).to_numpy()
        sc['shares'] = (sc['shares_gross'] - s).clip(lower=0.0)
    return h, sc


# ---- Houses we don't read, per stock (14 Dec 2026) ------------------------------------------------------------

UNREAD_UNDER = 0.5      # flagged when the houses we read held under half the fund shares the company filed...
UNREAD_MIN_PCT = 0.5    # ...and the rest is at least this % of the company (a smaller gap is noise, not a holder)
OVER_FILED = 1.1        # our houses' shares over 110% of the filed figure: one of the two is wrong, said so
# Fund houses whose portfolios we cannot read (collectors/mf_portfolios/houses.py NOT_COLLECTED, the ones with equity),
# and the word each is named by in a shareholding filing's list of mutual funds over 1%. A word, never a similarity.
UNREAD_HOUSES = {'Navi': r'\bNAVI\b', 'Union': r'\bUNION\b', 'Angel One': r'\bANGEL\s*ONE\b'}   # WhiteOak, Bajaj Finserv,
# Edelweiss and Kotak are read since 28 Dec 2026; Navi for November 2026 on, so it stays here for the quarters before


def _same_company(ch: pd.DataFrame, securities: pd.DataFrame | None) -> dict:
    """ISIN -> one key per company, across an ISIN change (a split or a bonus gives the shares a new ISIN). The
    shareholding table carries a company's current ISIN on every quarter while the houses' month-ends carry the ISIN of
    that month (JSW Dulux, split Oct 2026: INE133A01011 to INE133A01029; S. P. Apparels, Dec 2026), so a join on the ISIN
    alone read 0% seen. Linked by the houses' own bridge (`isin_before`) and by one NSE symbol in the security master."""
    parent: dict = {}

    def root(x):
        while parent.get(x, x) != x:
            x = parent[x]
        return x

    def link(a, b):
        if isinstance(a, str) and isinstance(b, str) and a and b:
            ra, rb = root(a), root(b)
            if ra != rb:
                parent[max(ra, rb)] = min(ra, rb)
    if 'isin_before' in ch:
        for a, b in ch[['isin_before', 'isin']].dropna().drop_duplicates().itertuples(index=False):
            link(a, b)
    if securities is not None and not securities.empty and {'isin', 'nse_symbol'} <= set(securities.columns):
        sec = securities.dropna(subset=['isin', 'nse_symbol'])
        sec = sec[sec['nse_symbol'].astype(str).str.strip().ne('')]
        for _, g in sec.groupby(sec['nse_symbol'].astype(str).str.upper())['isin']:
            v = list(dict.fromkeys(g))
            for b in v[1:]:
                link(v[0], b)
    return {x: root(x) for x in list(parent)}


def _company_key(isin: pd.Series, same: dict) -> pd.Series:
    """One key a company: its linked ISIN's issuer and share line (first nine characters), so a line whose three ISINs no table links any
    more is still one (J.B. Chemicals, merged into Torrent Pharma: INE572A01010, 01028, 01036)."""
    return isin.map(lambda x: same.get(x, x)).astype(object).where(isin.notna()).map(lambda x: x[:9] if isinstance(x, str) and len(x) == 12 else x)


def quarter_ends(sh: pd.DataFrame) -> pd.DataFrame:
    """Shareholding filings as at a quarter end, oldest first. A filing made for a listing or a rights issue carries another date in the
    month (22 of the 33 "our houses hold more than the company filed" of 28 Dec 2026 were read against one)."""
    q = pd.to_datetime(sh['quarter_end'], errors='coerce')
    return sh.assign(_at=q)[q.dt.is_quarter_end.fillna(False)].sort_values('_at', kind='stable').drop(columns='_at')


def unread_by_stock(ch: pd.DataFrame | None, shareholding: pd.DataFrame | None,
                    holders: pd.DataFrame | None = None, securities: pd.DataFrame | None = None,
                    holdings: pd.DataFrame | None = None) -> pd.DataFrame:
    """Per stock, at its newest quarter end with both: the mutual-fund shares the company filed (SEBI category B1a,
    every fund house) against the shares the houses we read held at that month end, every scheme, as filed (hedged
    shares in: the register counts them). What the filing has over ours sits with houses we don't read (or a house we
    read that was not compared that month: `houses` says how many were). One row per ISIN:

    month, filed, ours, seen (ours / filed), unread (filed - ours, not below 0), unread_pct (% of the company's total
    shares), houses, flag ('mostly unread' when seen < UNREAD_UNDER and unread_pct >= UNREAD_MIN_PCT; 'over filed' when
    ours > OVER_FILED x filed; else ''), named (an unread house the filing names over 1% that quarter, with its % of the
    company: 'Kotak Small Cap Fund 1.20%'; '' when none is named: under 1% each is not named in a filing), gap_houses
    and gap_shares (a house we read whose month-end is missing at that quarter end, though it held the stock at its
    nearest month-ends on both sides: 'bandhan' and the smaller of those two holdings; flag 'house month missing' when
    with it we would see UNREAD_UNDER or more: our gap, not a house we cannot read; Ecos Mobility and Rashi
    Peripherals, Bandhan's Feb-Sep 2026 not stored, 14 Dec 2026).

    A quarter end only: the filing is quarterly, so the months since it are not seen for these houses. A company whose
    ISIN changed is one company on both sides (`_same_company`, with `securities` when given).

    `holdings` (mf_holdings: every stored house-month, `kind`): what our houses held and which months each house has.
    Without it the changes table `ch` stands in, which has a house-month only when the month before is stored too, so a
    house just after a gap is left out of `ours` and the month before a gap is not seen (14 Dec 2026: Ecos and Hi-Tech
    Pipes read 'mostly unread', not Bandhan's gap). `ch` is still read for the ISIN bridge (`isin_before`)."""
    cols = ['isin', 'month', 'filed', 'ours', 'seen', 'unread', 'unread_pct', 'houses', 'flag', 'named', 'gap_houses',
            'gap_shares']
    src = holdings if holdings is not None and not holdings.empty else ch
    if src is None or src.empty or shareholding is None or shareholding.empty or \
            not {'isin', 'quarter_end', 'mf_shares'} <= set(shareholding.columns):
        return pd.DataFrame(columns=cols)
    c = src
    for kind in ('house_kind', 'kind'):   # mutual funds only: the filed figure is the mutual-fund holding
        if kind in c:
            c = c[c[kind].fillna('mf').eq('mf')]
            break
    col = 'shares_gross' if 'shares_gross' in c else 'shares'
    hm = c[['month', 'amc']].drop_duplicates()
    houses = hm.groupby('month')['amc'].size()
    house_months = hm.groupby('amc')['month'].apply(lambda m: sorted(set(m))).to_dict()
    same = _same_company(ch if ch is not None and not ch.empty else c, securities)
    key = lambda s_: _company_key(s_, same)  # noqa: E731
    shareholding = quarter_ends(shareholding)
    f = shareholding.dropna(subset=['isin']).assign(
        month=pd.to_datetime(shareholding['quarter_end'], errors='coerce').dt.to_period('M').astype(str),
        filed=pd.to_numeric(shareholding['mf_shares'], errors='coerce'),
        total=pd.to_numeric(shareholding.get('total_shares'), errors='coerce'))
    f = f[f['filed'].gt(0) & f['month'].isin(houses.index)]
    if f.empty:
        return pd.DataFrame(columns=cols)
    f = f.sort_values('month', kind='stable').drop_duplicates('isin', keep='last')[['isin', 'month', 'filed', 'total']]
    f['_k'] = key(f['isin'])
    c = c.assign(_k=key(c['isin']))
    c = c[c['_k'].isin(f['_k'])]
    ours = c.assign(_s=pd.to_numeric(c[col], errors='coerce').fillna(0.0)).groupby(['month', '_k'])['_s'].sum()
    f['ours'] = [float(ours.get((m, k), 0.0)) for m, k in zip(f['month'], f['_k'])]
    f['seen'] = f['ours'] / f['filed']
    f['unread'] = (f['filed'] - f['ours']).clip(lower=0.0)
    f['unread_pct'] = f['unread'] / f['total'].where(f['total'].gt(0)) * 100
    f['houses'] = f['month'].map(houses).astype(int)
    f['flag'] = ''
    f.loc[f['seen'].lt(UNREAD_UNDER) & f['unread_pct'].ge(UNREAD_MIN_PCT), 'flag'] = 'mostly unread'
    f.loc[f['ours'].gt(f['filed'] * OVER_FILED), 'flag'] = 'over filed'
    # A house we read with no month-end stored at that quarter end, holding the stock on both sides of the gap
    held = c.assign(_s=pd.to_numeric(c[col], errors='coerce').fillna(0.0)).groupby(['amc', 'month', '_k'])['_s'].sum()
    gh, gs = [], []
    for m, k, flag in zip(f['month'], f['_k'], f['flag']):
        names, tot = [], 0.0
        if flag == 'mostly unread':
            for amc, ms in house_months.items():
                if m in ms:
                    continue
                before, after = [x for x in ms if x < m], [x for x in ms if x > m]
                if not before or not after:
                    continue
                a, b = float(held.get((amc, before[-1], k), 0.0)), float(held.get((amc, after[0], k), 0.0))
                if a > 0 and b > 0:
                    names.append(amc)
                    tot += min(a, b)
        gh.append(', '.join(sorted(names)))
        gs.append(tot)
    f['gap_houses'], f['gap_shares'] = gh, gs
    gap = f['flag'].eq('mostly unread') & f['gap_shares'].gt(0) & \
        ((f['ours'] + f['gap_shares']) / f['filed']).ge(UNREAD_UNDER)
    f.loc[gap, 'flag'] = 'house month missing'
    f['named'] = ''
    if holders is not None and not holders.empty and {'isin', 'quarter_end', 'type', 'holder_name'} <= set(holders.columns):
        hd = holders[holders['type'].eq('mf')].assign(
            month=pd.to_datetime(holders['quarter_end'], errors='coerce').dt.to_period('M').astype(str))
        hd = hd.merge(f[['isin', 'month']], on=['isin', 'month'])
        nm = hd['holder_name'].astype(str).str.upper()
        hit = pd.Series(False, index=hd.index)
        for rx in UNREAD_HOUSES.values():
            hit |= nm.str.contains(rx, regex=True)
        hd = hd[hit]
        if len(hd):
            pc = pd.to_numeric(hd.get('pct_of_company'), errors='coerce')
            hd = hd.assign(_t=[f'{n} {p:.2f}%' if pd.notna(p) else str(n) for n, p in zip(hd['holder_name'], pc)], _p=pc)
            named = hd.sort_values('_p', ascending=False).groupby('isin')['_t'].agg('; '.join)
            f['named'] = f['isin'].map(named).fillna('')
    return f[cols].reset_index(drop=True)


# ---- A house's first buy of a company, and its exits (owner, 28 Dec 2026) ------------------------------------------
# "One tab for new / fresh mutual fund entries in a company, a fund entered first time. Similar exits where they fully exit / cut more than
# 70% of past holding." `mf_changes` compares two month-ends; both questions need every month-end a house has, on one share basis.
FIRST_MONTHS = 6        # month-ends the table holds
FIRST_MIN_BEFORE = 3    # earlier month-ends of a house needed before "never held it" says anything
EXIT_LEFT = 0.30        # what is left of the house's highest month-end holding: at or under this is a cut of 70% or more
FIRST_MIN_CR = 1.0      # Rs crore: a smaller first buy, or a smaller holding given up, is counted and not listed
SHORT_FILE = 0.5        # a house whose filed value is under this share of the month before: its file is taken as not whole
PRICE_JUMP = 1.8        # a share up this many times in a month: shares were probably joined together and the filing is not in our actions
STOPPED_DAYS = 7        # no trade up to the month-end nor since, with prices this many days newer: merged, delisted or a new ISIN
FRACTION_MAX = 100      # a share given for another is a ratio of whole numbers up to this
WHOLE = 0.5             # under half a share is none
FIRST_COLS = ['month', 'amc', 'isin', 'name', 'side', 'kind', 'left_out', 'shares_before', 'shares_prev', 'shares_now', 'peak_month', 'cut_pct', 'value_cr',
              'pct_of_company', 'schemes', 'n_schemes', 'listed_new', 'placed', 'offer', 'index_held', 'new_scheme', 'house_from', 'house_gaps', 'data_from',
              'houses_compared', 'houses_left']


def scheme_label(name) -> str:
    """A scheme's name for a reader: its description, former names and sheet code taken off."""
    t = re.sub(r'\s+', ' ', _CODED.sub('', str(name or '').strip()))
    s = re.sub(r'(?i)[\s,:–-]*\ban?\s+(?:open|close)[ -]?ended\b.*$', '', re.split(r'\s*\(', t)[0]).strip(' -:') or t
    return (s.title() if s.isupper() and ' ' in s else s)[:70]


def _issuer(isin: pd.Series) -> pd.Series:
    """The company inside an ISIN (INE 423A 01 024): the same after a split or bonus that brought a new ISIN."""
    return isin.astype(str).str[3:7]


def _whole_ratio(now: float, old: float, spare: float) -> bool:
    """`now` is `old` times a ratio of small whole numbers, but for the fractions of a share each scheme loses (`spare`)."""
    if not (now > 0 and old > 0):
        return False
    f = Fraction(now / old).limit_denominator(FRACTION_MAX)
    return bool(f) and f.numerator <= FRACTION_MAX and abs(now - old * float(f)) <= spare + 1


def offer_months(buybacks: pd.DataFrame | None, tenders: pd.DataFrame | None, symbols: dict | None = None) -> pd.DataFrame:
    """(month, isin, offer): the month a buyback by tender, an open offer for control or a delisting offer took the shares given to it (its
    close and about a week to pay). A holder's shares fall that month with no sale on the exchange."""
    out = []
    for t, col, kinds in ((buybacks, 'route', {'tender offer': 'buyback'}), (tenders, 'offer_type', {'buyback': 'buyback', 'takeover': 'open offer', 'delisting': 'delisting offer'})):
        if t is None or t.empty or not {col, 'offer_close'} <= set(t.columns):
            continue
        for r in t.to_dict('records'):
            day, kind = pd.to_datetime(r['offer_close'], errors='coerce'), kinds.get(r[col])
            if kind is None or pd.isna(day):
                continue
            isins = [r['isin']] if isinstance(r.get('isin'), str) and r['isin'] else (symbols or {}).get(str(r.get('symbol')).upper(), [])
            out += [((day + pd.Timedelta(days=7)).strftime('%Y-%m'), i, kind) for i in isins]
    return pd.DataFrame(out, columns=['month', 'isin', 'offer']).drop_duplicates(['month', 'isin'], keep='last')


def _scheme_rows(h: pd.DataFrame, sc: pd.DataFrame | None, lists: pd.DataFrame | None, factors: dict) -> tuple[pd.DataFrame, dict, set]:
    """(rows, seen, moved): amc, month, key, isin, name, scheme, n (net of hedges), g (as filed), passive, one scheme one key and one kind
    in every month; the months each scheme is in its house's files; long-short funds moved to a file of their own (`gone_sifs`). A house not
    read scheme by scheme in every month is one line for its active schemes and one for its index funds."""
    parts, seen, moved = [], {}, set()
    whole = set()
    if sc is not None and len(sc):
        lack = set(zip(h['amc'], h['month'])) - set(zip(sc['amc'], sc['month']))
        whole = set(h['amc']) - {a for a, _ in lack}
        joined, names = join_renamed(sc[sc['amc'].isin(whole)], factors)
        if len(joined):
            moved = gone_sifs(joined)
            g = joined['shares_gross'] if 'shares_gross' in joined else joined['shares']
            x = joined[['amc', 'month', 'isin', 'name', 'scheme']].assign(key=joined['scheme_key'], n=joined['shares'], g=g, passive=joined['passive'].astype(bool))
            x['passive'] = x.groupby(['amc', 'key'])['passive'].transform('max')
            parts.append(x)
            read = [x[['amc', 'month', 'key']].drop_duplicates()]
            if lists is not None and len(lists):    # a scheme read with no share left in it was read: it sold, it is not missing
                read.append(pd.DataFrame({'amc': lists['amc'], 'month': lists['month'], 'key': [names.get(k, k[1]) for k in zip(lists['amc'], lists['scheme_key'])]}))
            for a, m, k in pd.concat(read).drop_duplicates().itertuples(index=False):
                seen.setdefault((a, k), set()).add(m)
    y = h[~h['amc'].isin(whole)]
    if len(y):
        gross = y['shares_gross'] if 'shares_gross' in y else y['shares']
        agross = y['active_gross'] if 'active_gross' in y else y['active_shares']
        base = y[['amc', 'month', 'isin', 'name']].assign(scheme='')
        parts += [base.assign(key='', n=y['active_shares'], g=agross, passive=False), base.assign(key='index', n=y['shares'] - y['active_shares'], g=gross - agross, passive=True)]
    rows = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=['amc', 'month', 'isin', 'name', 'scheme', 'key', 'n', 'g', 'passive'])
    return rows[rows['g'].gt(WHOLE)], seen, moved


def entries_exits(h: pd.DataFrame, sc: pd.DataFrame | None = None, lists: pd.DataFrame | None = None, factors: dict | None = None, swaps: dict | None = None,
                  stock: pd.DataFrame | None = None, actions: pd.DataFrame | None = None, traded: pd.DataFrame | None = None, amfi: pd.DataFrame | None = None,
                  offers: pd.DataFrame | None = None, gaps=frozenset(), months: int = FIRST_MONTHS, untraded: dict | None = None) -> pd.DataFrame:
    """Per month, fund house and company (`FIRST_COLS`), for the last `months` month-ends, mutual fund houses only, shares net of hedges and
    held by schemes a manager picks for (not index funds, ETFs, funds of funds or arbitrage funds):

    side 'in', kind 'new': held at the month-end and at no earlier one we have, by the filed shares, hedged ones included.
    side 'out': held a month before and fewer now, down to EXIT_LEFT or less of the house's highest month-end holding: kind 'exit' (none
    left) or 'cut'. The peak is over every month-end, so a sale in stages is caught in the month it passes the line.

    Every holding a house ever had is carried forward on the latest share basis: splits and bonuses (`factors`), an ISIN that changed (the
    bridge `changes` uses), mergers and demergers (`swaps`), and a company is its issuer code, so an ISIN changed by a split is one company.

    A row that looks like either and is not is kept with the reason in `left_out`, so the page can count it: 'small' (under FIRST_MIN_CR),
    'index' (index funds only), 'hedged' (a hedge put on or taken off), 'low' (30% or less was left a month before already: told in the month it passed the line), 'back' (held before, sold and bought again), 'given' (shares given
    for others in a merger or demerger, or any share that had not traded yet: `untraded`), 'scheme unread' (all of it in schemes AMFI listed earlier and we had not read), 'scheme gone'
    (schemes no longer in the house's file held what is missing), 'stopped' (the share no longer trades: merged or delisted), 'joined' (shares joined together: the
    price jumped and the company's share count fell, `_fewer_shares`). A house is compared only when this month and the one before are read, with FIRST_MIN_BEFORE before this one and a
    file not under SHORT_FILE of the last one's value; the others are named in `houses_left`."""
    h = h[h['kind'].fillna('mf').eq('mf')] if 'kind' in h else h
    every = sorted(h['month'].unique()) if len(h) else []
    if len(every) < 2:
        return pd.DataFrame(columns=FIRST_COLS)
    factors, swaps = factors or {}, swaps or {}
    rows, seen, moved = _scheme_rows(h, sc, lists, factors)
    k3 = ['amc', 'key', 'isin']
    rows = rows.groupby(['month', *k3], as_index=False, sort=False).agg(n=('n', 'sum'), g=('g', 'sum'), name=('name', 'first'), scheme=('scheme', 'first'), passive=('passive', 'max'))
    label = {(r.amc, r.key): scheme_label(r.scheme) for r in rows.sort_values('month').drop_duplicates(['amc', 'key'], keep='last').itertuples() if r.scheme}
    read = {a: sorted(g.unique()) for a, g in h.groupby('amc')['month']}
    filed = h.groupby(['amc', 'month'])['value_lakh'].sum().to_dict() if 'value_lakh' in h else {}
    v = h.assign(_g=h['shares_gross'] if 'shares_gross' in h else h['shares'])
    v = v[v['value_lakh'].gt(0) & v['_g'].gt(0)].groupby(['month', 'isin'])[['value_lakh', '_g']].sum()
    px = v['value_lakh'] * 1e5 / v['_g']
    held_first = h.assign(_c=_issuer(h['isin'])).groupby('_c')['month'].min()
    has = traded is not None and len(traded) > 0
    first = last = pd.Series(dtype='datetime64[ns]')
    if has:
        co = _issuer(pd.Series(traded.index, index=traded.index))
        first, last = traded['first'].groupby(co).min(), traded['last'].groupby(co).max()
    totals = placed = {}
    if stock is not None and len(stock):
        st = stock[stock['house_kind'].eq('mf')] if 'house_kind' in stock else stock
        ix = list(zip(st['month'], st['isin']))
        totals = dict(zip(ix, pd.to_numeric(st['total_shares'], errors='coerce'))) if 'total_shares' in st else {}
        placed = dict(zip(ix, pd.to_numeric(st['placed_cr'], errors='coerce').fillna(0).gt(0))) if 'placed_cr' in st else {}
    offer = {(r.month, r.isin): r.offer for r in offers.itertuples()} if offers is not None else {}
    listed_at_amfi: dict = {}
    if amfi is not None and len(amfi):
        a = amfi.dropna(subset=['amc'])
        a = a.assign(_m=pd.to_datetime(a['date'], errors='coerce').dt.strftime('%Y-%m')).dropna(subset=['_m'])
        listed_at_amfi = a.groupby(['amc', 'scheme_key'])['_m'].min().to_dict()
    parents = pd.DataFrame(columns=['_c', 'ex'])
    if actions is not None and len(actions) and {'isin', 'ex_date', 'purpose'} <= set(actions.columns):
        d = actions[actions['purpose'].astype(str).str.lower().str.contains('demerg')]
        parents = pd.DataFrame({'_c': _issuer(d['isin']), 'ex': pd.to_datetime(d['ex_date'], errors='coerce')}).dropna()

    s = pd.DataFrame(columns=[*k3, 'name', 'passive'])
    price, joined, gave, out = pd.Series(dtype=float), {}, {}, []
    for i, m in enumerate(every):
        cur = rows[rows['month'].eq(m)]
        done = every[:i]
        cols = [f'{q}{x}' for x in done for q in 'ng']
        if i and len(s):
            before = {a: max((x for x in ms if x < m), default=None) for a, ms in read.items()}
            at = s['amc'].map(before)
            was = pd.Series(0.0, index=s.index)
            for x in set(at.dropna()):
                was = was.where(at.ne(x), s[f'g{x}'])
            live = was.gt(WHOLE)
            bridge = bridge_isins(cur.drop_duplicates(['amc', 'isin']), s[live].drop_duplicates(['amc', 'isin']))
            if bridge:
                s['isin'] = carry_isins(s, cur, bridge)
                price = price.rename(index=bridge)
                price = price[~price.index.duplicated()]
            t = swaps.get(m)
            for w in t.itertuples() if t is not None and len(t) else []:
                hit = s['isin'].eq(w.old) & live.reindex(s.index, fill_value=False)
                if w.kind != 'merger':      # what each house was given of the new share, by its holding of the old one at either month-end
                    a, b = was.reindex(s.index)[hit].groupby(s.loc[hit, 'amc']).sum(), cur[cur['isin'].eq(w.old)].groupby('amc')['g'].sum()
                    gave |= {(x, w.new[3:7]): (m, max(a.get(x, 0.0), b.get(x, 0.0)) * w.ratio) for x in set(a.index) | set(b.index)}
                if w.kind == 'merger':
                    s.loc[hit, cols] = s.loc[hit, cols] * w.ratio
                    s.loc[hit, 'isin'] = w.new
                elif w.new not in (untraded or {}).get(m, ()):   # given on the day, not held in the months before; one not traded yet is told as given by its first list
                    y = s[hit].copy()
                    keep = at.reindex(y.index)
                    for x in done:
                        y[[f'n{x}', f'g{x}']] = y[[f'n{x}', f'g{x}']].mul(w.ratio).where(keep.eq(x), 0.0)
                    s = pd.concat([s, y.assign(isin=w.new)], ignore_index=True)
                    live, at = live.reindex(s.index, fill_value=False), at.reindex(s.index)
            f = factors.get(m)
            if f is not None and len(f):
                f = f.drop_duplicates('isin').set_index('isin')['factor']
                by_line = f.groupby(f.index.str[:9]).first()   # the split filed under the ISIN of before
                k = s['isin'].map(f)
                k = k.fillna(s['isin'].where(s['isin'].isin(set(bridge.values()))).str[:9].map(by_line)).fillna(1.0)
                s[cols] = s[cols].mul(k, axis=0)
                pk = pd.Series(price.index, index=price.index).map(f).fillna(1.0)
                price = price / pk
            now = px.xs(m) if m in px.index.get_level_values(0) else pd.Series(dtype=float)
            r = (now / price.reindex(now.index)).dropna()
            for up in r.index[r.ge(PRICE_JUMP)]:
                if _fewer_shares(up, m, float(r[up]), totals, s, cur, before):
                    joined[up[3:7]] = m
            price = now.combine_first(price)
            s = s.groupby(k3, as_index=False, sort=False).agg({**{c: 'sum' for c in cols}, 'name': 'last', 'passive': 'max'})
        elif m in px.index.get_level_values(0):
            price = px.xs(m)
        s = s.merge(cur[[*k3, 'n', 'g', 'name', 'passive']].rename(columns={'n': f'n{m}', 'g': f'g{m}', 'name': '_name', 'passive': '_p'}), on=k3, how='outer')
        s['name'] = s.pop('_name').combine_first(s['name'])
        p = s.pop('_p')
        s['passive'] = p.where(p.notna(), s['passive']).astype(bool)
        cols = [*cols, f'n{m}', f'g{m}']
        s[cols] = s[cols].astype(float).fillna(0.0)
        if i and (untraded or {}).get(m):       # no share of it could change hands: a file that lists fewer, or more, has not sold or bought
            x = every[i - 1]
            for q in 'ng':
                was, now = s[f'{q}{x}'], s[f'{q}{m}']
                fix = s['isin'].isin(untraded[m]) & s[f'g{x}'].gt(WHOLE)
                s[f'{q}{m}'] = now.where(~(fix & s[f'g{m}'].le(WHOLE)), was)
                s[f'{q}{x}'] = was.where(~fix, s[f'{q}{m}'])
        if i < max(1, len(every) - months):
            continue
        pm = str(pd.Period(m, 'M') - 1)
        fit = {a for a, ms in read.items() if m in ms and pm in ms and sum(x < m for x in ms) >= FIRST_MIN_BEFORE and
               not (filed.get((a, m), 0.0) < SHORT_FILE * filed.get((a, pm), 0.0))}
        if fit:
            got = _month_moves(s[s['amc'].isin(fit)], m, pm, done, read, seen, moved, gaps)
            told = {'houses_compared': len(fit), 'houses_left': ','.join(sorted(set(read) - fit)), 'data_from': every[0]}
            by_house = dict(list(s.assign(_c=_issuer(s['isin'])).groupby('amc')))
            out += [_told(x, m, pm, by_house[x['amc']], price, totals, placed, offer, first, last, has, held_first, parents, joined, listed_at_amfi, seen, label, read, every, (untraded or {}).get(m, ()), gave) | told for x in got]
    r = pd.DataFrame(out, columns=FIRST_COLS)
    num = ['cut_pct', 'value_cr', 'pct_of_company']
    r[num] = r[num].apply(pd.to_numeric, errors='coerce').astype(float)
    return r.sort_values(['month', 'side', 'left_out', 'pct_of_company'], ascending=[False, True, True, False], kind='stable').reset_index(drop=True)


def _fewer_shares(isin: str, m: str, up: float, totals: dict, s: pd.DataFrame, cur: pd.DataFrame, before: dict) -> bool:
    """Were a company's shares joined into fewer in month `m`, its price up `up` times? Its own filings answer: its total shares fell. With no
    filing yet of a quarter that ends after it, the holders do: two houses or more, every count fallen by one whole number, that of the price. A share that only
    rose is not joined (MTAR, Sterlite Technologies, June to November 2026: Rs 766 Cr of real selling was explained away)."""
    was = [v for (y, i), v in totals.items() if i == isin and y < m and v and v > 0]
    late = [v for (y, i), v in totals.items() if i == isin and y >= m and v and v > 0]
    if was and late and min(late) < max(was) * .95:
        return min(late) <= max(was) / (up ** .5)
    if was and late and any(y >= str(pd.Period(m, 'M') + 3) for (y, i) in totals if i == isin):
        return False                              # a quarter-end since has been filed, and the count is what it was
    old = s[s['isin'].eq(isin)]
    old = pd.Series([r[f'g{before[r["amc"]]}'] if before.get(r['amc']) else 0.0 for _, r in old.iterrows()], index=old['amc'], dtype=float).groupby(level=0).sum()
    now = cur[cur['isin'].eq(isin)].groupby('amc')['g'].sum()
    x = (old / now.reindex(old.index)).replace([np.inf, -np.inf], np.nan).dropna()
    n = round(float(x.median())) if len(x) else 0
    return len(x) >= 2 and n >= 2 and bool((x / n - 1).abs().lt(SWAP_NEAR).all()) and abs(up / n - 1) < .25


def _month_moves(x: pd.DataFrame, m: str, pm: str, done: list, read: dict, seen: dict, moved: set, gaps) -> list[dict]:
    """Every house and company that may be a first buy or an exit in month `m` (`entries_exits`), with the figures the rest is judged by."""
    x = x.assign(_c=_issuer(x['isin']))
    k, n, g = ['amc', '_c'], [f'n{y}' for y in done], [f'g{y}' for y in done]
    act, ind = x[~x['passive']], x[x['passive']]
    A = act.groupby(k)[[*n, *g, f'n{m}', f'g{m}']].sum()
    P = ind.groupby(k)[[*n, *g, f'n{m}', f'g{m}']].sum()
    none = lambda f, at: pd.Series(0.0, index=at) if not len(f) else f.reindex(at).fillna(0.0)  # noqa: E731
    out = []
    new = A[A[f'g{m}'].gt(WHOLE) & A[f'g{pm}'].le(WHOLE)]
    ever, idx = new[g].max(axis=1).gt(WHOLE), none(P[f'g{pm}'], new.index)
    for key, now, net, back, i in zip(new.index, new[f'g{m}'], new[f'n{m}'], ever, idx):
        out.append({'amc': key[0], '_c': key[1], 'side': 'in', 'kind': 'new', 'left_out': 'back' if back else 'hedged' if net <= WHOLE else '', 'before': 0.0, 'prev': 0.0,
                    'now': net if net > WHOLE else now, 'index_held': i > WHOLE})
    # index funds alone: by rule, not by choice
    a_all, a_pm = none(A[[*g, f'g{m}']].max(axis=1), P.index), none(A[f'g{pm}'], P.index)
    for key, r in P[P[f'n{m}'].gt(WHOLE) & P[n].max(axis=1).le(WHOLE) & a_all.le(WHOLE)].iterrows():
        out.append({'amc': key[0], '_c': key[1], 'side': 'in', 'kind': 'new', 'left_out': 'index', 'before': 0.0, 'prev': 0.0, 'now': r[f'n{m}'], 'index_held': False})
    for key, r in P[P[f'n{pm}'].gt(WHOLE) & P[f'n{m}'].le(WHOLE) & a_pm.le(WHOLE)].iterrows():
        out.append({'amc': key[0], '_c': key[1], 'side': 'out', 'kind': 'exit', 'left_out': 'index', 'before': r[f'n{pm}'], 'prev': r[f'n{pm}'], 'now': 0.0, 'index_held': False})
    # exits: a long-short fund the house moved to a file of its own is not a sale, so it is not in the holding it is measured from
    off = {(a, y) for a, w, y in moved if w < m}
    b = act[[(a, y) not in off for a, y in zip(act['amc'], act['key'])]] if off else act
    B = b.groupby(k)[[*n, *g, f'n{m}', f'g{m}']].sum()
    peak = B[n].copy()
    for a, y in gaps:   # hedges not read that month: its net figure is the filed one, no peak
        if f'n{y}' in peak:
            peak.loc[peak.index.get_level_values(0) == a, f'n{y}'] = 0.0
    peak = peak.where(peak.max(axis=1).gt(WHOLE), B[n])
    top, topg = peak.max(axis=1), B[g].max(axis=1)
    down = B[f'n{pm}'].gt(WHOLE) & (B[f'n{pm}'] - B[f'n{m}']).gt(WHOLE) & (B[f'g{pm}'] - B[f'g{m}']).gt(WHOLE) & B[f'n{m}'].le(EXIT_LEFT * top)
    hedge = B[f'n{pm}'].gt(WHOLE) & B[f'n{m}'].le(EXIT_LEFT * top) & B[f'g{m}'].gt(EXIT_LEFT * topg)
    lost = _lost_schemes(b, B, m, read, seen, g)
    for key, r in B[down | hedge].iterrows():
        gross, net, hi = r[f'g{m}'], r[f'n{m}'], top[key]
        kind, why, gone = 'exit' if gross <= WHOLE else 'cut', '', lost.get(key, 0.0)
        if hedge[key]:
            why = 'hedged'
        elif gross + gone > (EXIT_LEFT if kind == 'cut' else .01) * topg[key]:
            why = 'scheme gone'
        if not why and kind == 'cut' and 0 < B.at[key, f'n{pm}'] <= EXIT_LEFT * top[key]:
            why = 'low'
        if kind == 'cut' and net <= WHOLE and not hedge[key]:   # what is left is hedged: told by the filed shares, not as none
            net, hi = gross, topg[key]
        prev = B.at[key, f'n{pm}'] if (key[0], pm) not in gaps else r[f'g{pm}']
        out.append({'amc': key[0], '_c': key[1], 'side': 'out', 'kind': kind, 'left_out': why, 'before': max(hi, 0.0), 'prev': prev, 'now': 0.0 if kind == 'exit' else net,
                    'peak_month': max(peak.loc[key][peak.loc[key].eq(top[key])].index)[1:], 'index_held': False})
    return out


def _lost_schemes(b: pd.DataFrame, B: pd.DataFrame, m: str, read: dict, seen: dict, g: list) -> dict:
    """(house, company) -> filed shares last held by schemes no longer in the house's files, at most the fall in the house's total when each
    went: a scheme merged into another of the house took its shares along, one whose file is missing may hold them still."""
    out: dict = {}
    for (a, y), x in b.groupby(['amc', 'key'], sort=False):
        ms = seen.get((a, y))
        end = max((q for q in ms if q <= m), default=None) if ms else None
        if end is None or end == m:
            continue
        nxt = min(q for q in read[a] if q > end)
        if f'g{end}' not in g:
            continue
        for c, held in x[x[f'g{end}'].gt(WHOLE)].groupby('_c')[f'g{end}'].sum().items():
            fall = B.at[(a, c), f'g{end}'] - B.at[(a, c), f'g{nxt}']
            out[(a, c)] = out.get((a, c), 0.0) + max(0.0, min(held, fall))
    return out


def _told(x: dict, m: str, pm: str, s: pd.DataFrame, price, totals, placed, offer, first, last, has, held_first, parents, joined, amfi, seen, label, read, every, untraded=(), gave=None) -> dict:
    """One row of `FIRST_COLS` from a candidate (`s`: its house's rows): its ISIN, schemes, rupees and share of the company, its labels, and the reasons only the
    price files and lists can give."""
    a, c, into = x['amc'], x['_c'], x['side'] == 'in'
    mine = s[s['_c'].eq(c) & s['passive'].eq(x['left_out'] == 'index')]
    q = held = mine[mine[f'g{m}' if into else f'g{pm}'].gt(WHOLE)].sort_values(f'g{m}' if into else f'g{pm}', ascending=False)
    if x['kind'] == 'cut':   # the schemes that cut
        q = held[(held[f'g{pm}'] - held[f'g{m}']).gt(WHOLE)]
        q = q if len(q) else held
    isin, name = q['isin'].iloc[0], q['name'].iloc[0]
    keys = list(dict.fromkeys(q['key']))
    names = [label[(a, y)] for y in keys if (a, y) in label]
    p, tot = price.get(isin), totals.get((m, isin))
    moved = x['now'] if into else max(x['prev'] - x['now'], 0.0)   # what was sold this month; the fall since the peak is in the share counts
    value = moved * p / 1e7 if p is not None and p > 0 else None
    end, start = month_end(m), pd.Timestamp(m + '-01')
    fresh = new_scheme = False
    why = x['left_out']
    if into:
        fresh = has and ((c in first.index and first[c] >= start) or (c not in first.index and held_first.get(c, m) >= m))
        firsts = [min(seen[(a, y)]) for y in keys if (a, y) in seen]
        new_scheme = bool(firsts) and len(firsts) == len(keys) and all(f == m for f in firsts)
        m0, given = (gave or {}).get((a, c), (None, 0.0))      # a first list, months late, of no more than it was given
        if not why and (isin in untraded or m0 and (pd.Period(m, 'M') - pd.Period(m0, 'M')).n <= CARRY_MONTHS and mine[f'g{m}'].sum() <= given + 1):
            why = 'given'
        if not why and new_scheme and all(amfi.get((a, y), m) < pm for y in keys):
            why = 'scheme unread'
        if not why and has:
            # shares given for others: a share this house held that stopped trading, or the parent in a filed demerger
            recent = [y for y in read[a] if y < m][-CARRY_MONTHS:]
            own = s[~s['passive']]
            own = own.assign(_q=own[[f'g{y}' for y in recent]].max(axis=1))
            own = own[own['_q'].gt(WHOLE) & own['_c'].ne(c)].groupby('_c')['_q'].sum()
            old = own[[z in last.index and last[z] <= end and (last.max() - last[z]).days > STOPPED_DAYS for z in own.index]]
            if fresh:
                old = pd.concat([old, own[own.index.isin(parents.loc[parents['ex'].gt(end - pd.Timedelta(days=SWAP_BACK)) & parents['ex'].le(end), '_c'])]])
            gross = mine[f'g{m}'].sum()
            why = 'given' if any(_whole_ratio(gross, z, len(keys)) for z in old) else ''
    elif why != 'index':
        if has and c in last.index and last[c] <= end and (last.max() - last[c]).days > STOPPED_DAYS:
            why = 'stopped'
        elif not why and c in joined and (x['kind'] == 'cut' or joined[c] == m):   # an exit in a later month is an exit on any count
            why = 'joined'
    if value is not None and value < FIRST_MIN_CR:
        why = 'small'
    ms = read[a]
    return {'month': m, 'amc': a, 'isin': isin, 'name': name, 'side': x['side'], 'kind': x['kind'], 'left_out': why, 'shares_before': x['before'], 'shares_prev': x['prev'], 'shares_now': x['now'],
            'peak_month': x.get('peak_month', ''), 'cut_pct': None if into or not x['before'] else (1 - x['now'] / x['before']) * 100, 'value_cr': value,
            'pct_of_company': moved / tot * 100 if tot and tot > 0 else None, 'schemes': '; '.join(dict.fromkeys(names)), 'n_schemes': len(names), 'listed_new': bool(fresh),
            'placed': bool(into and placed.get((m, isin), False)), 'offer': '' if into else offer.get((m, isin), ''), 'index_held': bool(x['index_held']), 'new_scheme': new_scheme,
            'house_from': ms[0], 'house_gaps': sum(ms[0] < y < m and y not in ms for y in every)}


SHOW = 8

def num(s):
    return pd.to_numeric(s, errors='coerce').astype('float64')


def day(s):
    """A date column as days, whatever the source wrote ('2025-10-08', '05-Oct-2026 21:47:48', a timestamp)."""
    d = pd.to_datetime(s, errors='coerce', format='mixed', dayfirst=False, utc=True)
    return d.dt.tz_localize(None).dt.normalize()


def far(a, b, tol, least=0.0):
    """Where two figures differ by more than `tol` of the larger, and by more than `least`."""
    a, b = num(a), num(b)
    return ((a - b).abs() > np.maximum(tol * np.maximum(a.abs(), b.abs()), least)) & a.notna() & b.notna()


class Audit:
    def __init__(self, read, out=print):
        self.read, self.out, self.found = read, out, []
        self.missing = []

    def check(self, table, what, df, bad, cols=(), tested=None, show=SHOW):
        bad = pd.Series(bad, index=df.index).fillna(False).astype(bool)
        n, of = int(bad.sum()), int(len(df) if tested is None else pd.Series(tested, index=df.index).fillna(False).sum())
        self.found.append((table, what, n, of))
        self.out(f'{"FAIL" if n else "ok  "} {table}: {what}: {n} of {of}')
        if n and len(cols):
            x = df.loc[bad, [c for c in dict.fromkeys(cols) if c in df]].head(show)
            self.out('       ' + x.to_string(index=False, max_colwidth=34).replace('\n', '\n       '))

    def run(self, only=()):
        unknown = sorted(set(only) - {n[2:] for n in dir(self) if n.startswith('t_')})
        if unknown:   # '0 checks' would read as a clean result (28 Dec 2026)
            raise SystemExit(f'no such check: {", ".join(unknown)}; nothing was checked')
        for name in [n for n in dir(self) if n.startswith('t_')]:
            if only and name[2:] not in only:
                continue
            try:
                getattr(self, name)()
            except Exception as exc:
                if type(exc).__name__ == 'NoSuchKey':
                    self.out(f'note {name[2:]}: a table of this check is not built yet; what was read before it is checked above')
                    self.missing.append(name[2:])
                    continue
                self.found.append((name[2:], 'the check itself failed', 1, 1))
                self.out(f'NOT CHECKED {name[2:]}: ' + traceback.format_exc().strip().splitlines()[-1])
                self.out('       ' + ' | '.join(traceback.format_exc().strip().splitlines()[-3:-1]))
        bad = sorted((f for f in self.found if f[2]), key=lambda f: -f[2])
        self.out(f'\n{len(self.found)} checks, {len(bad)} with something to look at')
        for t, w, n, of in bad:
            self.out(f'{n:>8} of {of:<8} {t}: {w}')
        return self.found

    def t_mf_moves(self):
        """Purchases and sales that were neither (28 Dec 2026): futures read as shares, shares no one could trade, one share under two ISINs, selling explained away."""
        t, C, H = 'mf_changes', self.read('clean/current/mf_changes.parquet'), self.read('clean/current/mf_holdings.parquet')
        c = ['amc', 'month', 'isin', 'shares_before', 'shares', 'change', 'traded_from']
        px, end = self.prices(), pd.to_datetime(C['month'].astype(str) + '-01') + pd.offsets.MonthEnd(0)
        if px is not None:
            first = day(px['date']).groupby(px['isin'].astype(str).str[3:7]).min()
            f = C['isin'].astype(str).str[3:7].map(first)
            allotted = num(C['gross_before']).eq(0) & (f - end).dt.days.le(10)      # a public issue allotted days before it lists is paid for
            self.check(t, 'bought or sold in a share that had not traded yet', C.assign(traded_from=f), f.gt(end) & num(C['change']).ne(0) & ~allotted, c, f.gt(end))
        h = H.assign(g=num(H['shares_gross']), line=H['isin'].astype(str).str[:9])
        x = h[h['g'].gt(.5)]
        self.check('mf_holdings', 'one share under its old and its new ISIN in one house and month', x, x.duplicated(['amc', 'month', 'line'], keep=False), ['amc', 'month', 'isin', 'g', 'carried'])
        x = h.sort_values('month')
        g = x.groupby(['amc', 'isin'], observed=True)['g']
        b, a = g.shift(), g.shift(-1)
        self.check('mf_holdings', 'exactly doubled one month and back the next', x.assign(before=b, after=a), x['g'].eq(b * 2) & a.eq(b) & b.gt(0), ['amc', 'month', 'isin', 'before', 'g', 'after'])
        # against what the company itself files for the house at a quarter-end: futures counted as shares show here first
        from collectors.mf_portfolios.houses import HOUSES
        word = lambda v: v.fillna('').astype(str).str.upper().str.extract(r'([A-Z0-9]+)', expand=False)  # noqa: E731
        names = pd.DataFrame({'amc': [z.key for z in HOUSES if z.kind == 'mf'], 'w': word(pd.Series([z.name for z in HOUSES if z.kind == 'mf']))}).drop_duplicates('w', keep=False)
        P = pd.concat([self.read(f'clean/current/{n}.parquet')[['isin', 'quarter_end', 'type', 'holder_name_filed', 'shares']] for n in ('public_holders', 'bse_public_holders')], ignore_index=True)
        P = P[P['type'].astype(str).eq('mf')]
        P = P.assign(w=word(P['holder_name_filed']), month=day(P['quarter_end']).dt.strftime('%Y-%m'), filed=num(P['shares'])).drop_duplicates(['isin', 'month', 'w', 'filed']).merge(names, on='w')
        P = P.groupby(['amc', 'month', 'isin'], as_index=False)['filed'].sum()        # some companies name a house's schemes line by line
        m = h[num(h['carried']).fillna(0).eq(0)][['amc', 'month', 'isin', 'g']].merge(P, on=['amc', 'month', 'isin']) if 'carried' in h else h[['amc', 'month', 'isin', 'g']].merge(P, on=['amc', 'month', 'isin'])
        self.check('mf_holdings', 'a house over what the company files for it by a twentieth', m.assign(over=m['g'] / m['filed'] - 1).sort_values('over', ascending=False),
                   (m['g'] > m['filed'] * 1.05).reindex(m.assign(over=m['g'] / m['filed'] - 1).sort_values('over', ascending=False).index), ['amc', 'month', 'isin', 'g', 'filed', 'over'])
        E, S = self.read('clean/current/mf_entries_exits.parquet'), self.read('clean/current/mf_stock_month.parquet')
        n = S.assign(n=num(S['total_shares'])).groupby('isin')['n'].agg(['min', 'max'])
        e = E.assign(fewest=E['isin'].map(n['min']), most=E['isin'].map(n['max']))
        self.check('mf_entries_exits', 'selling left out as shares joined, though the company\'s share count did not fall', e, e['left_out'].eq('joined') & (e['fewest'] > e['most'] * .95),
                   ['amc', 'month', 'isin', 'shares_prev', 'shares_now', 'value_cr'], e['left_out'].eq('joined'))
        gone = num(S['all_net']).ne(0) & num(S['all_houses_holding']).eq(0)
        self.check('mf_stock_month', 'the last house sold out and the rupees are blank', S, gone & num(S['all_net_cr']).isna(), ['month', 'house_kind', 'isin', 'all_net'], gone)



def run(read, keys):
    import sys
    import time
    import traceback
    import warnings
    from concurrent.futures import ThreadPoolExecutor
    from insiders_clean import mf_holdings as old
    from collectors.mf_portfolios.houses import BY_KEY
    warnings.filterwarnings('ignore')
    pd.set_option('display.max_rows', 400, 'display.width', 230, 'display.max_columns', 60, 'display.max_colwidth', 60)
    new, t0, S = sys.modules[__name__], time.time(), {}

    def q(name):
        def d(f):
            print(f'\n###### {name} [{time.time()-t0:.0f}s]')
            try:
                f()
            except Exception:
                print('ERR', name, traceback.format_exc()[-900:])
        return d

    def many(prefix):
        ks = sorted(k for k in keys(prefix) if k.endswith('.parquet'))
        with ThreadPoolExecutor(16) as pool:
            return dict(zip(ks, pool.map(read, ks)))
    c = lambda p: pd.concat([x for x in many(p).values() if x is not None and len(x)], ignore_index=True)
    h0, sc0, hg0, lists, amfi = (c(f'archive/{x}/') for x in ('mf_holdings', 'mf_schemes', 'mf_hedges', 'mf_scheme_list', 'amfi_schemes'))
    h0['kind'] = h0['kind'].fillna('mf')
    readset = {(k.rsplit('/', 1)[1][:-8], k.rsplit('/', 2)[1][6:]) for k in keys('archive/mf_hedges/') if k.endswith('.parquet')}
    acts0 = pd.concat([read(f'clean/current/{k}.parquet') for k in ('actions', 'bse_actions')], ignore_index=True)
    parts = []
    for m in pd.period_range('2025-09', '2027-01', freq='M'):
        for x in ('nse', 'bse'):
            p = read(f'prices/daily/{x}/{m}.parquet')
            if p is not None and len(p):
                parts.append(p.assign(date=pd.to_datetime(p['date'])).groupby('isin')['date'].agg(first='min', last='max'))
    PX = pd.concat([p.rename_axis('isin').reset_index()[['isin', 'first']].rename(columns={'first': 'date'}) for p in parts], ignore_index=True)
    traded = pd.concat(parts).groupby(level=0).agg({'first': 'min', 'last': 'max'})
    print('last day of prices', traded['last'].max())
    S['h'], S['sc'], S['hg'] = h0.copy(), sc0.copy(), hg0.copy()

    @q('1 futures: houses read again from the stored lines')
    def _():
        out = []
        for a in ('quant', 'kotak', 'uti', 'tata'):
            for k in sorted(keys('archive/mf_lines/')):
                if not k.endswith(f'/{a}.parquet'):
                    continue
                m = k.split('month=')[1][:7]
                l = read(k)
                l = l.assign(quantity=pd.to_numeric(l['quantity'], errors='coerce'))
                hold = h0[h0['amc'].eq(a) & h0['month'].eq(m)].groupby('isin')['shares'].sum()
                got = None
                for f in [None, *l['blob_sha256'].unique()]:
                    x = l if f is None else l[l['blob_sha256'].eq(f)]
                    e = x[x['row_type'].eq('holding') & is_equity(x['isin'].fillna('')) & x['quantity'].notna()]
                    d = int((e.groupby('isin')['quantity'].sum().sub(hold, fill_value=0).abs() > .5).sum())
                    if got is None or d < got[0]:
                        got = (d, x, e)
                d, x, e = got
                e = e.assign(future=future_lines(e))
                e['name'] = e['name'].where(e['name'].notna(), None)
                hn, sn = holdings(e, a, m).assign(kind='mf'), scheme_holdings(e, a, m, BY_KEY[a].name)
                g, rep = _hedges(e, x, None, lambda: [], 'lakh')
                g = hedge_rows(g, a, m, BY_KEY[a].name)
                L = e[e['future'] & e['quantity'].gt(0)]
                out.append({'amc': a, 'month': m, 'isins off the archive': d, 'long': len(L), 'long_cr': round(L['value_lakh'].sum() / 100), 'short': int((e['future'] & e['quantity'].lt(0)).sum()),
                            'old_cr': round(h0[h0['amc'].eq(a) & h0['month'].eq(m)]['value_lakh'].sum() / 100), 'held_cr': round(hn['value_lakh'].sum() / 100), 'hedged_sh': float(g['hedged_shares'].sum()), 'no_share': int((g['scheme_shares'].eq(0) & g['futures_qty'].lt(0)).sum())})
                for n, w in (('h', hn), ('sc', sn), ('hg', g)):
                    z = S[n]
                    S[n] = pd.concat([z[~(z['amc'].eq(a) & z['month'].eq(m))], w], ignore_index=True)
                if a in ('tata', 'uti'):
                    dup = e[e.duplicated(['scheme', 'isin'], keep=False)].sort_values(['scheme', 'isin'])
                    print(a, m, 'one scheme and share twice', len(dup), 'of which none negative', int((~dup.groupby(['scheme', 'isin'])['quantity'].transform('min').lt(0)).sum()))
                    print(dup[~dup.groupby(['scheme', 'isin'])['quantity'].transform('min').lt(0)][['scheme', 'isin', 'section', 'quantity', 'cells']].head(24).to_string(max_colwidth=130))
                    print(dup[['scheme', 'section', 'quantity', 'cells']].head(4).to_string(max_colwidth=130))
        print(pd.DataFrame(out).to_string())

    def build(M, h, sc, hg, fixed):
        t = time.time()
        netted, unread = M.hedge_houses(h, readset)
        if fixed:
            net_only = M.net_only_houses(sc, unread)
            print('net only', net_only)
            netted |= net_only
        hg = hg[hg['amc'].isin(netted)]
        h, sc = M.net_hedges(h, sc, hg)
        if fixed:
            h, sc = M.one_basis(h, sc, net_only)
        ms = sorted(h['month'].unique())
        acts, _x = M.unmoved_actions(acts0, h)
        gaps = M.hedge_gaps(h)
        fund, factors, swaps = h[h['kind'].eq('mf')], {}, {}
        for a, b in zip(ms, ms[1:]):
            factors[b] = M.share_factors(acts, a, b)
            swaps[b] = M.share_swaps(fund[fund['month'].eq(b)], fund[fund['month'].eq(a)], acts, (sc[sc['month'].eq(b)], sc[sc['month'].eq(a)]), *([traded] if fixed else []))
        print('swaps', round(time.time() - t))
        nm = h.drop_duplicates('isin').set_index('isin')['name']
        w = pd.concat(swaps.values())
        print(w.assign(o=w['old'].map(nm), n=w['new'].map(nm)).to_string())
        if fixed:
            h, sc, mis = M.misfiled_children(h, sc, swaps)
            print('misfiled', mis)
        h, sc, car, notc = M.carry_missing(h, sc, lists, factors, swaps)
        h, sc, dem = M.carry_demerged(h, sc, factors, swaps, *([traded] if fixed else []))
        print('carried', len(car), 'demerged', pd.DataFrame(dem).to_string())
        un = M.not_yet_traded(h, traded, swaps) if fixed else {}
        if fixed:
            v = h.groupby(['month', 'isin'])['value_lakh'].sum() / 100
            print('not yet traded', {m: {nm.get(i): round(v.get((m, i), 0), 1) for i in x if v.get((m, i), 0) > .5} for m, x in un.items()})
            print('gaps', gaps)
        joined = M.join_renamed(sc, factors)[0]
        moved = M.gone_sifs(joined)
        ch = []
        X = {}
        bad = {}
        for a, b in zip(ms, ms[1:]):
            g = {z for z, m in gaps if m in (a, b)}
            before = M.less_schemes(h[h['month'].eq(a)], joined, {z for z in moved if z[1] == a})[0]
            kw = {'untraded': un.get(b, ())} if fixed else {}
            x = M.changes(M.as_filed(h[h['month'].eq(b)], g), M.as_filed(before, g), factors=factors[b], swaps=swaps[b], **kw)
            ch.append(x)
            was = joined[joined['month'].eq(a) & ~pd.Series([k in moved for k in zip(joined['amc'], joined['month'], joined['scheme_key'])], index=joined.index)]
            y = M.scheme_changes(M.as_filed(joined[joined['month'].eq(b)], g), M.as_filed(was, g), factors[b], swaps[b], **kw)
            d = y.groupby(['amc', 'isin'])['change'].sum().sub(x.groupby(['amc', 'isin'])['change'].sum(), fill_value=0).abs()
            bad[b] = int((d > .5).sum())
            X[b] = y
        ch = M.tag_house_kind(pd.concat(ch, ignore_index=True), h)
        k = M.stock_months(ch)
        sh = pd.concat([read('clean/current/shareholding.parquet'), read('clean/current/bse_shareholding.parquet')], ignore_index=True)
        k = k.merge(M.company_shares(sh, acts, ms, ch, held=h['isin'].unique()), on=['month', 'isin'], how='left')
        k['new_issue'] = M.new_issues(k, h, traded['first'], pd.concat(swaps.values()), *([un] if fixed else []))
        k['placed_cr'] = M.placed_with_funds(k, read('clean/current/qip_allottees.parquet'))
        print('tables', round(time.time() - t), 'schemes not adding up', bad)
        e = M.entries_exits(h, sc, lists, factors, swaps, k, acts, traded, amfi, None, gaps, **({'untraded': un} if fixed else {}))
        print('entries', round(time.time() - t))
        return {'h': h, 'sc': sc, 'ch': ch, 'k': k, 'e': e, 'X': X}
    R = {}

    @q('2 old')
    def _():
        R['old'] = build(old, h0.copy(), sc0.copy(), hg0.copy(), False)

    @q('3 new')
    def _():
        R['new'] = build(new, S['h'], S['sc'], S['hg'], True)

    def pair(f):
        a, b = f(R['old']), f(R['new'])
        return pd.concat({'old': a, 'new': b}, axis=1)

    N = R['new']
    nm = N['h'].drop_duplicates('isin').set_index('isin')['name']

    @q('4 whole')
    def _():
        print(pair(lambda r: r['k'][r['k']['house_kind'].eq('mf')].groupby('month')[['all_net_cr', 'filed_net_cr', 'active_net_cr']].sum().round(0)).to_string())
        print(pair(lambda r: r['e'].groupby(['side', 'left_out']).size()).to_string())
        f = read('clean/current/market_flows.parquet')
        print(f[['source', 'segment', 'category']].drop_duplicates().to_string())
        f['m'] = pd.to_datetime(f['date']).dt.strftime('%Y-%m')
        z = f[f['category'].astype(str).str.lower().str.contains('mutual|mf')]
        print(z.groupby(['m', 'source', 'segment', 'category'])['net_cr'].sum().unstack([1, 2, 3]).round(0).to_string())
        g = lambda r: r['k'][r['k']['house_kind'].eq('mf') & ~r['k']['new_issue'].astype(bool)].groupby('month')['filed_net_cr'].sum().round(0)  # noqa: E731
        print(pair(g).to_string())

    @q('5 price of an exit by all')
    def _():
        k = N['k']; x = k[k['price_basis'].eq('month before')]
        print(k['price_basis'].value_counts().to_dict(), 'net', round(x['all_net_cr'].sum(), 1), 'over 1 Cr', int(x['all_net_cr'].abs().ge(1).sum()))
        print(x.assign(name=x['isin'].map(nm))[['month', 'house_kind', 'isin', 'name', 'all_net', 'price', 'all_net_cr', 'filed_net_cr']].sort_values('all_net_cr').head(25).to_string())
        x = k[k['price'].isna()]; print('blank left', len(x), x[['month', 'house_kind', 'isin', 'all_net']].head(12).to_string())

    @q('6 cases')
    def _():
        def ch(a, i, ms):
            f = lambda r: r['ch'][r['ch']['isin'].eq(i) & r['ch']['amc'].eq(a) & r['ch']['month'].isin(ms)].groupby('month')[['shares', 'shares_gross', 'change']].sum()  # noqa: E731
            print(a, i); print(pair(f).to_string())
        ch('tata', 'INE721A01047', ['2025-11', '2025-12', '2026-01', '2026-11'])
        ch('quant', 'INE002A01018', ['2026-09', '2026-10', '2026-11'])
        for i in ('INE1CDF01017', 'INE1CLE01013'):
            for a in ('kotak', 'hdfc', 'tata'):
                ch(a, i, ['2026-04', '2026-05', '2026-06', '2026-07'])
        for m, un in [('2026-04', None)]:
            pass
        e = N['e']; c = ['month', 'amc', 'isin', 'name', 'side', 'kind', 'left_out', 'shares_prev', 'shares_now', 'value_cr']
        print(e[e['left_out'].eq('joined')][c].to_string())
        g = e[e['left_out'].eq('given')]; print('given', len(g)); print(g[c].to_string())

    @q('7 the mark')
    def _():
        out = {}
        for k in keys('archive/mf_lines/'):
            if k.endswith('.parquet') and any(m in k for m in ('2025-11', '2026-05', '2026-11')):
                l = read(k); l = l.assign(quantity=pd.to_numeric(l['quantity'], errors='coerce'))
                e = l[l['row_type'].eq('holding') & is_equity(l['isin'].fillna('')) & l['quantity'].notna()]
                f = future_lines(e)
                if f.any():
                    hd = pd.Series([_is_future(s if isinstance(s, str) else '', kk if h == 'heading' else None, q_) for s, kk, h, q_ in zip(e['section'], e['line_kind'], e['kind_from'], e['quantity'])], index=e.index)
                    out[k[-28:]] = (int(f.sum()), int(e.loc[f, 'quantity'].gt(0).sum()), 'by mark only', int((f & ~hd).sum()))
        for a, b in out.items(): print(a, b)

    @q('8 the audit')
    def _():
        T = {'mf_changes': N['ch'], 'mf_holdings': N['h'], 'mf_entries_exits': N['e'], 'mf_stock_month': N['k']}
        for lab, D in (('new', T), ('live', {})):
            print('--', lab)
            a = Audit(lambda p: next((v for n, v in D.items() if p.endswith(n + '.parquet')), None) if any(p.endswith(n + '.parquet') for n in D) else read(p))
            a._px = PX
            a.t_mf_moves()
