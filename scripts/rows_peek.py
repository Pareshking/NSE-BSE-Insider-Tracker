"""Rows of one table for a few companies, printed (read only, 28 Dec 2026).

    ROWS|clean/current/bse_results.parquet|isin=INE701G01012;INE094B01013|period_end;xbrl_status
    ROWS|clean/current/bse_sast.parquet|isna=isin;group=company
    ROWS|clean/current/insider_trades.parquet|q=market_cap > 5 * market_cap_at_trade|symbol;market_cap
    ROWS|archive/mf_schemes/||xtab=amc;month;scheme_key
    BIG_NO_RESULT      every large NSE company without a September 2026 result: what BSE's archive holds of it
    SAME_HOLDER        a holder that left a company's list and one that joined it, near in name; a share passed between two like-named clients
                       in one day's large deals (institutions' names only)

Logs are public: columns that can name a person are never printed.
"""
from __future__ import annotations

import re

import pandas as pd

from clean_writer import read_parquet

NAMES = re.compile(r'person|holder|client|acquirer|seller|name|pan|address|json|remark|url|contact', re.I)


def rows(r2, spec: str) -> None:
    _, key, where, cols = (spec.split('|') + ['', ''])[:4]
    if key.endswith('/'):      # every file under it, `file` and `folder` as columns
        from concurrent.futures import ThreadPoolExecutor

        from clean_writer import list_keys
        keys = [k for k in list_keys(r2, key) if k.endswith('.parquet')]
        with ThreadPoolExecutor(16) as ex:
            got = list(ex.map(lambda k: read_parquet(r2, k), keys))
        df = pd.concat([d.assign(file=k.rsplit('/', 1)[1][:-8], folder=k.rsplit('/', 2)[1]) for k, d in zip(keys, got) if d is not None and len(d)],
                       ignore_index=True)
    else:
        df = read_parquet(r2, key)
    if df is None:
        print(f'{key}: not there')
        return
    for c in ('date', 'trade_date', 'transaction_date', 'trade_date_to', 'broadcast_ts'):     # `ym`: the row's month, for xtab and group
        if c in df and 'ym' not in df:
            df = df.assign(ym=pd.to_datetime(df[c], errors='coerce').dt.strftime('%Y-%m'))
    if where.startswith('isna='):
        col, _, where = where[5:].partition(';')
        df = df[df[col].isna()]
    if where.startswith('q='):         # q=market_cap > 5 * market_cap_at_trade : a pandas condition
        df, where = df.query(where[2:], engine='python'), ''
    if where and not where.startswith('group='):
        for part in where.split('&'):      # month=2026-07&isin=A;B : every part must hold
            col, vals = part.split('=', 1)
            df = df[df[col].astype(str).isin(re.split('[;,]', vals))]
    if cols.startswith('list='):       # list=amc;scheme;passive : the different values together, a line for each first one
        r, *rest = re.split('[;,]', cols[5:])
        for k, g in df[[r, *rest]].drop_duplicates().astype(str).groupby(r):
            print(f'{k} ({len(g)}): ' + ' | '.join(g[rest].agg('/'.join, axis=1).str[:420])[:6000])
        return None
    if cols.startswith('xtab='):       # xtab=amc;month;scheme_key : for each amc and month, how many different scheme_key
        r, c, v = re.split('[;,]', cols[5:])
        return print(df.groupby([r, c])[v].nunique().unstack(fill_value=0).to_string(max_rows=None))
    if where.startswith('group='):     # how many rows each value of a column has
        return print(df.groupby(re.split('[;,]', where[6:]), dropna=False).size().sort_values(ascending=False).head(80).to_string())
    keep = [c for c in (re.split('[;,]', cols) if cols else df.columns) if c in df.columns and not NAMES.search(c)]
    print(f'{key} {where}: {len(df):,} rows; columns {list(df.columns)}')
    print(df[keep].head(120).to_string(max_colwidth=40))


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


def caps(r2) -> None:
    """Market caps against shares in issue x the latest close: both exchanges' shares filings, both exchanges' caps."""
    sec = read_parquet(r2, 'clean/current/securities.parquet')
    q = lambda t: (read_parquet(r2, f'clean/current/{t}.parquet').assign(q=lambda d: pd.to_datetime(d['quarter_end'], errors='coerce'))   # noqa: E731
                   .sort_values('q').drop_duplicates('isin', keep='last').set_index('isin'))
    N, B = q('shareholding'), q('bse_shareholding')
    px = read_parquet(r2, 'artifacts/prices_summary_slim.parquet').drop_duplicates('isin').set_index('isin')
    out = sec[['isin', 'nse_symbol', 'bse_code', 'nse_market_cap', 'bse_market_cap', 'market_cap']].copy()
    for c in ('nse_market_cap', 'bse_market_cap', 'market_cap'):
        out[c] = (pd.to_numeric(out[c], errors='coerce') / 1e7).round(1)
    out['close'] = out['isin'].map(px['latest_close'])
    for tag, T in (('n', N), ('b', B)):
        out[tag + '_q'] = out['isin'].map(T['q']).dt.strftime('%Y-%m-%d')
        out[tag + '_worked'] = (pd.to_numeric(out['isin'].map(T['total_shares']), errors='coerce') * out['close'] / 1e7).round(1)
    w = out['n_worked'].fillna(out['b_worked'])
    r = out['market_cap'] / w
    print(f'with both a cap and a worked figure: {int(r.notna().sum()):,}; within 5%: {int(r.between(.95, 1.05).sum()):,}')
    far = out[(r.gt(1.15) | r.lt(1 / 1.15))].assign(r=r.round(2)).sort_values('market_cap', ascending=False)
    print(f'over 15% apart: {len(far)}')
    print(far.head(150).to_string())


FIRM = re.compile(r'fund|capital|partner|ltd|limited|trust|bank|insurance|llp|company|corporation|inc\b', re.I)


def same_holder(r2) -> None:
    """Is one holder shown as left and joined, or one transfer as a buy and a sale? (28 Dec 2026, 3M India and Valiant)"""
    from insiders_clean import public_holders
    ch = public_holders.changes(read_parquet(r2, 'clean/current/public_holders.parquet'))
    ch = ch[ch['change'].isin(['new', 'exited'])]
    words = lambda k: set(str(k).split('-'))  # noqa: E731
    pairs = []
    for i, g in ch.groupby('isin'):
        for n in g[g['change'].eq('new')].to_dict('records'):
            for e in g[g['change'].eq('exited')].to_dict('records'):
                a, b = words(n['holder_key']), words(e['holder_key'])
                near, times = len(a & b) / len(a | b), (n['shares'] or 0) / e['prev_shares'] if e['prev_shares'] else 0
                if near >= .4 or (.98 <= times <= 1.02):
                    pairs.append((round(near, 2), round(times, 3), n['type'], e['type'], n['symbol'], n['holder_key'], e['holder_key']))
    print(f'holders: {len(ch)} joined or left; {len(pairs)} pairs near in name or in shares')
    for p in sorted(pairs, reverse=True):
        people = p[2] not in ('mf', 'insurance', 'banks_fi', 'aif', 'other_dii', 'fpi')
        print('HOLD', *p[:5], '(names not printed)' if people else f'{p[5]} <- {p[6]}')
    d = read_parquet(r2, 'clean/current/deals.parquet')
    d = d[~d['client_is_market_maker'].astype('boolean').fillna(False)]
    n = 0
    for (i, day), g in d.groupby(['isin', 'date']):
        b, s = g[g['side'].eq('BUY')], g[g['side'].eq('SELL')]
        for x in b.to_dict('records'):
            for y in s.to_dict('records'):
                a, c = str(x['client_name']).lower().split(), str(y['client_name']).lower().split()
                if x['client_id'] != y['client_id'] and a[:1] == c[:1] and abs(x['quantity'] / y['quantity'] - 1) <= .02:
                    n += 1
                    firm = FIRM.search(x['client_name']) and FIRM.search(y['client_name'])
                    print('DEAL', day, x['symbol'], round(x['value'] / 1e7, 1), f'{y["client_name"]} -> {x["client_name"]}' if firm else '(people)')
    print(f'deals: {n} pairs')
