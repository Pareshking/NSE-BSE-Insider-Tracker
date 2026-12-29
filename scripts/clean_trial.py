"""The whole clean step on the stored filings with nothing written, set beside the tables the site reads (28 Dec 2026: a rule that mends many
rows is tried on all of them before it is merged). `CLEAN_TRIAL` in Clean peek. Prints companies, dates and figures, never a person's name."""
from __future__ import annotations

import io

import pandas as pd


class ReadOnly:
    """The storage client with writes kept in memory and read back from there."""
    def __init__(self, real):
        self._real, self.kept = real, {}

    def __getattr__(self, name):
        if name.startswith(('delete', 'copy', 'upload', 'create', 'complete')):
            raise PermissionError(f'a trial never calls {name}')
        return getattr(self._real, name)

    def put_object(self, Bucket, Key, Body, **_):
        self.kept[Key] = Body if isinstance(Body, bytes) else Body.read()
        return {}

    def get_object(self, Bucket, Key, **k):
        if Key in self.kept:
            return {'Body': io.BytesIO(self.kept[Key])}
        return self._real.get_object(Bucket=Bucket, Key=Key, **k)


_b = lambda s: s.astype('boolean').fillna(False).astype(bool)  # noqa: E731
_n = lambda s: pd.to_numeric(s, errors='coerce').astype(float)  # noqa: E731
SHOW = ['symbol', 'kind', 'side', 'quantity', 'price', 'value', 'pct_of_mcap', 'trade_date_to', 'broadcast_date', 'exchange', 'marks']


def compare(old: pd.DataFrame, new: pd.DataFrame, say=print) -> None:
    """What the counted rows of the insider table gained, lost and changed."""
    key = 'trade_id'
    o, n = (d[_b(d['is_primary'])].drop_duplicates(key).set_index(key) for d in (old, new))
    say(f'rows {len(old)} -> {len(new)}; counted {len(o)} -> {len(n)}; market {int(_b(o["is_market"]).sum())} -> {int(_b(n["is_market"]).sum())}')
    say(f'kinds before {o["kind"].value_counts().to_dict()}')
    say(f'kinds after  {n["kind"].value_counts().to_dict()}')
    line = lambda d, k: d.loc[k].assign(cr=(_n(d.loc[k, 'value']) / 1e7).round(2)).sort_values('cr', ascending=False)  # noqa: E731
    pr = lambda d, m: say(d[[c for c in SHOW if c in d and c != 'value'] + ['cr']].head(m).to_string(index=False, max_colwidth=44))  # noqa: E731
    new_, gone = n.index.difference(o.index), o.index.difference(n.index)
    say(f'\n== counted now, not before: {len(new_)}'); pr(line(n, new_), 45)
    say(f'\n== not counted any more: {len(gone)}'); pr(line(o, gone), 60)
    both = o.index.intersection(n.index)
    a, b = o.loc[both], n.loc[both]
    k = a['kind'].ne(b['kind'])
    say(f'\n== another kind: {int(k.sum())}'); pr(line(b.assign(kind=a['kind'] + '>' + b['kind']), both[k]), 45)
    v = (_n(a['value']) - _n(b['value'])).abs().gt(1)
    say(f'\n== another value: {int(v.sum())}'); pr(line(b.assign(price=a['price'].astype(str) + '>' + b['price'].round(2).astype(str)), both[v]), 25)
    p, q = _n(a['pct_of_mcap']), _n(b['pct_of_mcap'])
    d = (p - q).abs().gt(.25) & (p - q).abs().gt(.1 * pd.concat([p, q], axis=1).max(axis=1))
    say(f'\n== another share of the company: {int(d.sum())}')
    x = b[d].assign(was=p[d].round(2), now=q[d].round(2)); x = x.reindex((x['now'] - x['was']).abs().sort_values(ascending=False).index)
    say(x[['symbol', 'kind', 'side', 'quantity', 'trade_date_to', 'market_cap_basis', 'was', 'now']].head(70).to_string(index=False))


def deals(old: pd.DataFrame, new: pd.DataFrame, say=print) -> None:
    say(f'\n== deals: rows {len(old)} -> {len(new)}; Rs Cr {_n(old["value"]).sum() / 1e7:,.0f} -> {_n(new["value"]).sum() / 1e7:,.0f}')
    o, n = old.drop_duplicates('deal_id').set_index('deal_id'), new.drop_duplicates('deal_id').set_index('deal_id')
    both = o.index.intersection(n.index)
    q = (_n(n.loc[both, 'value']) - _n(o.loc[both, 'value'])).div(1e7).round(2)
    x = n.loc[both].assign(more=q)[q.abs().gt(.01)].sort_values('more', key=abs, ascending=False)
    say(f'another value: {len(x)}, new ids {len(n.index.difference(o.index))}, lost ids {len(o.index.difference(n.index))}')
    say(x[['symbol', 'date', 'side', 'quantity', 'price', 'more']].head(30).to_string(index=False))
    p, r = _n(o.loc[both, 'pct_of_mcap']), _n(n.loc[both, 'pct_of_mcap'])
    d = (p - r).abs().gt(.25) & (p - r).abs().gt(.1 * pd.concat([p, r], axis=1).max(axis=1))
    y = n.loc[both][d].assign(was=p[d].round(2), now=r[d].round(2)); y = y.reindex((y['now'] - y['was']).abs().sort_values(ascending=False).index)
    say(f'another share of the company: {len(y)}'); say(y[['symbol', 'date', 'side', 'quantity', 'market_cap_basis', 'was', 'now']].head(40).to_string(index=False))


def run(r2) -> int:
    import clean_writer as cw
    trial = ReadOnly(r2)
    cw.r2_client = lambda: trial
    get = lambda c, t: pd.read_parquet(io.BytesIO(c.get_object(Bucket=cw.BUCKET, Key=f'clean/current/{t}.parquet')['Body'].read()))  # noqa: E731
    old = {t: get(r2, t) for t in ('insider_trades', 'deals')}
    cw.main()
    pd.set_option('display.width', 230)
    print('\n######## TRIAL: nothing was written. Kept in memory:', len(trial.kept), 'files')
    compare(old['insider_trades'], get(trial, 'insider_trades'))
    deals(old['deals'], get(trial, 'deals'))
    return 0
