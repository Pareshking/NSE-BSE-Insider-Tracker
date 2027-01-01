"""The offers, dividends and meetings as the site would have shown them on each of the last 90 days, against what then happened (1 Jan 2027).

Vedanta's buyback was called over on the day it opened: the state was right on the day the code was written and nobody asked what it
said on a later one. `REPLAY` in Clean peek. Read only. Each day is rebuilt from what had been filed by its evening and no more.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pandas as pd

DAYS = 90


def _d(x):
    return pd.to_datetime(pd.Series(x).astype('string').str.slice(0, 19), errors='coerce', format='mixed').dt.normalize()


def offers(ann, reads, buybacks, qip, today, closed=()) -> pd.DataFrame:
    """One row a real offer and a wrong stretch: what it was, and what the table said."""
    from insiders_clean import coming
    told = pd.to_datetime(ann['broadcast_at'].astype(str).str[:19], errors='coerce').dt.normalize()
    read_on = pd.to_datetime(reads['broadcast_at'].astype(str).str[:19], errors='coerce').dt.normalize()
    b = buybacks[buybacks['route'].eq('tender offer') & buybacks['isin'].notna()].assign(_o=_d(buybacks['offer_open']), _c=_d(buybacks['offer_close']), _r=_d(buybacks['record_date']))
    q = qip[qip['isin'].notna() & qip['stage'].eq('listing')].assign(_o=_d(qip['bid_open_date']), _c=_d(qip['bid_close_date']))
    out = []
    for day in pd.date_range(today - pd.Timedelta(days=DAYS), today):
        x = coming.build(ann[told <= day], reads[read_on <= day], day, closed)
        bb, qq = (x[x['kind'].eq(k)] if len(x) else x for k in ('buyback', 'qip'))
        state = lambda y, i: list(y.loc[y['isin'].eq(i), 'state']) if len(y) else []  # noqa: E731,B023
        for r in b[b['_r'].notna() & (b['_r'] < day) & (b['_c'] >= day)].to_dict('records'):
            s = state(bb, r['isin'])
            if 'hand_in' not in s:
                out.append(('buyback', r['symbol'], f'record {r["_r"]:%d %b}, open {r["_o"]:%d %b} to {r["_c"]:%d %b}', day, s))
        for r in b[(b['_c'] < day) & (b['_c'] >= day - pd.Timedelta(days=60))].to_dict('records'):
            s = state(bb, r['isin'])
            if set(s) & {'coming', 'hand_in'}:
                out.append(('buyback closed', r['symbol'], f'closed {r["_c"]:%d %b}', day, s))
        for r in q[(q['_o'] < day) & (q['_c'] > day)].to_dict('records'):   # told on the evening it opens
            s = state(qq, r['isin'])
            if 'open' not in s:
                out.append(('qip', r['symbol'], f'open {r["_o"]:%d %b} to {r["_c"]:%d %b}', day, s))
        for r in q[(q['_c'] < day - pd.Timedelta(days=1)) & (q['_c'] >= day - pd.Timedelta(days=30))].to_dict('records'):
            if 'open' in state(qq, r['isin']):
                out.append(('qip closed', r['symbol'], f'closed {r["_c"]:%d %b}', day, ['open']))
    o = pd.DataFrame(out, columns=['what', 'symbol', 'truth', 'day', 'said'])
    o['said'] = o['said'].map(lambda s: ','.join(s) or 'nothing')
    seen = {'buybacks open in the window': int((b['_c'] >= today - pd.Timedelta(days=DAYS)).sum()), 'qips with bid dates': int((q['_c'] >= today - pd.Timedelta(days=DAYS)).sum()), 'qips in all': int((_d(q['allotment_date']) >= today - pd.Timedelta(days=DAYS)).sum())}
    print('tested:', seen)
    return o.groupby(['what', 'symbol', 'truth', 'said'], as_index=False).agg(first=('day', 'min'), last=('day', 'max'), days=('day', 'size')) if len(o) else o


def told_late(x: pd.DataFrame, when: str, today, label: str, filed: str | None = None) -> None:
    """Events whose row first reached us on or after the day itself, though the company had told the exchange before it."""
    x = x.assign(_w=_d(x[when]), _s=_d(x['first_seen']), _f=_d(x[filed]) if filed else pd.NaT)
    x = x[(x['_w'] >= today - pd.Timedelta(days=45)) & (x['_w'] <= today)]
    late = x[(x['_s'] >= x['_w'])]
    print(f'\n## {label}: {len(x)} in 45 days, {len(late)} first seen on the day or after it')
    if filed:
        known = late[late['_f'] < late['_w'] - pd.Timedelta(days=1)]
        print(f'   of them filed two days or more before it: {len(known)}')
        late = known
    if len(late):
        print(late.assign(_g=(late['_s'] - late['_w']).dt.days)[['symbol', '_w', '_s', '_f', '_g']].sort_values('_w', ascending=False).head(25).to_string(index=False))


def run(r2) -> int:
    import coming_offers as job
    from clean_writer import read_parquet
    today = pd.Timestamp((datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).date())
    t = lambda n: read_parquet(r2, f'clean/current/{n}.parquet')  # noqa: E731
    sec = t('securities')
    nse = job.todays_isin(job.announcements(r2, today), sec)
    reads = read_parquet(r2, job.READS_KEY)
    bse = job.bse_announcements(r2, today, sec, set(nse['symbol'].dropna()))
    o = offers(pd.concat([nse, bse], ignore_index=True), reads, t('buybacks'), t('qip'), today)
    print(f'## offers: {len(o)} wrong stretches')
    if len(o):
        print(o.to_string(index=False))
    for n in ('actions', 'bse_actions'):
        x = t(n)
        told_late(x[x['purpose'].isin(('dividend', 'split', 'bonus', 'rights'))], 'ex_date', today, n, 'broadcast_date')
    told_late(t('meetings'), 'meeting_date', today, 'meetings', 'intimation_ts')
    return 0
