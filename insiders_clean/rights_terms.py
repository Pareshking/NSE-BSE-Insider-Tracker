"""Rights ratios an exchange's list prints wrong (28 Dec 2026). Found by comparing the ratio with the shares the company added (`SITE_AUDIT:actions`),
taken only where the company's own terms and its own share counts agree. The filed ratio stays in the archive and in `subject`; the price adjustment
and the site read the right one."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

CORRECTED = Path(__file__).resolve().parents[1] / 'reference_data' / 'rights_ratio_corrected.csv'


def correct(actions: pd.DataFrame | None, stats: dict | None = None) -> pd.DataFrame | None:
    """`actions` with each listed ratio put right: same ISIN, same ex-date, and still the wrong ratio (a list the exchange mends is left)."""
    if actions is None or actions.empty or not {'isin', 'purpose', 'ex_date', 'ratio'} <= set(actions.columns):
        return actions
    a, n = actions, 0
    for x in pd.read_csv(CORRECTED, dtype=str).itertuples():
        hit = a['purpose'].eq('rights') & a['isin'].eq(x.isin) & a['ratio'].eq(x.ratio_filed)
        if hit.any():
            hit &= pd.to_datetime(a['ex_date'], errors='coerce').dt.normalize().eq(pd.Timestamp(x.ex_date))
        if hit.any():
            a = a.copy() if a is actions else a
            a.loc[hit, 'ratio'], n = x.ratio, n + int(hit.sum())
    if stats is not None:
        stats['rights_ratio_corrected'] = n
    return a
