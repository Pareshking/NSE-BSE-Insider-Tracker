"""Everyone who is not an insider: placements, QIPs, stakes, buybacks, pledges, fund portfolios, foreign holdings (docs/OTHERS_TEST.md: the
rules, written before the first result). Reads only.

    python scripts/others_test.py --check     what is held, no return
    python scripts/others_test.py
"""
from __future__ import annotations

import sys

import numpy as np
import pandas as pd

import early_test as et
import research_test as rt
from research_test import Store, say, show
from insiders_clean import issues, longtest as lt, participants, portfolio_test as pt, sast as ss, track
from insiders_clean.entities import entity_key
from insiders_clean.old_insider import PROMOTER, is_market, last_day, number
from insiders_clean.panel import interval

TABLES = ('preferential', 'preferential_allottees', 'qip', 'qip_allottees', 'rights', 'buybacks', 'tenders', 'sast', 'bse_sast', 'encumbrances', 'bse_reg31',
          'shareholding', 'public_holders', 'mf_stock_month', 'mf_changes', 'market_flows', 'fpi_sector_flows', 'deals', 'results')
FEW = ('stage', 'allottee_category', 'issue_category', 'instruments', 'mode', 'action_type', 'regulation', 'is_promoter', 'holder_kind', 'held_back_reason', 'event_type', 'route', 'house_kind',
       'month', 'quarter_end', 'categories_status', 'link_status', 'series', 'source', 'client_type', 'category')
LATE = pd.Timedelta(days=7)            # BSE's date to the day it was surely on its site (docs/EARLY_TEST.md)
LIVE = pd.Timestamp('2025-10-08')      # where the live tables begin
FUND = ('mutual_fund', 'insurer', 'pension', 'pms_aif', 'fund_other', 'fpi')
INDIAN = ('mutual_fund', 'insurer', 'pension', 'pms_aif')
AWAY = ('stake: fund sells in the market', 'stake: other outsider sells in the market', 'deal: funds sell', 'MF month: houses sold 0.5%+', 'quarter: foreign holding down 1+ point',
        'quarter: mutual fund holding down 1+ point', 'pledge: created')
ROUNDS = 200


def check(st: Store) -> None:
    have = set(st.keys('clean/current/'))
    for t in TABLES:
        k = f'clean/current/{t}.parquet'
        if k not in have:
            say(t, 'NOT THERE')
            continue
        d = st.read(k)
        say(f'== {t}: {len(d)} rows; columns {list(d.columns)}')
        for c in d:
            if any(w in c.lower() for w in ('date', 'posted', '_ts', 'broadcast', 'quarter_end')) and 'text' not in c:
                x = pd.to_datetime(d[c], errors='coerce', utc=True)
                if x.notna().any():
                    say(f'     {c}: {x.min():%d %b %Y} to {x.max():%d %b %Y}, {int(x.notna().sum())} filled')
            if c in FEW:
                say(f'     {c}: {d[c].astype(str).value_counts().head(16).to_dict()}')


def day(s) -> pd.Series:
    x = pd.to_datetime(s, errors='coerce', utc=True)
    return x.dt.tz_convert('Asia/Kolkata').dt.tz_localize(None).dt.normalize() if getattr(s, 'dt', None) is not None and getattr(s.dt, 'tz', None) is not None else x.dt.tz_localize(None).dt.normalize()


def ev(d: pd.DataFrame, keep, name: str, value=None) -> pd.DataFrame:
    k = keep.fillna(False).astype(bool) if isinstance(keep, pd.Series) else np.full(len(d), bool(keep))
    d = d[k]
    return pd.DataFrame({'isin': d['isin'], 'day': d['day'], 'value': d[value] if value else np.nan, 'signal': name}).dropna(subset=['isin', 'day'])


def table(m: pd.DataFrame, panel, h: str, parts: dict, by: str, need: float) -> pd.DataFrame:
    """One row per signal at horizon `h` for each part (name -> (from year, to year)), and the reading of docs/OTHERS_TEST.md."""
    m = m[m['p'] >= 0]
    when = panel.sessions[m['p'].to_numpy()]
    m = m.assign(_y=when.year, _q=when.year * 100 + (when.month if by == 'month' else when.quarter))
    rows = []
    for sig, g in m.groupby('signal', sort=False):
        away = sig in AWAY
        cost, k, r, ok = 0.0 if away else lt.COST_PCT, -1 if away else 1, {'signal': sig}, []
        for part, (a, b) in parts.items():
            x = g[g['_y'].between(a, b) & g[f'gross_{h}'].notna()]
            v = x[f'gross_{h}'].to_numpy() - cost
            if not len(v):
                r[f'n {part}'] = 0
                ok.append(False)
                continue
            lo, hi = interval(v, x['_q'].to_numpy())
            same = x[f'moved_{h}'].mean() - cost
            r |= {f'n {part}': len(v), f'avg {part}': v.mean(), f'low {part}': lo, f'high {part}': hi, f'same {part}': same}
            if len(parts) == 1:
                r |= {'median': np.median(v), 'ahead %': (v > 0).mean() * 100, 'return': x[f'ret_{h}'].mean() - cost}
            ok.append(len(v) >= lt.MIN_CASES and (lo if k > 0 else -hi) > 0 and k * same > 0 and k * v.mean() >= need)
        rows.append(r | {'reading': ('early sign' if need else 'HOLDS') if all(ok) else '-'})
    return pd.DataFrame(rows)


def measured(events: list, panel) -> pd.DataFrame:
    e = pd.concat(events, ignore_index=True)
    e = e[e['isin'].isin(panel.lines) & (e['day'] <= panel.sessions[-1])]
    order = {k: i for i, k in enumerate(dict.fromkeys(e['signal']))}
    m = lt.measure(lt.space(e, panel.sessions), panel)
    return m.sort_values('signal', key=lambda s: s.map(order), kind='stable')


def on_day(panel, isin, d) -> np.ndarray:
    """The last close printed by the public day, unadjusted: what an offer price is set beside."""
    p, c = panel.sessions.searchsorted(pd.to_datetime(d).to_numpy(), side='right') - 1, panel.lines.get_indexer(isin)
    out = panel.raw.to_numpy()[np.maximum(p, 0), c]
    return np.where((p >= 0) & (c >= 0), out, np.nan)


def kinds(names: pd.Series) -> pd.Series:
    got = {n: participants.classify(n)[0] for n in names.dropna().unique()}
    return names.map(got)


def old_stakes(st: Store, code_line: dict, first: str, last: str) -> pd.DataFrame:
    s = pd.concat([st.read(k) for k in st.keys('research/early/bse/sast/') if first <= k[-15:-8] <= last], ignore_index=True)
    s = s[s['flag'].str.strip().str.startswith(('29', '7'))]
    side = s['Acq_Sale'].str.strip().str.upper()
    name = s['shareholdername'].astype('string')
    d = pd.DataFrame({'isin': pd.to_numeric(s['scrip_code'], errors='coerce').map(code_line), 'told': pd.to_datetime(s['NEWDT'], errors='coerce').dt.normalize(), 'traded': last_day(s['Acquisition_date']),
                      'who': name.map(entity_key), 'name': name, 'buy': side.eq('ACQ'), 'sell': side.eq('SALE'), 'pct': number(s['Acq_sale_Pct']), 'after': number(s['Acquisition_Pct_After']),
                      'market': is_market(s['FLD_MODE']), 'promoter': s['Fld_NameOfPG'].astype('string').fillna('').str.match(PROMOTER)})
    n = {'filings': len(d), 'company not found': int(d['isin'].isna().sum()), 'no day, or told before the trade or over 180 days after': 0}
    good = d['told'].notna() & (d['told'] >= d['traded']) & ((d['told'] - d['traded']).dt.days <= 180)
    n['no day, or told before the trade or over 180 days after'] = int((~good).sum())
    insider = set(zip(d.loc[d['promoter'], 'isin'], d.loc[d['promoter'], 'who']))
    d = d[good & d['isin'].notna()]
    d = d[~d['promoter'] & [x not in insider for x in zip(d['isin'], d['who'])]]
    n['by outsiders'] = len(d)
    lender = d['name'].fillna('').str.contains(ss.SECURITY_HOLDER) & ~(d['name'].fillna('').str.contains(ss.FUND_TRUSTEE) & ~d['name'].fillna('').str.contains(ss.LENDER_WORDS))
    d = d[~lender & ~d['name'].fillna('').str.contains(ss.FILING_AGENT) & d['market']]
    n['in the market'] = len(d)
    say(f'old stake filings {first} to {last}: {n}')
    return d.assign(day=d['told'] + LATE)


def stakes(d: pd.DataFrame, insiders: set) -> list:
    """`insiders`: (company, person) who ever filed as an insider there."""
    d = d[[x not in insiders for x in zip(d['isin'], d['who'])]].drop_duplicates(['isin', 'who', 'day', 'pct', 'buy'])
    d = d.assign(fund=kinds(d['name']).isin(FUND))
    say(f'outsiders\' market stake filings: {len(d)}, by funds {int(d["fund"].sum())}, buys {int(d["buy"].sum())}, by year {d["day"].dt.year.value_counts().sort_index().to_dict()}')
    return [ev(d, d['buy'] & d['fund'], 'stake: fund buys in the market'), ev(d, d['buy'] & ~d['fund'], 'stake: other outsider buys in the market'),
            ev(d, d['buy'] & d['after'].ge(5) & (d['after'] - d['pct']).lt(5), 'stake: an outsider first above 5%'),
            ev(d, d['sell'] & d['fund'], AWAY[0]), ev(d, d['sell'] & ~d['fund'], AWAY[1])]


def deal_signals(d: pd.DataFrame) -> list:
    b = lt.by_type(d)
    name = {'dom_fund_buy': 'deal: Indian funds buy', 'fpi_buy': 'deal: foreign funds buy', 'person_buy': 'deal: individuals buy', 'company_buy': 'deal: companies buy', 'fund_sell': 'deal: funds sell'}
    return [b.assign(signal=b['signal'].map(name))[['isin', 'day', 'value', 'signal']]]


def fund_portfolio(b: pd.DataFrame, w: dict, starts: dict, level: dict) -> None:
    """Indian funds' deals, Rs 500 Cr or more, as in docs/OTHERS_TEST.md."""
    import multiprocessing as mp
    panel, big = w['panel'], w['big']
    e = pt.entries(lt.measure(lt.space(b.assign(signal='x'), panel.sessions), panel), panel, ('x',))
    e = e[[panel.sessions[p] > w['sme'].get(panel.lines[k], pd.Timestamp(0)) and bool(big[p, k]) for p, k in zip(e['p'], e['c'])]].reset_index(drop=True)
    hi = w['close'].rolling(250, min_periods=120).max().to_numpy()
    with np.errstate(invalid='ignore', divide='ignore'):
        near = panel.close / hi >= 0.95
    base = panel.ok & np.isfinite(panel.close) & big & ~np.asarray(panel.lines.str.startswith('?'))
    k, sets = 'Indian funds', ('same size of trading', 'also within 5% of their high')
    s = {n: int(panel.sessions.searchsorted(pd.Timestamp(d))) for n, d in starts.items()}
    rt._G.clear()
    rt._G.update(panel=panel, e={k: {p: e[e['p'] >= p].reset_index(drop=True) for p in s.values()}}, pool={(k, sets[0]): base, (k, sets[1]): base & near})
    jobs = [(k, n, p, i) for n in sets for p in s.values() for i in range(ROUNDS)]
    with mp.get_context('fork').Pool() as pool:
        got = dict(zip(jobs, pool.map(rt._strong_job, jobs, chunksize=10)))
    for n, p in s.items():
        x = rt._G['e'][k][p]
        r = pt.simulate(x, panel.close, panel.sessions, p)
        mine = pt.stats(r['eq'])
        say(f'INDIAN FUNDS\' DEALS from {n}: {mine["a_year"]:.1f}% a year, worst fall {mine["worst_fall"]:.1f}, {r["held"].mean():.1f} held, {len(r["trades"])} trades, {len(x)} possible, '
            f'{int(near[x["p"], x["c"]].sum())} within 5% of their high; {({q: round(pt.stats(v.iloc[p:].dropna())["a_year"], 1) for q, v in level.items()})}; by year {pt.by_year(r["eq"])}')
        for q in sets:
            a = np.array([got[k, q, p, i] for i in range(ROUNDS)])
            say(f'    random, {q}: middle {np.median(a):.1f}, 5th to 95th {np.quantile(a, .05):.1f} to {np.quantile(a, .95):.1f}; funds ahead of {(a < mine["a_year"]).mean() * 100:.1f}%')


def out(t: pd.DataFrame, title: str) -> None:
    show(t, list(t.columns), title)


def early(st: Store) -> None:
    w = et.main(others=st)
    panel = w['panel']
    who = pd.DataFrame({'isin': w['t']['isin'], 'person_id': w['t']['name'].map(entity_key), 'seen': w['t']['told'] + LATE}).dropna()
    d = lt.deal_events(rt.clean_all_deals(st, w['find'], w['names'], 'research/early/nse/'), who, panel.sessions)
    d = d[d['isin'].isin(panel.lines)]
    e = deal_signals(d) + stakes(old_stakes(st, w['codes'], '2010-01', '2015-12'), set(zip(who['isin'], who['person_id']))) + [lt.random_picks(panel).assign(signal='control: random companies')]
    m = measured(e, panel)
    for h in ('6M', '12M'):
        out(table(m, panel, h, {'10-15': (2010, 2015)}, 'quarter', 0), f'2010 TO 2015, {h}, points against peers after costs')
    level = et.index_level(st, panel.sessions)
    fund_portfolio(e[0][e[0]['signal'].eq('deal: Indian funds buy')], w, {'Jul 2010': '2010-07-01'}, level)


def placements(st: Store, w: dict) -> tuple[list, list]:
    """(long signals, short signals)."""
    panel, find = w['panel'], w['find']
    old = pd.concat(st.many('research/nse/issues/'), ignore_index=True)
    live = {k: st.read(f'clean/current/{k}.parquet') for k in ('preferential', 'rights', 'qip', 'preferential_allottees', 'qip_allottees')}
    got = {}
    for kind in issues.KINDS:
        o = issues.clean_qip(old)[0] if kind == 'qip' else issues.clean_issues(None, kind, old)[0]
        n = live[kind]
        o = o[~o['app_id'].isin(set(n['app_id']))] if len(o) else o
        x = pd.concat([o, n], ignore_index=True)
        x['day'] = day(x['posted_on'])
        line = lt.line_of(x['isin'].astype('string')).where(lambda s: s.isin(panel.lines))
        x['isin'] = line.fillna(pd.Series([find(s, t) if isinstance(s, str) and pd.notna(t) else None for s, t in zip(x['symbol'], x['day'])], index=x.index))
        say(f'{kind}: {len(o)} old and {len(n)} live records, company found {int(x["isin"].notna().sum())}; by stage and year {x.groupby(["stage", x["day"].dt.year]).size().unstack(0).fillna(0).astype(int).to_dict()}')
        got[kind] = x
    p, q, r = got['preferential'], got['qip'], got['rights']
    ap, done = p[p['stage'].eq('in_principle')], p[p['stage'].eq('listing')]
    done = done.assign(gap=(pd.to_numeric(done['offer_price'], errors='coerce') / on_day(panel, done['isin'], done['day']) - 1) * 100)
    say(f'placement price against the last close, done: {done["gap"].describe().round(1).to_dict()}')
    long = [ev(ap, ap['allottee_category'].eq('PROMOTER'), 'placement approved: to promoters'), ev(ap, ap['allottee_category'].eq('NON_PROMOTER'), 'placement approved: to outsiders'),
            ev(ap, ap['allottee_category'].eq('MIXED'), 'placement approved: to both'), ev(done, done['gap'].between(0, 400), 'placement done: at or above the last close'),
            ev(done, done['gap'].between(-99, -20), 'placement done: 20%+ below the last close'), ev(q, q['stage'].eq('listing'), 'QIP done'), ev(r, r['stage'].eq('listing'), 'rights issue done')]
    a = live['preferential_allottees']
    a = a.assign(k=kinds(a['allottee'].astype('string')))
    ind, fpi = set(a.loc[a['k'].isin(INDIAN), 'app_id']), set(a.loc[a['k'].eq('fpi'), 'app_id'])
    ap = ap.assign(at=pd.to_numeric(ap['amount_total'], errors='coerce') / pd.to_numeric(ap['securities_proposed'], errors='coerce'))
    ap['gap'] = (ap['at'] / on_day(panel, ap['isin'], ap['day']) - 1) * 100
    say(f'placement price against the last close, approved: {ap["gap"].describe().round(1).to_dict()}')
    f = live['qip_allottees']
    part = f[f['category'].eq('Mutual fund')].groupby('app_id')['pct_of_issue'].sum()
    say(f'mutual funds\' part of a QIP, as filed: {part.describe().round(1).to_dict()}')
    scale = 1.0 if part.max() <= 1.5 else 100.0
    new = ap['day'] >= '2025-04-01'
    short = [ev(ap, new & ap['app_id'].isin(ind), 'placement approved: an Indian fund among the names'), ev(ap, new & ap['app_id'].isin(fpi), 'placement approved: a foreign fund among the names'),
             ev(ap, new & ap['gap'].between(0, 400), 'placement approved: at or above the last close'), ev(ap, new & ap['gap'].between(-80, -10), 'placement approved: 10%+ below the last close'),
             ev(q, q['stage'].eq('listing') & q['app_id'].isin(set(part[part >= 0.25 * scale].index)), 'QIP done: mutual funds took a quarter+')]
    return long, short


def recent(st: Store, w: dict, live_ins: pd.DataFrame) -> list:
    """Signals whose data begins in 2025."""
    panel = w['panel']
    cur = lambda t: st.read(f'clean/current/{t}.parquet').assign(isin=lambda d: lt.line_of(d['isin'].astype('string')))  # noqa: E731
    m = cur('mf_stock_month')
    m = m[m['house_kind'].eq('mf')].copy()
    m['day'] = pd.to_datetime(m['month'] + '-01') + pd.DateOffset(months=1) + pd.Timedelta(days=11)
    share = m['active_net'] / m['total_shares'] * 100
    m = m.assign(share=share)
    say(f'fund months {m["month"].nunique()}; shares net bought as % of the company: {share.describe().round(3).to_dict()}')
    e = [ev(m, m['houses_new'].ge(2) & m['active_net'].gt(0), 'MF month: 2+ houses new to it'), ev(m, m['houses_new'].ge(1) & m['houses_holding'].eq(m['houses_new']) & m['active_net_cr'].ge(1), 'MF month: first house in'),
         ev(m, share.ge(0.5), 'MF month: houses bought 0.5%+'), ev(m, share.le(-0.5), AWAY[3]), ev(m, (m['houses_adding'] - m['houses_cutting']).ge(5), 'MF month: 5+ more houses adding than cutting')]
    s = cur('shareholding')
    s['q'] = pd.to_datetime(s['quarter_end'])
    s = s[s['categories_status'].eq('ok') & s['q'].dt.strftime('%m-%d').isin(['03-31', '06-30', '09-30', '12-31'])].sort_values(['isin', 'q', 'submission_date'])
    s = s.drop_duplicates(['isin', 'q'], keep='first').assign(day=lambda d: day(d['submission_date']))
    g = s.groupby('isin')
    ok = (s['q'] - g['q'].shift()).dt.days.between(80, 100)
    fpi, mf = (s['fpi_pct'] - g['fpi_pct'].shift()).where(ok), (s['mf_pct'] - g['mf_pct'].shift()).where(ok)
    say(f'quarters compared {int(ok.sum())}, by quarter {s.loc[ok, "q"].dt.strftime("%b %Y").value_counts().to_dict()}')
    e += [ev(s, fpi.ge(1), 'quarter: foreign holding up 1+ point'), ev(s, fpi.le(-1), AWAY[4]), ev(s, mf.ge(1), 'quarter: mutual fund holding up 1+ point'), ev(s, mf.le(-1), AWAY[5])]
    x = cur('encumbrances')
    x['day'] = day(x['broadcast_date'])
    e += [ev(x, x['event_type'].eq('Creation'), 'pledge: created'), ev(x, x['event_type'].eq('Release'), 'pledge: released')]
    b = cur('buybacks')
    b['day'] = day(b['ex_date'])
    e.append(ev(b, True, 'buyback: from the ex-date'))
    # the last month public when the insider's buy was
    i = live_ins[live_ins['signal'].isin(pt.ANY_BUY)].sort_values('day').drop_duplicates(['isin', 'day'])
    i = pd.merge_asof(i.astype({'day': 'datetime64[ns]'}), m[['isin', 'day', 'share']].astype({'day': 'datetime64[ns]'}).assign(seen=lambda d: d['day']).sort_values('day'), on='day', by='isin', tolerance=pd.Timedelta(days=35))
    i = i[i['day'] >= m['day'].min()]
    e += [ev(i, i['share'].ge(0.1), 'insider buy, and funds bought last month'), ev(i, ~i['share'].ge(0.1), 'insider buy, and funds did not')]
    return e


def later(st: Store) -> None:
    w = rt.run(st, alone='others')
    panel = w['panel']
    live = st.read('clean/current/insider_trades.parquet').assign(isin=lambda d: lt.line_of(d['isin']))
    who = pd.concat([x[['isin', 'person_id']].assign(seen=pd.to_datetime(x['broadcast_date'])) for x in (w['t'], live)]).dropna()
    now = track.events(live, None, w['close'])
    (places, short), long = placements(st, w), []
    code = et.codes(et.scrips(st), panel)
    old = old_stakes(st, code, '2016-01', '2025-09')
    s = st.read('clean/current/bse_sast.parquet')
    s = s[~s['is_promoter'].astype(bool) & s['held_back_reason'].isna() & s['is_market'].astype(bool)]
    s = pd.DataFrame({'isin': lt.line_of(s['isin'].astype('string')), 'who': s['acquirer_id'], 'name': s['acquirer_name'].astype('string'), 'day': day(s['broadcast_ts']), 'buy': s['action_type'].eq('Acquisition').fillna(False).astype(bool),
                      'sell': s['action_type'].eq('Sale').fillna(False).astype(bool), 'pct': pd.to_numeric(s['pct_acquired'], errors='coerce').fillna(pd.to_numeric(s['pct_sold'], errors='coerce')), 'after': pd.to_numeric(s['post_stake_pct'], errors='coerce')})
    c = [*s]
    long += stakes(pd.concat([old[old['day'] < LIVE][c], s[s['day'] >= LIVE]], ignore_index=True), set(zip(who['isin'], who['person_id'])))
    ld = st.read('clean/current/deals.parquet').assign(isin=lambda d: lt.line_of(d['isin']))
    deals = pd.concat([w['deals'][pd.to_datetime(w['deals']['date']) < rt.NEW_FROM], ld[(pd.to_datetime(ld['date']) >= rt.NEW_FROM) & ld['is_primary'].astype('boolean').fillna(True)]], ignore_index=True)
    d = lt.deal_events(deals, who, panel.sessions)
    ds = deal_signals(d[d['isin'].isin(panel.lines)])
    m = measured(places, panel)
    out(table(m, panel, '6M', {'23-24': (2022, 2024), '25-26': (2025, 2026)}, 'quarter', 0), 'PLACEMENTS, QIPS, RIGHTS, SIX MONTHS, points against peers after costs')
    out(table(m, panel, '6M', {'all': (2022, 2026)}, 'quarter', 0), 'THE SAME AS ONE')
    out(table(m, panel, '3M', {'all': (2022, 2026)}, 'quarter', 0), 'THE SAME, THREE MONTHS')
    m = measured(long + ds + [lt.random_picks(panel).assign(signal='control: random companies')], panel)
    say(f'not bought, by reason: {pd.crosstab(m["signal"], m["why"]).to_dict("index")}')
    out(table(m, panel, '6M', {'16-21': (2016, 2021), '22-26': (2022, 2026)}, 'quarter', 0), '2016 ON, SIX MONTHS, points against peers after costs')
    out(table(m, panel, '6M', {'all': (2016, 2026)}, 'quarter', 0), '2016 ON AS ONE')
    y = m[m['p'] >= 0].assign(y=lambda q: panel.sessions[q['p'].to_numpy()].year)
    out(y.groupby(['signal', 'y'], sort=False)['gross_6M'].mean().unstack().sort_index(axis=1).reset_index(), 'BY YEAR, SIX MONTHS, before costs')
    n = measured(short + recent(st, w, now) + [x[x['day'] >= LIVE] for x in places + long + ds] + [lt.random_picks(panel, 60000).loc[lambda q: q['day'] >= LIVE].assign(signal='control: random companies')], panel)
    for h in ('3M', '1M', '6M'):
        out(table(n, panel, h, {'': (2025, 2026)}, 'month', 3), f'OCTOBER 2025 ON, {h}, points against peers after costs (three months decides)')
    ix = pd.concat(st.many('research/nse/indices/', ['date', 'symbol', 'close']) + st.many('indices/daily/nse/', ['date', 'symbol', 'close']), ignore_index=True)
    ix['date'] = pd.to_datetime(ix['date'])
    level = {k: ix[ix['symbol'].str.lower() == k.lower()].drop_duplicates('date').set_index('date')['close'].sort_index().reindex(panel.sessions).ffill() for k in ('Nifty 500', 'Nifty Smallcap 250')}
    fund_portfolio(ds[0][ds[0]['signal'].eq('deal: Indian funds buy')], w, {'2020': '2020-01-01', '2024': '2024-01-01'}, level)


if __name__ == '__main__':
    import r2_writer
    store = Store(r2_writer.r2_client(), r2_writer.BUCKET)
    if '--check' in sys.argv:
        check(store)
    else:
        early(store)
        later(store)
