"""Buybacks: one row per buyback, with its price and route where NSE's
structured lists give them (TODO 12). No I/O; collectors/nse_events/run_daily.py
calls build() and writes clean/current/buybacks.parquet.

Sources, all NSE, confirmed 12 Oct 2026:
* tender offers (`/api/liveTenderPast-issues`, `liveTenderActive-issues`):
  buybacks by tender offer since 2015 with the offer price, shares sought,
  shares tendered and the offer dates. Route = tender offer.
* daily buyback reports (`/api/corporates-daily-buyback`): a company buying
  back on the market files one each day. Route = open market; the maximum
  price is only in the PDF announcement, so it stays empty.
* corporate actions with a 'Buy Back' purpose (record date, no price, no
  route). Matched to a tender offer of the same symbol that opens on or after
  the record date and within TENDER_AFTER_RECORD_DAYS; unmatched ones keep an
  empty route rather than a guess.
* BSE's buyback filings (XBRL, collectors/bse/offers.py, 27 Dec 2026): the terms NSE's lists leave out, for NSE-listed
  companies as well. They fill blanks only: route, price (`max_price` for an open-market buyback: the most the company
  may pay), shares and dates; `shares_bought` once the offer has closed. An offer NSE does not list becomes its own row.
"""
from __future__ import annotations

import hashlib

import pandas as pd

TENDER_AFTER_RECORD_DAYS = 60   # tender opens within this many days of the record date
OPEN_MARKET_GAP_DAYS = 90       # daily reports further apart than this start a new buyback
SINCE = pd.Timestamp('2025-01-01')  # tender buybacks kept from here (the product year and its lead-in)

COLUMNS = ['buyback_id', 'symbol', 'company', 'route', 'offer_price', 'shares_sought', 'offer_value',
           'shares_tendered', 'times_tendered', 'offer_open', 'offer_close', 'record_date', 'ex_date',
           'daily_reports', 'first_report', 'last_report', 'source', 'max_price', 'shares_bought']


def _id(*parts) -> str:
    return hashlib.sha1('|'.join(str(p) for p in parts).encode()).hexdigest()[:20]


def _d(s):
    return pd.to_datetime(s, errors='coerce')


def build(tenders: pd.DataFrame | None, daily: pd.DataFrame | None, actions: pd.DataFrame | None,
          terms: pd.DataFrame | None = None) -> tuple[pd.DataFrame, dict]:
    """(buybacks, report counts)."""
    rep = {}
    rows = []
    t = tenders[tenders['offer_type'] == 'buyback'].copy() if tenders is not None and not tenders.empty else pd.DataFrame()
    if not t.empty:
        t['offer_open'], t['offer_close'] = _d(t['offer_open']), _d(t['offer_close'])
        t = t[t['offer_open'] >= SINCE]
    a = actions[actions['purpose'] == 'buyback'].copy() if actions is not None and not actions.empty else pd.DataFrame()
    used = set()
    for r in a.to_dict('records'):
        rec = _d(r.get('record_date'))
        rec = rec if pd.notna(rec) else _d(r.get('ex_date'))
        match = None
        if pd.notna(rec) and not t.empty:
            c = t[(t['symbol'] == r['symbol']) & (t['offer_open'] >= rec)
                  & (t['offer_open'] <= rec + pd.Timedelta(days=TENDER_AFTER_RECORD_DAYS))]
            if len(c):
                match = c.sort_values('offer_open').iloc[0]
        row = {'symbol': r['symbol'], 'company': r.get('company_display') or r.get('company'),
               'isin': r.get('isin'), 'record_date': _d(r.get('record_date')), 'ex_date': _d(r.get('ex_date')),
               'source': 'NSE corporate actions'}
        if match is not None:
            used.add(match['event_id'])
            row.update(_tender_fields(match), source='NSE corporate actions + tender offers')
        row['buyback_id'] = _id('bb', r['symbol'], row['record_date'], row.get('offer_open'))
        rows.append(row)
    for _, m in (t[~t['event_id'].isin(used)].iterrows() if not t.empty else []):
        rows.append({'symbol': m['symbol'], 'company': m.get('company'), **_tender_fields(m), 'source': 'NSE tender offers',
                     'buyback_id': _id('bb', m['symbol'], None, m['offer_open'])})
    dl = daily.copy() if daily is not None and not daily.empty else pd.DataFrame()
    if not dl.empty:
        dl['report_date'] = _d(dl['report_date'])
        dl = dl.dropna(subset=['symbol', 'report_date']).sort_values(['symbol', 'report_date'])
        dl['run'] = dl.groupby('symbol')['report_date'].diff().gt(pd.Timedelta(days=OPEN_MARKET_GAP_DAYS)).groupby(dl['symbol']).cumsum()
        for (sym, _), g in dl.groupby(['symbol', 'run']):
            rows.append({'symbol': sym, 'company': g['company'].iloc[-1], 'route': 'open market',
                         'daily_reports': len(g), 'first_report': g['report_date'].min(), 'last_report': g['report_date'].max(),
                         'source': 'NSE daily buyback reports', 'buyback_id': _id('bb-om', sym, g['report_date'].min())})
    rep['bse_terms_filled'], rep['bse_rows_added'] = _bse_terms(rows, terms)
    out = pd.DataFrame(rows).reindex(columns=COLUMNS + ['isin']) if rows else pd.DataFrame(columns=COLUMNS + ['isin'])
    for c in ('offer_open', 'offer_close', 'record_date', 'ex_date', 'first_report', 'last_report'):
        out[c] = _d(out[c])
    out['latest'] = out[['offer_open', 'record_date', 'last_report']].max(axis=1)
    out = out.sort_values('latest', ascending=False, kind='stable').drop(columns='latest').reset_index(drop=True)
    rep.update(rows=len(out), tender=int((out['route'] == 'tender offer').sum()),
               open_market=int((out['route'] == 'open market').sum()), no_route=int(out['route'].isna().sum()),
               actions_matched=len(used), actions=len(a))
    return out, rep


MAX_PRICE = 300_000   # Rs a share: India's dearest shares trade under 2 lakh; above this an amount was typed as the price (Emami, 282 Cr)
MIN_SHARES = 1000     # BSE's list carries a made-up company (code 600001, an offer for 99 shares)
NEAR = pd.Timedelta(days=6)   # a record date or opening day this close is the same buyback


def _offers(terms: pd.DataFrame | None) -> list[dict]:
    """One offer per company and route: its terms (the filing before it opens) with the shares bought (the one after)."""
    if terms is None or terms.empty:
        return []
    t = terms.copy()
    for c in ('record_date', 'offer_open', 'offer_close', 'filed_on'):
        t[c] = _d(t[c])
    t['price'] = pd.to_numeric(t['price'], errors='coerce').where(lambda p: p.gt(0) & p.le(MAX_PRICE))
    t = t[~(pd.to_numeric(t['shares_sought'], errors='coerce') < MIN_SHARES)]
    out = []
    before = t[t['phase'].eq('before') & t['offer_open'].notna() & (t['offer_open'] >= SINCE)].sort_values('filed_on')
    for r in before.drop_duplicates(['isin', 'route', 'offer_open'], keep='last').to_dict('records'):
        done = t[t['phase'].eq('after') & t['isin'].eq(r['isin']) & t['route'].eq(r['route']) & (t['filed_on'] >= r['offer_open'])
                 & (t['filed_on'] <= r['offer_open'] + pd.Timedelta(days=300))].sort_values('filed_on')
        out.append(r | {'shares_bought': done['shares_bought'].iloc[0] if len(done) else None})
    return out


def _bse_terms(rows: list[dict], terms: pd.DataFrame | None) -> tuple[int, int]:
    filled = added = 0
    blank = lambda v: v is None or (not isinstance(v, str) and pd.isna(v))   # noqa: E731
    for o in _offers(terms):
        tender = o['route'] == 'tender offer'
        price = o['price'] if pd.notna(o['price']) else None
        got = {'route': o['route'], 'offer_price': price if tender else None, 'max_price': None if tender else price,
               'shares_sought': o['shares_sought'], 'offer_open': o['offer_open'], 'offer_close': o['offer_close'],
               'record_date': o['record_date'], 'shares_bought': o['shares_bought'],
               'offer_value': price * o['shares_sought'] if price and pd.notna(o['shares_sought']) else None}
        mine = [r for r in rows if (isinstance(o['nse_symbol'], str) and r['symbol'] == o['nse_symbol'].strip().upper())
                or (isinstance(r.get('isin'), str) and r.get('isin') == o['isin'])]
        near = lambda a, b: pd.notna(a) and pd.notna(b) and abs(a - b) <= NEAR   # noqa: E731
        hit = [r for r in mine if (r.get('route') in (None, o['route'])) and (
            near(r.get('record_date'), o['record_date']) or near(r.get('offer_open'), o['offer_open'])
            or (not tender and pd.notna(r.get('first_report')) and o['offer_open'] - NEAR <= r['first_report']
                and (pd.isna(o['offer_close']) or r['first_report'] <= o['offer_close'] + NEAR)))]
        for r in hit:
            new = {k: v for k, v in got.items() if not blank(v) and blank(r.get(k))}
            if new:
                r.update(new, source=f"{r['source']} + BSE buyback filing")
                filled += 1
        if not hit:
            sym = o['nse_symbol'].strip().upper() if isinstance(o['nse_symbol'], str) else str(o['bse_code'])
            rows.append({'symbol': sym, 'company': o['company'], 'isin': o['isin'], **got, 'source': 'BSE buyback filing',
                         'buyback_id': _id('bb-bse', o['isin'], o['route'], o['offer_open'])})
            added += 1
    return filled, added


def _tender_fields(m) -> dict:
    price, sought = m.get('offer_price'), m.get('shares_sought')
    return {'route': 'tender offer', 'offer_price': price, 'shares_sought': sought,
            'offer_value': price * sought if pd.notna(price) and pd.notna(sought) else None,
            'shares_tendered': m.get('shares_tendered'), 'times_tendered': m.get('times_tendered'),
            'offer_open': m.get('offer_open'), 'offer_close': m.get('offer_close')}
