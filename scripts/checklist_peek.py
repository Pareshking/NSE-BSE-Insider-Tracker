"""CHECKLIST: one line for every table the site reads (read-only, 28 Dec 2026): rows, companies, the span of its own date, the trading days inside
the span with no row, and the last day held. Which tables the audit (scripts/site_data_audit.py) has no check for is named at the end.
Prints counts and dates only, never a person's name."""
from __future__ import annotations

import io
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

HERE = Path(__file__).resolve().parent
DATES = ('date', 'transaction_date', 'trade_date', 'txn_date', 'deal_date', 'filed_at', 'filing_time', 'broadcast_at', 'disclosed_at', 'submission_date', 'ex_date',
         'meeting_date', 'announced_at', 'event_date', 'month', 'quarter_end', 'period_end', 'allotment_date', 'open_date', 'entry_date', 'signal_date')
FILED = ('broadcast_ts', 'broadcast_at', 'filed_at', 'filing_time', 'disclosed_at', 'submission_date', 'reporting_date', 'made_public', 'announced_at')
HAPPENED = ('transaction_date', 'trade_date_to', 'trade_date', 'date', 'ex_date', 'meeting_date', 'allotment_date', 'event_date', 'offer_open', 'report_date', 'month', 'quarter_end', 'period_end')
DAILY = ('prices', 'price_history', 'deals', 'insider_trades', 'market_flows', 'depository_trades', 'sast', 'bse_sast')

ROLLING = ('price_history',)


def line(key: str, body: bytes, days: set) -> str:
    d = pd.read_parquet(io.BytesIO(body))
    name = key.rsplit('/', 1)[-1][:-8]
    who = next((c for c in ('isin', 'instrument_id', 'symbol') if c in d), None)
    col = next((c for c in DATES if c in d), None) or next((c for c in d if c.endswith(('_date', '_at'))), None)
    out = f'{key}|{len(d)}|{d[who].nunique() if who else ""}'
    if col is None or not len(d):
        return out + '||||cols ' + ','.join(map(str, d.columns))[:160]
    v = pd.to_datetime(d[col], errors='coerce', utc=False, format='mixed') if d[col].dtype == object else pd.to_datetime(d[col], errors='coerce')
    v = v.dt.tz_localize(None) if getattr(v.dt, 'tz', None) is not None else v
    got = set(v.dropna().dt.date)
    miss = ''
    if name in DAILY and got and days:
        gone = sorted(x for x in days if max(min(got), min(days)) <= x <= max(got) and x not in got)
        miss = f'{len(gone)} trading days with no row' + (': ' + ', '.join(map(str, gone[:12])) if gone else '')
    return out + f'|{col}|{min(got) if got else ""}|{max(got) if got else ""}|{int(v.isna().sum())} without a date; {miss}'


def fell(now: dict[str, int], text: str) -> list[str]:
    """Tables with fewer rows than docs/DATA_CHECKLIST.md last wrote down. On 28 Dec 2026 the depository trades fell from
    1,06,092 to 1,01,376 in a day and only a reader of two lists saw it. A table that keeps the last 13 months falls by itself."""
    out = []
    for name, was in re.findall(r'^\| `(\w+)` \|[^|]*\|[^|]*\| ([\d,]+) \|', text, re.M):
        was = int(was.replace(',', ''))
        if name in now and now[name] < was and name not in ROLLING:
            out.append(f'{name}|{was}|{now[name]}|{now[name] - was}')
    return out


def run(r2) -> int:
    from clean_writer import get, list_keys
    keys = [k for p in ('clean/current/', 'artifacts/') for k in list_keys(r2, p) if k.endswith('.parquet')]
    with ThreadPoolExecutor(8) as pool:
        bodies = dict(zip(keys, pool.map(lambda k: get(r2, k), keys)))
    days = set()
    for k in keys:
        if k.endswith('/prices.parquet') or k.endswith('/price_history.parquet'):
            try:
                p = pd.read_parquet(io.BytesIO(bodies[k]), columns=['date'])
                n = pd.to_datetime(p['date']).dt.date.value_counts()
                days |= set(n[n > 500].index)
            except Exception as e:  # noqa: BLE001
                print('no days from', k, type(e).__name__)
    print(f'trading days known: {len(days)}', min(days, default=''), max(days, default=''))
    print('KEY|ROWS|COMPANIES|DATE|FIRST|LAST|NOTE')
    for k in sorted(keys):
        try:
            print(line(k, bodies[k], days))
        except Exception as e:  # noqa: BLE001
            print(f'{k}|unreadable: {type(e).__name__}: {str(e)[:120]}')
    held = {k.rsplit('/', 1)[-1][:-8]: pq.read_metadata(io.BytesIO(bodies[k])).num_rows for k in keys if bodies[k]}
    print('FEWER ROWS THAN IN docs/DATA_CHECKLIST.md (a fault until explained): table|was|now|change')
    print('\n'.join(fell(held, (HERE.parent / 'docs' / 'DATA_CHECKLIST.md').read_text())) or 'none')
    print('ROWS BY MONTH, Oct 2025 on (a table that begins late or has a hole):')
    months = pd.period_range('2025-10', '2026-12', freq='M')
    print('table|date|' + '|'.join(m.strftime('%b%y') for m in months))
    for k in sorted(keys):
        try:
            d = pd.read_parquet(io.BytesIO(bodies[k]))
            for col in [c for c in FILED if c in d][:1] + [c for c in HAPPENED if c in d][:1]:
                v = pd.to_datetime(d[col], errors='coerce', format='mixed') if d[col].dtype == object else pd.to_datetime(d[col], errors='coerce')
                v = v.dt.tz_localize(None) if getattr(v.dt, 'tz', None) is not None else v
                n = v.dropna().dt.to_period('M').value_counts()
                print(f"{k.rsplit('/', 1)[-1][:-8]}|{col}|" + '|'.join(str(int(n.get(m, 0))) for m in months))
        except Exception as e:  # noqa: BLE001
            print(k, type(e).__name__, str(e)[:100])
    src = (HERE / 'site_data_audit.py').read_text()
    print('NO CHECK IN THE AUDIT:', ', '.join(sorted(k.rsplit('/', 1)[-1][:-8] for k in keys if f"'{k.rsplit('/', 1)[-1][:-8]}'" not in src and k.rsplit('/', 1)[-1][:-8] not in src)))
    return 0
