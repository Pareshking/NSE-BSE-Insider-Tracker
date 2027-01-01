"""NSE corporate-event payloads -> tidy rows. Pure functions, no I/O.

Every row gets `event_id` (a stable hash of the fields that identify the
event, so re-fetching the same event over the rolling window never adds it
twice) and keeps the NSE payload in `raw_json` for audit.
"""
from __future__ import annotations

import hashlib
import html
import json
import re

import pandas as pd

from insiders_clean.archive import with_kept
from insiders_clean.dates import parse_dates
from insiders_clean.entities import entity_display, entity_key


def _id(*parts) -> str:
    return hashlib.sha1('|'.join('' if p is None else str(p).strip() for p in parts).encode()).hexdigest()[:20]


def _num(v):
    if v is None:
        return None
    s = str(v).replace(',', '').strip()
    if s in ('', '-', 'NA', 'Nil', 'nil'):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _raw(r: dict) -> str:
    return json.dumps(r, ensure_ascii=False, sort_keys=True, default=str)


def _frame(rows: list[dict], columns: list[str]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=columns) if rows else pd.DataFrame(columns=columns)


# --- SAST Regulation 29 -------------------------------------------------------

SAST_COLUMNS = ['event_id', 'symbol', 'company', 'target_company', 'transaction_date', 'shares_traded',
                'percent_equity_traded', 'acquirer_name', 'acquirer_id', 'is_promoter', 'regulation',
                'action_type', 'mode', 'is_market', 'trade_date_from', 'trade_date_to', 'shares_acquired',
                'shares_sold', 'shares_after', 'pct_acquired', 'pct_sold', 'post_stake_pct', 'broadcast_ts',
                'application_no', 'attachment', 'instrument', 'raw_json']


def sast_instrument(raw_json) -> str | None:
    """What the stake is in, as filed (acqType: 'Equity shares', 'Warrant', 'Voting Rights other than by shares',
    'Others'), from a stored filing's raw JSON; None when not filed. A warrant or a voting right is not a
    share bought (audit 22 Oct: Craft Emerging's 5.79% of Jindal Supreme is voting rights)."""
    try:
        v = json.loads(raw_json).get('acqType') if isinstance(raw_json, str) else None
    except (ValueError, AttributeError):
        return None
    return v.strip() if isinstance(v, str) and v.strip() else None


def parse_sast(rows: list[dict]) -> pd.DataFrame:
    """Reg 29(1): crossing 5%. Reg 29(2): a holder of 5%+ moving 2% or more.
    This is where funds and individual investors outside the promoter group
    show up, which the insider (PIT) filings do not cover."""
    out = []
    for r in rows or []:
        span = str(r.get('acquirerDate') or '')
        dates = re.findall(r'\d{1,2}-[A-Za-z]{3}-\d{4}', span)
        out.append({
            'event_id': _id('sast', r.get('application_no'), r.get('acquirerName'), r.get('acqSaleType'),
                            r.get('noOfShareAcq'), r.get('noOfShareSale'), r.get('noOfShareAft')),
            'symbol': (r.get('symbol') or '').strip().upper() or None,
            'company': r.get('company'),
            'acquirer_name': entity_display(r.get('acquirerName')),
            'acquirer_id': entity_key(r.get('acquirerName')),
            'is_promoter': str(r.get('promoterType') or '').upper() == 'Y',
            'regulation': r.get('regType'),
            'action_type': r.get('acqSaleType'),          # Acquisition / Sale / Both
            'mode': r.get('acquisitionMode'),              # Open Market / Inter-se transfer / Preferential Allotment / Others ...
            'is_market': str(r.get('acquisitionMode') or '').strip().lower() == 'open market',
            'trade_date_from': dates[0] if dates else None,
            'trade_date_to': dates[-1] if dates else None,
            'shares_acquired': _num(r.get('noOfShareAcq')),
            'shares_sold': _num(r.get('noOfShareSale')),
            'shares_after': _num(r.get('noOfShareAft')),
            'pct_acquired': _num(r.get('totAcqShare')),
            'pct_sold': _num(r.get('totSaleShare')),
            'post_stake_pct': _num(r.get('totAftShare')),
            'broadcast_ts': r.get('timestamp') or r.get('sysTime'),
            'application_no': r.get('application_no'),
            'attachment': r.get('attachement'),
            'instrument': (r.get('acqType') or '').strip() or None,
            'raw_json': _raw(r),
        })
    df = _frame(out, SAST_COLUMNS)
    for c in ('trade_date_from', 'trade_date_to'):
        df[c] = parse_dates(df[c])
    for c in ('shares_acquired', 'shares_sold', 'shares_after', 'pct_acquired', 'pct_sold', 'post_stake_pct'):
        df[c] = pd.to_numeric(df[c], errors='coerce')
    # Names used in the PR 3 spec; the detailed columns stay alongside.
    df['target_company'] = df['company']
    df['transaction_date'] = df['trade_date_to']
    # Net of both sides ('Both' rows file a buy and a sale); empty when the
    # filing gives neither figure, never a made-up zero.
    has_qty = df['shares_acquired'].notna() | df['shares_sold'].notna()
    has_pct = df['pct_acquired'].notna() | df['pct_sold'].notna()
    df['shares_traded'] = (df['shares_acquired'].fillna(0) - df['shares_sold'].fillna(0)).where(has_qty)
    df['percent_equity_traded'] = (df['pct_acquired'].fillna(0) - df['pct_sold'].fillna(0)).where(has_pct)
    return df[SAST_COLUMNS]


# --- SAST Regulation 31: encumbrances ---------------------------------------------

SAST_SAME = ['symbol', 'acquirer_id', 'action_type', 'trade_date_from', 'trade_date_to', 'shares_traded',
             'percent_equity_traded', 'post_stake_pct']


def drop_sast_refilings(df: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """One disclosure filed again under a new application number is one row (13 Nov 2026: the Stakes render showed
    Silgo Retail / Dempal Shah +1.77% and Molbio / Kotak MF +0.49% twice; `event_id` hashes the application number, so
    a re-filing is a new id). Rows with the same company, acquirer, action, trade dates, shares and stake after are one
    disclosure: the latest broadcast is kept. Returns the table and how many rows were dropped."""
    cols = [c for c in SAST_SAME if c in df]
    if df.empty or len(cols) < len(SAST_SAME):
        return df, 0
    at = pd.to_datetime(df['broadcast_ts'], errors='coerce', format='mixed') if 'broadcast_ts' in df else pd.Series(pd.NaT, index=df.index)
    order = df.assign(_at=at).sort_values('_at', kind='stable')
    keep = ~order.duplicated(cols, keep='last')
    # filed again with the percentage rounded another way (Kronox 29 Sep 2026: 85,66,400 shares as 23.08% then 23.09%; Century
    # Ply, Electcast, Raj TV): the same shares on the same days, leaving the same stake, is the same move (28 Dec 2026)
    sized = pd.to_numeric(order['shares_traded'], errors='coerce').abs() > 0
    keep &= ~(sized & order['post_stake_pct'].notna() & order.duplicated([c for c in cols if c not in ('percent_equity_traded', 'trade_date_from', 'action_type')], keep='last'))
    # 'Both' in one copy and 'Sale' in the next (Gallantt, 2 and 5 Jan 2026), or 7.00% and 7.01%: the shares moved carry the side, and
    # the shares held after say it is the same move (28 Dec 2026)
    if 'shares_after' in order:
        k = ['symbol', 'acquirer_id', 'trade_date_to', 'shares_traded', 'shares_after']
        keep &= ~(sized & order['shares_after'].notna() & order.duplicated(k, keep='last'))
        if 'mode' in order:     # the later copy says only 'Others' where the first said a transfer within the family: the fuller word stays
            said = order['mode'].astype('string').str.contains('inter', case=False).fillna(False).astype(bool)
            other = order['mode'].astype('string').str.strip().str.lower().isin(['others', 'other']).fillna(False).astype(bool)
            inter = order['mode'].where(said).groupby([order[c] for c in k], dropna=False).transform('first')
            order['mode'] = order['mode'].mask(sized & other & inter.notna(), inter)
    # the same disclosure under a longer or shorter spelling of one name ("Gulshan V Chopra" and "Gulshan Chopra", Niraj Cement,
    # 20 Nov 2026: one move of 21.44 points listed twice): every word of one name is in the other, all else equal
    rest = [c for c in cols if c != 'acquirer_id']
    left = order[keep]
    words = left['acquirer_id'].astype(str).str.split('-').map(set)
    for _, g in left[left.duplicated(rest, keep=False) & left['shares_traded'].notna()].groupby(rest, dropna=False):
        idx = list(g.index)
        for i, a in enumerate(idx):
            if any(len(words[a] & words[b]) >= 2 and (words[a] <= words[b] or words[b] <= words[a]) for b in idx[i + 1:]):
                keep[a] = False
    return order[keep].drop(columns='_at').sort_index(), int((~keep).sum())


ENCUMBRANCE_SAME = ['symbol', 'promoter_id', 'lender', 'event_type', 'event_from', 'event_to', 'shares']


def drop_encumbrance_refilings(df: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """One Reg 31 event filed again is one row (28 Dec 2026: 76 of 1,020 rows; Incredible Industries' release of 86,25,763
    shares sent twice within a minute, Anand Rathi's of 27 May 2026 again on 9 Jun with the opening pledge corrected). Same
    company, promoter, lender, event, days and shares, and either the same pledge left after it or another reporting day:
    the latest broadcast is kept. Two equal pledges in one filing leave different totals, so they stay two."""
    if df.empty or not {*ENCUMBRANCE_SAME, 'post_event_holding', 'reporting_date', 'broadcast_ts'} <= set(df.columns):
        return df, 0
    order = df.assign(_at=pd.to_datetime(df['broadcast_ts'], errors='coerce', format='mixed')).sort_values('_at', kind='stable')
    sized = pd.to_numeric(order['shares'], errors='coerce') > 0
    again = sized & order.duplicated([*ENCUMBRANCE_SAME, 'post_event_holding'], keep='last')
    left = order[~again]
    for _, g in left[left.duplicated(ENCUMBRANCE_SAME, keep=False) & sized[left.index]].groupby(ENCUMBRANCE_SAME, dropna=False):
        last = g['reporting_date'].iloc[-1]
        again.loc[[i for i, d in zip(g.index[:-1], g['reporting_date'].iloc[:-1]) if d != last]] = True
    return order[~again].drop(columns='_at').sort_index(), int(again.sum())


ENCUMBRANCE_COLUMNS = ['event_id', 'symbol', 'company', 'promoter_name', 'promoter_id', 'lender', 'event_type',
                       'encumbrance_type', 'event_from', 'event_to', 'shares', 'pct_of_company',
                       'encumbered_shares', 'encumbered_pct', 'pre_event_holding', 'pre_event_holding_pct',
                       'post_event_holding', 'post_event_holding_pct', 'reporting_date', 'broadcast_ts',
                       'broadcast_date', 'attachment', 'raw_json']


def parse_encumbrances(rows: list[dict]) -> pd.DataFrame:
    """Reg 31(1)/(2): a promoter's pledge, non-disposal undertaking or other encumbrance created, released or
    invoked, one row per disclosure as NSE lists it. `shares` / `pct_of_company` are the event's
    (eventDetailsHolding / eventDetailsPerc), the lender is eventDetailsEntity; the encumbered and pre/post
    holdings are kept under NSE's own names, as filed, not reinterpreted."""
    out = []
    for r in rows or []:
        out.append({
            'event_id': _id('reg31', r.get('seqId'), r.get('symbol'), r.get('promoterName'), r.get('eventDetailsType'),
                            r.get('eventDetailsHolding'), r.get('eventDetailsFromDate')),
            'symbol': (r.get('symbol') or '').strip().upper() or None,
            'company': r.get('companyName'),
            'promoter_name': entity_display(r.get('promoterName')),
            'promoter_id': entity_key(r.get('promoterName')),
            'lender': (r.get('eventDetailsEntity') or '').strip() or None,
            'event_type': (r.get('eventDetailsType') or '').strip() or None,            # Creation / Release / Invocation
            'encumbrance_type': (r.get('eventDetailsTypeEncumb') or '').strip() or None,  # Pledge / Non disposal undertaking / Others
            'event_from': r.get('eventDetailsFromDate'),
            'event_to': r.get('eventDetailsToDate'),
            'shares': _num(r.get('eventDetailsHolding')),
            'pct_of_company': _num(r.get('eventDetailsPerc')),
            'encumbered_shares': _num(r.get('encumbHolding')),
            'encumbered_pct': _num(r.get('encumbPerc')),
            'pre_event_holding': _num(r.get('preeventHolding')),
            'pre_event_holding_pct': _num(r.get('preeventHoldingPerc')),
            'post_event_holding': _num(r.get('postEventHolding')),
            'post_event_holding_pct': _num(r.get('postEventHoldingPerc')),
            'reporting_date': r.get('reportingDate'),
            'broadcast_ts': r.get('broadcastdate') or r.get('sysTime'),
            'broadcast_date': r.get('broadcastdate'),
            'attachment': r.get('attachment'),
            'raw_json': _raw(r),
        })
    df = _frame(out, ENCUMBRANCE_COLUMNS)
    for c in ('event_from', 'event_to', 'reporting_date', 'broadcast_date'):
        df[c] = parse_dates(df[c])
    for c in ('shares', 'pct_of_company', 'encumbered_shares', 'encumbered_pct', 'pre_event_holding', 'pre_event_holding_pct',
              'post_event_holding', 'post_event_holding_pct'):
        df[c] = pd.to_numeric(df[c], errors='coerce')
    return df[ENCUMBRANCE_COLUMNS]


# --- Corporate actions -----------------------------------------------------------

CA_COLUMNS = ['event_id', 'symbol', 'isin', 'company', 'series', 'purpose', 'subject', 'ex_date', 'record_date',
              'ratio', 'face_value', 'rights_premium', 'rights_issue_price', 'dividend_per_share', 'face_value_from', 'face_value_to', 'needs_price_gap',
              'broadcast_date', 'raw_json']
# Order matters: 'Scheme Of Arrangement - Bonus' is a bonus, not a scheme to skip.
# Demergers, schemes and capital reductions are kept since 20 Nov 2026 (price-jump audit): BSE writes 'Spin Off',
# 'Scheme of Arrangement', 'Amalgamation', 'Reduction of Capital' (raw_v2/bse/corporate_actions, Oct 2025 - Nov 2026:
# 30 such rows, every one dropped, among them VEDL 30 Apr 2026, SKFINDIA 15 Oct 2025, TMPV 14 Oct 2025, ALLCARGO
# 12 Nov 2025, INDIAGLYCO 02 Sep 2026, VERANDA 06 Oct 2026 and BHAGYANGR 08 Oct 2026, each a 40-91% one-day fall on
# the site's line). They classify a price move (insiders_clean/adjust.py, price_jumps.py); no factor is read from them.
_PURPOSES = [
    (r'buy\s*-?\s*back', 'buyback'),
    (r'\bbonus\b', 'bonus'),
    (r'\bspli?t|sub-?division', 'split'),
    (r'spin\s*-?\s*off|de-?merger', 'demerger'),
    (r'reduction\s+of\s+(?:share\s+)?capital|capital\s+reduction', 'capital_reduction'),
    (r'scheme\s+of\s+arrangement|amalgamation', 'scheme'),
    (r'\brights?\b', 'rights'),
    (r'dividend', 'dividend'),
]
KEPT_PURPOSES = {p for _, p in _PURPOSES}
SCHEME_PURPOSES = ('demerger', 'capital_reduction', 'scheme')


def action_purpose(subject) -> str | None:
    s = str(subject or '').lower()
    for pat, purpose in _PURPOSES:
        if re.search(pat, s):
            return purpose
    return None


ACTION_NOT_KEPT = 'purpose not kept (action_purpose)'


def dividend_amount(subject) -> float | None:
    """Rupees a share (or a trust's unit) in an action's line: the sum of its dividends, or, where a trust's line opens with the
    total distribution and then lists its parts (interest, dividend, repayment), that total alone. None when no amount is printed."""
    amounts = [float(x) for x in re.findall(r'r[se]\.?\s*(\d+(?:\.\d+)?)\s*(?:/-)?\s*per\s*(?:sh|unit)', str(subject or ''), re.IGNORECASE)]
    # two dividends, one typed short: "Dividend - Rs 4 Per Share/Special Dividend - 8 Per Share" (Linde India), "... - Rs 7.50" (D-Link)
    parts = [re.findall(r'dividend\W*(?:r[se]\.?)?\s*(\d+(?:\.\d+)?)', x, re.IGNORECASE) for x in re.split(r'[/&](?=\s*\w*\s*dividend)', str(subject or ''), flags=re.IGNORECASE)]
    if len(parts) > 1 and all(len(x) == 1 for x in parts):
        amounts = [float(x[0]) for x in parts]
    # "Distribution - Rs 1.556 Consisting Of ..." (Knowledge Realty Trust, Nov 2025): the total, without "per unit"
    total = re.match(r'\s*distribution\W*r[se]\.?\s*(\d+(?:\.\d+)?)', str(subject or ''), re.IGNORECASE)
    if total:
        return float(total.group(1))
    if not amounts:
        return None
    return amounts[0] if re.match(r'\s*distribution', str(subject), re.IGNORECASE) else sum(amounts)


def special_counted_twice(nse: pd.DataFrame, bse: pd.DataFrame | None) -> pd.Series:
    """{row: the dividend} where NSE's line names the whole dividend first and its special part after it, so the sum counts the part twice:
    BSE lists the parts on a line each, and they come to NSE's first figure (Andhra Sugars, 18 Sep 2026: "1.20 / Special 0.20", BSE 1.00 and
    0.20; the company's own letter of 30 May says 1.20 with the special in it)."""
    out: dict = {}
    if bse is not None and len(bse) and {'isin', 'ex_date', 'dividend_per_share', 'subject'} <= set(bse.columns):
        b = bse[bse['purpose'].eq('dividend')].assign(_d=lambda x: pd.to_datetime(x['ex_date']).dt.normalize(), _v=lambda x: pd.to_numeric(x['dividend_per_share'], errors='coerce')).drop_duplicates(['isin', '_d', '_v', 'subject'])
        parts = b.dropna(subset=['_v']).groupby(['isin', '_d'])['_v'].apply(list).to_dict()
        for i, r in nse[nse['purpose'].eq('dividend')].iterrows():
            said = re.findall(r'dividend\W*(?:r[se]\.?)?\s*(\d+(?:\.\d+)?)', str(r['subject']), re.IGNORECASE)
            on_bse = parts.get((r['isin'], pd.Timestamp(r['ex_date']).normalize())) if pd.notna(r['ex_date']) else None
            if len(said) == 2 and on_bse and len(on_bse) == 2:
                whole, part = map(float, said)
                if abs(sum(on_bse) - whole) < 1e-6 and min(abs(part - x) for x in on_bse) < 1e-6:
                    out[i] = whole
    return pd.Series(out, dtype=float)


def parse_corporate_actions(rows: list[dict], keep_all: bool = False) -> tuple[pd.DataFrame, int]:
    """(kept actions, number dropped). Kept: buyback, bonus, split, demerger,
    capital reduction, scheme of arrangement or amalgamation, rights, dividend.
    Dropped: interest payments, unit distributions and the like (counted, not
    silently lost). With `keep_all` (what the collector archives, 21 Nov 2026)
    the dropped rows come back too, with purpose 'other', the subject as filed,
    kept = false and drop_reason ACTION_NOT_KEPT; the kept rows are unchanged."""
    out, dropped = [], 0
    for r in rows or []:
        subject = str(r.get('subject') or '').strip()
        purpose = action_purpose(subject)
        if purpose is None:
            dropped += 1
            if not keep_all:
                continue
        ratio = re.search(r'(\d+)\s*:\s*(\d+)', subject)
        price = re.search(r'(?:premium|@|price)[^0-9]*(\d+(?:\.\d+)?)', subject, re.IGNORECASE)
        fv = re.search(r'fro?m\s+r[se]\.?\s*(\d+(?:\.\d+)?).*?to\s+r[se]\.?\s*(\d+(?:\.\d+)?)', subject, re.IGNORECASE)
        out.append({
            'event_id': _id('ca', r.get('symbol'), r.get('series'), subject, r.get('exDate'), r.get('recDate')),
            'symbol': (r.get('symbol') or '').strip().upper() or None,
            'isin': r.get('isin'),
            'company': r.get('comp'),
            'series': r.get('series'),
            'purpose': purpose,
            'subject': subject,
            'ex_date': r.get('exDate'),
            'record_date': r.get('recDate'),
            'ratio': f'{ratio.group(1)}:{ratio.group(2)}' if ratio and purpose in ('bonus', 'rights') else None,
            'face_value': _num(r.get('faceVal')),
            # Rights: NSE writes the premium over face value; the issue price
            # is face value + premium.
            'rights_premium': float(price.group(1)) if price and purpose == 'rights' else None,
            'rights_issue_price': (float(price.group(1)) + (_num(r.get('faceVal')) or 0))
                                  if price and purpose == 'rights' and _num(r.get('faceVal')) is not None else None,
            'dividend_per_share': dividend_amount(subject) if purpose == 'dividend' else None,
            'face_value_from': float(fv.group(1)) if fv and purpose == 'split' else None,
            'face_value_to': float(fv.group(2)) if fv and purpose == 'split' else None,
            # Buyback price and route are not in this feed; the price-gap
            # work needs them from the offer documents.
            'needs_price_gap': purpose in ('buyback', 'rights'),
            'broadcast_date': r.get('caBroadcastDate'),
            'raw_json': _raw(r),
        })
    df = _frame(out, CA_COLUMNS)
    for c in ('ex_date', 'record_date', 'broadcast_date'):
        df[c] = parse_dates(df[c])
    if keep_all:
        other = df['purpose'].isna()
        df.loc[other, 'purpose'] = 'other'
        df = with_kept(df, ~other, ACTION_NOT_KEPT)
    return df, dropped


# --- Board meetings ---------------------------------------------------------------

BM_COLUMNS = ['event_id', 'symbol', 'isin', 'company', 'meeting_date', 'purposes', 'results', 'dividend',
              'buyback', 'bonus', 'fund_raising', 'split', 'rights', 'preferential', 'nse_purpose', 'description',
              'intimation_ts', 'raw_json']
_BM_FLAGS = {
    'results': r'financial\s+results|quarterly\s+results|audited|unaudited',
    'dividend': r'dividend',
    'buyback': r'buy\s*-?\s*back',
    'bonus': r'\bbonus\b',
    'fund_raising': r'fund\s*-?\s*rais|raising\s+of\s+funds|\bqip\b|qualified\s+institutions',
    'split': r'split|sub-?division',
    'rights': r'rights\s+issue',
    'preferential': r'preferential',
}


BM_NOT_KEPT = 'no kept purpose (_BM_FLAGS)'
BM_NO_KEY = 'no symbol or meeting date'


def _bm_group(df: pd.DataFrame, flag_cols: list, dropna: bool = True) -> pd.DataFrame:
    """The rows of one meeting (symbol, meeting date) combined into one."""
    return (df.sort_values('intimation_ts')
              .groupby(['symbol', 'meeting_date'], as_index=False, sort=False, dropna=dropna)
              .agg({**{c: 'any' for c in flag_cols}, 'isin': 'first', 'company': 'first',
                    # NSE's purpose field as filed: a label can come from it while the description says other things
                    # (13 Nov 2026: Natural Capsules "fund raising", description only results), so the page shows it
                    'nse_purpose': lambda s: ' | '.join(dict.fromkeys(x for x in s if x)),
                    'description': lambda s: ' | '.join(dict.fromkeys(x for x in s if x)),
                    'intimation_ts': 'last', 'raw_json': lambda s: '[' + ','.join(s) + ']'}))


def parse_board_meetings(rows: list[dict], keep_all: bool = False) -> tuple[pd.DataFrame, int]:
    """(meetings that consider results, dividend, buyback, bonus, fund
    raising, split, rights or preferential issue; number dropped). NSE files
    an 'intimation' row whose purpose is only in the description, so both
    fields are read; the rows for one meeting are combined into one.

    With `keep_all` (what the collector archives, 21 Nov 2026) the other rows
    come back too, with kept = false: the rows of a meeting with no kept
    purpose, combined the same way (event_id from 'bm_other', BM_NOT_KEPT),
    and rows with no symbol or meeting date, which the grouping used to lose
    without a count (BM_NO_KEY). They are grouped apart from the kept rows,
    so a kept meeting is exactly what it was."""
    out, dropped = [], 0
    for r in rows or []:
        text = f"{r.get('bm_purpose') or ''} {r.get('bm_desc') or ''}"
        flags = {k: bool(re.search(p, text, re.IGNORECASE)) for k, p in _BM_FLAGS.items()}
        if not any(flags.values()):
            dropped += 1
            if not keep_all:
                continue
        out.append({'event_id': None, 'symbol': (r.get('bm_symbol') or '').strip().upper() or None,
                    'isin': r.get('sm_isin'), 'company': r.get('sm_name'), 'meeting_date': r.get('bm_date'),
                    **flags, 'nse_purpose': (r.get('bm_purpose') or '').strip(), 'description': (r.get('bm_desc') or '').strip(),
                    'intimation_ts': r.get('bm_timestamp'), 'raw_json': _raw(r)})
    df = _frame(out, BM_COLUMNS)
    columns = BM_COLUMNS + (['kept', 'drop_reason'] if keep_all else [])
    if df.empty:
        return (with_kept(df, True, None) if keep_all else df), dropped
    flag_cols = list(_BM_FLAGS)
    has_flag = df[flag_cols].any(axis=1)
    no_key = df['symbol'].isna() | df['meeting_date'].isna()
    parts = []
    if (has_flag & ~no_key).any():
        g = _bm_group(df[has_flag & ~no_key], flag_cols)
        g['event_id'] = [_id('bm', s, d) for s, d in zip(g['symbol'], g['meeting_date'])]
        parts.append(with_kept(g, True, None) if keep_all else g)
    if keep_all:
        for mask, tag, reason in ((~has_flag & ~no_key, 'bm_other', BM_NOT_KEPT), (no_key, 'bm_nokey', BM_NO_KEY)):
            if mask.any():
                g = _bm_group(df[mask], flag_cols, dropna=False)
                # rows with no key are told apart by their own text (one group may hold several meetings)
                g['event_id'] = [_id(tag, s, d) if tag == 'bm_other' else _id(tag, s, d, rj)
                                 for s, d, rj in zip(g['symbol'], g['meeting_date'], g['raw_json'])]
                parts.append(with_kept(g, False, reason))
    if not parts:
        return _frame([], columns), dropped
    df = pd.concat(parts, ignore_index=True)
    df['purposes'] = df[flag_cols].apply(lambda row: ','.join(c for c in flag_cols if row[c]), axis=1)
    df['meeting_date'] = parse_dates(df['meeting_date'])
    return df[columns], dropped


# --- Shareholding pattern -----------------------------------------------------------

SH_COLUMNS = ['event_id', 'record_id', 'symbol', 'isin', 'company', 'quarter_end', 'submission_date',
              'promoter_holding_pct', 'public_holding_pct', 'employee_trust_pct', 'revised', 'xbrl_url', 'raw_json']


def parse_shareholding_listing(rows: list[dict]) -> pd.DataFrame:
    out = []
    for r in rows or []:
        out.append({
            'event_id': _id('shp', r.get('recordId')),
            'record_id': str(r.get('recordId') or ''),
            'symbol': (r.get('symbol') or '').strip().upper() or None,
            'isin': r.get('isin'),
            'company': r.get('name'),
            'quarter_end': r.get('date'),
            'submission_date': r.get('submissionDate'),
            'promoter_holding_pct': _num(r.get('pr_and_prgrp')),
            'public_holding_pct': _num(r.get('public_val')),
            'employee_trust_pct': _num(r.get('employeeTrusts')),
            'revised': str(r.get('revisedData') or '').upper() == 'Y',
            'xbrl_url': r.get('xbrl'),
            'raw_json': _raw(r),
        })
    df = _frame(out, SH_COLUMNS)
    for c in ('quarter_end', 'submission_date'):
        df[c] = parse_dates(df[c])
    return df


_PROMOTER_CTX = 'ShareholdingOfPromoterAndPromoterGroup_ContextI'
_PUBLIC_CTX = 'PublicShareholding_ContextI'
_TOTAL_CTX = 'ShareholdingPattern_ContextI'


def _fact(xml: str, tag: str, ctx: str):
    # BSE Ltd files the same contexts under `in-capmkt` (its four quarters to June 2026 read as failed until 28 Dec 2026)
    m = re.search(rf'<in-(?:bse-shp|capmkt):{tag}\b[^>]*contextRef="{ctx}"[^>]*>([^<]*)<', xml)
    return _num(m.group(1)) if m else None


_NON_PROMOTER_NON_PUBLIC_CTX = 'SharesHeldByNonPromoterNonPublicShareholders_ContextI'


def parse_shp_xbrl(xml: str) -> dict:
    """Promoter, public and total shares and promoter pledges from a
    shareholding-pattern XBRL (SEBI's in-bse-shp taxonomy, as NSE files it).

    promoter_pledge_pct is pledged shares as a % of the promoter group's own
    shares, which is what a pledge warning needs (Zee, Jun 2026: 2,060,000 of
    38,316,284 = 5.38%, matching the filing's own 0.0538), not a % of the
    company.

    A company with no promoter group (ITC, L&T, ICICI Bank, Swiggy, AYE, Jun
    2026) files no promoter context at all; when public plus non-promoter
    non-public shares then make up the whole total, promoter shares are 0 as
    filed (`no_promoter_group`), and the pledge % stays blank (nothing to
    pledge). The same when the promoter table is there with its share count
    left empty (132 BSE filings, 28 Dec 2026): the other holders make up every
    share, so none is left for a promoter. Raises ValueError, with the reason, otherwise."""
    total = _fact(xml, 'NumberOfShares', _TOTAL_CTX)
    if not total:
        raise ValueError('total shares not found')
    promoter = _fact(xml, 'NumberOfShares', _PROMOTER_CTX)
    public = _fact(xml, 'NumberOfShares', _PUBLIC_CTX)
    no_group = False
    if promoter is None:
        rest = (public or 0.0) + (_fact(xml, 'NumberOfShares', _NON_PROMOTER_NON_PUBLIC_CTX) or 0.0)
        if public is None or abs(rest - total) >= 1:
            if f'id="{_PROMOTER_CTX}"' in xml:
                raise ValueError('promoter context filed without a share count')
            raise ValueError('no promoter context and public shares do not make up the total')
        promoter, no_group = 0.0, True
    pledged = _fact(xml, 'NumberOfSharesEncumberedUnderPledged', _PROMOTER_CTX) or 0.0
    encumbered = _fact(xml, 'NumberOfSharesEncumbered', _PROMOTER_CTX) or pledged
    return {
        'promoter_shares': promoter, 'public_shares': public, 'total_shares': total,
        'promoter_pledged_shares': pledged, 'promoter_encumbered_shares': encumbered,
        'promoter_pledge_pct': None if no_group else round(pledged / promoter * 100, 4) if promoter else 0.0,
        'promoter_encumbered_pct': None if no_group else round(encumbered / promoter * 100, 4) if promoter else 0.0,
        'promoter_holding_pct_xbrl': round(promoter / total * 100, 4),
        'public_holding_pct_xbrl': round(public / total * 100, 4) if public is not None else None,
        'no_promoter_group': no_group,
    }


# --- Buybacks: tender offers and daily open-market reports ------------------------

TENDER_COLUMNS = ['event_id', 'symbol', 'company', 'series', 'offer_type', 'offer_type_raw', 'issue_type',
                  'offer_price', 'shares_sought', 'shares_tendered', 'times_tendered', 'accepted_price',
                  'offer_open', 'offer_close', 'status', 'raw_json']


TENDER_BIDS = ('demand', 'bidDetails')   # NSE's bid book in each tender row


def tender_kind(offer_type) -> str:
    s = str(offer_type or '').lower()
    if re.search(r'buy\s*-?\s*back', s):
        return 'buyback'
    if 'delist' in s:
        return 'delisting'
    if re.search(r'take\s*-?\s*over', s):
        return 'takeover'
    return 'other'


def parse_tender_offers(past: list[dict], active: list[dict] = ()) -> pd.DataFrame:
    """NSE's tender-offer list -> one row per offer. NSE spells the type five
    ways ('Buy back', 'BuyBack', ...); offer_type is the normalised kind.
    offer_price is NSE's 'band' (past) or 'floorPrice' (active): the fixed
    buyback price, or the floor of a reverse book building."""
    out = []
    for r, status in [(r, 'past') for r in past or []] + [(r, 'active') for r in active or []]:
        sym = (r.get('symbol') or '').strip().upper() or None
        opened = r.get('offerDate') or r.get('todStartDate')
        out.append({
            'event_id': _id('tender', sym, r.get('series'), opened),
            'symbol': sym, 'company': r.get('company'), 'series': r.get('series'),
            'offer_type': tender_kind(r.get('offerType')), 'offer_type_raw': r.get('offerType'),
            'issue_type': r.get('issueType'),
            'offer_price': _num(r.get('band') if 'band' in r else r.get('floorPrice')),
            'shares_sought': _num(r.get('issueSize')),
            'shares_tendered': _num(r.get('totQty')),
            'times_tendered': _num(r.get('numberOfTimes') if 'numberOfTimes' in r else r.get('numberOfTImes')),
            'accepted_price': _num(r.get('allocatedPrice')),
            'offer_open': opened, 'offer_close': r.get('offerEndDate') or r.get('todEndDate'),
            'status': status,
            'raw_json': _raw({k: v for k, v in r.items() if k not in TENDER_BIDS}),
            # The bid book (21 Nov 2026: every raw field reaches the archive). Archive only: raw_json above leaves it
            # out as it always has, and the clean table is built without this column (insiders_clean/archive.py).
            'bids_json': _raw({k: r[k] for k in TENDER_BIDS if k in r}) if any(k in r for k in TENDER_BIDS) else None,
        })
    df = _frame(out, TENDER_COLUMNS + ['bids_json'])
    for c in ('offer_open', 'offer_close'):
        df[c] = parse_dates(df[c])
    # An offer that is still open is in both lists on its last day; the active row is newer.
    return df.drop_duplicates('event_id', keep='last').reset_index(drop=True)[TENDER_COLUMNS + ['bids_json']]


DAILY_BB_COLUMNS = ['event_id', 'symbol', 'company', 'report_ts', 'report_date', 'text', 'attachment', 'raw_json']


def parse_daily_buybacks(rows: list[dict]) -> pd.DataFrame:
    """Daily buyback reports, as filed. The share counts are only in the
    free text (and NSE does not say whether they are the day's or the total),
    so they are kept as text, not read into a number."""
    out = [{'event_id': _id('dbb', r.get('symbol'), r.get('exchdisstime') or r.get('an_dt'), r.get('attchmntFile')),
            'symbol': (r.get('symbol') or '').strip().upper() or None, 'company': r.get('sm_name'),
            'report_ts': r.get('exchdisstime') or r.get('an_dt'), 'report_date': r.get('exchdisstime') or r.get('an_dt'),
            'text': r.get('attchmntText'), 'attachment': r.get('attchmntFile'), 'raw_json': _raw(r)}
           for r in rows or []]
    df = _frame(out, DAILY_BB_COLUMNS)
    df['report_date'] = parse_dates(df['report_date'].astype('string').str[:11])
    return df.drop_duplicates('event_id').reset_index(drop=True)


# --- Promoter and promoter-group members (docs/TODO.md item 21) ------------------
#
# Table II of the shareholding pattern names every promoter and promoter-group
# member. In the XBRL each member has a pair of contexts on its own axis: a
# duration context `D_<Section>_Context<n>` carrying NameOfTheShareholder (and,
# for "any other", CategoryOfOther...Shareholders), and an instant context
# `<Section>_Context<n>` carrying NumberOfShares and the % of the company.
# Promoter members, and only they, also carry TypeOfPromoterShareholding
# (masked by NSE as '******', like the PAN). Checked on 14 filings, taxonomies
# 2025-05-31 and 2025-10-31 (ASIANPAINT, RELIANCE, NESTLEIND, COALINDIA, INFY,
# ADANIENT, ZEEL, CHEVIOT, BFINVEST, MOTILALOFS, JSWINFRA, RIIL, EMCURE,
# ANUHPHR): in every one the members' shares add up exactly to the promoter
# total. Public holders named in Table III (mutual funds, insurers, 1%+
# holders) sit on other axes and carry no promoter type. The PAN is never read.

PROMOTER_SECTIONS = {
    'IndividualsOrHUF': 'Individual or HUF',
    'CentralGovernmentOrStateGovernments': 'Central or state government',
    'OthersIndianShareholders': None,          # the filed category: Bodies Corporate, Trusts, ...
    'NonResidentIndividualsOrForeignIndividuals': 'Non-resident or foreign individual',
    'OtherForeignShareholders': None,          # the filed category: Bodies Corporate, Overseas Corporate Bodies, ...
}
_FACT = re.compile(r'<in-(?:bse-shp|capmkt):(\w+)\b[^>]*?contextRef="([^"]+)"[^>]*>([^<]*)<')
_MEMBER_CTX = re.compile(r'^D_(\w+?)_Context(\d+)$')


def _words(section: str) -> str:
    return re.sub(r'(?<=[a-z])(?=[A-Z])', ' ', section).capitalize()


def _shp_pct_base(xml: str) -> float | None:
    """SEBI's % base of a shareholding pattern: total shares less the shares a custodian holds against depository
    receipts (Table IV C1). None when the file has no total. Every % in a filing is shares / this base."""
    total = _fact(xml, 'NumberOfShares', _TOTAL_CTX)
    return (total - (_fact(xml, 'NumberOfShares', 'CustodianOrDRHolder_ContextI') or 0.0)) if total else None


def parse_shp_members(xml: str) -> tuple[list[dict], dict]:
    """(members, check) from a shareholding-pattern XBRL. Each member: order in
    the filing, name as filed, section, sub-category, shares, % of the
    company (shares / SEBI's % base, to 4 decimals: the filed % is a percentage in taxonomy 2025-05-31 and a fraction in
    2025-10-31, so it is not read), pledged shares. `check` compares the members' shares with the
    promoter total of the same file: 'match', 'mismatch', or 'no_members'
    when the file names nobody (a company with no promoter group: 0 = 0 is
    'match')."""
    facts: dict[str, dict] = {}
    for tag, ctx, val in _FACT.findall(xml):
        facts.setdefault(ctx, {})[tag] = html.unescape(val).strip()
    base = _shp_pct_base(xml)
    members = []
    for ctx, f in facts.items():
        m = _MEMBER_CTX.match(ctx)
        name = f.get('NameOfTheShareholder')
        if not m or not name:
            continue
        section = m.group(1)
        if 'TypeOfPromoterShareholding' not in f and section not in PROMOTER_SECTIONS:
            continue
        inst = facts.get(ctx[2:], {})
        shares = _num(inst.get('NumberOfShares'))
        filed_cat = f.get('CategoryOfOtherIndianShareholders') or f.get('CategoryOfOtherForeignShareholders')
        members.append({
            'member_no': int(m.group(2)),
            'member_name_filed': name,
            'section': section,
            'sub_category': filed_cat or PROMOTER_SECTIONS.get(section) or _words(section),
            'shares': shares,
            'pct_of_company': round(shares / base * 100, 4) if shares is not None and base else None,
            'pledged_shares': _num(inst.get('NumberOfSharesEncumberedUnderPledged')),
        })
    order = list(PROMOTER_SECTIONS)
    members.sort(key=lambda r: (order.index(r['section']) if r['section'] in order else len(order), r['member_no']))
    for i, r in enumerate(members, 1):
        r['member_no'] = i
    promoter = _fact(xml, 'NumberOfShares', _PROMOTER_CTX) or 0.0
    held = sum(r['shares'] or 0.0 for r in members)
    check = ('no_members' if not members and promoter else
             'match' if abs(held - promoter) < 1 else 'mismatch')
    return members, {'members': len(members), 'member_shares': held, 'promoter_shares': promoter, 'check': check}


# --- Ownership by investor type (Tables III and IV of the shareholding pattern) ----
#
# Every category of SEBI's shareholding pattern is an instant context
# `<Category>_ContextI` on CategoryOfShareholdersAxis carrying NumberOfShares.
# The public section (Table III) has four subtotals, each the sum of its
# sub-categories as filed; a category with no holders is left out of the file
# (read as 0). Context names are the same in taxonomies 2025-05-31 and
# 2025-10-31, checked on 44 filings, Jun 2025 to Sep 2026 (HDFCBANK,
# RELIANCE, SBIN, LT, ITC, INFY, ICICIBANK, ASIANPAINT, COALINDIA, LICI,
# ZEEL, MOTILALOFS and 21 more companies): in each one the sub-categories add up to
# their subtotal and the buckets below to the total.
#
# The % base is SEBI's: total shares less the shares a custodian holds
# against depository receipts (Table IV C1, `CustodianOrDRHolder`), "as a %
# of total no. of shares (calculated as per SCRR, 1957)". It is what each
# filing's own % column and NSE's listing (promoter_holding_pct) use: SBIN Sep
# 2026, promoter 5,079,775,288 of 9,230,766,786 shares with 70,396,990 under
# DRs = 55.45% as filed and listed (55.03% of all shares). The filed % of
# every category in the 44 filings matched shares / this base to 4 decimals.

SHP_CATEGORIES = ('promoter', 'mf', 'insurance', 'banks_fi', 'aif', 'other_dii', 'fpi', 'other_foreign', 'govt',
                  'retail', 'hni', 'corporate', 'other_public', 'non_public_other')
# subtotal context -> {sub-category context: bucket}; SEBI's row in the comment.
SHP_PUBLIC = {
    'InstitutionsDomestic': {                                                       # B1
        'MutualFundsOrUTI': 'mf',                                                   # a
        'VentureCapitalFunds': 'other_dii',                                         # b
        'AlternativeInvestmentFunds': 'aif',                                        # c
        'Banks': 'banks_fi',                                                        # d
        'InsuranceCompanies': 'insurance',                                          # e
        'ProvidentFundsOrPensionFunds': 'other_dii',                                # f
        'AssetReconstructionCompanies': 'other_dii',                                # g
        'SovereignWealthFundsDomestic': 'other_dii',                                # h
        'NBFCsRegisteredWithRBI': 'banks_fi',                                       # i
        'OtherFinancialInstitutions': 'banks_fi',                                   # j
        'OtherInstitutionsDomestic': 'other_dii',                                   # k any other
    },
    'InstitutionsForeign': {                                                        # B2
        'ForeignDirectInvestment': 'other_foreign',                                 # a
        'ForeignVentureCapitalInvestors': 'other_foreign',                          # b
        'SovereignWealthFundsForeign': 'other_foreign',                             # c
        'InstitutionsForeignPortfolioInvestorCategoryOne': 'fpi',                   # d
        'InstitutionsForeignPortfolioInvestorCategoryTwo': 'fpi',                   # e
        'OverseasDepositories': 'other_foreign',                                    # f holding DRs
        'OtherInstitutionsForeign': 'other_foreign',                                # g any other
    },
    'Governments': {                                                                # B3
        'CentralGovernmentOrPresidentOfIndia': 'govt',                              # a
        'StateGovernmentsOrGovernors': 'govt',                                      # b
        'ShareholdingByCompaniesOrBodiesCorporateWhereCentralOrStateGovernmentIsPromoter': 'govt',  # c
    },
    'NonInstitutions': {                                                            # B4
        'AssociateCompaniesOrSubsidiaries': 'other_public',                         # a
        'DirectorsAndDirectorsRelatives': 'other_public',                           # b
        'KeyManagerialPersonnel': 'other_public',                                   # c
        'RelativesOfPromotersOtherThanPromoterGroup': 'other_public',               # d
        'TrustsWhereAnyPersonBelongingToPromoterAndPromoterGroupIsTrusteeOrBeneficiaryOrAuthorOfTrust':
            'other_public',                                                         # e
        'InvestorEducationAndProtectionFund': 'other_public',                       # f
        'ResidentIndividualShareholdersHoldingNominalShareCapitalUpToRsTwoLakh': 'retail',       # g
        'ResidentIndividualShareholdersHoldingNominalShareCapitalInExcessOfRsTwoLakh': 'hni',    # h
        'NonResidentIndians': 'other_public',                                       # i
        'ForeignNationals': 'other_public',                                         # j
        'ForeignCompanies': 'other_public',                                         # k
        'BodiesCorporate': 'corporate',                                             # l
        'OtherNonInstitutions': 'other_public',                                     # m any other: HUF, trusts, LLPs, ...
    },
}
# Table IV, non-promoter non-public: C1 custodian / DR holder (outside the % base, `dr`), C2 employee benefit trusts.
SHP_NON_PUBLIC = {'CustodianOrDRHolder': 'dr', 'EmployeeBenefitsTrusts': 'non_public_other'}
# Table II sub-categories: only the promoter total is used here (the members are parse_shp_members).
SHP_PROMOTER_PARTS = {'Indian', 'Foreign', 'IndividualsOrHinduUndividedFamily', 'CentralGovernmentOrStateGovernmentS',
                      'OtherIndianShareholders', 'NonResidentIndividualsOrForeignIndividuals',
                      'OtherForeignShareholders'}
_SHP_TOTALS = {'ShareholdingPattern', 'ShareholdingOfPromoterAndPromoterGroup', 'PublicShareholding',
               'SharesHeldByNonPromoterNonPublicShareholders'}
_CATEGORY_FACT = re.compile(r'<in-(?:bse-shp|capmkt):NumberOfShares\b[^>]*?contextRef="(\w+?)_ContextI"[^>]*>([^<]*)<')
_SHP_KNOWN = (_SHP_TOTALS | SHP_PROMOTER_PARTS | set(SHP_PUBLIC) | set(SHP_NON_PUBLIC)
              | {c for parts in SHP_PUBLIC.values() for c in parts})


def parse_shp_categories(xml: str) -> dict:
    """Shares and % by investor type from a shareholding-pattern XBRL:
    `{bucket}_shares` and `{bucket}_pct` for each of SHP_CATEGORIES, plus
    `dr_shares` (held by a custodian against depository receipts),
    `pct_base_shares` (total less dr_shares, SEBI's % base, see above),
    `categories_check` and `categories_unmapped`.

    Each bucket is the sum of the sub-categories mapped to it (SHP_PUBLIC,
    SHP_NON_PUBLIC); promoter is parse_shp_xbrl's promoter shares (0 as filed
    for a company with no promoter group). Nothing is filled by difference.
    `categories_check` is 'match' when each filed subtotal (domestic
    institutions, foreign institutions, government, non-institutions, public,
    non-promoter non-public) equals the sum of its filed sub-categories and
    the buckets plus dr_shares add up to the total, within one share (the %
    then add up to 100); 'mismatch' otherwise. `categories_unmapped` names
    what did not map: a subtotal's shares found in none of its filed
    sub-categories, or a category context this parser does not know
    (reported, never put in a bucket); blank when nothing. Raises ValueError,
    as parse_shp_xbrl does, when the totals are missing."""
    base = parse_shp_xbrl(xml)
    total = base['total_shares']
    filed: dict[str, float] = {}
    for ctx, val in _CATEGORY_FACT.findall(xml):
        n = _num(val)
        if n is not None:
            filed.setdefault(ctx, n)
    buckets = dict.fromkeys(SHP_CATEGORIES + ('dr',), 0.0)
    buckets['promoter'] = base['promoter_shares']
    notes, mismatch = [], False
    groups = dict(SHP_PUBLIC, SharesHeldByNonPromoterNonPublicShareholders=SHP_NON_PUBLIC)
    for subtotal, parts in groups.items():
        held = 0.0
        for ctx, bucket in parts.items():
            buckets[bucket] += filed.get(ctx, 0.0)
            held += filed.get(ctx, 0.0)
        gap = filed.get(subtotal, 0.0) - held
        if abs(gap) >= 1:
            notes.append(f'{subtotal}: {gap:.0f} shares in no filed sub-category')
            mismatch = True
    gap = filed.get('PublicShareholding', 0.0) - sum(filed.get(s, 0.0) for s in SHP_PUBLIC)
    if abs(gap) >= 1:
        notes.append(f'PublicShareholding: {gap:.0f} shares in no filed subtotal')
        mismatch = True
    for ctx in sorted(set(filed) - _SHP_KNOWN):
        notes.append(f'unknown category {ctx}: {filed[ctx]:.0f} shares')
    summed = sum(buckets.values())
    if abs(summed - total) >= 1:
        notes.append(f'categories add up to {summed:.0f}, total is {total:.0f}')
        mismatch = True
    pct_base = total - buckets['dr']
    if pct_base <= 0:
        raise ValueError('no shares outside depository receipts')
    out = {}
    for b in SHP_CATEGORIES:
        out[f'{b}_shares'] = buckets[b]
        out[f'{b}_pct'] = round(buckets[b] / pct_base * 100, 4)
    out['dr_shares'] = buckets['dr']
    out['pct_base_shares'] = pct_base
    out['categories_check'] = 'mismatch' if mismatch else 'match'
    out['categories_unmapped'] = '; '.join(notes) or None
    return out


# --- Public shareholders named in Tables III and IV (over 1% of the company) ------
#
# SEBI's form names every public shareholder holding more than 1% under its
# sub-category. In the XBRL each named holder is a pair of contexts on its own
# axis, as the promoter members are: `D_<Section>_Context<n>` carrying
# NameOfTheShareholder (and a PAN, never read), and `<Section>_Context<n>`
# carrying NumberOfShares and the % of the company. The section is the
# sub-category's context name, some prefixed `DetailsOfSharesHeldBy`, and the
# two FPI ones shortened (`...PortfolioInvestorOne`, not `...CategoryOne`).
# The "any other" rows (B1k, B2g, B4m) also carry
# WhetherACategoryOrMoreThan1PercentageOfShareholding: 'Category' marks a
# sub-category total typed as a name ("Foreign Institutional Investors",
# "HUF", "Clearing Members"), not a holder; it is left out and counted.
#
# Only sections seen in real filings are read (PUBLIC_HOLDER_SECTIONS, with
# a filing each was seen in; 19 Nov 2026: 123 filings of the Sep 2026 quarter
# fetched from NSE's archive, 5 of Jun 2026, ZEEL Jun 2026 and the
# shp_members fixtures, taxonomies 2025-05-31 and 2025-10-31; in all of them
# the named holders of a category add up to no more than its filed total).
# Any other section with a name is reported in `unmapped`, never put in a
# type.
# Table IV C (custodian of depository receipts, employee benefit trusts) is
# not public and not read.
#
# pct_of_company is shares / SEBI's % base (total less depository-receipt
# shares, as parse_shp_categories), not the filed %: taxonomy 2025-05-31 files
# the % as a percentage (MOTILALOFS Jun 2025: 5.09 for 5.09%), 2025-10-31 as
# a fraction (ITC Sep 2026: 0.0336 for 3.36%).

# XBRL section -> (SEBI sub-category context, type). Types are parse_shp_categories' buckets.
PUBLIC_HOLDER_SECTIONS = {
    'MutualFundsOrUTI': ('MutualFundsOrUTI', 'mf'),                                                    # ITC, ASIANPAINT
    'AlternativeInvestmentFunds': ('AlternativeInvestmentFunds', 'aif'),                               # ARIS
    'DetailsOfSharesHeldByBanks': ('Banks', 'banks_fi'),                                               # AADHARHFC
    'InsuranceCompanies': ('InsuranceCompanies', 'insurance'),                                         # ITC, ADANIENT
    'ProvidentFundsOrPensionFunds': ('ProvidentFundsOrPensionFunds', 'other_dii'),                     # ITC, ETERNAL
    'NBFCsRegisteredWithRBI': ('NBFCsRegisteredWithRBI', 'banks_fi'),                                  # MOMSBELIEF
    'DetailsOfSharesHeldByOtherFinancialInstitutions': ('OtherFinancialInstitutions', 'banks_fi'),     # ITC
    'DetailsOfSharesHeldByOtherInstitutionsDomestic': ('OtherInstitutionsDomestic', 'other_dii'),      # ITC, ESSENTIA
    'DetailsOfSharesHeldByForeignDirectInvestment': ('ForeignDirectInvestment', 'other_foreign'),      # ITC, ETERNAL
    'DetailsOfSharesHeldByInstitutionsForeignPortfolioInvestorOne':
        ('InstitutionsForeignPortfolioInvestorCategoryOne', 'fpi'),                                    # ITC, ADANIENT
    'DetailsOfSharesHeldByInstitutionsForeignPortfolioInvestorTwo':
        ('InstitutionsForeignPortfolioInvestorCategoryTwo', 'fpi'),                                    # AAATECH
    'OverseasDepositories': ('OverseasDepositories', 'other_foreign'),                                 # ICICIBANK
    'DetailsOfSharesHeldByOtherInstitutionsForeign': ('OtherInstitutionsForeign', 'other_foreign'),    # ITC, ETERNAL
    'DetailsOfSharesHeldByCentralGovernmentOrPresidentOfIndia': ('CentralGovernmentOrPresidentOfIndia', 'govt'),  # IDEA
    'DetailsOfSharesHeldByStateGovernmentsOrGovernors': ('StateGovernmentsOrGovernors', 'govt'),
    'DetailsOfSharesHeldByShareholdingByCompaniesOrBodiesCorporateWhereCentralOrStateGovernmentIsPromoter':
        ('ShareholdingByCompaniesOrBodiesCorporateWhereCentralOrStateGovernmentIsPromoter', 'govt'),   # GSPLTRANS
    'DetailsOfSharesHeldByDirectorsAndDirectorsRelatives': ('DirectorsAndDirectorsRelatives', 'other_public'),  # ETERNAL
    'DetailsOfSharesHeldByKeyManagerialPersonnel': ('KeyManagerialPersonnel', 'other_public'),
    'DetailsOfSharesHeldByTrustsWhereAnyPersonBelongingToPromoterAndPromoterGroupIsTrusteeOrBeneficiaryOrAuthorOfTrust':
        ('TrustsWhereAnyPersonBelongingToPromoterAndPromoterGroupIsTrusteeOrBeneficiaryOrAuthorOfTrust',
         'other_public'),                                                                               # HEALTHX
    'DetailsOfSharesHeldByInvestorEducationAndProtectionFund': ('InvestorEducationAndProtectionFund', 'other_public'),
    'DetailsOfSharesHeldByResidentIndividualShareholdersHoldingNominalShareCapitalInExcessOfRsTwoLakh':
        ('ResidentIndividualShareholdersHoldingNominalShareCapitalInExcessOfRsTwoLakh', 'hni'),       # AAATECH
    'DetailsOfSharesHeldByNonResidentIndians': ('NonResidentIndians', 'other_public'),                 # ARIS
    'DetailsOfSharesHeldByForeignCompanies': ('ForeignCompanies', 'other_public'),                     # ADANIENT
    'DetailsOfSharesHeldByBodiesCorporate': ('BodiesCorporate', 'corporate'),                          # AAATECH
    'OtherNonInstitutions': ('OtherNonInstitutions', 'other_public'),                                  # B4m: trusts, LLPs, ...
}
# SEBI's other public rows, first seen named on 27 Dec 2026 in 18 of 360 BSE filings of the Sep 2026 quarter (individuals
# up to Rs 2 lakh of a small company are over 1% of it: 512431, 543725; associates 543247; foreign nationals 538547;
# relatives of promoters 523850). The section is the row's context with or without the prefix, as in the rows above.
for _rows in SHP_PUBLIC.values():
    for _c, _kind in _rows.items():
        if not any(c == _c for c, _ in PUBLIC_HOLDER_SECTIONS.values()):
            PUBLIC_HOLDER_SECTIONS.update({_c: (_c, _kind), f'DetailsOfSharesHeldBy{_c}': (_c, _kind)})
_NOT_PUBLIC = {'CustodianOrDRHolder', 'EmployeeBenefitsTrusts'}   # Table IV C
_ANY_OTHER_CATEGORY = ('CategoryOfOtherNonInstitutions', 'CategoryOfOtherInstitutions')


def parse_shp_public_holders(xml: str) -> tuple[list[dict], dict]:
    """(holders, check) from a shareholding-pattern XBRL: every public
    shareholder the filing names (Tables III and IV). Each holder: order in
    the filing, name as filed, section (the XBRL's), category (SEBI's
    sub-category context, as parse_shp_categories reads it), type (its
    bucket), sub_category (the filed category of an "any other" row: Trusts,
    LLP, ...), shares as filed, pct_of_company (% of SEBI's base).

    `check`: holders, category_rows (sub-category totals typed as names, left
    out), unmapped (sections with a name this parser does not read, with
    their row count), over_category (a category whose named holders add up to
    more shares than the filed category total), and 'ok' / 'unmapped' /
    'over_category'. The promoter members (Table II) are parse_shp_members'."""
    facts: dict[str, dict] = {}
    for tag, ctx, val in _FACT.findall(xml):
        facts.setdefault(ctx, {})[tag] = html.unescape(val).strip()
    base = _shp_pct_base(xml)
    holders, skipped, unmapped = [], 0, {}
    for ctx, f in facts.items():
        m = _MEMBER_CTX.match(ctx)
        name = f.get('NameOfTheShareholder')
        if not m or not name:
            continue
        section = m.group(1)
        if section in PROMOTER_SECTIONS or 'TypeOfPromoterShareholding' in f or section in _NOT_PUBLIC:
            continue
        if section not in PUBLIC_HOLDER_SECTIONS:
            unmapped[section] = unmapped.get(section, 0) + 1
            continue
        if f.get('WhetherACategoryOrMoreThan1PercentageOfShareholding', '').strip().lower() == 'category':
            skipped += 1
            continue
        category, kind = PUBLIC_HOLDER_SECTIONS[section]
        shares = _num(facts.get(ctx[2:], {}).get('NumberOfShares'))
        holders.append({
            'holder_no': int(m.group(2)), 'holder_name_filed': name, 'section': section, 'category': category,
            'type': kind, 'sub_category': next((f[k] for k in _ANY_OTHER_CATEGORY if f.get(k)), None),
            'shares': shares,
            'pct_of_company': round(shares / base * 100, 4) if shares is not None and base else None,
        })
    order = list(PUBLIC_HOLDER_SECTIONS)
    holders.sort(key=lambda r: (order.index(r['section']), r['holder_no']))
    for i, r in enumerate(holders, 1):
        r['holder_no'] = i
    named: dict[str, float] = {}
    for r in holders:
        named[r['category']] = named.get(r['category'], 0.0) + (r['shares'] or 0.0)
    over = {c: (n, _fact(xml, 'NumberOfShares', f'{c}_ContextI') or 0.0) for c, n in named.items()}
    over = {c: v for c, v in over.items() if v[0] - v[1] >= 1}
    check = 'over_category' if over else 'unmapped' if unmapped else 'ok'
    return holders, {'holders': len(holders), 'category_rows': skipped, 'unmapped': unmapped,
                     'over_category': {c: f'{n:.0f} named, {t:.0f} filed' for c, (n, t) in over.items()},
                     'check': check}
