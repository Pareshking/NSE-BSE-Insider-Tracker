"""What a filing is measured against: every other share that traded about as much that day (docs/LONG_TEST.md).

One measure for the ten-year test (longtest.py) and the nightly record (track.py). Pure functions, no I/O.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .symbols import SHARES

CAP_PCT = 300.0
LOOK, MIN_TRADED, MIN_DAILY_VALUE = 60, 40, 10e5
GROUPS, MOVE_GROUPS, MOVE_SESSIONS = 5, 3, 126
ENTRY_WAIT = 5
MIN_PERIODS = 4


def site_rows(px: pd.DataFrame, replaced=()) -> pd.DataFrame:
    """The site's adjusted price rows (slim.adjust_prices) as one row per share and day: NSE's most traded series, else
    BSE's. `replaced`: ISINs whose prints were moved under the ISIN that followed them, left out so none counts twice."""
    p = px[px['isin'].astype(str).str.match(SHARES) & ~px['isin'].isin(set(replaced)) & (px['adj'] > 0)]
    p = p.assign(src=p['exchange'].astype(str), value=pd.to_numeric(p['value'], errors='coerce').fillna(0),
                 _r=p['exchange'].ne('NSE').astype(int))
    return p.sort_values(['isin', 'date', '_r', 'value'], ascending=[True, True, True, False]).drop_duplicates(['isin', 'date'])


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


def measure(ev: pd.DataFrame, panel: Panel, horizons: dict) -> pd.DataFrame:
    """Per event: `p` the entry session (-1 when it could not be bought, `why` says so), `gross_{h}` return less the average
    of its traded-value group, `moved_{h}` less the group with the same past move, `stopped_{h}` no trade left by then."""
    ev = ev.reset_index(drop=True).copy()
    n = len(panel.sessions)
    start = panel.sessions.searchsorted(ev['day'].to_numpy(), side='right')
    col = np.array([panel.col.get(i, -1) for i in ev['isin']], dtype=int)
    P, why = np.full(len(ev), -1), np.array(['ok'] * len(ev), dtype=object)
    res = {f'{k}_{h}': np.full(len(ev), np.nan) for h in horizons for k in ('ret', 'gross', 'moved', 'wiped')}
    stop = {h: np.zeros(len(ev), dtype=bool) for h in horizons}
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
        for h, k in horizons.items():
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


def interval(x: np.ndarray, period: np.ndarray, draws: int = 2000, seed: int = 7) -> tuple[float, float]:
    """90% range of the average, redrawing whole periods (quarters over ten years, months in the live record): the cases
    of one period rise and fall together. Blank under MIN_PERIODS."""
    codes, q = pd.factorize(period)
    if len(q) < MIN_PERIODS:
        return np.nan, np.nan
    s, n = np.bincount(codes, weights=x), np.bincount(codes)
    pick = np.random.default_rng(seed).integers(0, len(q), size=(draws, len(q)))
    lo, hi = np.percentile(s[pick].sum(1) / n[pick].sum(1), [5, 95])
    return float(lo), float(hi)
