"""The site's signals on 2010 to 2015 (docs/EARLY_TEST.md: the rules, written before the first run). Reads research/early/; writes nothing but BSE's list of
companies, once (research/early/bse/scrips.parquet).

    python scripts/early_test.py --check     counts of the data, no return
    python scripts/early_test.py
"""
from __future__ import annotations

import sys
from collections import Counter

import numpy as np
import pandas as pd

import research_test as rt
from research_test import ROOT, Store, say, show
from insiders_clean import frameworks as fw, longtest as lt, old_insider as oi, portfolio_test as pt, track

START, END = pd.Timestamp('2010-07-01'), pd.Timestamp('2015-12-31')
SCRIPS = 'research/early/bse/scrips.parquet'
RANDOM = 200


def scrips(st: Store) -> pd.DataFrame:
    if SCRIPS not in st.keys(SCRIPS):
        from collectors.bse.client import BSEClient
        bse, rows = BSEClient(allow_in_page=False, pace=(1.5, 2.5)), []
        for s in ('Active', 'Suspended', 'Delisted'):
            got = bse._payload('ListofScripData/w', {'Group': '', 'Scripcode': '', 'industry': '', 'segment': 'Equity', 'status': s}, 'scrips', {'status': s})
            if not isinstance(got, list) or len(got) < 500:
                raise SystemExit(f'BSE list of companies, {s}: {len(got)} rows')
            rows += got
        st.put(SCRIPS, pd.DataFrame(rows).astype('string'))
    d = st.read(SCRIPS)
    return pd.DataFrame({'code': pd.to_numeric(d['SCRIP_CD'], errors='coerce'), 'isin': d['ISIN_NUMBER'].str.strip(), 'symbol': d['scrip_id'].str.strip(),
                         'status': d['Status']}).dropna(subset=['code'])


def months(st: Store, what: str, day: str | None = None) -> pd.DataFrame:
    """A table of scripts/bse_old_tables.py; `day`: keep a row only in the file of the month it was told (BSE adds strays of Apr 2009 to some)."""
    out = []
    for k in st.keys(f'research/early/bse/{what}/'):
        if k[-15:-8] > f'{END:%Y-%m}':      # the takeover filings of 2016 on are beside these since 27 Dec 2026
            continue
        d = st.read(k)
        out.append(d[pd.to_datetime(d[day], errors='coerce').dt.strftime('%Y-%m').eq(k[-15:-8])] if day else d)
    return pd.concat(out, ignore_index=True)


def early_prices(st: Store) -> pd.DataFrame:
    px = pd.concat(st.many('research/early/nse/prices/', rt.COLS), ignore_index=True)
    px['date'] = pd.to_datetime(px['date'])
    for c in ('open', 'high', 'low', 'close', 'prev_close', 'volume', 'value'):
        px[c] = pd.to_numeric(px[c], errors='coerce')
    return px[px['date'] <= END].assign(exchange='NSE', symbol=lambda d: d['symbol'].astype(str).str.strip().str.upper())


def index_level(st: Store, sessions) -> dict:
    ix = pd.concat(st.many('research/early/nse/indices/', ['date', 'symbol', 'close']), ignore_index=True)
    ix = ix.assign(date=pd.to_datetime(ix['date']), k=ix['symbol'].astype(str).str.strip().str.lower())
    say(f'indices with 500 in the name: {sorted(k for k in ix["k"].unique() if "500" in k)}')
    ours = ix[ix['k'].isin(['nifty 500', 'cnx 500', 's&p cnx 500'])].drop_duplicates('date').set_index('date')['close'].astype(float).sort_index()
    old = pd.read_csv(ROOT / 'insiders_clean/nifty500_2010_2012.csv', parse_dates=['date']).set_index('date')['close']
    both = pd.concat([ours, old], axis=1, keys=['a', 'b']).dropna()
    say(f'Nifty 500: ours from {ours.index.min():%d %b %Y}; {len(both)} days in both, largest difference {((both["a"] / both["b"] - 1).abs().max() * 100):.3f}%')
    whole = pd.concat([old[old.index < ours.index.min()], ours]).reindex(sessions)
    say(f'sessions without a Nifty 500 close: {int(whole.isna().sum())}')
    small = ix[ix['k'].isin(['cnx smallcap', 'nifty smallcap 100', 'nifty free float smallcap 100', 'cnx smallcap 100'])].drop_duplicates('date').set_index('date')['close'].astype(float)
    return {'Nifty 500': whole.ffill(), 'Smallcap 100': small.reindex(sessions).ffill()}


def main(others: Store | None = None) -> dict | None:
    """`others`: hand the cleaned data to scripts/others_test.py instead of testing the insiders."""
    import r2_writer
    st, check = others or Store(r2_writer.r2_client(), r2_writer.BUCKET), '--check' in sys.argv
    listed = scrips(st)
    px = early_prices(st)
    px, how = oi.fill_isins(px, listed)
    lost = px[px['isin'].astype(str).str.startswith('?')]
    say(f'prices {len(px)} rows; symbols whose early rows had no ISIN, by where it came from: {how}; without one {lost["symbol"].nunique()} symbols, '
        f'{lost["value"].sum() / px.loc[px["date"] < "2011-07-01", "value"].sum() * 100:.1f}% of the money traded before Jul 2011')
    say(f'the largest of those: {lost.groupby("symbol")["value"].sum().nlargest(25).index.tolist()}')
    px = px[px['isin'].astype(str).str.match(rt.SHARES) | px['isin'].astype(str).str.startswith('?')]
    names = px.assign(line=lt.line_of(px['isin'])).drop_duplicates('line', keep='last').set_index('line')['symbol'].to_dict()
    sme = px[px['series'].isin(['SM', 'ST', 'SZ'])].assign(line=lambda d: lt.line_of(d['isin'])).groupby('line')['date'].max().to_dict()
    find = lt.symbol_lines(px)
    acts = pd.concat(st.many('research/early/nse/actions/'), ignore_index=True)
    say(f'actions {len(acts)}, with an ISIN {int(acts["isin"].notna().sum())}: {acts["purpose"].value_counts().head(8).to_dict()}')
    px, f = lt.adjusted(lt.one_series(px, None), oi.filed_actions(acts))
    say(f'adjusted: {f.loc[f["kind"].isin(["split_bonus", "demerger"]), ["kind", "kind_basis"]].value_counts().to_dict()}; '
        f'large resets left: {f.loc[f["kind"].eq("other_large"), "kind_basis"].value_counts().to_dict()}')
    moves = j = px.assign(j=px.groupby('isin')['adj'].pct_change())
    j = j[(j['j'].abs() > 0.4) & (j['date'].diff().dt.days.between(0, 10))]
    say(f'one-day moves over 40% left: up {int((j["j"] > 0).sum())}, down {int((j["j"] < 0).sum())}, by year {j["date"].dt.year.value_counts().sort_index().to_dict()}')
    panel = lt.Panel(px)
    k = panel.lines.get_indexer(j['isin'])
    q = panel.sessions.get_indexer(j['date'])
    j = j.assign(buyable=[a > 0 and bool(panel.ok[a - 1, b]) for a, b in zip(q, k)], was=j['close'] / (1 + j['j']))
    say(f'of those, in a company buyable the day before: {int(j["buyable"].sum())}; median price before {j["was"].median():.2f}; series {j["series"].value_counts().to_dict()}')
    show(pd.concat([j[j['buyable']].head(60), j[~j['buyable']].sample(min(12, int((~j['buyable']).sum())), random_state=1)]).assign(pct=lambda d: d['j'] * 100),
         ['symbol', 'date', 'prev_close', 'close', 'pct', 'value', 'buyable'], 'MOVES OVER 40%')
    fell = moves[moves['j'].lt(-0.18) & moves['close'].gt(5) & moves['value'].gt(5e5)]
    a = acts.assign(line=lt.line_of(acts['isin']), ex=pd.to_datetime(acts['ex_date'], errors='coerce'))
    a = a[~a['purpose'].isin(['dividend'])]
    near = [(r.symbol, r.date, r.j * 100, '; '.join(f'{x.ex:%d %b %Y} {x.purpose} {str(x.subject)[:70]}' for x in a[(a['line'] == r.isin) & (a['ex'] - r.date).abs().le(pd.Timedelta(days=15))].itertuples())) for r in fell.itertuples()]
    near = pd.DataFrame(near, columns=['symbol', 'date', 'pct', 'filed'])
    say(f'falls over 18% in a day, price over Rs 5: {len(near)}, with an action filed within 15 days {int(near["filed"].ne("").sum())}')
    with pd.option_context('display.width', 260, 'display.max_colwidth', 170, 'display.max_rows', 300):
        print(near[near['filed'].ne('') | near['pct'].lt(-40)].round(1).to_string(index=False), flush=True)
    named = ~panel.lines.str.startswith('?')
    say(f'{len(panel.sessions)} sessions {panel.sessions[0]:%d %b %Y} to {panel.sessions[-1]:%d %b %Y}; companies {len(panel.lines)}, stopped trading before the end '
        f'{int((panel.last < len(panel.sessions) - 60).sum())}; buyable at each year end '
        f'{ {int(y): int(panel.ok[np.flatnonzero(panel.sessions.year == y)[-1]].sum()) for y in sorted(set(panel.sessions.year))} }')
    t, n = oi.table(months(st, 'insider92', 'BroadcastDTtm'), months(st, 'insider15'), sast := months(st, 'sast'), codes(listed, panel))
    say(f'insider rows: {n}')
    say(f'by year told and side: {t.groupby([t["told"].dt.year, "side"]).size().unstack().to_dict("index")}')
    # shares in issue, from every filing that gives a holding and its percentage
    s = pd.DataFrame({'isin': pd.to_numeric(sast['scrip_code'], errors='coerce').map(codes(listed, panel)), 'day': oi.last_day(sast['Acquisition_date']),
                      'held': oi.number(sast['Acquisition_After']), 'pct': oi.number(sast['Acquisition_Pct_After'])}).dropna()
    h = pd.concat([t[['isin', 'traded', 'holding_after', 'pct_after']].set_axis(['isin', 'day', 'held', 'pct'], axis=1), s], ignore_index=True)
    cap = fw.caps(fw.shares_in_issue(h['isin'], h['day'], h['held'], h['pct'], panel), panel)
    p = panel.sessions.searchsorted(t['traded'].to_numpy(), side='right') - 1
    t, p = t[p >= 0].reset_index(drop=True), p[p >= 0]
    c = panel.lines.get_indexer(t['isin'])
    began = np.isfinite(panel.close[p, c])
    price, worth = pd.Series(panel.raw.to_numpy()[p, c]).where(began), pd.Series(cap[p, c])
    say(f'trades with a price on their day {int(price.notna().sum())} of {len(t)}; with a market cap {int(worth.notna().sum())}')
    buys = t[t['side'].eq('BUY') & t['market']]
    say(f'market buys {len(buys)}, by role {buys["role"].value_counts().to_dict()}; other holders of 5% or more {int((buys["role"].eq("other") & buys["pct_after"].ge(5)).sum())}')
    close = pd.DataFrame(panel.exact, index=panel.sessions, columns=panel.lines)
    big = np.nan_to_num(cap) >= fw.MIN_CAP
    if others is not None:
        return {'t': t, 'panel': panel, 'close': close, 'big': big, 'sme': sme, 'find': find, 'names': names, 'codes': codes(listed, panel), 'listed': listed}

    def events(**k):
        ev = track.events(oi.for_signals(t, price, worth, **k), None, close)
        ev = lt.space(ev[ev['isin'].isin(panel.lines)][['isin', 'day', 'signal', 'value']], panel.sessions)
        return lt.measure(ev[ev['day'] <= END], panel)
    m = events()
    start = int(panel.sessions.searchsorted(START))

    def pick(m, kinds=pt.KINDS, strong=True, large=False):
        e = pt.entries(m, panel, kinds, strong)
        return e[[panel.sessions[a] > sme.get(panel.lines[b], pd.Timestamp(0)) and (not large or big[a, b]) for a, b in zip(e['p'], e['c'])]].reset_index(drop=True)
    e, e500 = pick(m), pick(m, large=True)
    say(f'events: {m["signal"].value_counts().to_dict()}; not bought: {Counter(m.loc[m["p"] < 0, "why"])}')
    for k, x in (('the answer', e), ('Rs 500 Cr or more', e500)):
        x = x[x['p'] >= start]
        say(f'{k}: {len(x)} possible buys of {x["c"].nunique()} companies, {x["signal"].value_counts().to_dict()}, by year {pd.Series(panel.sessions[x["p"]].year).value_counts().sort_index().to_dict()}')
    level = index_level(st, panel.sessions)
    if check:
        return say('checked; no return worked out')
    grow = (level['Nifty 500'] / level['Nifty 500'].shift()).fillna(1).to_numpy()
    go = lambda x, **k: pt.simulate(x, panel.close, panel.sessions, start, **k)  # noqa: E731
    early, owners = events(wait=pd.Timedelta(0)), events(big_holders=True)
    runs = {'THE ANSWER: near-high and cluster, all sizes': go(e), 'the same, Rs 500 Cr or more': go(e500), 'twelve months': go(e, hold=252), 'twelve months, Rs 500 Cr or more': go(e500, hold=252),
            'waiting money in Nifty 500': go(e, idle=grow), 'near-high alone': go(pick(m, pt.KINDS[:1])), 'cluster alone': go(pick(m, pt.KINDS[1:])),
            'any insider buy': go(pick(m, pt.ANY_BUY, False)), 'any insider buy, Rs 500 Cr or more': go(pick(m, pt.ANY_BUY, False, True)),
            'every insider buy, no slots': pt.follow_all(pick(m, pt.ANY_BUY, False), panel.close, panel.sessions, start),
            'unknown 5% holders as owners': go(pick(owners)), "WRONG, trusting BSE's date": go(pick(early))}
    rows = [{'portfolio': k, **pt.stats(r['eq']), 'held': r['held'].mean(), **({'trades': len(r['trades']), 'won': (r['trades']['ret'] > 0).mean() * 100,
             'middle_trade': r['trades']['ret'].median() * 100, 'no_slot': r['no_slot']} if 'trades' in r else {})} for k, r in runs.items()]
    index = {k: v.iloc[start:].dropna() for k, v in level.items()}
    d = pd.DataFrame(rows + [{'portfolio': f'{k} (from {v.index[0]:%b %Y})', **pt.stats(v)} for k, v in index.items() if len(v)])
    show(d, list(d.columns), f'{panel.sessions[start]:%d %b %Y} TO {panel.sessions[-1]:%d %b %Y}, percent')
    y = pd.DataFrame({k: pt.by_year(r['eq']) for k, r in runs.items()} | {k: pt.by_year(v) for k, v in index.items() if len(v)}).T.reset_index(names='portfolio')
    show(y, list(y.columns), 'YEAR BY YEAR, percent')
    hi = close.rolling(250, min_periods=120).max().to_numpy()
    with np.errstate(invalid='ignore', divide='ignore'):
        near = panel.close / hi >= 0.95
    pool = panel.ok & np.isfinite(panel.close) & named
    rng = np.random.default_rng(20)
    for who, x, base in (('all sizes', e, pool), ('Rs 500 Cr or more', e500, pool & big)):
        mine = pt.stats(go(x)['eq'])['a_year']
        for name, q in (('same size of trading', base), ('also within 5% of their high', base & near)):
            a = np.array([pt.stats(go(pt.look_alikes(x, q, panel, rng))['eq'])['a_year'] for _ in range(RANDOM)])
            say(f'{who}: {RANDOM} random portfolios, {name}: middle {np.median(a):.1f}% a year, 5th to 95th {np.quantile(a, .05):.1f} to {np.quantile(a, .95):.1f}; '
                f'insiders {mine:.1f}, ahead of {(a < mine).mean() * 100:.1f}%')
    luck = np.random.default_rng(3)
    a = np.array([pt.stats(go(e.assign(_l=luck.random(len(e))).sort_values(['p', '_l']))['eq'])['a_year'] for _ in range(100)])
    say(f'names in a random order when slots are short: middle {np.median(a):.1f}, 5th to 95th {np.quantile(a, .05):.1f} to {np.quantile(a, .95):.1f}')
    s = lt.summary(m, panel)
    s = s[s['horizon'].eq(lt.DECIDES)]
    show(s[s['part'].eq('all')], ['label', 'cases', 'companies', 'mean', 'low', 'high', 'median', 'beat', 'mean_same_move', 'stopped'], 'EACH SIGNAL, SIX MONTHS AGAINST PEERS, after costs')
    y = s[~s['part'].isin(['all', 'early', 'late'])].pivot(index='label', columns='part', values='mean').reset_index()
    show(y, list(y.columns), 'BY YEAR')
    tr = runs['THE ANSWER: near-high and cluster, all sizes']['trades']
    w = pd.concat([tr.nlargest(6, 'made'), tr.nsmallest(6, 'made')])
    show(w.assign(company=[names.get(panel.lines[k]) for k in w['c']], bought=panel.sessions[w['p']], sold=panel.sessions[w['out']], pct=w['ret'] * 100),
         ['company', 'signal', 'bought', 'sold', 'pct'], 'BEST AND WORST TRADES BY MONEY')
    # a day of over 30% inside a trade may be a split we missed
    g = {k: v for k, v in px.assign(j=px.groupby('isin')['adj'].pct_change())[['isin', 'date', 'j']].query('abs(j) > 0.3').groupby('isin')}
    out = [{'company': names.get(panel.lines[r.c]), 'bought': panel.sessions[r.p], 'pct': r.ret * 100, 'day': x.date, 'move': x.j * 100} for r in tr.itertuples()
           if panel.lines[r.c] in g for x in g[panel.lines[r.c]].itertuples() if panel.sessions[r.p] < x.date <= panel.sessions[r.out]]
    show(pd.DataFrame(out, columns=['company', 'bought', 'pct', 'day', 'move']), ['company', 'bought', 'pct', 'day', 'move'], 'TRADES WITH A DAY OF OVER 30%')


def codes(listed: pd.DataFrame, panel) -> dict:
    d = listed[listed['isin'].astype('string').str.len().eq(12).fillna(False)]
    line = lt.line_of(d['isin'])
    return dict(zip(d['code'][line.isin(panel.lines)], line[line.isin(panel.lines)]))


if __name__ == '__main__':
    main()
