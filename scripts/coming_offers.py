"""Announced offers that have not run yet -> clean/current/coming_offers.parquet (insiders_clean/coming.py).

Runs after the NSE announcements are collected (announcement-collect.yml), or alone:

    python scripts/coming_offers.py

Reads the window's buyback and QIP filings from NSE's archive, one at a time with a pause. A filing already read by this
version is not asked for again; one that failed is tried on the next runs, up to 5 times. A refusal (401, 403, 429) stops
the reading at once and the run fails, after the table is written from what is read so far. Only the terms are kept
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

from insiders_clean import coming  # noqa: E402

IST = timezone(timedelta(hours=5, minutes=30))
READS_KEY = 'archive/coming_offers/reads.parquet'
CLEAN_KEY = 'clean/current/coming_offers.parquet'
MAX_TRIES = 5
PAUSE = 2.0
REFUSED = (401, 403, 429)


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


def run(ann: pd.DataFrame, old: pd.DataFrame | None, today, download, text_of, sleep=time.sleep, closed=()) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """(every reading, the table, the counts)."""
    want = coming.wanted(ann, today)
    have = {r['event_id']: r for r in old.to_dict('records')} if old is not None and len(old) else {}
    done = {e for e, r in have.items() if r.get('version') == coming.VERSION and (r['status'] != 'failed' or (r.get('tries') or 0) >= MAX_TRIES)}
    todo = want[~want['event_id'].isin(done)]
    n = {'filings': len(want), 'already_read': len(want) - len(todo), 'read': 0, 'failed': 0, 'refused': None}
    for k, row in enumerate(todo.to_dict('records')):
        if k:
            sleep(PAUSE)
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
    reads = pd.DataFrame(list(have.values())).reindex(columns=coming.READ_COLUMNS + ['tries'])
    for c in ('record_date', 'event_date'):
        reads[c] = pd.to_datetime(reads[c], errors='coerce')
    for c in ('price', 'max_price', 'shares', 'amount', 'pct_of_company', 'floor_price', 'max_discount', 'issue_price'):
        reads[c] = pd.to_numeric(reads[c], errors='coerce')
    for c in ('needs_holders_vote', 'owners_take_part'):
        reads[c] = reads[c].astype('boolean')
    table = coming.build(ann, reads, today, closed)
    n['offers'] = table['state'].value_counts().to_dict() if len(table) else {}
    return reads, table, n


def announcements(r2, today) -> pd.DataFrame:
    from clean_writer import read_parquet
    first = pd.Timestamp(today) - pd.Timedelta(days=coming.WINDOW_DAYS)
    parts = [read_parquet(r2, f'archive/announcements/nse/year={m.year}/month={m.month:02d}.parquet') for m in pd.period_range(first, today, freq='M')]
    cols = ['event_id', 'symbol', 'isin', 'company', 'subject', 'text', 'file_url', 'broadcast_at']
    parts = [p[cols] for p in parts if p is not None and len(p)]
    if not parts:
        raise SystemExit('no NSE announcements in the archive for the window: nothing written')
    return pd.concat(parts, ignore_index=True)


def main() -> int:
    from announcement_sample import download, text_of
    from clean_writer import CALENDAR_KEY, get, put, put_parquet, read_parquet
    from r2_writer import r2_client
    r2, today = r2_client(), datetime.now(IST).date()
    cal = json.loads(get(r2, CALENDAR_KEY) or b'{}')
    closed = [d for year in (cal.get('holidays') or {}).values() for d in year]
    reads, table, n = run(announcements(r2, today), read_parquet(r2, READS_KEY), today, download, text_of, closed=closed)
    n['holiday_years'] = sorted(cal.get('holidays') or {})
    put_parquet(r2, READS_KEY, reads)
    put_parquet(r2, CLEAN_KEY, table)
    put(r2, f'clean/reports/coming_offers/{today}.json', json.dumps(n, indent=2, default=str).encode(), 'application/json')
    print(json.dumps(n, indent=2, default=str))
    show = table[~table['state'].isin(('over', 'dropped'))] if len(table) else table
    print(show[['symbol', 'kind', 'state', 'announced_on', 'price', 'max_price', 'floor_price', 'record_date', 'last_day_to_buy', 'read', 'reason']].to_string(index=False) if len(show) else 'no offer ahead')
    if n['refused']:
        print(f'NSE refused a file ({n["refused"]}): stopped asking; the rest is read on the next run')
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
