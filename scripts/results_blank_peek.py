"""RESULTS_BLANK: results filings read but with no revenue or no profit in the table: which tags the file has (28 Dec 2026).
Read only; companies, dates, tags and figures only."""
import io
import json

import pandas as pd
from clean_writer import list_keys
from r2_writer import BUCKET

from insiders_clean import results


def run(r2) -> int:
    get = lambda k: pd.read_parquet(io.BytesIO(r2.get_object(Bucket=BUCKET, Key=k)['Body'].read()))   # noqa: E731
    c = get('clean/current/results.parquet')
    c = c[pd.to_datetime(c['period_end'], errors='coerce').ge('2025-03-01')].copy()
    keys = ['symbol', 'period_end', 'consolidated']
    for name, cols in (('no revenue and no profit', ['quarter_revenue', 'quarter_profit']), ('revenue, no profit', ['quarter_profit'])):
        have = c.assign(_h=c[cols].notna().any(axis=1)).groupby(keys)['_h'].transform('any')
        bad = c[c['xbrl_status'].eq('ok') & ~have & (c['quarter_revenue'].notna() if name.startswith('rev') else True)].drop_duplicates(keys)
        print(f'\n== {name}, in no filing of that quarter: {len(bad)} company-quarters; of them with a year-to-date figure {int(bad["ytd_revenue"].notna().sum())}')
        print(bad.groupby('period_end').size().to_string())
        a = pd.concat([get(k) for k in list_keys(r2, 'archive/nse_events/results/') if k.endswith('.parquet')], ignore_index=True).set_index('event_id')
        for r in bad.head(400).sort_values('symbol').iloc[:: max(1, len(bad) // 14)].itertuples():
            show(r, a)
        for s in ('LT', 'IOC', 'DIVISLAB', 'GLENMARK', 'CGPOWER', 'MANAPPURAM'):
            for r in bad[bad['symbol'].eq(s)].head(1).itertuples():
                show(r, a)
    return 0


def show(r, a):
    p = json.loads(a.at[r.event_id, 'xbrl_json'])
    q, y = results.periods(p)
    print(f'\n--- {r.symbol} {r.period_end} {r.consolidated}; quarter context {q}, year {y}')
    for k, x in p['contexts'].items():
        if x.get('dimension'):
            continue
        f = p['facts'].get(k, {})
        nums = {t: v for t, v in f.items() if isinstance(v, float) and any(w in t for w in ('Revenue', 'Income', 'Profit', 'Earnings'))}
        print('  ', k, x.get('start'), x.get('end'), len(f), 'facts', dict(list(nums.items())[:9]))
