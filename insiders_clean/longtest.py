"""The ten-year test of signals (docs/LONG_TEST.md: the rules, set before the first result). Pure functions, no I/O.

A company is its `line`: the first nine characters of the ISIN (issuer and share class), the same before and after a split.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import adjust, signals, track

HORIZONS = {'1M': 21, '3M': 63, '6M': 126, '12M': 252}
DECIDES = '6M'
SPLIT_YEAR = 2022              # rules judged on the years before it, then once on it and after
COST_PCT = 0.5
CAP_PCT = 300.0
LOOK, MIN_TRADED, MIN_DAILY_VALUE = 60, 40, 10e5
GROUPS, MOVE_GROUPS, MOVE_SESSIONS = 5, 3, 126
ENTRY_WAIT = 5
PROVEN_MIN, PROVEN_PCT = 5, 5.0
MIN_CASES = 30
DOMESTIC = ('mutual_fund', 'insurer', 'pension', 'pms_aif')
LABELS = {**{k: v for k, v in track.SIGNALS.items() if k not in ('window_open_buy', 'fund_deal_buy')},
          'dom_fund_buy': 'Domestic fund buys in a bulk or block deal', 'fpi_buy': 'Foreign fund buys in a bulk or block deal',
          'person_buy': 'Individual buys in a bulk or block deal', 'company_buy': 'Company buys in a bulk or block deal',
          'proven_buy': 'Big investor with a good record so far buys', 'unproven_buy': 'Big investor without one buys',
          'fund_sell': 'Fund sells in a bulk or block deal', 'random': 'Control: companies picked at random'}
SALES = ('promoter_sell', 'officer_sell', 'fund_sell')


def line_of(isin: pd.Series) -> pd.Series:
    return isin.astype(str).str[:9]


# --- prices -----------------------------------------------------------------

def one_series(nse: pd.DataFrame, bse: pd.DataFrame | None) -> pd.DataFrame:
    """One row per line and day: NSE's most traded regular series, and BSE's for a day a company that has been on NSE did
    not trade there (so one that left NSE keeps its price). Marked exchange 'NSE' throughout, as one run of prices."""
    n = adjust.regular_series(nse)
    n = n.assign(isin=line_of(n['isin']), src='NSE')
    parts = [n]
    if bse is not None and len(bse):
        b = bse.assign(isin=line_of(bse['isin']), src='BSE')
        parts.append(b[b['isin'].isin(set(n['isin']))])
    p = pd.concat(parts, ignore_index=True)
    p = p[p['close'] > 0].assign(_r=lambda d: d['src'].ne('NSE').astype(int), value=lambda d: d['value'].fillna(0))
    p = p.sort_values(['isin', 'date', '_r', 'value'], ascending=[True, True, True, False]).drop_duplicates(['isin', 'date'])
    return p.drop(columns='_r').assign(exchange='NSE', series='EQ').reset_index(drop=True)


def adjusted(px: pd.DataFrame, actions: pd.DataFrame | None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(px with `adj`, factors). The site's own rule for which resets are splits, bonuses and demergers (adjust.py)."""
    acts = actions.assign(isin=line_of(actions['isin'])) if actions is not None and len(actions) else actions
    f = adjust.implied_factors(px, actions=acts)
    use = f['factor'].where(f['kind'].isin(adjust.KIND_ADJUSTED) & (f['factor'] > 0), 1.0).fillna(1.0)
    f = f.assign(_f=use).sort_values(['isin', 'date'], ascending=[True, False])
    after = f.groupby('isin', sort=False)['_f'].cumprod() / f['_f']      # factors of every later session
    out = px.merge(f.assign(_m=after)[['isin', 'date', '_m']], on=['isin', 'date'], how='left')
    out['adj'] = out['close'] * out.pop('_m').fillna(1.0)
    return out, f.drop(columns='_f')


class Panel:
    """Sessions x lines: adjusted close carried forward, what traded, and each day's buyable groups."""

    def __init__(self, px: pd.DataFrame, min_lines: int = 300):
        on_nse = px[px['src'] == 'NSE'] if 'src' in px else px
        n = on_nse.groupby('date')['isin'].size()
        self.sessions = pd.DatetimeIndex(n[n >= min_lines].index).sort_values()
        self.lines = pd.Index(sorted(px['isin'].unique()))
        self.col = {k: i for i, k in enumerate(self.lines)}
        p = px[px['date'].isin(self.sessions)]
        r, c = self.sessions.get_indexer(p['date']), self.lines.get_indexer(p['isin'])
        shape = (len(self.sessions), len(self.lines))

        def grid(v):
            g = np.full(shape, np.nan)
            g[r, c] = np.asarray(v, dtype=float)
            return g
        self.exact = grid(p['adj'])
        self.close = pd.DataFrame(self.exact, index=self.sessions, columns=self.lines).ffill().to_numpy()
        self.raw = pd.DataFrame(grid(p['close']), index=self.sessions, columns=self.lines).ffill()
        self.traded = np.isfinite(self.exact)
        self.last = np.where(self.traded.any(0), shape[0] - 1 - self.traded[::-1].argmax(0), -1)
        locked = (p['open'].eq(p['high']) & p['high'].eq(p['low']) & (p['close'] > p['prev_close'] * 1.015)).to_numpy()
        self.locked_up = grid(locked) == 1
        val = pd.DataFrame(np.nan_to_num(grid(p['value'])))
        med = val.rolling(LOOK, min_periods=LOOK).median().to_numpy()
        days = pd.DataFrame(self.traded.astype(float)).rolling(LOOK, min_periods=LOOK).sum().to_numpy()
        self.ok = (np.nan_to_num(med) >= MIN_DAILY_VALUE) & (np.nan_to_num(days) >= MIN_TRADED)
        self.med, self._g, self._m = med, {}, {}

    def groups(self, p: int) -> tuple[np.ndarray, np.ndarray]:
        """Per line at session p: its traded-value group (0 the least traded; -1 not buyable), and that group cut again by
        the past six months' move (-1 without six months of prices)."""
        if p not in self._g:
            g = np.full(len(self.lines), -1)
            m = g.copy()
            i = np.flatnonzero(self.ok[p])
            if len(i) >= GROUPS * MOVE_GROUPS:
                g[i] = pd.Series(self.med[p, i]).rank(method='first').sub(1).floordiv(len(i) / GROUPS).astype(int).clip(0, GROUPS - 1)
                if p >= MOVE_SESSIONS:
                    mv = self.close[p] / self.close[p - MOVE_SESSIONS]
                    for k in range(GROUPS):
                        j = np.flatnonzero((g == k) & np.isfinite(mv))
                        if len(j) >= MOVE_GROUPS:
                            m[j] = k * MOVE_GROUPS + pd.Series(mv[j]).rank(method='first').sub(1).floordiv(len(j) / MOVE_GROUPS) \
                                .astype(int).clip(0, MOVE_GROUPS - 1)
            self._g[p] = (g, m)
        return self._g[p]

    def ret(self, p: int, h: int) -> np.ndarray:
        """Percent from session p to p+h for every line, at the last price traded by then, cut at CAP_PCT."""
        with np.errstate(invalid='ignore', divide='ignore'):
            return np.minimum((self.close[p + h] / self.close[p] - 1) * 100, CAP_PCT)

    def peers(self, p: int, h: int) -> tuple[np.ndarray, np.ndarray]:
        """Average return from p to p+h of each traded-value group, and of each group by past move."""
        if (p, h) not in self._m:
            r, out = self.ret(p, h), []
            for g, k in zip(self.groups(p), (GROUPS, GROUPS * MOVE_GROUPS)):
                j = (g >= 0) & np.isfinite(r)
                n = np.bincount(g[j], minlength=k)
                with np.errstate(invalid='ignore', divide='ignore'):
                    out.append(np.where(n > 0, np.bincount(g[j], weights=r[j], minlength=k) / n, np.nan))
            self._m[(p, h)] = tuple(out)
        return self._m[(p, h)]


# --- which company a filing is about ------------------------------------------

def symbol_lines(nse: pd.DataFrame):
    """(symbol, day) -> line, from the price files: the company that used the symbol that day; for a symbol taken later, the
    company that uses it if it was trading then (NSE lists old filings under the present symbol). None when neither."""
    n = nse.assign(line=line_of(nse['isin']))
    span = n.groupby(['symbol', 'line'])['date'].agg(['min', 'max']).reset_index()
    by = {s: list(zip(g['min'], g['max'], g['line'])) for s, g in span.groupby('symbol')}
    life = n.groupby('line')['date'].agg(['min', 'max'])
    life = {k: (a, b) for k, a, b in zip(life.index, life['min'], life['max'])}
    near = pd.Timedelta(days=15)

    def find(symbol, day):
        c = by.get(str(symbol).strip().upper(), [])
        if pd.isna(day):
            return None
        hit = [x for a, b, x in c if a - near <= day <= b + near]
        if not hit:
            hit = [x for _, _, x in c if life[x][0] - near <= day <= life[x][1] + near]
        return hit[0] if len(set(hit)) == 1 else None
    return find


class LineMaster:
    """Stands in for securities.SecurityMaster where the symbol has already been turned into its line."""

    def __init__(self, names: dict):
        self.names = names

    def resolve(self, exchange, symbol=None, isin=None, name=None):
        return (symbol, 'symbol') if symbol in self.names else (None, 'unmatched')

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
    """Per client, company and day, the deals that count: isin, day, client, type, value (net, + a buy). `insider_names`:
    isin, person_id, seen of every filing."""
    d = deals[deals['isin'].notna() & ~deals['client_is_market_maker'].astype(bool) & ~deals['needs_review'].astype(bool)].copy()
    d['day'] = pd.to_datetime(d['date']).dt.normalize()
    first = insider_names.groupby(['isin', 'person_id'])['seen'].min()
    seen = pd.Series([first.get((i, c)) for i, c in zip(d['isin'], d['client_id'])], index=d.index, dtype='datetime64[ns]')
    d = d[~(seen <= d['day'] + pd.Timedelta(days=10))]
    key = d['investor_group_id'] if 'investor_group_id' in d else d['client_id']
    d['client'] = key.where(key.notna(), d['client_id'])
    g = d.groupby(['isin', 'day', 'client', 'client_type'], as_index=False)['signed_value'].sum()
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
    """Per event: `p` the entry session (-1 when it could not be bought, `why` says so), `gross_{h}` return less the average
    of its traded-value group, `moved_{h}` less the group with the same past move, `stopped_{h}` no trade left by then."""
    ev = ev.reset_index(drop=True).copy()
    n = len(panel.sessions)
    start = panel.sessions.searchsorted(ev['day'].to_numpy(), side='right')
    col = np.array([panel.col.get(i, -1) for i in ev['isin']], dtype=int)
    P, why = np.full(len(ev), -1), np.array(['ok'] * len(ev), dtype=object)
    res = {f'{k}_{h}': np.full(len(ev), np.nan) for h in HORIZONS for k in ('ret', 'gross', 'moved', 'wiped')}
    stop = {h: np.zeros(len(ev), dtype=bool) for h in HORIZONS}
    size = np.full(len(ev), -1)
    for i, (s, c) in enumerate(zip(start, col)):
        if c < 0:
            why[i] = 'no price'
            continue
        days = np.flatnonzero(panel.traded[s:s + ENTRY_WAIT, c])
        if not len(days):
            why[i] = 'did not trade within five sessions' if s < n else 'after the last price'
            continue
        p = s + days[0]
        g, m = panel.groups(p)
        if g[c] < 0:
            why[i] = 'too little trading'
            continue
        if panel.locked_up[p, c]:
            why[i] = 'locked at the upper band'
            continue
        P[i], size[i] = p, g[c]
        for h, k in HORIZONS.items():
            if p + k >= n:
                continue
            r = min((panel.close[p + k, c] / panel.close[p, c] - 1) * 100, CAP_PCT)
            pg, pm = panel.peers(p, k)
            res[f'ret_{h}'][i], res[f'gross_{h}'][i] = r, r - pg[g[c]]
            if m[c] >= 0:
                res[f'moved_{h}'][i] = r - pm[m[c]]
            stop[h][i] = panel.last[c] < p + k - LOOK      # no trade in the last 60 sessions of the holding time
            res[f'wiped_{h}'][i] = (-100.0 if stop[h][i] else r) - pg[g[c]]
    return ev.assign(p=P, why=why, size=size, **res, **{f'stopped_{h}': v for h, v in stop.items()})


def interval(x: np.ndarray, quarter: np.ndarray, draws: int = 2000, seed: int = 7) -> tuple[float, float]:
    """90% range of the average, redrawing whole quarters (the cases of one quarter rise and fall together)."""
    codes, q = pd.factorize(quarter)
    if len(q) < 4:
        return np.nan, np.nan
    s, n = np.bincount(codes, weights=x), np.bincount(codes)
    pick = np.random.default_rng(seed).integers(0, len(q), size=(draws, len(q)))
    lo, hi = np.percentile(s[pick].sum(1) / n[pick].sum(1), [5, 95])
    return float(lo), float(hi)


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
