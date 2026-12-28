"""NEW_HOLDERS: institutions "new above 1%" beside one that left with about the same shares: one holder under two spellings? (28 Dec 2026)
Read only; funds, insurers and banks only, never a person."""
import io

import pandas as pd
from r2_writer import BUCKET

from insiders_clean import public_holders as ph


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
