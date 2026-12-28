"""The one trade table (28 Nov 2026; owner: "have qty, price etc separate columns"): every list of insider trades, deals and filings
draws these columns, so a reader learns one table and shares, price, value and size are always their own right-aligned, sortable cells.

`trade_frame` turns a frame of trades (the clean `insider_trades` / `deals` shape) into the standard columns; `cols` lists them as
`ui/table.Col`s for `kit.table`. Pure pandas, no Streamlit. A column that is empty for every row is dropped by `kit.table`.
"""
from __future__ import annotations

import pandas as pd

from insiders_clean import slim
from ui.table import Col


def trade_frame(df: pd.DataFrame, prices: pd.DataFrame | None = None, date_col: str = 'broadcast_date', who_col: str = 'person_name',
                role_col: str | None = 'person_role', company_col: str = 'company', side_col: str = 'side') -> pd.DataFrame:
    """Standard columns: date, side, company, symbol, who, sub (the role), qty, price, value, pct (of the company), now (latest close),
    since (the move from the trade price to the latest close, in %: how the trade has done). Missing inputs stay empty, never zero."""
    if df is None or df.empty:
        return pd.DataFrame(columns=['date', 'side', 'company', 'symbol', 'who', 'sub', 'qty', 'price', 'value', 'pct', 'now', 'since'])
    g = lambda c: df[c] if c in df else pd.Series([None] * len(df), index=df.index)  # noqa: E731
    out = pd.DataFrame({'date': pd.to_datetime(g(date_col), errors='coerce'), 'side': g(side_col), 'company': g(company_col),
                        'symbol': g('nse_symbol') if 'nse_symbol' in df else g('symbol'), 'who': g(who_col),
                        'sub': g(role_col) if role_col else None, 'qty': pd.to_numeric(g('quantity'), errors='coerce'),
                        'price': pd.to_numeric(g('price'), errors='coerce'), 'value': pd.to_numeric(g('value'), errors='coerce'),
                        'pct': pd.to_numeric(g('pct_of_mcap'), errors='coerce')}, index=df.index)
    now = pd.Series([None] * len(df), index=df.index, dtype=float)
    if prices is not None and not prices.empty and 'isin' in df and {'isin', 'latest_close'} <= set(prices.columns):
        now = df['isin'].map(prices.drop_duplicates('isin').set_index('isin')['latest_close'])
    out['now'] = pd.to_numeric(now, errors='coerce')
    # the price paid put on the basis of today's close: a split, bonus, demerger or rights issue since
    paid = out['price'] * slim.split_since(df, prices, date_col)
    out['since'] = ((out['now'] / paid - 1) * 100).where(paid > 0)
    return out


def cols(company: bool = True, role: bool = True) -> list[Col]:
    """The standard column set, in the order a reader compares them: when, who, (company), shares, price, value, size, now, since."""
    c = [Col('date', 'Date', 'date')]
    if company:
        c.append(Col('company', 'Company', 'co'))
    c += [Col('who', 'Who', sub='sub' if role else '', wrap=True), Col('qty', 'Shares', 'shares'), Col('price', 'Price', 'price'),
          Col('value', 'Value', 'money'), Col('pct', '% of company', 'spct'), Col('now', 'Now', 'price', phone=False),
          Col('since', 'Since', 'spct', help='The move from the trade price to the latest close, in per cent', phone=False)]
    return c
