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
from insiders_clean import adjust, day_range, frameworks as fw, longtest as lt, past, portfolio_test as pt, track  # noqa: E402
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


def load_actions(st: Store) -> pd.DataFrame:
    """NSE's corporate actions, and BSE's for what NSE does not list: a company on BSE alone at the time. A BSE row is left out
    when NSE has the same kind of action for the company within 15 days, so no split is applied twice."""
    nse = pd.concat(st.many('research/nse/actions/'), ignore_index=True)
    nse = with_live_actions(nse, *(st.read(f'clean/current/{t}.parquet') for t in ('actions', 'bse_actions')))
    more = st.many('research/bse/actions/')
    if not more:
        return nse
    s = st.read('clean/current/securities.parquet', ['isin', 'bse_code']).dropna()
    code = {}
    if st.keys('research/early/bse/scrips.parquet'):       # delisted and suspended companies too
        g = st.read('research/early/bse/scrips.parquet')
        code = dict(zip(g['SCRIP_CD'].astype(str).str.replace(r'\.0$', '', regex=True), g['ISIN_NUMBER'].str.strip()))
    code.update(zip(s['bse_code'].astype(str).str.replace(r'\.0$', '', regex=True), s['isin']))
    b = pd.concat(more, ignore_index=True)
    b['isin'] = b['bse_code'].astype(str).map(code)
    b = b[b['isin'].astype(str).str.match(SHARES)]
    return with_bse_actions(nse, b)


def with_live_actions(old: pd.DataFrame, *live) -> pd.DataFrame:
    """The nightly tables' splits, bonuses, rights and dividends that the yearly files lack: SME companies' splits, those listed after the
    files were saved, and ratios put right since (Sahana System 31 Jul 2026, Anlon 2 Nov 2026; data panel, 28 Dec 2026)."""
    k = lambda d: pd.DataFrame({'line': lt.line_of(d['isin']), 'purpose': d['purpose'], 'ex': pd.to_datetime(d['ex_date'], errors='coerce')})  # noqa: E731
    for t in live:
        if t is None or t.empty:
            continue
        b = t[t['purpose'].isin(['split', 'bonus', 'rights', 'dividend']) & t['isin'].notna()].reset_index(drop=True)
        near = k(b).assign(i=b.index).merge(k(old).dropna(), on=['line', 'purpose'], suffixes=('', '_n'))
        held = set(near.loc[(near['ex'] - near['ex_n']).abs().dt.days.le(15), 'i'])
        add = b[~b.index.isin(held)]
        say(f'corporate actions: {len(add)} from the nightly tables that the yearly files lack ({add["purpose"].value_counts().to_dict()})')
        old = pd.concat([old, add.reindex(columns=list(dict.fromkeys([*old.columns, *add.columns])))], ignore_index=True)
    return old


def with_bse_actions(nse: pd.DataFrame, bse: pd.DataFrame) -> pd.DataFrame:
    b = bse[bse['purpose'].isin(['split', 'bonus', 'rights', 'dividend']) & bse['isin'].notna()].reset_index(drop=True)
    k = lambda d: pd.DataFrame({'line': lt.line_of(d['isin']), 'purpose': d['purpose'], 'ex': pd.to_datetime(d['ex_date'], errors='coerce')})  # noqa: E731
    near = k(b).assign(i=b.index).merge(k(nse).dropna(), on=['line', 'purpose'], suffixes=('', '_n'))
    held = set(near.loc[(near['ex'] - near['ex_n']).abs().dt.days.le(15), 'i'])
    add = b[~b.index.isin(held)]
    say(f'corporate actions: NSE {len(nse)}; from BSE {len(add)} it does not list ({add["purpose"].value_counts().to_dict()})')
    return pd.concat([nse, add], ignore_index=True)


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
    W['units'] = fw.shares_in_issue(line, day, raw['beforeSharesNo'], raw['history_befAcqSharesPer'], panel)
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


def clean_all_deals(st: Store, find, names, at: str = 'research/nse/') -> pd.DataFrame:
    parts = []
    for cat in ('bulk_deals', 'block_deals'):
        parts += [normalise(d).assign(exchange='nse', category=cat) for d in st.many(f'{at}{cat}/')]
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


def without_jumps(px: pd.DataFrame, jump: pd.Series) -> pd.DataFrame:
    """px with every one-day move of over 40% taken out of the line, up and down alike, for cases and peers."""
    later = jump.where(jump.notna(), 0).add(1)[::-1].groupby(px['isin'][::-1]).cumprod()[::-1]
    after = later / jump.where(jump.notna(), 0).add(1)      # the jumps after this session, not its own
    return px.assign(adj=px['adj'] * after)


def checks(ev, m, panel, px, close) -> None:
    """Could the result be something else? Asked after the first result was seen (26 Dec 2026), so none of it changes a
    verdict: jumps the adjustment may have missed, strength near the high without any insider, and a few large winners."""
    h = lt.DECIDES
    j = px.groupby('isin')['adj'].pct_change()
    near = px.groupby('isin')['date'].diff().dt.days.between(0, 10)
    jump = j.where((j.abs() > 0.4) & near)
    prev = px.groupby('isin')['close'].shift()
    x = px.assign(jump=jump, prev=prev, reset=(px['prev_close'] / prev - 1).abs() > 0.1)[jump.notna()].copy()
    r, c = panel.sessions.searchsorted(x['date']), panel.lines.get_indexer(x['isin'])
    x['buyable'] = np.array([panel.ok[min(a, len(panel.sessions) - 1), b] for a, b in zip(r, c)], dtype=bool)
    say(f'jumps over 40%: {len(x)}; in buyable shares {int(x["buyable"].sum())}; of those the exchange reset the base price on '
        f'{int((x["buyable"] & x["reset"]).sum())}; price under Rs 5 {int((x["close"] < 5).sum())}')
    show(x[x['buyable']].sort_values('value', ascending=False).head(25), ['date', 'symbol', 'prev', 'prev_close', 'close', 'jump', 'reset'],
         'THE LARGEST OF THEM')
    calm = lt.Panel(without_jumps(px, jump))
    hi = close.rolling(250, min_periods=120).max().to_numpy()
    with np.errstate(invalid='ignore', divide='ignore'):
        off = panel.close / hi - 1
    rng, picks = np.random.default_rng(5), []
    for name, ok in (('any_near_high', panel.ok & (off >= -0.05)), ('any_far_below', panel.ok & (off <= -0.30))):
        a, b = np.nonzero(ok)
        i = rng.integers(0, len(a), 5000)
        picks.append(pd.DataFrame({'isin': panel.lines[b[i]], 'day': panel.sessions[a[i]], 'value': np.nan, 'signal': name}))
    nh = ev[ev['signal'] == 'promoter_buy_near_high'][['isin', 'day']].assign(_n=True)
    plain = ev[ev['signal'] == 'promoter_buy'].merge(nh, on=['isin', 'day'], how='left')
    plain = plain[plain['_n'].isna()].drop(columns='_n').assign(signal='promoter_buy_not_near_high')
    more = lt.space(pd.concat([*picks, plain], ignore_index=True), panel.sessions)
    both = {'as measured': pd.concat([m, lt.measure(more, panel)], ignore_index=True),
            'jumps taken out': lt.measure(pd.concat([ev, more], ignore_index=True), calm)}
    out = []
    for way, d in both.items():
        s = lt.summary(d, panel if way == 'as measured' else calm)
        out.append(s[s['part'].isin(['all', 'early', 'late']) & s['horizon'].eq(h)].assign(way=way))
    s = pd.concat(out)
    show(s.pivot_table(index='signal', columns=['way', 'part'], values='mean').round(1).reset_index().set_axis(
        ['signal'] + [f'{a[:4]} {b}' for a, b in s.pivot_table(index='signal', columns=['way', 'part'], values='mean').columns], axis=1),
        ['signal', 'as m all', 'as m early', 'as m late', 'jump all', 'jump early', 'jump late'], 'SIX MONTHS WITH THE JUMPS TAKEN OUT')
    rows = []
    for sig, g in both['as measured'].groupby('signal'):
        v = g[f'gross_{h}'].dropna().to_numpy() - (0 if sig in lt.SALES else lt.COST_PCT)
        if len(v) < 100:
            continue
        top = np.sort(v)[::-1][:max(1, len(v) // 20)]
        draw = rng.choice(v, size=(4000, 25)).mean(1)
        rows.append({'signal': sig, 'cases': len(v), 'mean': v.mean(), 'without_best_5pct': np.sort(v)[:-len(top)].mean(), 'lost_over_20': (v < -20).mean() * 100,
                     'won_over_50': (v > 50).mean() * 100, 'baskets_of_25_ahead': (draw > 0).mean() * 100})
    show(pd.DataFrame(rows), ['signal', 'cases', 'mean', 'without_best_5pct', 'lost_over_20', 'won_over_50', 'baskets_of_25_ahead'],
         'HOW MUCH RESTS ON THE WINNERS (percent of cases; baskets drawn at random from the ten years)')


def splits(st: Store) -> None:
    """Read only (`--splits`): the filed splits and bonuses whose ratio is not read, and what is filed around each one-day
    move of over 40% that is left after adjusting."""
    nse, bse = load_prices(st)
    names = nse.assign(line=lt.line_of(nse['isin'])).drop_duplicates('line', keep='last').set_index('line')['symbol'].to_dict()
    acts = load_actions(st)
    px, _ = lt.adjusted(lt.one_series(nse, bse), acts)
    a = acts.assign(line=lt.line_of(acts['isin']), ex_date=pd.to_datetime(acts['ex_date'], errors='coerce'))
    low = a['subject'].astype(str).str.lower()
    said = low.str.contains(r'bonus|split|sub-?division|consolidat') & ~low.str.contains('debenture')
    e = adjust.expected_factors(a.assign(isin=a['line'])).set_index(['isin', 'ex_date'])['expected']
    a['expected'] = [e.get((x, y), np.nan) for x, y in zip(a['line'], a['ex_date'])]
    both = low.str.contains('bonus') & low.str.contains('split|sub-?division')
    pd.set_option('display.max_colwidth', 110)
    say(f'filed splits and bonuses {int(said.sum())}; no ratio read {int((said & a["expected"].isna()).sum())}; both in one line {int((said & both).sum())}')
    show(a[said & (a['expected'].isna() | both)].sort_values('ex_date'), ['symbol', 'ex_date', 'expected', 'subject'], 'NOT READ, OR BOTH')
    px = px.sort_values(['isin', 'date'])
    j, near = px.groupby('isin')['adj'].pct_change(), px.groupby('isin')['date'].diff().dt.days.between(0, 10)
    x = px.assign(jump=j, prev=px.groupby('isin')['close'].shift())[(j.abs() > 0.4) & near & (px['close'] > 5)].copy()
    k = a[['line', 'ex_date', 'subject', 'expected']].dropna(subset=['ex_date'])
    by = dict(tuple(k.groupby('line')))
    def filed(r):
        q = by.get(r.isin)
        q = q[(q['ex_date'] - r.date).abs().dt.days <= 12] if q is not None else []
        return ' | '.join(f'{u.ex_date:%d%b} {str(u.subject)[:60]} ({u.expected:.3g})' for u in q.itertuples()) if len(q) else ''
    x['filed'] = [filed(r) for r in x.itertuples()]
    x['name'], x['move'] = x['isin'].map(names), x['close'] / x['prev']
    say(f'moves over 40% at Rs 5 or more: {len(x)}, with something filed near {int(x["filed"].ne("").sum())}')
    show(x[x['filed'].ne('')], ['date', 'name', 'prev', 'close', 'move', 'filed'], 'WITH SOMETHING FILED NEAR')
    show(x[x['filed'].eq('')].sort_values('value', ascending=False).head(60), ['date', 'name', 'isin', 'prev', 'prev_close', 'close', 'move'], 'WITH NOTHING FILED')


THEIRS = 'https://github.com/Pareshking/Paresh/releases/download/data-latest/nse_long_close.parquet'


def against(st: Store) -> None:
    """Read only (`--against`): our adjusted closes beside the owner's other project's (Pareshking/Paresh, nse_long_close: every stock
    an index has listed, from 2008, adjusted there for splits, bonuses, demergers, rights and dividends of 10%+). Each session where
    the two moves differ by more than 5% is a factor one of us has and the other has not."""
    import urllib.request
    b = pd.read_parquet(io.BytesIO(urllib.request.urlopen(THEIRS, timeout=120).read()))
    nse, bse = load_prices(st)
    names = nse.assign(line=lt.line_of(nse['isin'])).drop_duplicates('line', keep='last').set_index('line')['symbol']
    acts = load_actions(st)
    px, f = lt.adjusted(lt.one_series(nse, bse), acts)
    kinds = f.dropna(subset=['factor']).set_index(['isin', 'date'])[['kind', 'kind_basis', 'factor']]
    a = acts.assign(line=lt.line_of(acts['isin']), ex_date=pd.to_datetime(acts['ex_date'], errors='coerce')).dropna(subset=['ex_date'])
    filed = {k: g for k, g in a.groupby('line')}
    out, both, days = [], 0, 0
    for line, g in px.groupby('isin', sort=False):
        s = names.get(line)
        if s not in b:
            continue
        m = g.set_index('date')[['adj', 'close']].join(b[s].rename('b'), how='inner').dropna()
        if len(m) < 2:
            continue
        both, days = both + 1, days + len(m)
        r = (m['adj'] / m['adj'].shift()) / (m['b'] / m['b'].shift())
        for d in r.index[(np.log(r).abs() > np.log(1.05)).to_numpy()]:
            k = m.index.get_loc(d)
            q = filed.get(line)
            q = q[(q['ex_date'] - d).abs().dt.days <= 7] if q is not None else []
            kk = kinds.loc[(line, d)] if (line, d) in kinds.index else None
            out.append({'line': line, 'symbol': s, 'date': d, 'before': m['close'].iloc[k - 1], 'close': m['close'].iloc[k],
                        'ours': m['adj'].iloc[k] / m['adj'].iloc[k - 1], 'theirs': m['b'].iloc[k] / m['b'].iloc[k - 1],
                        'we_did': '' if kk is None or kk['kind'] == 'none' else f'{kk["kind"]}/{kk["kind_basis"]}/{kk["factor"]:.3f}',
                        'filed': ' | '.join(str(x)[:70] for x in q['subject']) if len(q) else ''})
    x = pd.DataFrame(out).sort_values(['date', 'symbol'])
    h = nse[nse['symbol'].eq('HATSUN') & nse['date'].between('2018-07-18', '2018-08-02')]
    show(h.sort_values('date'), ['date', 'isin', 'series', 'prev_close', 'close', 'value'], 'HATSUN AS PRINTED')
    say(f'compared {both} shares of {len(b.columns)}, {days} sessions: {len(x)} moves differ by over 5%, in {x["symbol"].nunique()} shares')
    print('CSV\n' + x.round(4).to_csv(index=False, sep='~') + 'END', flush=True)


def signal_only(ins, panel, close, st: Store, sme: dict, big=None) -> None:
    """docs/PORTFOLIO_TEST.md, "Insider buying alone": no rule about the price. Reads only. `big`: sessions x lines, large enough."""
    if big is not None:
        say('ONLY COMPANIES WORTH RS 500 CR OR MORE ON THE DAY')
    ix = pd.concat(st.many('research/nse/indices/', ['date', 'symbol', 'close']) + st.many('indices/daily/nse/', ['date', 'symbol', 'close']), ignore_index=True)
    ix['date'] = pd.to_datetime(ix['date'])
    level = lambda name: ix[ix['symbol'].str.lower() == name].drop_duplicates('date').set_index('date')['close'].sort_index().reindex(panel.sessions).ffill()  # noqa: E731
    start = int(panel.sessions.searchsorted(pd.Timestamp('2020-01-01')))
    t = st.read('clean/current/insider_trades.parquet')
    now = track.events(t.assign(isin=lt.line_of(t['isin'])), None, close)
    c = ['isin', 'day', 'signal', 'value']
    ev = pd.concat([ins.loc[ins['day'] < NEW_FROM, c], now.loc[now['day'] >= NEW_FROM, c]], ignore_index=True)
    ev = lt.space(ev[ev['isin'].isin(panel.lines) & ev['signal'].isin([*pt.ANY_BUY, *pt.KINDS, *track.SALES])], panel.sessions)
    m = lt.measure(ev[~ev['signal'].isin(track.SALES)].reset_index(drop=True), panel)
    out = ev[ev['signal'].isin(track.SALES)]
    sold = set(zip(panel.sessions.searchsorted(out['day'], side='right').tolist(), [panel.col[i] for i in out['isin']]))

    def pick(kinds, strong_first=False):      # main board only: SME lots are beyond Rs 1 lakh a name
        e = pt.entries(m, panel, kinds, strong_first)
        return e[[panel.sessions[p] > sme.get(panel.lines[k], pd.Timestamp(0)) and (big is None or big[p, k]) for p, k in zip(e['p'], e['c'])]].reset_index(drop=True)
    e = pick(pt.ANY_BUY)
    since = e[e['p'] >= start]
    say(f'buys since 2020: {since["signal"].value_counts().to_dict()}; companies {since["c"].nunique()}; sales made public {len(sold)}')
    go = lambda x, **k: pt.simulate(x, panel.close, panel.sessions, start, **k)  # noqa: E731
    main = go(e)
    runs = {'THE ANSWER: any insider buy, 25 slots, 6 months': main, 'every buy held, no slots': pt.follow_all(e, panel.close, panel.sessions, start),
            'sold when insiders sell, else kept': go(e, hold=10 ** 6, sold=sold), 'six months, or when insiders sell': go(e, sold=sold),
            '20 slots': go(e, slots=20), '30 slots': go(e, slots=30), '50 slots': go(e, slots=50), '12 months': go(e, hold=252), 'after tax': go(e, tax=True)}
    for k in pt.ANY_BUY:
        runs[f'only: {track.SIGNALS[k]}'] = go(pick((k,)))
        runs[f'only, every buy, no slots: {k}'] = pt.follow_all(pick((k,)), panel.close, panel.sessions, start)
    runs['for comparison: near-high and cluster (the last test)'] = go(pick(pt.KINDS, True))
    rows = [{'portfolio': k, **pt.stats(r['eq']), 'held': r['held'].mean(), **({'trades': len(r['trades']), 'won': (r['trades']['ret'] > 0).mean() * 100,
             'middle_trade': r['trades']['ret'].median() * 100, 'average_trade': r['trades']['ret'].mean() * 100, 'no_slot': r['no_slot']} if 'trades' in r else {})}
            for k, r in runs.items()]
    index = {k: level(k.lower()).iloc[start:].dropna() for k in ('Nifty 500', 'Nifty Smallcap 250', 'Nifty Midcap 150')}
    t = pd.DataFrame(rows + [{'portfolio': k, **pt.stats(v)} for k, v in index.items()])
    show(t, list(t.columns), f'INSIDER BUYING ALONE, {panel.sessions[start]:%d %b %Y} TO {panel.sessions[-1]:%d %b %Y}, MAIN BOARD, percent')
    y = pd.DataFrame({k: pt.by_year(r['eq']) for k, r in runs.items()} | {k: pt.by_year(v) for k, v in index.items()}).T.reset_index(names='portfolio')
    show(y, list(y.columns), 'YEAR BY YEAR, percent')
    # with more buys than slots, which ones got in is luck
    luck = np.random.default_rng(3)
    a = np.array([pt.stats(go(e.assign(_l=luck.random(len(e))).sort_values(['p', '_l']))['eq'])['a_year'] for _ in range(100)])
    say(f'names taken in a random order, 100 times: middle {np.median(a):.1f}% a year, 5th to 95th {np.quantile(a, .05):.1f} to {np.quantile(a, .95):.1f}')
    rows = []
    for y0 in range(2020, 2026):
        s0 = int(panel.sessions.searchsorted(pd.Timestamp(f'{y0}-01-01')))
        rows.append({'begun': y0, 'slots_25': pt.stats(pt.simulate(e, panel.close, panel.sessions, s0)['eq'])['a_year'],
                     'every_buy': pt.stats(pt.follow_all(e, panel.close, panel.sessions, s0)['eq'])['a_year'],
                     **{k: pt.stats(level(k).iloc[s0:])['a_year'] for k in ('nifty 500', 'nifty smallcap 250')}})
    show(pd.DataFrame(rows), list(rows[0]), 'BEGUN IN EACH YEAR, percent a year to today')
    rng, pool = np.random.default_rng(20), panel.ok & np.isfinite(panel.close) & (True if big is None else big)
    every = lambda x: pt.follow_all(x, panel.close, panel.sessions, start)  # noqa: E731
    for name, f, mine in (('25 slots', go, main), ('every buy', every, runs['every buy held, no slots'])):
        a = np.array([pt.stats(f(pt.look_alikes(since, pool, panel, rng))['eq'])['a_year'] for _ in range(100)])
        x = pt.stats(mine['eq'])['a_year']
        say(f'{name}: 100 portfolios of random companies of the same size of trading: middle {np.median(a):.1f}% a year, 5th to 95th {np.quantile(a, .05):.1f} to '
            f'{np.quantile(a, .95):.1f}; insiders {x:.1f}, ahead of {(a < x).mean() * 100:.0f}%')
    w = pd.concat([main['trades'].nlargest(5, 'made'), main['trades'].nsmallest(5, 'made')])
    show(w.assign(company=[SYMBOL.get(panel.lines[k], panel.lines[k]) for k in w['c']], bought=panel.sessions[w['p']], pct=w['ret'] * 100),
         ['company', 'signal', 'bought', 'pct'], 'FIVE BEST AND FIVE WORST TRADES BY MONEY')


_G: dict = {}


def _strong_job(job):
    """In a worker: the yearly result of one portfolio of random companies in place of the insiders' (line, pool, start, round)."""
    who, kind, start, seed = job
    g = _G
    rng = np.random.default_rng([20, seed, start, *map(ord, who + kind)])
    return pt.stats(pt.simulate(pt.look_alikes(g['e'][who][start], g['pool'][who, kind], g['panel'], rng), g['panel'].close, g['panel'].sessions, start)['eq'])['a_year']


def strength(ins, panel, close, st: Store, sme: dict, big, rounds: int = 200) -> None:
    """docs/PORTFOLIO_TEST.md, "Rs 500 Cr and up against random strong shares". Reads only."""
    import multiprocessing as mp
    t = st.read('clean/current/insider_trades.parquet')
    now = track.events(t.assign(isin=lt.line_of(t['isin'])), None, close)
    c = ['isin', 'day', 'signal', 'value']
    ev = pd.concat([ins.loc[ins['day'] < NEW_FROM, c], now.loc[now['day'] >= NEW_FROM, c]], ignore_index=True)
    ev = lt.space(ev[ev['isin'].isin(panel.lines) & ev['signal'].isin(pt.KINDS)], panel.sessions)
    e = pt.entries(lt.measure(ev, panel), panel)
    e = e[[panel.sessions[p] > sme.get(panel.lines[k], pd.Timestamp(0)) for p, k in zip(e['p'], e['c'])]].reset_index(drop=True)
    lines = {'all sizes': e, 'Rs 500 Cr or more': e[[bool(big[p, k]) for p, k in zip(e['p'], e['c'])]].reset_index(drop=True)}
    hi = close.rolling(250, min_periods=120).max().to_numpy()
    with np.errstate(invalid='ignore', divide='ignore'):
        near = panel.close / hi >= 0.95
    base = panel.ok & np.isfinite(panel.close)
    starts = {y: int(panel.sessions.searchsorted(pd.Timestamp(f'{y}-01-01'))) for y in (2020, 2024)}
    _G.clear()
    _G.update(panel=panel, e={k: {s: x[x['p'] >= s].reset_index(drop=True) for s in starts.values()} for k, x in lines.items()},
              pool={(k, n): base & a & b for k, a in (('all sizes', True), ('Rs 500 Cr or more', big)) for n, b in (('same size of trading', True), ('also within 5% of their high', near))})
    jobs = [(k, n, s, i) for k, n in _G['pool'] for s in starts.values() for i in range(rounds)]
    with mp.get_context('fork').Pool() as pool:
        got = dict(zip(jobs, pool.map(_strong_job, jobs, chunksize=10)))
    ix = pd.concat(st.many('research/nse/indices/', ['date', 'symbol', 'close']) + st.many('indices/daily/nse/', ['date', 'symbol', 'close']), ignore_index=True)
    ix['date'] = pd.to_datetime(ix['date'])
    level = lambda name: ix[ix['symbol'].str.lower() == name].drop_duplicates('date').set_index('date')['close'].sort_index().reindex(panel.sessions).ffill()  # noqa: E731
    for y, s in starts.items():
        for k in lines:
            x = _G['e'][k][s]
            r = pt.simulate(x, panel.close, panel.sessions, s)
            mine = pt.stats(r['eq'])
            say(f'BEGUN {y}, {k}: insiders {mine["a_year"]:.1f}% a year, worst fall {mine["worst_fall"]:.1f}, {r["held"].mean():.1f} names held, {len(r["trades"])} trades, '
                f'{len(x)} possible buys, {int(near[x["p"], x["c"]].sum())} of them within 5% of their high; by year {pt.by_year(r["eq"])}')
            for n in ('same size of trading', 'also within 5% of their high'):
                a = np.array([got[k, n, s, i] for i in range(rounds)])
                few = np.mean([(_G['pool'][k, n][p] & (panel.groups(p)[0] == q)).sum() == 0 for p, q in zip(x['p'], x['size'])]) * 100
                say(f'    {rounds} random portfolios, {n}: middle {np.median(a):.1f}% a year, 5th to 95th {np.quantile(a, .05):.1f} to {np.quantile(a, .95):.1f}; '
                    f'insiders ahead of {(a < mine["a_year"]).mean() * 100:.1f}%; buys with no look-alike, kept as they were {few:.1f}%')
        say(f'BEGUN {y}: Nifty 500 {pt.stats(level("nifty 500").iloc[s:].dropna())["a_year"]:.1f}, Smallcap 250 {pt.stats(level("nifty smallcap 250").iloc[s:].dropna())["a_year"]:.1f}')


def _grid_job(job):
    """One portfolio in a worker: (entry name, exit name, round of random companies or None) -> yearly results of the three stretches."""
    name, out, seed = job
    e, g = _G['e'][name], _G
    if seed is not None:
        e = pt.look_alikes(e, g['pool'], g['panel'], np.random.default_rng([seed, list(g['e']).index(name)]))
    x = dict(fw.EXITS[out])
    r = pt.simulate(e, g['panel'].close, g['panel'].sessions, g['start'], sold=g['sold'] if x.pop('on_sale', False) else frozenset(), idle=g['idle'], **x)
    return name, out, seed, {k: fw.part(r['eq'], a, b) for k, (a, b) in STRETCH.items()}, r


STRETCH = {'chosen on': ('2020-01-01', '2024-01-01'), 'checked on': ('2024-01-01', '2100-01-01'), 'all': ('2020-01-01', '2100-01-01')}
ROUNDS = 100


def frameworks(ins, t, deals, panel, close, st: Store, sme: dict, big) -> None:
    """docs/FRAMEWORKS.md. Reads only."""
    live, live_deals = st.read('clean/current/insider_trades.parquet'), st.read('clean/current/deals.parquet')
    live, live_deals = live.assign(isin=lt.line_of(live['isin'])), live_deals.assign(isin=lt.line_of(live_deals['isin']))
    now = track.events(live, None, close)
    c = ['isin', 'day', 'signal', 'value']
    deals = pd.concat([deals[pd.to_datetime(deals['date']) < NEW_FROM], live_deals[pd.to_datetime(live_deals['date']) >= NEW_FROM]], ignore_index=True)
    if 'is_primary' in live_deals:      # one row a deal where two sources hold it
        deals = deals[deals['is_primary'].astype('boolean').fillna(True)]
    who = pd.concat([x[['isin', 'person_id']].assign(seen=pd.to_datetime(x['broadcast_date'])) for x in (t, live)]).dropna()
    d = lt.deal_events(deals, who, panel.sessions)
    d = d[d['isin'].isin(panel.lines)]
    say(f'deals by an outside client: {len(d)}, by year {d["day"].dt.year.value_counts().sort_index().to_dict()}')
    ev = pd.concat([ins.loc[ins['day'] < NEW_FROM, c], now.loc[now['day'] >= NEW_FROM, c], lt.by_type(d)[c], lt.by_record(d, panel)[c]], ignore_index=True)
    ev = ev[ev['isin'].isin(panel.lines)].reset_index(drop=True)
    buys = pd.concat([fw.decision_buys(t).loc[lambda x: x['day'] < NEW_FROM], fw.decision_buys(live).loc[lambda x: x['day'] >= NEW_FROM]])
    want = fw.entries(ev, buys, d, panel)
    m = lt.measure(lt.space(pd.concat([v.assign(signal=k) for k, v in want.items()], ignore_index=True), panel.sessions), panel)
    start = int(panel.sessions.searchsorted(pd.Timestamp('2020-01-01')))
    board = np.array([p >= 0 and panel.sessions[p] > sme.get(i, pd.Timestamp(0)) for p, i in zip(m['p'], m['isin'])])
    col = panel.lines.get_indexer(m['isin'])
    large = np.array([p >= 0 and big[p, k] for p, k in zip(m['p'], col)])
    since = m['p'] >= start
    say(f'since 2020: buys {int(since.sum())}, on the main board {int((since & board).sum())}, of those worth Rs 500 Cr or more {int((since & board & large).sum())}')
    m = m[since & board & large]
    e = {k: pt.entries(m, panel, (k,)) for k in want}
    out = ev[ev['signal'].isin(track.SALES)]
    ix = pd.concat(st.many('research/nse/indices/', ['date', 'symbol', 'close']) + st.many('indices/daily/nse/', ['date', 'symbol', 'close']), ignore_index=True)
    ix['date'] = pd.to_datetime(ix['date'])
    level = lambda name: ix[ix['symbol'].str.lower() == name].drop_duplicates('date').set_index('date')['close'].sort_index().reindex(panel.sessions).ffill()  # noqa: E731
    n500 = level('nifty 500')
    _G.update(e=e, panel=panel, start=start, pool=panel.ok & np.isfinite(panel.close) & big, idle=(n500 / n500.shift()).fillna(1).to_numpy(),
              sold=set(zip(panel.sessions.searchsorted(out['day'], side='right').tolist(), panel.lines.get_indexer(out['isin']).tolist())))
    for p in sorted({int(x) for x in m['p']}):
        panel.groups(p)                  # before the workers are made, so each has them
    jobs = [(k, x, None) for k in e for x in fw.EXITS] + [(k, '6 months', s) for s in range(ROUNDS) for k in e]
    with get_context('fork').Pool(WORKERS) as pool:
        res = pool.map(_grid_job, jobs, chunksize=4)
    index = {k: {s: fw.part(level(k.lower()).iloc[start:], a, b) for s, (a, b) in STRETCH.items()} for k in ('Nifty 500', 'Nifty Smallcap 250', 'Nifty Midcap 150')}
    rows = [{'framework': k, 'sold': '', **{f'{s}': v[s]['a_year'] for s in STRETCH}, 'worst_fall': v['all']['worst_fall']} for k, v in index.items()]
    luck = {(k, s): np.array([r[3][s]['a_year'] for r in res if r[0] == k and r[2] is not None]) for k in e for s in STRETCH}
    for k, x, seed, v, r in res:
        if seed is None:
            six = x == '6 months'
            rows.append({'framework': k, 'sold': x, **{s: v[s]['a_year'] for s in STRETCH}, 'worst_fall': v['all']['worst_fall'], 'held': r['held'].mean(),
                         'trades': len(r['trades']), 'won': (r['trades']['ret'] > 0).mean() * 100 if len(r['trades']) else np.nan, 'no_slot': r['no_slot'],
                         **({f'random {s}': np.median(luck[k, s]) for s in STRETCH} | {f'ahead of {s}': (luck[k, s] < v[s]['a_year']).mean() * 100 for s in STRETCH} if six else {})})
    g = pd.DataFrame(rows)
    show(g, ['framework', 'sold', *STRETCH, 'worst_fall', 'held', 'trades', 'won', 'no_slot'], 'EVERY FRAMEWORK, percent a year')
    f = g[g['sold'].ne('')]
    show(f[f['sold'].eq('6 months')], ['framework', *[x for s in STRETCH for x in (s, f'random {s}', f'ahead of {s}')]], 'SIX MONTHS, AGAINST RANDOM COMPANIES OF RS 500 CR OR MORE')
    show(f.pivot(index='framework', columns='sold', values='chosen on').reset_index(), ['framework', *fw.EXITS], '2020-2023 BY EXIT, percent a year')
    show(f.pivot(index='framework', columns='sold', values='checked on').reset_index(), ['framework', *fw.EXITS], '2024-2026 BY EXIT, percent a year')
    f = f.assign(enough=f['trades'] >= 60)
    say(f'rank agreement of the {len(f)} frameworks between the two stretches: {f["chosen on"].rank().corr(f["checked on"].rank()):.2f}; '
        f'of the {f["framework"].nunique()} entries, averaged over exits: {f.groupby("framework")[["chosen on", "checked on"]].mean().rank().corr().iloc[0, 1]:.2f}')
    use = f[f['enough']]
    entry = use.groupby('framework')['chosen on'].mean().sort_values(ascending=False)
    leave = use.groupby('sold')['chosen on'].mean().sort_values(ascending=False)
    say(f'ENTRY CHOSEN ON 2020-2023: {entry.round(1).to_dict()}')
    say(f'EXIT CHOSEN ON 2020-2023: {leave.round(1).to_dict()}')
    pick = f[f['framework'].eq(entry.index[0]) & f['sold'].eq(leave.index[0])]
    show(pick, ['framework', 'sold', *STRETCH, 'worst_fall', 'held', 'trades'], 'THE CHOICE, AND HOW IT DID AFTERWARDS')
    best = np.array([max(luck[k, 'chosen on'][i] for k in e) for i in range(ROUNDS)])
    say(f'the best of {len(e)} random frameworks on 2020-2023: middle {np.median(best):.1f}% a year, 95th {np.quantile(best, .95):.1f}; '
        f'the best real one at six months {f.loc[f["sold"].eq("6 months"), "chosen on"].max():.1f}')
    y = pd.DataFrame({f'{k} | {x}': pt.by_year(r['eq']) for k, x, seed, v, r in res if seed is None and x == '6 months'}
                     | {k: pt.by_year(level(k.lower()).iloc[start:]) for k in index}).T.reset_index(names='framework')
    show(y, list(y.columns), 'SIX MONTHS, YEAR BY YEAR, percent')


def portfolio(m, panel, close, st: Store, sme: dict, px) -> None:
    """docs/PORTFOLIO_TEST.md."""
    ix = pd.concat(st.many('research/nse/indices/', ['date', 'symbol', 'close']) + st.many('indices/daily/nse/', ['date', 'symbol', 'close']), ignore_index=True)
    ix['date'] = pd.to_datetime(ix['date'])
    level = lambda name: ix[ix['symbol'].str.lower() == name].drop_duplicates('date').set_index('date')['close'].sort_index().reindex(panel.sessions).ffill()  # noqa: E731
    start = int(panel.sessions.searchsorted(pd.Timestamp('2020-01-01')))
    # the stored filings end with 2025: this year's come from the site's own table, read the same way (added after the first run, which had bought
    # nothing in 2026)
    t = st.read('clean/current/insider_trades.parquet')
    now = track.events(t.assign(isin=lt.line_of(t['isin'])), None, close)
    now = now[(now['day'] >= NEW_FROM) & now['isin'].isin(panel.lines)]
    m = pd.concat([m, lt.measure(now[['isin', 'day', 'signal', 'value']].reset_index(drop=True), panel)], ignore_index=True)
    say(f'2026 events added: {now.loc[now["signal"].isin(pt.KINDS), "signal"].value_counts().to_dict()}')
    n500 = level('nifty 500')
    grow = (n500 / n500.shift()).fillna(1).to_numpy()
    e, alone, four = pt.entries(m, panel), pt.entries(m, panel, pt.KINDS[:1]), pt.entries(m, panel, (*pt.KINDS, 'spotlight', 'promoter_buy'))
    go = lambda ev, **k: pt.simulate(ev, panel.close, panel.sessions, start, **k)  # noqa: E731
    main = go(e)
    best = main['trades'].nlargest(5, 'made')
    less = e[~pd.MultiIndex.from_frame(e[['p', 'c']]).isin(pd.MultiIndex.from_frame(best[['p', 'c']]))]
    runs = {'THE ANSWER: 25 slots, 6 months': main, '20 slots': go(e, slots=20), '30 slots': go(e, slots=30), '12 months': go(e, hold=252),
            'waiting money in Nifty 500': go(e, idle=grow), 'after tax': go(e, tax=True), 'near-high buys alone': go(alone), 'all four kinds': go(four),
            'without its five best trades': go(less)}
    small = np.array([panel.sessions[p] <= sme.get(panel.lines[c], pd.Timestamp(0)) for p, c in zip(e['p'], e['c'])], dtype=bool)
    say(f'of {len(e)} possible buys, {int(small[e["p"] >= start].sum())} since 2020 were on the SME board')
    runs['main board only (no SME lots)'] = board = go(e[~small])
    rows = [{'portfolio': k, **pt.stats(r['eq']), 'held': r['held'].mean(), 'trades': len(r['trades']), 'won': (r['trades']['ret'] > 0).mean() * 100,
             'middle_trade': r['trades']['ret'].median() * 100, 'no_slot': r['no_slot']} for k, r in runs.items()]
    index = {k: level(k.lower()).iloc[start:].dropna() for k in ('Nifty 500', 'Nifty Smallcap 250', 'Nifty Midcap 150')}
    rows += [{'portfolio': k, **pt.stats(v)} for k, v in index.items() if len(v)]
    t = pd.DataFrame(rows)
    show(t, list(t.columns), f'PORTFOLIO FROM {panel.sessions[start]:%d %b %Y} TO {panel.sessions[-1]:%d %b %Y}, percent')
    y = pd.DataFrame({k: pt.by_year(r['eq']) for k, r in runs.items()} | {k: pt.by_year(v) for k, v in index.items() if len(v)}).T.reset_index(names='portfolio')
    show(y, list(y.columns), 'YEAR BY YEAR, percent')
    say(f'companies held at each year end: { {int(k): int(v) for k, v in main["held"].groupby(main["held"].index.year).last().items()} }')
    w = pd.concat([best, main['trades'].nsmallest(5, 'made')])
    w = w.assign(company=[SYMBOL.get(panel.lines[c], panel.lines[c]) for c in w['c']], bought=panel.sessions[w['p']], sold=panel.sessions[w['out']], ret=w['ret'] * 100)
    show(w, ['company', 'signal', 'bought', 'sold', 'ret'], 'FIVE BEST AND FIVE WORST TRADES BY MONEY')
    j = px[px['date'] >= panel.sessions[start]].assign(j=lambda d: d.groupby('isin')['adj'].pct_change())
    j = j[j['j'].abs() > 0.3]
    big = {k: g for k, g in j.groupby('isin')}
    out = []
    for r in pd.concat([main['trades'], board['trades']]).drop_duplicates(['c', 'p']).itertuples():
        g = big.get(panel.lines[r.c])
        if g is not None:
            g = g[(g['date'] > panel.sessions[r.p]) & (g['date'] <= panel.sessions[r.out])]
            out += [{'company': SYMBOL.get(panel.lines[r.c]), 'bought': panel.sessions[r.p], 'trade': r.ret * 100, 'day': d, 'day_move': x * 100} for d, x in zip(g['date'], g['j'])]
    show(pd.DataFrame(out, columns=['company', 'bought', 'trade', 'day', 'day_move']), ['company', 'bought', 'trade', 'day', 'day_move'], 'TRADES WITH A DAY OF OVER 30%: A MISSED SPLIT?')
    show(board['trades'].assign(company=[SYMBOL.get(panel.lines[c], panel.lines[c]) for c in board['trades']['c']], bought=panel.sessions[board['trades']['p']],
                                pct=board['trades']['ret'] * 100), ['company', 'signal', 'bought', 'pct'], 'EVERY TRADE, MAIN BOARD ONLY')
    # which of the names got a slot is luck when there are more names than slots; so is the day it began
    luck = np.random.default_rng(3)
    a = np.array([pt.stats(go(e[~small].assign(_l=luck.random((~small).sum())).sort_values(['p', '_l']))['eq'])['a_year'] for _ in range(200)])
    say(f'main board, names taken in a random order when slots are short, 200 times: middle {np.median(a):.1f}% a year, lowest {a.min():.1f}, highest {a.max():.1f}')
    rows = []
    for y0 in range(2020, 2026):
        s0 = int(panel.sessions.searchsorted(pd.Timestamp(f'{y0}-01-01')))
        q = pt.simulate(e[~small], panel.close, panel.sessions, s0)
        rows.append({'begun': y0, 'portfolio': pt.stats(q['eq'])['a_year'], 'nifty_500': pt.stats(n500.iloc[s0:])['a_year'],
                     'smallcap_250': pt.stats(level('nifty smallcap 250').iloc[s0:])['a_year'], 'worst_fall': pt.stats(q['eq'])['worst_fall']})
    show(pd.DataFrame(rows), list(rows[0]), 'MAIN BOARD, BEGUN IN EACH YEAR, percent a year to today')
    main, e = board, e[~small]      # the comparison below is for what can be bought with Rs 1 lakh a name
    hi = close.rolling(250, min_periods=120).max().to_numpy()
    with np.errstate(invalid='ignore', divide='ignore'):
        near = panel.close / hi >= 0.95
    rng = np.random.default_rng(20)
    for name, pool in (('random companies of the same size of trading', panel.ok & np.isfinite(panel.close)), ('the same, within 5% of their high', panel.ok & near)):
        a = np.array([pt.stats(go(pt.look_alikes(e, pool, panel, rng))['eq'])['a_year'] for _ in range(200)])
        mine = pt.stats(main['eq'])['a_year']
        say(f'200 portfolios of {name}: middle {np.median(a):.1f}% a year, 5th to 95th {np.quantile(a, .05):.1f} to {np.quantile(a, .95):.1f}; '
            f'the insider portfolio ({mine:.1f}) is ahead of {(a < mine).mean() * 100:.0f}%; ahead of Nifty 500: {(a > pt.stats(index["Nifty 500"])["a_year"]).mean() * 100:.0f}%')


SYMBOL: dict = {}
NEW_FROM = '2026-01-01'      # the stored filings end the day before


def run(st: Store, alone: str = '') -> pd.DataFrame | None:
    nse, bse = load_prices(st)
    say(f'prices: NSE {len(nse)} rows, BSE filling {len(bse)}')
    find = lt.symbol_lines(nse)
    names = nse.assign(line=lt.line_of(nse['isin'])).drop_duplicates('line', keep='last').set_index('line')['symbol'].to_dict()
    SYMBOL.update(names)
    sme = nse[nse['series'].isin(['SM', 'ST', 'SZ'])].assign(line=lambda d: lt.line_of(d['isin'])).groupby('line')['date'].max().to_dict()
    acts = load_actions(st)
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
    if alone == 'signal-only':
        return signal_only(ins, panel, close, st, sme)
    if alone:
        cap = fw.caps(W['units'], panel)
        big = np.nan_to_num(cap) >= fw.MIN_CAP
        say(f'worth Rs 500 Cr or more and buyable, at each year end: { {int(y): int((panel.ok & big)[np.flatnonzero(panel.sessions.year == y)[-1]].sum()) for y in sorted(set(panel.sessions.year))} }; '
            f'buyable with no market cap known today {int((panel.ok[-1] & ~np.isfinite(cap[-1])).sum())}')
        uni = st.read('clean/current/universe.parquet').assign(line=lambda d: lt.line_of(d['isin'])).drop_duplicates('line').set_index('line')
        ours = pd.Series(cap[-1], index=panel.lines)
        both = pd.concat([ours, pd.to_numeric(uni['market_cap'], errors='coerce')], axis=1, keys=['a', 'b']).dropna()
        x = both['a'] / both['b']
        say(f'market cap today against the site: {len(both)} companies, middle ratio {x.median():.2f}, within 10% {x.between(.9, 1.1).mean() * 100:.0f}%, '
            f'same side of Rs 500 Cr {((both["a"] >= fw.MIN_CAP) == (both["b"] >= fw.MIN_CAP)).mean() * 100:.0f}%')
        if alone == 'others':       # scripts/others_test.py
            return {'t': t, 'ins': ins, 'panel': panel, 'close': close, 'big': big, 'sme': sme, 'find': find, 'deals': clean_all_deals(st, find, names)}
        if alone == 'strength':
            return strength(ins, panel, close, st, sme, big)
        signal_only(ins, panel, close, st, sme, big)
        return frameworks(ins, t, clean_all_deals(st, find, names), panel, close, st, sme, big)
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
    checks(ev, m, panel, px, close)
    portfolio(m, panel, close, st, sme, px)
    st.put('research/results/events.parquet', m.drop(columns=['p']))
    st.put('research/results/summary.parquet', s)
    st.put('research/results/audit.parquet', a)
    st.put('artifacts/long_test.parquet', s)
    say('written')
    return s


if __name__ == '__main__':
    import r2_writer
    store = Store(r2_writer.r2_client(), r2_writer.BUCKET)
    alone = next((k for k in ('signal-only', 'frameworks', 'strength') if f'--{k}' in sys.argv), '')
    if alone:
        run(store, alone=alone)
    else:
        (splits if '--splits' in sys.argv else against if '--against' in sys.argv else run)(store)
