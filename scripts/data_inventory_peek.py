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


def main() -> None:
    r2 = r2_client()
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
        mv = df[fl_.str.contains('missing_or_zero_value')]
        print('    missing value by kind/mode:', mv['mode_raw'].astype(str).str.strip().value_counts().head(10).to_dict(), '; has price:', int(mv['price'].notna().sum()))


if __name__ == '__main__':
    main()
