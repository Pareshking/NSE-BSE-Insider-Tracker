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


def face_of_the_day(actions: pd.DataFrame | None, stats: dict | None = None) -> pd.DataFrame | None:
    """`actions` with a rights price on the face value of its own day (2 Jan 2027). NSE prints the premium and, beside an old issue, the face value
    of today: Delphi World Money, Oct 2025, premium 181 on a face of 10, read as 183 after its split to 2 in Feb 2026; BSE says 191. Where the share
    was split after the issue and the line carries the new face, the face before the first such split is the one that was paid."""
    need = {'isin', 'purpose', 'ex_date', 'face_value', 'rights_premium', 'rights_issue_price', 'face_value_from', 'face_value_to'}
    if actions is None or actions.empty or not need <= set(actions.columns):
        return actions
    a, n = actions, 0
    day = pd.to_datetime(a['ex_date'], errors='coerce')
    splits = a[a['purpose'].eq('split') & a['face_value_from'].notna() & a['face_value_to'].notna()].assign(_d=day).sort_values('_d')
    for i, r in a[a['purpose'].eq('rights') & a['rights_premium'].notna()].iterrows():
        later = splits[splits['isin'].eq(r['isin']) & splits['_d'].gt(day[i])]
        if len(later) and float(r['face_value'] or 0) in set(later['face_value_to'].astype(float)):
            a = a.copy() if a is actions else a
            face = float(later['face_value_from'].iloc[0])
            a.loc[i, ['face_value', 'rights_issue_price']] = [face, float(r['rights_premium']) + face]
            n += 1
    if stats is not None:
        stats['rights_face_of_the_day'] = n
    return a
