"""NSE's four industry levels for named companies, added to reference_data/nse_industry.csv. Run in a cloud session:

    python scripts/nse_industry_list.py AARADHYA AARON          (or the symbols on standard input, any separator)

NSE's quote address refuses GitHub's runners (403, 28 Dec 2026) and answers a cloud session. Who is missing: Clean peek with
ROWS|clean/current/industry.parquet|q=basic_industry.isna() and nse_symbol.notna()|list=source;nse_symbol
One company at a time (never beside another NSE job); the first refusal stops it and what was read is kept. Commit the file; the next
Industry build reads it (insiders_clean/industry.saved_rows).
"""
from __future__ import annotations

import re
import sys
import time

import pandas as pd

import industry as run
from collectors.nse_events.client import BASE, NSEClient
from insiders_clean import industry as I

COLUMNS = ['nse_symbol', 'isin', *I.LEVELS, 'read_on']


def main(symbols: list[str]) -> None:
    old = pd.read_csv(run.SAVED_NSE, dtype=str) if run.SAVED_NSE.exists() else pd.DataFrame(columns=COLUMNS)
    report: dict = {}
    got = run.fetch_nse(symbols, report, time.monotonic() + 3 * 3600, nse=NSEClient(pause=(1.2, 2.0)), host=BASE)
    new = got[got['status'] == I.OK].assign(read_on=lambda d: pd.to_datetime(d['fetched_at']).dt.strftime('%Y-%m-%d'))
    out = pd.concat([old, new], ignore_index=True)[COLUMNS].drop_duplicates('nse_symbol', keep='last').sort_values('nse_symbol')
    out.to_csv(run.SAVED_NSE, index=False)
    print(report, f'{len(new)} read, {len(out)} in the file; without a class:', got.loc[got['status'] != I.OK, 'nse_symbol'].tolist())


if __name__ == '__main__':
    main([s for s in (sys.argv[1:] or re.split(r'[\s|,]+', sys.stdin.read())) if s])
