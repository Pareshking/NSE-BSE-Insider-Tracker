"""Rows of one table for a few companies, printed (read only, 28 Dec 2026).

    ROWS|clean/current/bse_results.parquet|isin=INE701G01012,INE094B01013|period_end,xbrl_status
    BIG_NO_RESULT      every large NSE company without a September 2026 result: what BSE's archive holds of it

Logs are public: columns that can name a person are never printed.
"""
from __future__ import annotations

import re

import pandas as pd

from clean_writer import read_parquet

NAMES = re.compile(r'person|holder|client|acquirer|seller|name|pan|address|json|remark|url|contact', re.I)


def rows(r2, spec: str) -> None:
    _, key, where, cols = (spec.split('|') + ['', ''])[:4]
    df = read_parquet(r2, key)
    if df is None:
        print(f'{key}: not there')
        return
    if where:
        col, vals = where.split('=', 1)
        df = df[df[col].astype(str).isin(vals.split(','))]
    keep = [c for c in (cols.split(',') if cols else df.columns) if c in df.columns and not NAMES.search(c)]
    print(f'{key} {where}: {len(df):,} rows; columns {list(df.columns)}')
    print(df[keep].head(60).to_string(max_colwidth=40))


def big_no_result(r2) -> None:
    sec, nse, bse = (read_parquet(r2, f'clean/current/{t}.parquet') for t in ('securities', 'results', 'bse_results'))
    arch = pd.concat([read_parquet(r2, f'archive/bse_events/results/year={y}.parquet') for y in (2025, 2026)], ignore_index=True)
    big = sec[pd.to_numeric(sec['market_cap'], errors='coerce').ge(5e9) & sec['nse_symbol'].notna() & ~sec['is_sme'].astype(bool)]
    have = set()
    for t in (nse, bse):
        have |= set(t.loc[pd.to_datetime(t['period_end'], errors='coerce').eq(pd.Timestamp('2026-09-30')), 'isin'].dropna())
    last = lambda d: d.groupby(['period_end', 'xbrl_status'], dropna=False).size().sort_index(ascending=False).head(3).to_dict()   # noqa: E731
    for _, c in big[~big['isin'].isin(have)].iterrows():
        code = str(c['bse_code']).replace('.0', '')
        a = arch[arch['bse_code'].astype(str).eq(code)]
        twins = sec.loc[sec['bse_code'].astype(str).str.replace('.0', '', regex=False).eq(code), 'isin'].tolist()
        print(f"{c['nse_symbol']} {code} {c['isin']} twins {twins} | archive {last(a)} | site bse {last(bse[bse['bse_code'].astype(str).eq(code)])}"
              f" isin {bse.loc[bse['bse_code'].astype(str).eq(code), 'isin'].unique().tolist()} | site nse {last(nse[nse['isin'].eq(c['isin'])])}")
