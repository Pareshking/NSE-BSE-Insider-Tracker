"""Announced offers that have not run yet -> clean/current/coming_offers.parquet (insiders_clean/coming.py).

Runs after the NSE announcements are collected (announcement-collect.yml), or alone:

    python scripts/coming_offers.py

Reads the window's buyback and QIP filings, one at a time with a pause: from NSE, then from BSE for the companies that file only
there. A filing already read by this
version is not asked for again; one that failed is tried on the next runs, up to 5 times. A refusal (401, 403, 429) stops
that exchange's reading at once and the run fails, after the table is written from what is read so far. Only the terms are kept
(archive/coming_offers/reads.parquet), never the text.
"""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

from insiders_clean.calendar import listed_holidays  # noqa: E402
from insiders_clean import coming  # noqa: E402

IST = timezone(timedelta(hours=5, minutes=30))
READS_KEY = 'archive/coming_offers/reads.parquet'
CLEAN_KEY = 'clean/current/coming_offers.parquet'
MAX_TRIES = 5
PAUSE = 2.0
BSE_PAUSE, BSE_MINUTES = 5.0, 10   # BSE refuses a client that is too fast; its own list is asked for 4 to 6 seconds apart
# BSE headings that name a buyback or a QIP and hold no terms: the notice of a meeting, the use of money raised long ago
BSE_NO_TERMS = r'^(?:board meeting|monitoring agency report|reg\. ?32\b.*|daily buy ?back.*)$'
BSE_NO_TERMS_SAID = r'deviation|regulation 32\b|reg\. ?32\b'
REFUSED = (401, 403, 429)
ANN_COLUMNS = ['event_id', 'symbol', 'isin', 'company', 'subject', 'text', 'file_url', 'broadcast_at']


def read_one(row: dict, download, text_of) -> dict:
    base = {'event_id': row['event_id'], 'symbol': row['symbol'], 'isin': row['isin'], 'company': row['company'], 'broadcast_at': str(row['broadcast_at']),
            'file_url': row['file_url'], 'about': row['about'], 'version': coming.VERSION}
    data = download(row['file_url'])
    text, notes = text_of(data, limit=None)
    if len(text.strip()) < 200:
        return {**base, 'status': 'no_text', 'reason': 'the filing is a scan with no text we could read'}
    missing = [n for n in notes if n.startswith('pages without text')]
    if missing:   # rule 8: never half a document
        return {**base, 'status': 'part', 'reason': 'some of the filing’s pages could not be read'}
    terms = coming.read_buyback(text) if row['about'] == 'buyback' else coming.read_qip(text)
    return {**base, 'status': 'ok', 'reason': None, **{k: v for k, v in terms.items() if k in coming.READ_COLUMNS}}


def _priced(table: pd.DataFrame, row: dict) -> bool:
    """A letter already gave the price of the offer this newspaper page announces."""
    x = table[table['symbol'].eq(row['symbol']) & table['kind'].eq('buyback') & (table['price'].notna() | table['max_price'].notna())] if len(table) else table
    day = pd.Timestamp(row['broadcast_at']).normalize()
    return bool(len(x) and ((x['announced_on'] <= day) & (x['ended_on'].isna() | (x['ended_on'] >= day))).any())


def run(ann: pd.DataFrame, old: pd.DataFrame | None, today, download, text_of, sleep=time.sleep, closed=(), minutes: float = 30, clock=time.monotonic, lists=()) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """(every reading, the table, the counts). The letters first, newest first; then a newspaper page only where no letter gave the
    price: it is a large scan and takes minutes. After `minutes` no new file is started, and the next run goes on."""
    want = coming.wanted(ann, today)
    want = want.sort_values('broadcast_at', ascending=False, kind='stable') if len(want) else want
    have = {r['event_id']: r for r in old.to_dict('records')} if old is not None and len(old) else {}
    done = {e for e, r in have.items() if r.get('version') == coming.VERSION and (r['status'] != 'failed' or (r.get('tries') or 0) >= MAX_TRIES)}
    page = want['said'].str.contains(coming.ANNOUNCED) & ~want['said'].str.contains(coming.CHANGED) if len(want) else pd.Series(dtype=bool)
    n = {'filings': len(want), 'already_read': int(want['event_id'].isin(done).sum()) if len(want) else 0, 'read': 0, 'failed': 0, 'price_known': 0, 'left_for_next_run': 0, 'refused': None}
    start, asked = clock(), 0
    for pages in (False, True):
        table = coming.build(ann, _reads(have), today, closed, lists) if pages else None
        for row in want[page.eq(pages) & ~want['event_id'].isin(done)].to_dict('records') if len(want) else []:
            if n['refused']:
                break
            if pages and _priced(table, row):
                n['price_known'] += 1
                continue
            if clock() - start > minutes * 60:
                n['left_for_next_run'] += 1
                continue
            if asked:
                sleep(PAUSE)
            asked += 1
            try:
                have[row['event_id']] = {**read_one(row, download, text_of), 'tries': 1}
                n['read'] += 1
            except Exception as exc:  # noqa: BLE001 -- one file failing is written down, and the next is read
                code = getattr(getattr(exc, 'response', None), 'status_code', None)
                if code in REFUSED:
                    n['refused'] = code
                    break
                tries = int((have.get(row['event_id']) or {}).get('tries') or 0) + 1
                have[row['event_id']] = {'event_id': row['event_id'], 'symbol': row['symbol'], 'isin': row['isin'], 'company': row['company'], 'broadcast_at': str(row['broadcast_at']), 'file_url': row['file_url'],
                                         'about': row['about'], 'version': coming.VERSION, 'status': 'failed', 'reason': f'the filing could not be downloaded or opened ({code or type(exc).__name__})', 'tries': tries}
                n['failed'] += 1
    reads = _reads(have)
    table = coming.build(ann, reads, today, closed, lists)
    n['record_dates'] = table.attrs.get('record_dates')
    n['offers'] = table['state'].value_counts().to_dict() if len(table) else {}
    return reads, table, n


def both(nse: pd.DataFrame, bse: pd.DataFrame) -> pd.DataFrame:
    parts = [x for x in (nse, bse) if len(x)]
    if len(parts) < 2:
        return parts[0] if parts else nse
    return pd.concat(parts, ignore_index=True).sort_values(['announced_on', 'symbol'], ascending=[False, True], kind='stable').reset_index(drop=True)


def _reads(have: dict) -> pd.DataFrame:
    reads = pd.DataFrame(list(have.values())).reindex(columns=coming.READ_COLUMNS + ['tries'])
    for c in ('record_date', 'event_date'):
        reads[c] = pd.to_datetime(reads[c], errors='coerce')
    for c in ('price', 'max_price', 'shares', 'amount', 'pct_of_company', 'floor_price', 'max_discount', 'issue_price'):
        reads[c] = pd.to_numeric(reads[c], errors='coerce')
    for c in ('needs_holders_vote', 'owners_take_part'):
        reads[c] = reads[c].astype('boolean')
    return reads


def announcements(r2, today) -> pd.DataFrame:
    from clean_writer import read_parquet
    first = pd.Timestamp(today) - pd.Timedelta(days=coming.WINDOW_DAYS)
    parts = [read_parquet(r2, f'archive/announcements/nse/year={m.year}/month={m.month:02d}.parquet') for m in pd.period_range(first, today, freq='M')]
    parts = [p[ANN_COLUMNS] for p in parts if p is not None and len(p)]
    if not parts:
        raise SystemExit('no NSE announcements in the archive for the window: nothing written')
    return pd.concat(parts, ignore_index=True)


def _bse_ids(securities: pd.DataFrame, on_nse=None) -> dict:
    """BSE code -> (ISIN, symbol) of the companies to read from BSE: those with no NSE symbol and, given `on_nse` (the symbols with any
    filing on NSE in the window), those NSE trades but that file nothing there. Kama Holdings, 30 Dec 2026: a buyback at Rs 2,500, last
    day to buy the next day, filed on BSE alone while NSE's list had its symbol."""
    s = securities[securities['bse_code'].notna()]
    s = s[s['nse_symbol'].isna() | (~s['nse_symbol'].isin(set(on_nse)) if on_nse else False)]
    code = s['bse_code'].astype(str).str.replace(r'\.0$', '', regex=True)
    return dict(zip(code, zip(s['isin'], s['nse_symbol'].fillna(code))))


def bse_only(raw: pd.DataFrame, securities: pd.DataFrame, on_nse=None) -> pd.DataFrame:
    """BSE's announcements of companies that do not file on NSE, in the shape of NSE's (`symbol` is NSE's, else BSE's code, as the other
    tables have it).
    The heading of a meeting's outcome seldom says what was decided: where the company called the meeting for a buyback, the outcomes of
    the next 30 days are read as well."""
    ids = _bse_ids(securities, on_nse)
    a = raw[raw['bse_code'].astype(str).isin(ids)].copy()
    if a.empty:
        return pd.DataFrame(columns=ANN_COLUMNS)
    code = a['bse_code'].astype(str)
    a['symbol'], a['isin'] = code.map(lambda c: ids[c][1]), code.map(lambda c: ids[c][0])
    a['text'] = a['headline'].fillna('').astype(str) + ' ' + a['raw_json'].map(_more)
    sub, said = a['subcategory'].fillna('').astype(str), a['subject'].fillna('').astype(str) + ' ' + a['text']
    day = pd.to_datetime(a['broadcast_at'].astype(str).str[:10], errors='coerce')
    called = a[sub.eq('Board Meeting') & said.str.contains(coming.BUYBACK)].assign(_d=day).groupby('symbol')['_d'].agg(list).to_dict()
    after = pd.Series([any(0 <= (d - x).days <= 30 for x in called.get(c, ())) for c, d in zip(a['symbol'], day)], index=a.index)
    a.loc[after & sub.str.contains('outcome', case=False), 'text'] += ' (the meeting was called for a buyback)'
    keep = ~sub.str.contains(BSE_NO_TERMS, case=False, regex=True) & ~said.str.contains(BSE_NO_TERMS_SAID, case=False, regex=True)
    return a.loc[keep, ANN_COLUMNS].reset_index(drop=True)


def _more(raw) -> str:
    """The rest of a heading BSE cut short."""
    try:
        return str(json.loads(raw).get('MORE') or '')
    except (TypeError, ValueError, AttributeError):
        return ''


def bse_announcements(r2, today, securities, on_nse=None) -> pd.DataFrame:
    from clean_writer import read_parquet
    first = pd.Timestamp(today) - pd.Timedelta(days=coming.WINDOW_DAYS)
    parts = [read_parquet(r2, f'archive/announcements/bse/year={m.year}/month={m.month:02d}.parquet') for m in pd.period_range(first, today, freq='M')]
    codes = set(_bse_ids(securities, on_nse))   # a notice in one month, its outcome in the next: joined before they are read together
    parts = [p[p['bse_code'].astype(str).isin(codes)] for p in parts if p is not None and len(p)]
    if not parts:
        raise SystemExit('no BSE announcements in the archive for the window: nothing written')
    return bse_only(pd.concat(parts, ignore_index=True), securities, on_nse)


def todays_isin(ann: pd.DataFrame, securities: pd.DataFrame | None) -> pd.DataFrame:
    """NSE's announcement list names a company by the ISIN it had before a split (PC Jeweller, Sudarshan, Emami, 29 Dec 2026): the
    symbol's ISIN of today is the one every other table has. A symbol no longer listed keeps the filed one."""
    if securities is None or securities.empty:
        return ann
    s = securities.dropna(subset=['nse_symbol', 'isin']).drop_duplicates('nse_symbol').set_index('nse_symbol')['isin']
    return ann.assign(isin=ann['symbol'].map(s).fillna(ann['isin']))


def main() -> int:
    from announcement_sample import download, text_of
    from clean_writer import CALENDAR_KEY, get, put, put_parquet, read_parquet
    from r2_writer import r2_client
    r2, today = r2_client(), datetime.now(IST).date()
    cal = json.loads(get(r2, CALENDAR_KEY) or b'{}')
    closed = sorted(listed_holidays(cal))
    sec = read_parquet(r2, 'clean/current/securities.parquet')
    nse = announcements(r2, today)
    lists = [read_parquet(r2, f'clean/current/{t}.parquet') for t in ('actions', 'coming_actions', 'bse_actions', 'bse_coming_actions')]
    reads, table, n = run(todays_isin(nse, sec), read_parquet(r2, READS_KEY), today, download, text_of, closed=closed, lists=lists)
    reads, more, n['bse_only'] = run(bse_announcements(r2, today, sec, set(nse['symbol'].dropna())), reads, today, download, text_of, sleep=lambda _: time.sleep(BSE_PAUSE), closed=closed, minutes=BSE_MINUTES, lists=lists)
    table = both(table, more)
    n['holiday_years'] = sorted({d[:4] for d in closed})
    put_parquet(r2, READS_KEY, reads)
    put_parquet(r2, CLEAN_KEY, table)
    put(r2, f'clean/reports/coming_offers/{today}.json', json.dumps(n, indent=2, default=str).encode(), 'application/json')
    print(json.dumps(n, indent=2, default=str))
    show = table[~table['state'].isin(('over', 'dropped'))] if len(table) else table
    print(show[['symbol', 'kind', 'state', 'announced_on', 'price', 'max_price', 'floor_price', 'record_date', 'last_day_to_buy', 'read', 'reason']].to_string(index=False) if len(show) else 'no offer ahead')
    refused = [(x, k['refused']) for x, k in (('NSE', n), ('BSE', n['bse_only'])) if k['refused']]
    for x, code in refused:
        print(f'{x} refused a file ({code}): stopped asking; the rest is read on the next run')
    return 1 if refused else 0


if __name__ == '__main__':
    raise SystemExit(main())
