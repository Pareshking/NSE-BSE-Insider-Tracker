"""NEW_HOLDERS: institutions "new above 1%" beside one that left with about the same shares: one holder under two spellings? (28 Dec 2026)
Read only; funds, insurers and banks only, never a person."""
import io

import pandas as pd
from r2_writer import BUCKET

from insiders_clean import public_holders as ph
from insiders_clean import results


def run(r2) -> int:
    H = pd.concat([pd.read_parquet(io.BytesIO(r2.get_object(Bucket=BUCKET, Key=f'clean/current/{t}.parquet')['Body'].read())) for t in ('public_holders', 'bse_public_holders')], ignore_index=True)
    print(H['type'].value_counts().to_dict())
    c = ph.changes(H[H['type'].isin(['mf', 'insurance', 'banks_fi', 'fpi', 'aif', 'pension'])])
    print(c['change'].value_counts().to_dict())
    new, gone = c[c['change'].eq('new')], c[c['change'].eq('exited')]
    m = new.merge(gone, on=['isin', 'type'], suffixes=('', '_g'))
    m['r'] = m['shares'] / m['prev_shares_g']
    m = m[m['r'].between(.7, 1.4)]
    m['word'] = m['holder_key'].str.split('-').str[0].eq(m['holder_key_g'].str.split('-').str[0])
    print('pairs', len(m), 'first word same', int(m['word'].sum()))
    for w, g in m.groupby('word'):
        print('\nfirst word same' if w else '\nfirst word differs', g['type'].value_counts().to_dict())
        for r in g.sort_values('pct_of_company', ascending=False).head(70 if w else 45).itertuples():
            print(f'{str(r.symbol)[:11]:12}{r.type:10}{r.r:.3f}  {r.holder_key_g[:62]:63}-> {r.holder_key[:62]}')
    return 0


def profits(r2) -> int:
    """PROFIT_HELD: the held profits judged again from the figures as filed. Read only; company figures."""
    d = pd.read_parquet(io.BytesIO(r2.get_object(Bucket=BUCKET, Key='clean/current/results.parquet')['Body'].read()))
    was = {a: d[f'{a}_profit'].notna() for a in ('quarter', 'ytd')}
    for a in was:
        d[f'{a}_profit'] = d[f'{a}_profit_filed']
    d['quarter_revenue'] = d['quarter_revenue_filed'] if 'quarter_revenue_filed' in d else d['quarter_revenue']
    n = results.hold_doubtful(d)
    for a, w in was.items():
        now = n[f'{a}_profit'].notna()
        print(a, 'held before', int((~w & d[f'{a}_profit_filed'].notna()).sum()), 'held now', int((~now & d[f'{a}_profit_filed'].notna()).sum()), 'let through', int((now & ~w).sum()), 'newly held', int((w & ~now).sum()))
        cols = [c for c in ('profit', 'profit_filed', 'profit_owners', 'eps_basic', 'total_income', 'total_expenses', 'profit_before_tax', 'tax')]
        for title, m in (('let through', now & ~w), ('still held', ~now & d[f'{a}_profit_filed'].notna())):
            print(f'\n{a}: {title}')
            for r in n[m].sort_values(f'{a}_profit_filed', key=lambda s: -s.abs()).head(45 if a == 'quarter' else 8).to_dict('records'):
                print(f"{str(r['symbol'])[:11]:12}{str(r['period_end'])[:10]} {str(r['consolidated'])[:4]} " + ' '.join(f'{c}={r[f"{a}_{c}"] if c == "eps_basic" else r[f"{a}_{c}"] / 1e7:.2f}' for c in cols if pd.notna(r.get(f'{a}_{c}'))) + f" | {r['figures_doubt'] or ''}"[:120])
    blank = d['quarter_profit_filed'].isna() & d['quarter_revenue'].notna()
    print('\nrevenue and no profit filed under the names we read:', int(blank.sum()), d.loc[blank, 'kind'].value_counts().to_dict())
    import collections
    import json
    want, tags, got = set(d.loc[blank, 'event_id']), collections.Counter(), 0
    for y in (2025, 2026):
        x = pd.read_parquet(io.BytesIO(r2.get_object(Bucket=BUCKET, Key=f'archive/nse_events/results/year={y}.parquet')['Body'].read()), columns=['event_id', 'symbol', 'kind', 'xbrl_json'])
        for r in x[x['event_id'].isin(want) & x['xbrl_json'].notna()].drop_duplicates('event_id').to_dict('records'):
            j = json.loads(r['xbrl_json'])
            s = results.summary(j, r['kind'])
            got += s['quarter_profit'] is not None
            if s['quarter_profit'] is None:
                q, _ = results.periods(j)
                tags.update({t: 1 for t, v in results.same_period(j, q).items() if 'Profit' in t and isinstance(v, float)})
                print(r['symbol'], r['kind'], end='; ')
    print('\nfilled by the older names:', got, 'of', len(want), '\nprofit names in the rest:', tags.most_common(12))
    return 0
