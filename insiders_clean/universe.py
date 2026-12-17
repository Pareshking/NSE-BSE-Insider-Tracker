"""The study universe: which companies reach the site, the track record, the forward record and the basket.

Since 17 Dec 2026 every company (owner: "Remove the Rs 100 Cr cut"; "I need focus on all caps"): MIN_MARKET_CAP is
None, so no company is left out for its size, and one with no market cap stays in with its sizes blank. From 12 Oct
to 17 Dec 2026 the floor was Rs 100 Cr (owner, 12 Oct: "stocks I am never going to invest in or study"); setting
MIN_MARKET_CAP to a number brings a floor back without a backfill, since collection and raw stay complete (rule 5).

The clean step writes clean/current/universe.parquet, one row per ISIN with its latest market cap (NSE's when listed
there, else BSE's) and `in_universe`; the site cuts every table it reads to it (none while there is no floor), and the
track record, forward record and basket use the same list (latest market cap, owner 18 Oct 2026).
"""
from __future__ import annotations

import pandas as pd

MIN_MARKET_CAP: float | None = None   # no floor (owner, 17 Dec 2026); was 100e7 (Rs 100 Cr) from 12 Oct 2026
COLUMNS = ['isin', 'company', 'nse_symbol', 'bse_code', 'market_cap', 'in_universe', 'why']


def floor() -> float | None:
    """The market-cap floor in rupees, or None when every company is in."""
    return MIN_MARKET_CAP


def _why(m) -> str:
    """Why a company is left out ('' when it is in)."""
    if floor() is None:
        return ''
    return 'no market cap' if pd.isna(m) else '' if m >= floor() else f'under Rs {floor() / 1e7:,.0f} Cr'


def table(securities: pd.DataFrame) -> pd.DataFrame:
    """securities (one row per ISIN, with market_cap) -> the universe table."""
    if securities is None or securities.empty:
        return pd.DataFrame(columns=COLUMNS)
    s = securities.drop_duplicates('isin').copy()
    if 'company' not in s and 'display_name' in s:
        s['company'] = s['display_name']
    for c in COLUMNS:
        if c not in s:
            s[c] = None
    mcap = pd.to_numeric(s['market_cap'], errors='coerce')
    s['market_cap'] = mcap
    s['in_universe'] = True if floor() is None else mcap.ge(floor()).fillna(False).astype(bool)
    s['in_universe'] = s['in_universe'].astype(bool)
    s['why'] = [_why(m) for m in mcap]
    return s[COLUMNS].reset_index(drop=True)


def report(u: pd.DataFrame) -> dict:
    """Counts for the cleaning report. `no_market_cap` counts companies without one whether or not they are in."""
    n = len(u)
    mcap = pd.to_numeric(u['market_cap'], errors='coerce') if n else pd.Series(dtype=float)
    return {'min_market_cap': floor(), 'isins': int(n), 'in_universe': int(u['in_universe'].sum()) if n else 0,
            'under_cutoff': int(u['why'].astype(str).str.startswith('under').sum()) if n else 0,
            'no_market_cap': int(mcap.isna().sum()) if n else 0}
