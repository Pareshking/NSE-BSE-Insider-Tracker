"""BSE's data service for the depositories' own trade reports (sddsastPM), nightly with the SAST stream of
collectors.bse.events. What the rows are and how they are cleaned: insiders_clean/depository.py.

One call gives every company's trades between two trade dates: Flag 0 = promoters, 1 = everyone else holding 5% and more
(checked 27 Dec 2026: 64,041 and 2,10,682 rows from 2018 on; a month of both is 5,000 to 15,000 rows, one to four seconds).
The first run reads from the start of the product window, then each night the last DAYS days, and on Fridays the last
RECHECK: 99 in 100 rows are out within 16 days of the trade, the slowest seen took 73.

archive/bse_events/depository/year=YYYY.parquet -> clean/current/depository_trades.parquet (every trade once).
"""
from __future__ import annotations

from datetime import date, timedelta

import pandas as pd

from insiders_clean import depository, sast

PREFIX = 'archive/bse_events/depository/'
TABLE = 'clean/current/depository_trades.parquet'
SINCE = date(2025, 10, 8)
DAYS, RECHECK, RECHECK_ON = 21, 80, 4   # Friday: the nightly run is Monday to Friday


def _months(a: date, b: date):
    while a <= b:
        end = min(date(a.year + (a.month == 12), a.month % 12 + 1, 1) - timedelta(days=1), b)
        yield a, end
        a = end + timedelta(days=1)


def whole(store) -> pd.DataFrame | None:
    keys = sorted(k for k in store.cw.list_keys(store.r2, PREFIX) if k.endswith('.parquet'))
    frames = [f for f in (store.cw.read_parquet(store.r2, k) for k in keys) if f is not None and not f.empty]
    return pd.concat(frames, ignore_index=True) if frames else None


def update(store, bse, today: date, master, stats: dict, ask: bool = True, start: date | None = None, promoters: set | None = None) -> pd.DataFrame:
    """The clean trades table, after asking BSE for the days due (`ask` False: the archive as it stands)."""
    arch = whole(store)
    if arch is not None:    # rows kept under BSE's own numbers until 28 Dec 2026
        arch = depository.once(arch.assign(event_id=depository.event_ids(arch)))
    if ask:
        since = start or (SINCE if arch is None else today - timedelta(days=RECHECK if today.weekday() == RECHECK_ON else DAYS))
        new = []
        for a, b in _months(max(since, SINCE), today):
            for flag in ('0', '1'):
                rows = bse.depository_trades(flag, a, b)
                stats['rows_sent'] = stats.get('rows_sent', 0) + len(rows)
                if not rows:
                    stats.setdefault('empty', []).append(f'{flag}:{a}..{b}')
                new.append(depository.parse(rows))
        new = [f for f in new if not f.empty]
        if new:
            fresh = pd.concat(new, ignore_index=True)
            sent, fresh = len(fresh), depository.once(fresh)
            stats['sent_twice'] = sent - len(fresh)
            stats['new'] = int((~fresh['event_id'].isin(set() if arch is None else set(arch['event_id']))).sum())
            arch = fresh if arch is None else depository.once(pd.concat([arch, fresh], ignore_index=True))
            for y in sorted(fresh['trade_date'].dropna().dt.year.unique()):
                store.cw.put_parquet(store.r2, f'{PREFIX}year={y}.parquet', arch[arch['trade_date'].dt.year == y].reset_index(drop=True))
    table, stats['clean'] = depository.clean(arch, master, pd.Timestamp(SINCE))
    if not table.empty:
        stats['promoters_named_elsewhere'] = sast.mark_promoters(table, promoters or set(), 'holder_id', 'holder_name')
        store.cw.put_parquet(store.r2, TABLE, table)
    return table
