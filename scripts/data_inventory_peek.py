"""What the stored data holds for the rows of docs/SITE_INVENTORY.md part 3 (read-only, 28 Nov 2026).

Measures, in one run, the "check first" of each candidate: how many days each source holds, its columns, and whether the fields we would
show are filled. Also reads the cleaned insider rows after a clean run: what is still held back and how many values were put right.
Prints only; writes nothing to R2, calls no exchange.
"""
from __future__ import annotations

import io
import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
from clean_writer import get, list_keys, read_parquet  # noqa: E402
from r2_writer import r2_client  # noqa: E402

pd.set_option('display.width', 220)
pd.set_option('display.max_columns', 40)


def span(r2, label: str, prefix: str) -> list[str]:
    keys = [k for k in list_keys(r2, prefix) if not k.endswith('/')]
    print(f'--- {label}: {len(keys)} objects under {prefix}' + (f'; first {keys[0]}, last {keys[-1]}' if keys else ''))
    return sorted(keys)


def last_frame(r2, keys: list[str]) -> pd.DataFrame | None:
    for k in reversed([k for k in keys if k.endswith('.parquet')]):
        df = read_parquet(r2, k)
        if df is not None and len(df):
            print(f'    read {k}: {len(df):,} rows; columns {list(df.columns)[:40]}')
            return df
    return None


def filled(df: pd.DataFrame, cols: list[str]) -> None:
    for c in cols:
        if c in df:
            s = df[c].replace('', pd.NA)
            print(f'    {c}: {int(s.notna().sum()):,} of {len(df):,} filled' + (f'; examples {s.dropna().astype(str).unique()[:5].tolist()}' if s.notna().any() else ''))


def bucket_sizes(r2) -> None:
    """What the bucket holds, by the first two path segments: objects and megabytes. For the owner's storage question (28 Nov 2026:
    "whatever is not required must be cleaned so R2 is clean"): a list to decide from, never a deletion."""
    import collections
    from clean_writer import BUCKET
    tot: dict = collections.defaultdict(lambda: [0, 0])
    token = None
    while True:
        kw = {'Bucket': BUCKET}
        if token:
            kw['ContinuationToken'] = token
        resp = r2.list_objects_v2(**kw)
        for o in resp.get('Contents', []):
            seg = o['Key'].split('/')
            k = '/'.join(seg[:2]) if len(seg) > 2 else seg[0]
            tot[k][0] += 1
            tot[k][1] += o['Size']
        if not resp.get('IsTruncated'):
            break
        token = resp.get('NextContinuationToken')
    grand = sum(v[1] for v in tot.values())
    print(f'--- Bucket by first two path segments: {sum(v[0] for v in tot.values()):,} objects, {grand / 1e6:,.0f} MB')
    for k, (n, b) in sorted(tot.items(), key=lambda kv: -kv[1][1])[:45]:
        print(f'    {k}: {n:,} objects, {b / 1e6:,.1f} MB ({b / grand:.1%})')


def main() -> None:
    r2 = r2_client()
    import os
    if os.environ.get('BUCKET', 'true') != 'false':
        bucket_sizes(r2)
    ks = span(r2, 'F&O and every other UDiFF column (row 1)', 'prices/udiff_extra/')
    df = last_frame(r2, ks)
    if df is not None:
        if 'FinInstrmTp' in df:
            print('    FinInstrmTp counts:', df['FinInstrmTp'].value_counts().head(8).to_dict())
        filled(df, ['OpnIntrst', 'ChngInOpnIntrst', 'XpryDt', 'StrkPric', 'OptnTp', 'UndrlygPric'])
    ks = span(r2, 'NSE PR-zip members (row 2)', 'archive/nse_pr/')
    for kind in sorted({k.split('/')[2] for k in ks if k.count('/') >= 3}):
        print(f'    member kind {kind}: {sum(1 for k in ks if k.split("/")[2] == kind)} month files')
    ks = span(r2, 'Index valuation (row 3)', 'indices/daily/nse/')
    df = last_frame(r2, ks)
    if df is not None:
        filled(df, ['pe', 'pb', 'div_yield', 'change_pct'])
        if 'symbol' in df:
            print('    indices:', sorted(df['symbol'].astype(str).unique())[:12], '...')
    for label, prefix in (('Announcements NSE (row 4)', 'clean/reports/announcements/'), ('Announcements BSE (row 4)', 'clean/reports/announcements_bse/'),
                          ('Filing text cache (row 5)', 'archive/filing_text/'), ('Fund lines (row 6)', 'archive/mf_lines/')):
        span(r2, label, prefix)
    df = read_parquet(r2, 'clean/current/fpi_sector_flows.parquet')
    print('--- FPI sector flows (row 7):', 'missing' if df is None else f'{len(df):,} rows; columns {list(df.columns)}')
    if df is not None:
        filled(df, ['auc_equity_cr', 'prev_net_equity_cr'])
    df = read_parquet(r2, 'clean/current/results.parquet')
    print('--- Results (row 8):', 'missing' if df is None else f'{len(df):,} rows')
    if df is not None:
        filled(df, ['quarter_' + m for m in ('revenue', 'other_income', 'total_expenses', 'finance_costs', 'depreciation', 'tax', 'profit', 'eps_basic', 'eps_diluted')]
               + ['segments', 'audit_opinion', 'period_type', 'revenue_basis'])
        print('    kinds:', df['kind'].value_counts().to_dict() if 'kind' in df else '?')
        if 'audit_opinion' in df:
            print('    audit_opinion values:', df['audit_opinion'].value_counts().head(8).to_dict())
    df = read_parquet(r2, 'clean/current/tradability.parquet')
    print('--- Tradability (row 9):', 'missing' if df is None else f'{len(df):,} rows')
    if df is not None:
        for c in ('asm_lt_stage', 'asm_st_stage', 'gsm_stage', 'esm_stage', 'series'):
            if c in df:
                print(f'    {c}:', df[c].value_counts(dropna=False).head(8).to_dict())
    df = read_parquet(r2, 'clean/current/actions.parquet')
    print('--- Corporate actions (row 13):', 'missing' if df is None else f'{len(df):,} rows; purposes {df["purpose"].value_counts().head(8).to_dict() if "purpose" in df else "?"}')
    if df is not None:
        filled(df, ['dividend_per_share', 'ex_date', 'record_date'])
    df = read_parquet(r2, 'clean/current/securities.parquet')
    if df is not None:
        print('--- Securities flags (row 11):', {c: df[c].value_counts(dropna=False).head(5).to_dict() for c in ('is_sme', 'mcap_category', 'bse_group') if c in df})
    df = read_parquet(r2, 'clean/current/insider_trades.parquet')
    print('--- Insider rows after the last clean run (the held-back counts):', 'missing' if df is None else f'{len(df):,} rows')
    if df is not None:
        if 'value_repair' in df:
            print('    value_repair:', df['value_repair'].value_counts(dropna=False).to_dict())
        else:
            print('    no value_repair column yet: the clean run predates the repair change')
        fl = df['flags'].fillna('').astype(str).str.split(',').explode()
        print('    flags:', fl[fl != ''].value_counts().to_dict())
        print('    security_match:', df['security_match'].value_counts(dropna=False).to_dict() if 'security_match' in df else '?')
        print('    kind over all rows:', df['kind'].value_counts().head(14).to_dict(), '; designated persons:', int((df['person_role'] == 'designated_person').sum()))
        print('    needs_review:', int(df['needs_review'].astype(bool).sum()) if 'needs_review' in df else '?')
        fl_ = df['flags'].fillna('').astype(str)
        ne = df[fl_.str.contains('not_equity_shares')]
        print('    security_type_raw of the not_equity_shares rows:', ne['security_type_raw'].astype(str).str.strip().value_counts().head(25).to_dict())
        um = df[fl_.str.contains('unmatched_security')]
        print('    unmatched by exchange:', um['exchange'].value_counts().to_dict(), '; share of all rows by exchange:', df['exchange'].value_counts().to_dict())
        print('    unmatched examples (symbol | company):', [f'{a} | {b}' for a, b in zip(um['symbol'].astype(str).head(30), um['company'].astype(str).head(30))])
        print('    unmatched by year of broadcast:', pd.to_datetime(um['broadcast_date'], errors='coerce').dt.to_period('M').value_counts().sort_index().to_dict())
        mo = df[fl_.str.contains('unrecognised_mode')]
        print('    mode_raw of the unrecognised_mode rows:', mo['mode_raw'].astype(str).str.strip().value_counts().head(25).to_dict())
        ao = ne[ne['security_type_raw'].astype(str).str.strip().str.lower().eq('any other instrument')]
        print(f'    "Any other instrument": {len(ao):,} rows; by exchange {ao["exchange"].value_counts().to_dict()}; kind {ao["kind"].value_counts().head(8).to_dict()}')
        print('    "Any other instrument" mode_raw:', ao['mode_raw'].astype(str).str.strip().value_counts().head(15).to_dict())
        print('    "Any other instrument" transaction_type_raw:', ao['transaction_type_raw'].astype(str).str.strip().value_counts().head(8).to_dict() if 'transaction_type_raw' in ao else '?')
        print('    "Any other instrument" person_role:', ao['person_role'].value_counts().head(6).to_dict(), '; is_market', int(ao['is_market'].astype(bool).sum()),
              '; with value', int(ao['value'].gt(0).sum()), '; value sum Rs Cr', round(float(ao['value'].fillna(0).sum()) / 1e7, 1))
        print('    "Any other instrument" top companies:', ao['company'].astype(str).value_counts().head(10).to_dict())
        smp = ao.sort_values('value', ascending=False).head(14)
        for r in smp.to_dict('records'):
            print('      ', r.get('exchange'), '|', str(r.get('company'))[:28], '|', str(r.get('person_name'))[:26], '|', r.get('person_role'), '|', r.get('mode_raw'), '|',
                  r.get('quantity'), '|', r.get('value'), '|', str(r.get('broadcast_date'))[:10])
        mv = df[fl_.str.contains('missing_or_zero_value')]
        print('    missing value by kind/mode:', mv['mode_raw'].astype(str).str.strip().value_counts().head(10).to_dict(), '; has price:', int(mv['price'].notna().sum()))


if __name__ == '__main__':
    main()
