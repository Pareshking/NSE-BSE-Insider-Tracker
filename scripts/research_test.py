"""Run the ten-year test (docs/LONG_TEST.md) on the stored history and print counts only.

Reads research/ (scripts/research_save.py, scripts/nse_history_backfill.py --research), prices/daily/ and indices/daily/ for
2025 on, and clean/current/universe.parquet. Writes research/results/{events,summary,audit}.parquet and
artifacts/long_test.parquet (the summary, for the Evidence page), and artifacts/past_*.parquet (insiders_clean/past.py, the
history on the company pages). Asks no exchange.
"""
from __future__ import annotations

import io
import sys
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from multiprocessing import get_context
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'scripts'))
from insiders_clean import day_range, longtest as lt, past, track  # noqa: E402
from insiders_clean.calendar import Calendar  # noqa: E402
from insiders_clean.dates import parse_dates  # noqa: E402
from insiders_clean.deals import clean_deals  # noqa: E402
from insiders_clean.insider import clean_insider  # noqa: E402
from insiders_clean.missing import normalise  # noqa: E402
from insiders_clean.participants import add_participant_columns  # noqa: E402
from insiders_clean.report import Report  # noqa: E402

SHARES = r'^IN[E9]\w{4}01\w{3}$'
COLS = ['date', 'isin', 'symbol', 'series', 'open', 'high', 'low', 'close', 'prev_close', 'volume', 'value']
PARTS, WORKERS = 16, 4
T0 = time.time()
W: dict = {}       # what the cleaning workers read (forked, never copied)


def say(*a):
    print(f'[{time.time() - T0:5.0f}s]', *a, flush=True)


class Store:
    def __init__(self, client, bucket):
        self.c, self.b = client, bucket

    def keys(self, prefix):
        out, tok = [], None
        while True:
            kw = {'Bucket': self.b, 'Prefix': prefix, **({'ContinuationToken': tok} if tok else {})}
            r = self.c.list_objects_v2(**kw)
            out += [o['Key'] for o in r.get('Contents', []) if o['Key'].endswith('.parquet')]
            tok = r.get('NextContinuationToken')
            if not tok:
                return sorted(out)

    def read(self, key, columns=None):
        return pd.read_parquet(io.BytesIO(self.c.get_object(Bucket=self.b, Key=key)['Body'].read()), columns=columns)

    def many(self, prefix, columns=None, fix=lambda d: d):
        with ThreadPoolExecutor(8) as ex:
            return list(ex.map(lambda k: fix(self.read(k, columns)), self.keys(prefix)))

    def put(self, key, df, rows=None):
        buf = io.BytesIO()
        df.to_parquet(buf, index=False, compression='zstd', row_group_size=rows)
        say(f'{key}: {len(df)} rows, {buf.tell() / 1e6:.1f} MB')
        self.c.put_object(Bucket=self.b, Key=key, Body=buf.getvalue())


def load_prices(st: Store) -> tuple[pd.DataFrame, pd.DataFrame]:
    def fix(d):
        d = d[d['isin'].astype(str).str.match(SHARES)].copy()
        d['date'] = pd.to_datetime(d['date'])
        for c in ('open', 'high', 'low', 'close', 'prev_close', 'volume', 'value'):
            d[c] = pd.to_numeric(d[c], errors='coerce')
        return d
    nse = pd.concat(st.many('research/nse/prices/', COLS, fix) + st.many('prices/daily/nse/', COLS, fix), ignore_index=True)
    nse['exchange'] = 'NSE'
    here = pd.MultiIndex.from_arrays([lt.line_of(nse['isin']), nse['date']]).unique()
    lines = set(here.get_level_values(0))

    def gaps(d):   # BSE only for a company that has been on NSE, on a day it did not trade there
        d = fix(d)
        k = lt.line_of(d['isin'])
        d, k = d[k.isin(lines)], k[k.isin(lines)]
        return d[~pd.MultiIndex.from_arrays([k, d['date']]).isin(here)]
    bse = pd.concat(st.many('research/bse/prices/', COLS, gaps) + st.many('prices/daily/bse/', COLS, gaps), ignore_index=True)
    return nse, bse.assign(exchange='BSE')


def _clean_part(raw):
    rep = Report('2026-12-26')
    out = clean_insider(raw, W['master'], W['cal'], rep, '2026-12-26', price_ranges=W['ranges'], market_cap_daily=W['caps'],
                        drop_held=True)
    return out, {k: v.get('count', v) if isinstance(v, dict) else v
                 for k, v in rep.table('insider_trades').get('removed', {}).items()}


def clean_filings(st: Store, find, panel, names, px) -> pd.DataFrame:
    raw = pd.concat(st.many('research/nse/insider_trading/'), ignore_index=True)
    raw = normalise(raw).assign(exchange='nse', category='insider_trading')
    day = pd.to_datetime(parse_dates(raw['acqtoDt']), errors='coerce')
    ask = pd.DataFrame({'s': raw['canonical_symbol'], 'd': day}).drop_duplicates()
    got = {(s, d): find(s, d) for s, d in zip(ask['s'], ask['d'])}
    line = pd.Series([got.get((s, d)) for s, d in zip(raw['canonical_symbol'], day)], index=raw.index)
    say(f'filings {len(raw)}; company found for {int(line.notna().sum())}; not found {int(line.isna().sum())} '
        f'(symbols {raw.loc[line.isna(), "canonical_symbol"].nunique()}, no trade date {int(day.isna().sum())})')
    W['caps'] = lt.market_caps(line, day, raw['beforeSharesNo'], raw['history_befAcqSharesPer'], panel)
    say(f'market cap on the day for {len(W["caps"])} company-days')
    raw = raw[line.notna()].assign(canonical_symbol=line[line.notna()], canonical_isin=None)
    W['ranges'] = day_range.day_ranges(px)
    W['master'] = lt.LineMaster(names)
    W['cal'] = Calendar([d.date() for d in panel.sessions], confirmed_through=panel.sessions[-1].date())
    part = raw['canonical_symbol'].map(lambda x: zlib.crc32(x.encode()) % PARTS)      # one company's filings stay together
    jobs = [g.reset_index(drop=True) for _, g in raw.groupby(part)]
    del raw
    with get_context('fork').Pool(WORKERS) as pool:
        res = pool.map(_clean_part, jobs, chunksize=1)
    removed: dict = {}
    for _, r in res:
        for k, v in r.items():
            removed[k] = removed.get(k, 0) + (v if isinstance(v, (int, float)) else len(v))
    t = pd.concat([r[0] for r in res if len(r[0])], ignore_index=True)
    say(f'clean filings {len(t)}; market trades {int(t["is_market"].sum())}; removed {dict(sorted(removed.items(), key=lambda x: -x[1]))}')
    return t.assign(market_cap=t['market_cap_at_trade'].where(t['market_cap_basis'].ne('none')))


def clean_all_deals(st: Store, find, names) -> pd.DataFrame:
    parts = []
    for cat in ('bulk_deals', 'block_deals'):
        parts += [normalise(d).assign(exchange='nse', category=cat) for d in st.many(f'research/nse/{cat}/')]
    raw = pd.concat(parts, ignore_index=True)
    day = pd.to_datetime(parse_dates(raw['BD_DT_DATE']), errors='coerce')
    ask = pd.DataFrame({'s': raw['canonical_symbol'], 'd': day}).drop_duplicates()
    got = {(s, d): find(s, d) for s, d in zip(ask['s'], ask['d'])}
    line = pd.Series([got.get((s, d)) for s, d in zip(raw['canonical_symbol'], day)], index=raw.index)
    say(f'deals {len(raw)}; company found for {int(line.notna().sum())}')
    raw = raw[line.notna()].assign(canonical_symbol=line[line.notna()], canonical_isin=None).reset_index(drop=True)
    rep = Report('2026-12-26')
    d = add_participant_columns(clean_deals(raw, lt.LineMaster(names), rep, '2026-12-26'))
    say(f'clean deals {len(d)}; market maker legs {int(d["client_is_market_maker"].sum())}; '
        f'by type {d["client_type"].value_counts().to_dict()}')
    return d


def show(df, cols, title):
    say(title)
    with pd.option_context('display.width', 250, 'display.max_rows', 500, 'display.max_columns', 30, 'display.max_colwidth', 60):
        print(df[cols].round(1).to_string(index=False), flush=True)


def run(st: Store) -> pd.DataFrame:
    nse, bse = load_prices(st)
    say(f'prices: NSE {len(nse)} rows, BSE filling {len(bse)}')
    find = lt.symbol_lines(nse)
    names = nse.assign(line=lt.line_of(nse['isin'])).drop_duplicates('line', keep='last').set_index('line')['symbol'].to_dict()
    acts = pd.concat(st.many('research/nse/actions/'), ignore_index=True)
    px = lt.one_series(nse, bse)
    del nse, bse
    px, f = lt.adjusted(px, acts)
    say(f'adjustments applied: {f.loc[f["kind"].isin(["split_bonus", "demerger"]), ["kind", "kind_basis"]].value_counts().to_dict()}; '
        f'large resets not applied: {f.loc[f["kind"].eq("other_large"), "kind_basis"].value_counts().to_dict()}')
    jump = px.groupby('isin')['adj'].pct_change()
    big = px[(jump.abs() > 0.4) & px['date'].diff().dt.days.between(0, 10)]
    say(f'one-day moves over 40% left after adjusting: up {int((jump[big.index] > 0).sum())}, down {int((jump[big.index] < 0).sum())}, '
        f'by year {big["date"].dt.year.value_counts().sort_index().to_dict()}')
    panel = lt.Panel(px)
    alive = panel.last >= len(panel.sessions) - 60
    say(f'{len(panel.sessions)} sessions {panel.sessions[0]:%d %b %Y} to {panel.sessions[-1]:%d %b %Y}; sessions a year '
        f'{pd.Series(panel.sessions.year).value_counts().sort_index().to_dict()}; companies {len(panel.lines)}, trading now {int(alive.sum())}')
    say('buyable companies at each year end: ' + str({int(y): int(panel.ok[np.flatnonzero(panel.sessions.year == y)[-1]].sum())
                                                       for y in sorted(set(panel.sessions.year))}))
    t = clean_filings(st, find, panel, names, px)
    close = pd.DataFrame(panel.exact, index=panel.sessions, columns=panel.lines)
    ins = track.events(t, None, close)
    say(f'insider events {ins["signal"].value_counts().to_dict()}')
    deals = clean_all_deals(st, find, names)
    who = t[['isin', 'person_id']].assign(seen=pd.to_datetime(t['broadcast_date'])).dropna()
    d = lt.deal_events(deals, who, panel.sessions)
    say(f'deals by an outside client: {len(d)} client-days, types {d["type"].value_counts().to_dict()}')
    # the company pages' history first: what happened, whatever the test below says (row groups small, read by company)
    st.put(past.KEYS['moves'], past.moves(t, d, panel), rows=5000)
    st.put(past.KEYS['years'], past.years(t), rows=10000)
    st.put(past.KEYS['prices'], past.prices(panel), rows=20000)
    ev = lt.space(pd.concat([ins[['isin', 'day', 'signal', 'value']], lt.by_type(d), lt.by_record(d, panel), lt.random_picks(panel)], ignore_index=True),
                  panel.sessions)
    m = lt.measure(ev, panel)
    say('events not bought, by reason:')
    print(pd.crosstab(m['signal'], m['why']).to_string(), flush=True)
    s = lt.summary(m, panel)
    s['verdict'] = s['signal'].map({k: lt.verdict(s, k) for k in s['signal'].unique()})
    s['through'] = panel.sessions[-1]
    parts = ['all', 'early', 'late']
    c = ['label', 'part', 'cases', 'companies', 'mean', 'low', 'high', 'median', 'beat', 'mean_same_move', 'mean_return', 'stopped',
         'mean_if_stopped_lost_all', 'verdict']
    show(s[s['part'].isin(parts) & s['horizon'].eq(lt.DECIDES)], c, 'SIX MONTHS, against peers, after costs')
    show(s[s['part'].eq('all')], ['label', 'horizon', 'cases', 'mean', 'low', 'high', 'median', 'beat', 'mean_same_move'], 'EVERY HORIZON')
    y = s[~s['part'].isin(parts) & s['horizon'].eq(lt.DECIDES)].pivot(index='label', columns='part', values='mean').reset_index()
    show(y, list(y.columns), 'SIX MONTHS BY YEAR, average against peers')
    ix = pd.concat(st.many('research/nse/indices/', ['date', 'symbol', 'close']) + st.many('indices/daily/nse/', ['date', 'symbol', 'close']),
                   ignore_index=True)
    ix['date'] = pd.to_datetime(ix['date'])
    nifty = ix[ix['symbol'].str.lower() == 'nifty 500'].drop_duplicates('date').set_index('date')['close'].sort_index()
    say(f'Nifty 500 closes {len(nifty)}; sessions without one {int((~panel.sessions.isin(nifty.index)).sum())}')
    uni = st.read('clean/current/universe.parquet')
    today = set(lt.line_of(uni.loc[uni['in_universe'].astype(bool), 'isin']))
    a = lt.audit(ev, panel, nifty, today)
    show(a, list(a.columns), 'THE SITE\'S METHOD AND EACH CORRECTION (six months, no costs)')
    st.put('research/results/events.parquet', m.drop(columns=['p']))
    st.put('research/results/summary.parquet', s)
    st.put('research/results/audit.parquet', a)
    st.put('artifacts/long_test.parquet', s)
    say('written')
    return s


if __name__ == '__main__':
    import r2_writer
    run(Store(r2_writer.r2_client(), r2_writer.BUCKET))
