"""insiders_clean/cross_check.py on the stored tables, printed (read only). `CROSS_CHECK` in Clean peek; `CROSS_CHECK:name:name` for some."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

SHOW = 25


def peek(r2, only=(), show=SHOW) -> int:
    from clean_writer import read_parquet
    from insiders_clean import cross_check
    kept = {}

    def table(name):
        if name not in kept:
            kept[name] = read_parquet(r2, f'clean/current/{name}.parquet')
        return kept[name]
    today = (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).date()
    x, n = cross_check.run(table, today, only)
    for name, k in n.items():
        g = x[x['check'].eq(name)].sort_values('day', ascending=False)
        print(f'\n## {name}: {k if isinstance(k, str) else len(g)}' + ('' if isinstance(k, str) else f' ({g["kind"].value_counts().to_dict()})'))
        if len(g):
            if len(g) > show:
                print('by month:', g.assign(m=g['day'].astype(str).str[:7], w=g['first'].str.startswith(('insider', 'not', 'large'))).groupby(['m', 'w']).size().unstack(fill_value=0).to_dict())
            print(g.drop(columns=['check', 'isin', *([] if name != 'owners_trades_and_the_depositories' else ['kind'])])[lambda d: d['first'].str.startswith('insider list') if name == 'owners_trades_and_the_depositories' else slice(None)].assign(day=g['day'].astype(str).str[:10]).head(show).to_string(index=False, max_colwidth=90))
    return 1 if any(isinstance(k, str) for k in n.values()) else 0
