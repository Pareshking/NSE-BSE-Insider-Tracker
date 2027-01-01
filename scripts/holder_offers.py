"""Rights issues and delisting offers while a holder can still act -> clean/current/holder_offers.parquet (insiders_clean/holder_offers.py).

Runs after the announcements are collected (announcement-collect.yml), or alone: python scripts/holder_offers.py. Files are asked for one at a
time with a pause; a filing read by this version is not asked for again; 401, 403 or 429 stops that exchange's reading and the run fails after
the table is written. Only the terms are kept (archive/holder_offers/reads.parquet), never the text."""
from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

from takeover_offers import IST, PAUSE, REFUSED, both_orders  # noqa: E402

from insiders_clean.calendar import listed_holidays  # noqa: E402
from insiders_clean import holder_offers as ho  # noqa: E402
from insiders_clean.coming import last_buying_day  # noqa: E402

READS_KEY = 'archive/holder_offers/reads.parquet'
CLEAN_KEY = 'clean/current/holder_offers.parquet'
MAX_TRIES = 4
MONTHS = 14
SHARED = ('event_id', 'symbol', 'isin', 'company', 'file_url', 'exchange', 'kind', 'stage')


def read_one(row: dict, download, text_of, total=None) -> dict:
    base = {k: row[k] for k in SHARED} | {'broadcast_at': str(row['broadcast_at']), 'version': ho.VERSION}
    data = download(row['file_url'])
    text, notes = text_of(data, limit=None)
    if len(text.strip()) < 300:
        return {**base, 'status': 'no_text', 'reason': 'the filing is a scan with no text we could read'}
    if any(n.startswith('pages without text') for n in notes):   # rule 8: never half a document
        return {**base, 'status': 'part', 'reason': 'some of the filing’s pages could not be read'}
    return {**base, 'status': 'ok', 'reason': None, **{k: v for k, v in ho.read(both_orders(data, text, notes), row['kind'], row['stage'], total).items() if k in ho.READ_COLUMNS}}


def run(ann: pd.DataFrame, old, today, download, text_of, totals: dict | None = None, buy_by=None, past: dict | None = None, listed: dict | None = None, sleep=time.sleep, minutes: float = 15, clock=time.monotonic) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    want = ho.wanted(ann, today, listed)
    have = {r['event_id']: r for r in old.to_dict('records')} if old is not None and len(old) else {}
    fresh = lambda r: r.get('version') == ho.VERSION or (r.get('version') == 1 and not (r.get('kind') == 'delisting' and r.get('price_is') == 'floor'))  # noqa: E731
    done = {e for e, r in have.items() if fresh(r) and (r['status'] != 'failed' or (r.get('tries') or 0) >= MAX_TRIES)}
    n = {'filings': len(want), 'offers': int(want['offer_id'].nunique()) if len(want) else 0, 'already_read': int(want['event_id'].isin(done).sum()) if len(want) else 0, 'read': 0, 'failed': 0, 'not_needed': 0, 'left_for_next_run': 0, 'refused': {}}
    of = want.groupby('offer_id')['event_id'].agg(list).to_dict() if len(want) else {}
    when = dict(zip(want['event_id'], want['broadcast_at'])) if len(want) else {}
    start, asked = clock(), 0
    for row in want[~want['event_id'].isin(done)].to_dict('records') if len(want) else []:
        if row['exchange'] in n['refused']:
            n['left_for_next_run'] += 1
            continue
        mine = [have[e] for e in of[row['offer_id']] if e in have and e in done]
        newest = max((when[r['event_id']] for r in mine if r['status'] == 'ok'), default=None)
        if newest is not None and row['broadcast_at'] <= newest and ho.enough(mine):
            n['not_needed'] += 1
            continue
        if clock() - start > minutes * 60:
            n['left_for_next_run'] += 1
            continue
        if asked:
            sleep(PAUSE.get(row['exchange'], 5.0))
        asked += 1
        try:
            have[row['event_id']] = {**read_one(row, download, text_of, (totals or {}).get(row['isin'])), 'tries': 1}
            n['read'] += 1
        except Exception as exc:  # noqa: BLE001 -- one file failing is written down, and the next is read
            code = getattr(getattr(exc, 'response', None), 'status_code', None)
            if code in REFUSED:
                n['refused'][row['exchange']] = code
                continue
            tries = int((have.get(row['event_id']) or {}).get('tries') or 0) + 1
            have[row['event_id']] = {k: row[k] for k in SHARED} | {'broadcast_at': str(row['broadcast_at']), 'version': ho.VERSION, 'status': 'failed', 'reason': f'the filing could not be downloaded or opened ({code or type(exc).__name__})', 'tries': tries}
            n['failed'] += 1
        done.add(row['event_id'])
    reads = pd.DataFrame(list(have.values())).reindex(columns=ho.READ_COLUMNS + ['tries'])
    for c in ('record_date', 'opens', 'sell_by', 'closes'):
        reads[c] = pd.to_datetime(reads[c], errors='coerce')
    for c in ho.NUMBERS:
        reads[c] = pd.to_numeric(reads[c], errors='coerce')
    table = ho.build(ann, reads, today, buy_by, past, listed)
    n['states'] = {f'{k} {s}': int(v) for (k, s), v in table.groupby(['kind', 'state']).size().items()} if len(table) else {}
    return reads, table, n


def inputs(r2, today) -> tuple:
    """(the filings, shares in all by ISIN, the last-day-to-buy rule with the exchange's holidays, the finished issues, record dates by ISIN, allotment days on the exchanges' lists)."""
    from clean_writer import CALENDAR_KEY, get, read_parquet
    from takeover_offers import announcements
    sec = read_parquet(r2, 'clean/current/securities.parquet')
    ann = announcements(r2, today, sec, ho.ABOUT, MONTHS, both=True)
    cal = json.loads(get(r2, CALENDAR_KEY) or b'{}')
    closed = sorted(listed_holidays(cal))
    totals = {}
    for t in ('bse_shareholding', 'shareholding'):
        h = read_parquet(r2, f'clean/current/{t}.parquet')
        if h is not None and {'isin', 'quarter_end', 'total_shares'} <= set(h):
            totals.update(h.sort_values('quarter_end').dropna(subset=['total_shares']).groupby('isin')['total_shares'].last().to_dict())
    past = ho.finished(read_parquet(r2, 'archive/bse_events/rights_terms/all.parquet'), sec, read_parquet(r2, 'clean/current/rights.parquet'), today)
    gone, listed = {}, {}
    for x, d in ((past, 'allotted_on'), (read_parquet(r2, 'clean/current/rights.parquet'), 'allotment_date')):
        for i, day in zip(x['isin'], pd.to_datetime(x[d], errors='coerce')) if x is not None and d in x else ():
            if pd.notna(day):
                listed.setdefault(i, []).append(day)
    for t in ('actions', 'bse_actions'):
        a = read_parquet(r2, f'clean/current/{t}.parquet')
        if a is not None and {'isin', 'purpose', 'ex_date'} <= set(a):
            for i, d in a.loc[a['purpose'].eq('rights') & a['isin'].notna(), ['isin', 'ex_date']].assign(ex_date=lambda x: pd.to_datetime(x['ex_date'], errors='coerce')).dropna().itertuples(index=False):
                gone.setdefault(i, []).append(d)
    return ann, totals, lambda day: last_buying_day(day, closed), past, gone, listed


def show(table: pd.DataFrame) -> str:
    with pd.option_context('display.width', 260, 'display.max_rows', 300):
        return table[['kind', 'symbol', 'state', 'price', 'price_is', 'pay_now', 'new', 'held', 'amount', 'record_date', 'opens', 'sell_by', 'closes', 'last_filed_on', 'reason']].to_string(index=False) if len(table) else 'none'


def main() -> int:
    from announcement_sample import download, text_of
    from clean_writer import put, put_parquet, read_parquet
    from r2_writer import r2_client
    r2, today = r2_client(), datetime.now(IST).date()
    ann, totals, buy_by, past, gone, listed = inputs(r2, today)
    reads, table, n = run(ann, read_parquet(r2, READS_KEY), today, download, text_of, totals, buy_by, gone, listed, minutes=float(os.environ.get('HOLDER_MINUTES') or 15))
    n['finished'] = len(past)
    put_parquet(r2, READS_KEY, reads)
    put_parquet(r2, CLEAN_KEY, ho.shaped(pd.concat([x for x in (table, past) if len(x)], ignore_index=True)) if len(table) or len(past) else table)
    put(r2, f'clean/reports/holder_offers/{today}.json', json.dumps(n, indent=2, default=str).encode(), 'application/json')
    print(json.dumps(n, indent=2, default=str))
    print(show(table))
    for x, code in n['refused'].items():
        print(f'{x} refused a file ({code}): stopped asking; the rest is read on the next run')
    return 1 if n['refused'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
