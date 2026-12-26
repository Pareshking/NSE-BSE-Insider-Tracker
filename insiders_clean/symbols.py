"""Which company used a symbol on a day, from the price files themselves (docs/LONG_TEST.md, fault 6).

Today's exchange lists know only today's symbols: a renamed or reused symbol reads as another company and one that has left the
exchange as none. A company is its `line`: the first nine characters of the ISIN (issuer and share class), the same before and
after a split.
"""
from __future__ import annotations

import io

import pandas as pd

PRICE_KEY = 'prices/daily/nse/{month}.parquet'
NEAR = pd.Timedelta(days=15)
SHARES = r'^IN[E9]\w{4}01\w{3}$'      # company shares: no fund units, bonds, rights entitlements or preference shares


def line_of(isin: pd.Series) -> pd.Series:
    return isin.astype(str).str[:9]


def spans(prices: pd.DataFrame) -> pd.DataFrame:
    """symbol, isin, min, max: the first and last day each NSE symbol printed under each ISIN. Shares only: a
    company's bonds trade under its symbol too."""
    p = prices.dropna(subset=['symbol', 'isin', 'date'])
    p = p[p['isin'].astype(str).str.match(SHARES)]
    p = p.assign(symbol=p['symbol'].astype(str).str.strip().str.upper(), date=pd.to_datetime(p['date']))
    return p.groupby(['symbol', 'isin'])['date'].agg(['min', 'max']).reset_index()


def load(get, months) -> pd.DataFrame | None:
    """spans over the given months of the NSE price layer, through `get(key) -> bytes | None`. None when no month is there."""
    parts = []
    for m in months:
        body = get(PRICE_KEY.format(month=m))
        if body:
            parts.append(spans(pd.read_parquet(io.BytesIO(body), columns=['date', 'isin', 'symbol'])))
    if not parts:
        return None
    return pd.concat(parts).groupby(['symbol', 'isin']).agg({'min': 'min', 'max': 'max'}).reset_index()


class SymbolDays:
    """(symbol, day) -> the line that used it."""

    def __init__(self, spans_: pd.DataFrame):
        s = spans_.assign(line=line_of(spans_['isin']))
        g = s.groupby(['symbol', 'line']).agg({'min': 'min', 'max': 'max'}).reset_index()
        self.by: dict[str, list] = {}
        for k, a, b, x in zip(g['symbol'], g['min'], g['max'], g['line']):
            self.by.setdefault(k, []).append((a, b, x))
        life = g.groupby('line').agg({'min': 'min', 'max': 'max'})
        self.life = {k: (a, b) for k, a, b in zip(life.index, life['min'], life['max'])}
        last = s.sort_values('max').drop_duplicates('line', keep='last')
        self.last_isin = dict(zip(last['line'], last['isin']))
        self.first_day = s['min'].min() if len(s) else pd.NaT

    def line(self, symbol, day) -> str | None:
        """The company that used the symbol that day; for a symbol taken later, the company that uses it if it was trading
        then (NSE lists old filings under the present symbol). None when neither, or when two fit."""
        c = self.by.get(str(symbol).strip().upper(), [])
        if pd.isna(day):
            return None
        day = pd.Timestamp(day)
        hit = [x for a, b, x in c if a - NEAR <= day <= b + NEAR]
        if len(set(hit)) > 1:      # handed over within the fortnight: the one whose own days hold it
            hit = [x for a, b, x in c if a <= day <= b] or hit
        if not hit:
            hit = [x for _, _, x in c if self.life[x][0] - NEAR <= day <= self.life[x][1] + NEAR]
        return hit[0] if len(set(hit)) == 1 else None

    def isin(self, symbol, day) -> str | None:
        """The last ISIN that company traded under."""
        return self.last_isin.get(self.line(symbol, day))


def symbol_lines(nse: pd.DataFrame):
    """(symbol, day) -> line, from NSE price rows."""
    return SymbolDays(spans(nse)).line
