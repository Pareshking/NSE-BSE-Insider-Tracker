"""Ownership by investor type, quarter by quarter, for the Company page: the `{type}_pct` columns that
collectors/nse_events/parsers.parse_shp_categories reads from each shareholding-pattern XBRL (SEBI's
Table III and IV; % of total shares less shares under depository receipts, as the filing states them).

A quarter is used only when its categories were parsed and add up (`categories_check == 'match'`);
any other quarter is listed as not parsed, never filled in."""
from __future__ import annotations

import pandas as pd

# Shown rows -> the parser's investor types they add up.
ROWS = [('Promoter', ('promoter',)), ('Mutual funds', ('mf',)), ('Insurance', ('insurance',)), ('FPI', ('fpi',)),
        ('Other DII and AIF', ('banks_fi', 'aif', 'other_dii')), ('Retail (up to ₹2 L)', ('retail',)), ('HNI', ('hni',)),
        ('Bodies corporate', ('corporate',)),
        ('Other', ('other_foreign', 'govt', 'other_public', 'non_public_other'))]


def by_quarter(rows: pd.DataFrame | None, quarters: int = 5) -> tuple[pd.DataFrame, list]:
    """(table, not parsed): one row per ROWS label and one column per quarter end (oldest first) for the
    company's latest `quarters` quarters, values in % of shares; plus a `change` column, the latest
    parsed quarter less the one before it (points), when both are parsed. `not parsed` lists the quarter
    ends whose categories are missing or do not add up; their column is blank."""
    if rows is None or rows.empty or 'quarter_end' not in rows:
        return pd.DataFrame(), []
    r = rows.assign(q=pd.to_datetime(rows['quarter_end'], errors='coerce')).dropna(subset=['q'])
    r = r.sort_values('q').drop_duplicates('q', keep='last').tail(quarters)
    # A blank check (pd.NA in a text column, e.g. a BSE-only quarter) is not parsed: `== 'match'` alone gave NA,
    # and the Company page stopped on it (Site preview, 22 Oct).
    ok = (r['categories_check'].eq('match').fillna(False).astype(bool) if 'categories_check' in r
          else pd.Series(False, index=r.index))
    table = pd.DataFrame(index=[label for label, _ in ROWS])
    for (_, x), good in zip(r.iterrows(), ok):
        col = []
        for _, types in ROWS:
            vals = [pd.to_numeric(x.get(f'{t}_pct'), errors='coerce') for t in types]
            col.append(float(sum(vals)) if good and all(pd.notna(v) for v in vals) else float('nan'))
        table[x['q']] = col
    parsed = [q for q, good in zip(r['q'], ok) if good]
    table['change'] = (table[parsed[-1]] - table[parsed[-2]]) if len(parsed) >= 2 else float('nan')
    return table, [q for q, good in zip(r['q'], ok) if not good]


JUMPS = (('promoter_holding_pct', 20.0), ('mf_pct', 10.0), ('fpi_pct', 15.0))   # points a figure leaves by, and is back within a quarter of
SHARES_JUMP = 3.0


def fresh_promoter_pct(df: pd.DataFrame, by: str) -> int:
    """The list's promoter % left over from the filing before, though this filing's own shares moved (Rubfila, Sep 2026: 58.47% listed twice,
    57.19% by the filing's count; Malu Paper 69.80% against 72.90%): the filing's own figure is used, in place. Only where the listed % is the
    earlier filing's to the paisa and the shares are not: elsewhere the list is the corrected one (Neogen, DEE Development). Returns the rows."""
    if df.empty or not {by, 'quarter_end', 'promoter_holding_pct', 'promoter_shares', 'total_shares'} <= set(df.columns):
        return 0
    s = df.assign(_q=pd.to_datetime(df['quarter_end'], errors='coerce')).sort_values([by, '_q'], kind='stable')
    num = lambda c: pd.to_numeric(s[c], errors='coerce').astype(float)   # noqa: E731
    base = num('pct_base_shares').fillna(num('total_shares')) if 'pct_base_shares' in s else num('total_shares')
    own, listed = num('promoter_shares') / base.where(base > 0) * 100, num('promoter_holding_pct')
    before = lambda x: x.groupby(s[by]).shift()   # noqa: E731
    old = (own - listed).abs().gt(1) & own.between(0, 100, inclusive='right') & (listed - before(listed)).abs().lt(.005) & (own - before(own)).abs().gt(1)
    hit = s.index[old]
    df.loc[hit, 'promoter_holding_pct'] = own[hit].round(2)
    if 'public_holding_pct' in df:
        df.loc[hit, 'public_holding_pct'] = (100 - own[hit]).round(2)
    return len(hit)


def hold_passing_jumps(df: pd.DataFrame, by: str) -> tuple[pd.DataFrame, int]:
    """(table, rows held). One filing between two that agree with each other and not with it (28 Dec 2026, about 34 rows: a promoter
    stake of 37.5%, 94.2%, 37.5%; a share count five times smaller for one filing) is a slip in that filing, not a sale and a purchase.
    Its holdings are blanked, so nothing is ranked or compared on them; what was filed stays in `promoter_holding_pct_filed` and
    `total_shares_filed`, with `figures_doubt` saying why. The first and the latest filing are never held: nothing after them to judge by."""
    df = df.copy()
    df['figures_doubt'] = pd.Series(None, index=df.index, dtype=object)
    if df.empty or not {by, 'quarter_end', 'promoter_holding_pct'} <= set(df.columns):
        return df, 0
    s = df.assign(_q=pd.to_datetime(df['quarter_end'], errors='coerce')).sort_values([by, '_q'], kind='stable')
    odd = pd.Series(False, index=s.index)
    for c, lim in JUMPS:
        if c not in s:
            continue
        x = pd.to_numeric(s[c], errors='coerce').astype(float)
        a, b = x.groupby(s[by]).shift(), x.groupby(s[by]).shift(-1)
        odd |= (x - a).abs().gt(lim) & (x - b).abs().gt(lim) & (a - b).abs().lt(lim / 4)
    if 'total_shares' in s:
        n = pd.to_numeric(s['total_shares'], errors='coerce').astype(float)
        a, b = n.groupby(s[by]).shift(), n.groupby(s[by]).shift(-1)
        r = n / a
        odd |= (r.gt(SHARES_JUMP) | r.lt(1 / SHARES_JUMP)) & (b / a).between(.7, 1.4)
    odd = odd.reindex(df.index)
    df['promoter_holding_pct_filed'] = df['promoter_holding_pct']
    if 'total_shares' in df:
        df['total_shares_filed'] = df['total_shares']
    if odd.any():
        for c in [c for c in df.columns if c in ('total_shares', 'pct_base_shares', 'promoter_shares') or c.endswith('_pct')]:
            df[c] = pd.to_numeric(df[c], errors='coerce').mask(odd)
        if 'categories_check' in df:
            df.loc[odd, 'categories_check'] = 'doubt'
        df.loc[odd, 'figures_doubt'] = 'the filings before and after agree with each other and not with this one'
    return df, int(odd.sum())
