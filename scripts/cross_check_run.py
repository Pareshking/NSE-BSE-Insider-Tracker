"""insiders_clean/cross_check.py on the stored tables. Every evening, as the last step of Announcement collection, `main` writes what disagrees to
clean/current/cross_check.parquet, each with the day it was first seen, and prints what is new: a fault shows the night it starts, not the day
the owner meets it. `peek` prints only (`CROSS_CHECK` in Clean peek; `CROSS_CHECK:name:name` for some)."""
from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1])]
KEY = 'clean/current/cross_check.parquet'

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


def with_first_seen(now: pd.DataFrame, old: pd.DataFrame | None, today) -> pd.DataFrame:
    """Tonight's disagreements, each with the day it was first seen. What was settled since drops out."""
    key = ['check', 'isin', 'day', 'first', 'second']
    name = lambda x: x[key].astype('string').fillna('').agg('|'.join, axis=1)    # noqa: E731
    seen = dict(zip(name(old), old['first_seen'])) if old is not None and len(old) else {}
    first = name(now).map(seen) if len(now) else pd.Series(dtype=object)
    return now.assign(first_seen=pd.to_datetime(first).fillna(pd.Timestamp(today).normalize()))


def main() -> int:
    from clean_writer import put_parquet, r2_client, read_parquet
    from insiders_clean import cross_check
    r2, kept = r2_client(), {}

    def table(name):
        if name not in kept:
            kept[name] = read_parquet(r2, f'clean/current/{name}.parquet')
        return kept[name]
    today = pd.Timestamp(datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).tz_localize(None).normalize()
    x, n = cross_check.run(table, today)
    x = with_first_seen(x, read_parquet(r2, KEY), today)
    new = x[x['first_seen'].eq(today)]
    print('two of our tables disagree:', n, '| new today:', new['check'].value_counts().to_dict())
    print(new.drop(columns=['isin', 'first_seen']).head(80).to_string(index=False, max_colwidth=90))
    put_parquet(r2, KEY, x)
    broken = {k: v for k, v in n.items() if isinstance(v, str)}
    for k, v in broken.items():
        print(f'::warning::the check {k} did not run: {v}')
    return 1 if broken else 0


if __name__ == '__main__':
    raise SystemExit(main())
