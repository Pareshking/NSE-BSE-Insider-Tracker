"""The ten-year test of signals (docs/LONG_TEST.md: the rules, set before the first result). Pure functions, no I/O.

A company is its `line`: the first nine characters of the ISIN (issuer and share class), the same before and after a split.
"""
from __future__ import annotations

import re

import numpy as np
import pandas as pd

from . import adjust, signals, track
from .panel import CAP_PCT, ENTRY_WAIT, GROUPS, LOOK, MIN_DAILY_VALUE, MIN_TRADED, Panel, interval  # noqa: F401
from .panel import measure as _measure
from .symbols import line_of, symbol_lines  # noqa: F401

HORIZONS = {'1M': 21, '3M': 63, '6M': 126, '12M': 252}
DECIDES = '6M'
SPLIT_YEAR = 2022              # rules judged on the years before it, then once on it and after
COST_PCT = 0.5
PROVEN_MIN, PROVEN_PCT = 5, 5.0
MIN_CASES = 30
DOMESTIC = ('mutual_fund', 'insurer', 'pension', 'pms_aif')
LABELS = {**{k: v for k, v in track.SIGNALS.items() if k not in ('window_open_buy', 'fund_deal_buy')},
          'dom_fund_buy': 'Domestic fund buys in a bulk or block deal', 'fpi_buy': 'Foreign fund buys in a bulk or block deal',
          'person_buy': 'Individual buys in a bulk or block deal', 'company_buy': 'Company buys in a bulk or block deal',
          'proven_buy': 'Big investor with a good record so far buys', 'unproven_buy': 'Big investor without one buys',
          'fund_sell': 'Fund sells in a bulk or block deal', 'random': 'Control: companies picked at random'}
SALES = ('promoter_sell', 'officer_sell', 'fund_sell')


# --- prices -----------------------------------------------------------------

# A share's own market. NSE also prints other windows under the same ISIN (IL, foreign institutions trading at a premium: HDFCBANK 2016 at
# 1,146 beside 984 in EQ); they stand only when none of these printed that day.
MAIN_SERIES = ('EQ', 'BE', 'BZ', 'SM', 'ST', 'SZ')
SME_SERIES = ('SM', 'ST', 'SZ')
PAST_BAND = 0.75           # close / previous close under this in one session: past the widest daily band (20%), so the share count changed
LARGE_DIVIDEND = 0.10       # of the last close: money back to the holder, not a fall
# Taken from the owner's other project (Pareshking/Paresh: data/nse_prices/notes.json and its long price file, checked there against several sources),
# found by comparing 28.5 lakh closes on 26 Dec 2026: actions that NSE's list lacks or files without saying what they were.
KNOWN = {('INE529F01', '2018-08-29'): 10.0,       # SIGIND 1:10 consolidation
         ('INE792Z01', '2019-07-09'): 2 / 3,      # SIRCA, SME list
         ('INE358U01', '2019-07-25'): 5 / 7,      # ZOTA, SME list
         ('INE0J5801', '2023-11-02'): 5 / 9,      # JSLL bonus 4:5, SME list
         ('INE0J5801', '2025-06-12'): 0.2,        # JSLL split 10 to 2, SME list
         ('INE0FFK01', '2024-02-02'): 1 / 3,      # NPST, SME list
         ('INE266D01', '2024-04-10'): 0.5,        # GRAUWEIL bonus 1:1, while NSE had withdrawn dealings
         ('INE189B01', '2022-06-06'): 0.89}       # STYRENIX special dividend
KNOWN_BY_SYMBOL = {('ABIRLANUVO', '2016-01-20'): 0.4662, ('GRASIM', '2017-07-19'): 0.8029, ('ADANIENT', '2018-09-06'): 0.776,
                   ('CESC', '2018-10-30'): 0.826, ('AGI', '2019-08-19'): 0.263, ('HSIL', '2019-08-19'): 0.263,
                   ('INFIBEAM', '2025-06-26'): 0.8933}       # rights 67:267       # demergers, at the ex-date's own fall


def one_series(nse: pd.DataFrame, bse: pd.DataFrame | None) -> pd.DataFrame:
    """One row per line and day: NSE's own market (MAIN_SERIES, the most traded), and BSE's for a day a company that has been on NSE did
    not trade there (so one that left NSE keeps its price). Marked exchange 'NSE' throughout, as one run of prices."""
    n = adjust.regular_series(nse)
    n = n.assign(full=n['isin'], isin=line_of(n['isin']), src='NSE')
    parts = [n]
    if bse is not None and len(bse):
        b = bse.assign(full=bse['isin'], isin=line_of(bse['isin']), src='BSE')
        parts.append(b[b['isin'].isin(set(n['isin']))])
    p = pd.concat(parts, ignore_index=True)
    main = p['series'].astype(str).str.strip().str.upper().isin(MAIN_SERIES) if 'series' in p else True
    p['sme'] = p['series'].astype(str).str.strip().str.upper().isin(SME_SERIES) if 'series' in p else False
    p = p[p['close'] > 0].assign(_r=np.where(p['src'].ne('NSE'), 2, np.where(main, 0, 1))[p['close'] > 0], value=lambda d: d['value'].fillna(0))
    p = p.sort_values(['isin', 'date', '_r', 'value'], ascending=[True, True, True, False]).drop_duplicates(['isin', 'date'])
    # A thinly traded share's BSE print between two NSE sessions that agree with each other and not with it (Mro-Tek, 5 Feb 2021: 21.70
    # on BSE, 36 and 34 on NSE around it) is another market's price, not a fall and a rise.
    on = p['src'].eq('NSE')
    last = p['close'].where(on).groupby(p['isin']).ffill()
    after = p['close'].where(on).groupby(p['isin']).bfill()
    apart = lambda a, b: (a / b - 1).abs()  # noqa: E731
    p = p[on | last.isna() | after.isna() | ~(apart(after, last).le(0.2) & apart(p['close'], last).gt(0.25) & apart(p['close'], after).gt(0.25))]
    return p.drop(columns='_r').assign(exchange='NSE', series='EQ').reset_index(drop=True)


def adjusted(px: pd.DataFrame, actions: pd.DataFrame | None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(px with `adj`, factors). The site's own rule for which resets are splits, bonuses and demergers (adjust.py), with what ten
    years of NSE's action list allow: a clean ratio with nothing filed counts only when the ISIN changed that day or the price is
    BSE's (penny shares reset after a halt read as bonuses), and rights issues, dividends of 10% or more and KNOWN are taken out."""
    acts = actions.assign(isin=line_of(actions['isin'])) if actions is not None and len(actions) else actions
    f = adjust.implied_factors(px, actions=acts, scheme_fall=adjust.SCHEME_FALL)
    f = history_factors(f, px, acts)
    use = f['factor'].where(f['kind'].isin(adjust.KIND_ADJUSTED) & (f['factor'] > 0), 1.0).fillna(1.0)
    f = f.assign(_f=use).sort_values(['isin', 'date'], ascending=[True, False])
    after = f.groupby('isin', sort=False)['_f'].cumprod() / f['_f']      # factors of every later session
    out = px.merge(f.assign(_m=after)[['isin', 'date', '_m']], on=['isin', 'date'], how='left')
    out['adj'] = out['close'] * out.pop('_m').fillna(1.0)
    return out, f.drop(columns='_f')


DIVIDEND = re.compile(r'r[se]\.?\s*(\d+(?:\.\d+)?)\s*(?:/-)?\s*per\s*sh', re.I)


def history_factors(f: pd.DataFrame, px: pd.DataFrame, acts: pd.DataFrame | None) -> pd.DataFrame:
    f = f.sort_values(['isin', 'date']).reset_index(drop=True)
    if {'full', 'src'} <= set(px):
        f = f.merge(px[['isin', 'date', 'full', 'src', *(['sme'] if 'sme' in px else [])]], on=['isin', 'date'], how='left')
        same = f['full'].eq(f.groupby('isin')['full'].shift()) & f['src'].eq('NSE')
        f.loc[same & f['kind_basis'].eq('ratio'), ['kind', 'kind_basis']] = 'other_large', 'nothing_filed'
        f = f.drop(columns=['full', 'src'])
    done = f['kind'].isin(adjust.KIND_ADJUSTED)
    if acts is not None and len(acts):
        num = lambda c: pd.to_numeric(acts[c], errors='coerce') if c in acts else pd.Series(np.nan, index=acts.index)  # noqa: E731
        r = acts['ratio'].astype(str).str.extract(r'^(\d+):(\d+)$').astype(float) if 'ratio' in acts else pd.DataFrame({0: num('x'), 1: num('x')})
        a = pd.DataFrame({'isin': acts['isin'], 'ex': pd.to_datetime(acts['ex_date'], errors='coerce').dt.normalize(), 'purpose': acts['purpose'],
                          'new': r[0], 'held': r[1], 'at': num('rights_issue_price'), 'div': num('dividend_per_share')}).dropna(subset=['isin', 'ex'])
        if 'subject' in acts:      # 'Dividend - Rs 9.50/- Per Share': the '/-' of older lines hid the amount
            said = acts['subject'].map(lambda s: sum(float(x) for x in DIVIDEND.findall(str(s))) or np.nan)
            a['div'] = a['div'].fillna(said.reindex(a.index))
        a['div'] = a['div'].where(a['purpose'].eq('dividend'))
        a = a[(a['purpose'].eq('rights') & a['at'].notna() & a['new'].gt(0)) | a['div'].gt(0)]
        a = a.sort_values('ex').astype({'ex': 'datetime64[ns]'})
        left = f.reset_index()[['index', 'isin', 'date']].sort_values('date').astype({'date': 'datetime64[ns]'})
        hit = pd.merge_asof(a, left, left_on='ex', right_on='date', by='isin', direction='forward', tolerance=pd.Timedelta(days=10)).dropna(subset=['index'])
        for i, g in hit.groupby(hit['index'].astype(int)):
            was, now = f.at[i, 'last_close'], f.at[i, 'close']
            if done[i] or not was > 0:
                continue
            x, basis = 1.0, []
            q = g[g['purpose'].eq('rights') & (g['at'] < was)].drop_duplicates(['new', 'held', 'at'])
            if len(q):
                q = q.iloc[0]
                x, basis = (q['held'] * was + q['new'] * q['at']) / ((q['held'] + q['new']) * was), ['rights']
            d = g.drop_duplicates(['purpose', 'div'])['div'].sum()
            if d >= LARGE_DIVIDEND * was and was - now >= d / 2:
                x, basis = x * now / (now + d), basis + ['large_dividend']
            if basis:
                f.loc[i, ['factor', 'kind', 'kind_basis']] = x, 'split_bonus', '+'.join(basis)
        r = pd.DataFrame({'isin': acts['isin'], 'ex': pd.to_datetime(acts['ex_date'], errors='coerce').dt.normalize()})
        r = r[acts['purpose'].eq('rights')].dropna().drop_duplicates()
        unread = pd.MultiIndex.from_frame(f[['isin', 'date']]).isin(pd.MultiIndex.from_frame(r))
    else:
        unread = np.zeros(len(f), dtype=bool)
    # NSE lists no splits or bonuses for most of its SME board, and BSE's rights lines carry no terms (Sandur Manganese, 26 Jul 2022).
    # A close more than 25% down in one session is past any daily band there, so the whole fall is taken as the share count's; the
    # day's own move, 20% at most, goes with it. The main board is left alone: shares with futures have no band (Yes Bank, March 2020).
    fell = f['close'] / f['last_close'] < PAST_BAND
    fell &= (f['date'] - f.groupby('isin')['date'].shift()).dt.days.le(10) & ~f['kind'].isin(adjust.KIND_ADJUSTED)
    small = f['sme'].fillna(False).astype(bool) if 'sme' in f else pd.Series(False, index=f.index)
    small &= small.groupby(f['isin']).shift(fill_value=False)
    for hit, basis in ((fell & small, 'past_band'), (fell & unread, 'rights_no_terms')):
        f.loc[hit, 'factor'] = f['close'] / f['last_close']
        f.loc[hit, ['kind', 'kind_basis']] = 'split_bonus', basis
    f = f.drop(columns='sme', errors='ignore')
    day = f['date'].dt.strftime('%Y-%m-%d')
    sym = f['symbol'].astype(str) if 'symbol' in f else pd.Series('', index=f.index)
    want = {d for _, d in (*KNOWN, *KNOWN_BY_SYMBOL)}
    for i in f.index[day.isin(want)]:
        x = KNOWN.get((f.at[i, 'isin'], day[i])) or KNOWN_BY_SYMBOL.get((sym[i], day[i]))
        if x:
            f.loc[i, ['factor', 'kind', 'kind_basis']] = x, 'split_bonus', 'known'
    return f


# --- which company a filing is about ------------------------------------------

class LineMaster:
    """Stands in for securities.SecurityMaster where the symbol has already been turned into its line."""

    def __init__(self, names: dict):
        self.names = names

    def resolve(self, exchange, symbol=None, isin=None, name=None, day=None):
        return (symbol, 'symbol') if symbol in self.names else (None, 'unmatched')

    def writer_isin(self, isin, symbol=None, name=None):
        return isin

    def record(self, isin):
        return {'isin': isin, 'display_name': self.names.get(isin), 'nse_symbol': isin, 'bse_code': None, 'market_cap': None}


def market_caps(line: pd.Series, day: pd.Series, held: pd.Series, pct: pd.Series, panel: Panel) -> pd.DataFrame:
    """Market cap on each filing's day (columns symbol, date, market_cap, as market_cap.load_daily). A filing gives shares
    held and the % of the company they are, so the shares in issue follow; the middle of the five filings nearest in time is
    used (a holding under 0.5% is too rounded to divide by). Carried across splits by the adjusted price."""
    d = pd.DataFrame({'line': line, 'day': pd.to_datetime(day), 'held': pd.to_numeric(held, errors='coerce'),
                      'pct': pd.to_numeric(pct, errors='coerce')}).dropna(subset=['line', 'day'])
    pos = panel.sessions.searchsorted(d['day'].to_numpy(), side='right') - 1
    d = d[pos >= 0].assign(p=pos[pos >= 0])
    c = panel.lines.get_indexer(d['line'])
    d = d[c >= 0].assign(c=c[c >= 0])
    d['raw'] = panel.raw.to_numpy()[d['p'], d['c']]
    d['adj'] = panel.close[d['p'], d['c']]
    good = d[(d['pct'].between(0.5, 100)) & (d['held'] > 0) & (d['adj'] > 0)]
    good = good.assign(units=good['held'] / good['pct'] * 100 * good['raw'] / good['adj']).drop_duplicates(['line', 'day', 'units'])
    obs = {k: (g['day'].to_numpy(), g['units'].to_numpy()) for k, g in good.groupby('line')}
    ask = d.drop_duplicates(['line', 'day'])
    cap = []
    for k, t, a in zip(ask['line'], ask['day'].to_numpy(), ask['adj']):
        if k not in obs:
            cap.append(np.nan)
            continue
        near = np.argsort(np.abs(obs[k][0] - t), kind='stable')[:5]
        cap.append(float(np.median(obs[k][1][near])) * a)
    return pd.DataFrame({'symbol': ask['line'].to_numpy(), 'date': ask['day'].dt.normalize().to_numpy(), 'market_cap': cap}).dropna()


# --- events -------------------------------------------------------------------

def deal_events(deals: pd.DataFrame, insider_names: pd.DataFrame, sessions: pd.DatetimeIndex) -> pd.DataFrame:
    """Per client, company and day, the deals that count: isin, day, client, name, type, value (net, + a buy). `insider_names`:
    isin, person_id, seen of every filing."""
    d = deals[deals['isin'].notna() & ~deals['client_is_market_maker'].astype(bool) & ~deals['needs_review'].astype(bool)].copy()
    d['day'] = pd.to_datetime(d['date']).dt.normalize()
    first = insider_names.groupby(['isin', 'person_id'])['seen'].min()
    seen = pd.Series([first.get((i, c)) for i, c in zip(d['isin'], d['client_id'])], index=d.index, dtype='datetime64[ns]')
    d = d[~(seen <= d['day'] + pd.Timedelta(days=10))]
    key = d['investor_group_id'] if 'investor_group_id' in d else d['client_id']
    d['client'] = key.where(key.notna(), d['client_id'])
    g = d.groupby(['isin', 'day', 'client', 'client_type'], as_index=False).agg(signed_value=('signed_value', 'sum'), name=('client_name', 'first'))
    return g.rename(columns={'client_type': 'type', 'signed_value': 'value'})


def by_type(d: pd.DataFrame) -> pd.DataFrame:
    """The signals read from who dealt that day, all of a type added up."""
    out = []
    for name, types, side in (('dom_fund_buy', DOMESTIC, 1), ('fpi_buy', ('fpi',), 1), ('person_buy', ('individual',), 1),
                              ('company_buy', ('corporate',), 1), ('fund_sell', signals.FUND_TYPES, -1)):
        net = d[d['type'].isin(types)].groupby(['isin', 'day'])['value'].sum() * side
        out.append(net[net >= track.MIN_VALUE].reset_index().assign(signal=name))
    return pd.concat(out, ignore_index=True)


def by_record(d: pd.DataFrame, panel: Panel) -> pd.DataFrame:
    """Non-fund buyers read on their own record so far: proven or unproven (docs/LONG_TEST.md). Only deals whose three
    months had ended before the day count, so nothing later is used."""
    b = d[(d['value'] >= track.MIN_VALUE) & d['type'].isin(('individual', 'corporate', 'trust', 'pms_aif', 'unknown'))]
    spaced = [track._space(g, panel.sessions) for _, g in b.groupby('client')]
    if not spaced:
        return pd.DataFrame(columns=['isin', 'day', 'value', 'signal'])
    m = measure(pd.concat(spaced, ignore_index=True).assign(signal='deal'), panel)
    h, rows = HORIZONS['3M'], []
    for _, g in m.groupby('client'):
        g = g.sort_values('day')
        done, x = g['p'].to_numpy() + h, g['gross_3M'].to_numpy()
        for i, (isin, day, v) in enumerate(zip(g['isin'], g['day'], g['value'])):
            now = panel.sessions.searchsorted(day, side='right') - 1
            past = x[(done <= now) & (g['p'].to_numpy() >= 0) & np.isfinite(x)]
            if len(past) >= PROVEN_MIN:
                good = past.mean() > PROVEN_PCT and (past > 0).mean() > 0.5
                rows.append({'isin': isin, 'day': day, 'value': v, 'signal': 'proven_buy' if good else 'unproven_buy'})
    return pd.DataFrame(rows, columns=['isin', 'day', 'value', 'signal'])


def random_picks(panel: Panel, n: int = 5000, seed: int = 11) -> pd.DataFrame:
    """The control: any buyable company on any day. It must come out at about nothing before costs, or the measure is wrong."""
    p, c = np.nonzero(panel.ok)
    i = np.random.default_rng(seed).integers(0, len(p), n)
    return pd.DataFrame({'isin': panel.lines[c[i]], 'day': panel.sessions[p[i]], 'value': np.nan, 'signal': 'random'})


def space(ev: pd.DataFrame, sessions: pd.DatetimeIndex) -> pd.DataFrame:
    return pd.concat([track._space(g.reset_index(drop=True), sessions) for _, g in ev.groupby('signal')], ignore_index=True)


# --- measuring ----------------------------------------------------------------

def measure(ev: pd.DataFrame, panel: Panel) -> pd.DataFrame:
    return _measure(ev, panel, HORIZONS)


def summary(m: pd.DataFrame, panel: Panel) -> pd.DataFrame:
    """One row per signal, part ('all', 'early', 'late', each year) and horizon."""
    m = m[m['p'] >= 0]
    when = panel.sessions[m['p'].to_numpy()]
    m = m.assign(year=when.year, quarter=when.year * 10 + when.quarter)
    rows = []
    for sig, g in m.groupby('signal'):
        cost = 0.0 if sig in SALES else COST_PCT
        parts = {'all': g, 'early': g[g['year'] < SPLIT_YEAR], 'late': g[g['year'] >= SPLIT_YEAR],
                 **{str(y): x for y, x in g.groupby('year')}}
        for part, d in parts.items():
            for h in HORIZONS:
                x = d[d[f'gross_{h}'].notna()]
                if x.empty:
                    continue
                v = x[f'gross_{h}'].to_numpy() - cost
                lo, hi = interval(v, x['quarter'].to_numpy()) if part in ('all', 'early', 'late') else (np.nan, np.nan)
                mv = x[f'moved_{h}'].dropna() - cost
                rows.append({'signal': sig, 'label': LABELS.get(sig, sig), 'part': part, 'horizon': h, 'cases': len(v),
                             'companies': x['isin'].nunique(), 'mean': v.mean(), 'low': lo, 'high': hi, 'median': np.median(v),
                             'beat': (v > 0).mean() * 100, 'mean_same_move': mv.mean() if len(mv) else np.nan,
                             'mean_return': x[f'ret_{h}'].mean() - cost, 'stopped': int(x[f'stopped_{h}'].sum()),
                             'mean_if_stopped_lost_all': x[f'wiped_{h}'].mean() - cost})
    return pd.DataFrame(rows)


def verdict(s: pd.DataFrame, signal: str) -> str:
    """'holds' or 'not shown to work', by the rule of docs/LONG_TEST.md."""
    d = s[(s['signal'] == signal) & (s['horizon'] == DECIDES)].set_index('part')
    if not {'early', 'late'} <= set(d.index):
        return 'not shown to work'
    k = -1 if signal in SALES else 1
    edge = 'high' if k < 0 else 'low'
    ok = all(d.at[p, 'cases'] >= MIN_CASES and k * d.at[p, edge] > 0 and k * d.at[p, 'mean_same_move'] > 0 for p in ('early', 'late'))
    return 'holds' if ok else 'not shown to work'


def audit(ev: pd.DataFrame, panel: Panel, nifty: pd.Series, today: set) -> pd.DataFrame:
    """The site's present way of measuring and each correction in turn, on the same events (six months, no costs):
    `today` = lines the site's study universe holds now."""
    m = measure(ev, panel)
    n, h = len(panel.sessions), HORIZONS[DECIDES]
    ix = nifty.reindex(panel.sessions).ffill().to_numpy()
    s = panel.sessions.searchsorted(m['day'].to_numpy(), side='right')
    c = np.array([panel.col.get(i, 0) for i in m['isin']])
    ok = (s + h < n) & m['isin'].isin(panel.lines).to_numpy()
    s0, s1 = np.where(ok, s, 0), np.where(ok, s + h, 0)
    exact = np.where(ok, (panel.exact[s1, c] / panel.exact[s0, c] - 1) * 100, np.nan)
    last = np.where(ok & np.isfinite(panel.exact[s0, c]), (panel.close[s1, c] / panel.exact[s0, c] - 1) * 100, np.nan)
    nif = np.where(ok, (ix[s1] / ix[s0] - 1) * 100, np.nan)
    m = m.assign(site=np.where(m['isin'].isin(today), exact - nif, np.nan), all_companies=exact - nif, last_price=last - nif,
                 against_peers=m[f'gross_{DECIDES}'])
    rows = []
    for sig, g in m.groupby('signal'):
        for way in ('site', 'all_companies', 'last_price', 'against_peers'):
            x = g[way].dropna()
            rows.append({'signal': sig, 'way': way, 'cases': len(x), 'median': x.median(), 'mean': x.mean()})
    return pd.DataFrame(rows)
