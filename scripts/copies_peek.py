"""COPIES: why pairs of insider rows on both exchanges, or refiled pledges and stakes, were not joined (28 Dec 2026).
Read only; prints companies, dates and figures, never a person's name."""
import io
import pandas as pd
from r2_writer import BUCKET


def get(r2, p):
    return pd.read_parquet(io.BytesIO(r2.get_object(Bucket=BUCKET, Key=p)['Body'].read()))


def run(r2) -> int:
    pd.set_option('display.width', 330, 'display.max_columns', 60, 'display.max_colwidth', 26)
    T = get(r2, 'clean/current/insider_trades.parquet')
    P = T[T['is_primary'].astype(bool) & pd.to_numeric(T['quantity'], errors='coerce').gt(0)].copy()
    k = ['isin', 'person_id', 'side', 'quantity', 'trade_date_to']
    two = P.groupby(k)['exchange'].transform('nunique').gt(1)
    X = P[two].sort_values(k + ['exchange'])
    print(len(X), 'rows', X.groupby(k).ngroups, 'groups')
    diff = {}
    show = ['kind', 'price', 'value_filed', 'holding_before', 'holding_after', 'intimation_date', 'broadcast_date', 'trade_date_from', 'app_id', 'person_role', 'mode_raw', 'security_type_raw']
    sizes = {}
    for _, g in X.groupby(k):
        n, b = g[g['exchange'].eq('nse')], g[g['exchange'].eq('bse')]
        sizes[(len(n), len(b))] = sizes.get((len(n), len(b)), 0) + 1
        a, z = n.iloc[0], b.iloc[0]
        d = tuple(c for c in show[:-4] if str(a[c]) != str(z[c]) and c not in ('app_id',))
        diff[d] = diff.get(d, 0) + 1
    print('nse x bse rows in a group:', sizes)
    for d, n in sorted(diff.items(), key=lambda x: -x[1]):
        print(n, d)
    print(X[['nse_symbol', 'exchange', 'side', 'quantity', 'trade_date_to'] + show].head(130).to_string(index=False))
    # every primary BSE row whose company has an NSE row the same day and quantity by a person of another id
    k2 = ['isin', 'side', 'quantity', 'trade_date_to', 'holding_after']
    Q = P[pd.to_numeric(P['quantity']).gt(50)]
    t2 = Q.groupby(k2)['exchange'].transform('nunique').gt(1) & ~Q.index.isin(X.index)
    Y = Q[t2].sort_values(k2 + ['exchange'])
    print('\nsame company, side, shares, day and holding on both exchanges, another person id:', len(Y))
    Y = Y.assign(id_len=Y['person_id'].str.len(), words=Y['person_id'].str.count('-') + 1)
    print(Y[['nse_symbol', 'exchange', 'side', 'quantity', 'trade_date_to', 'words', 'id_len'] + show].head(80).to_string(index=False))
    E = get(r2, 'clean/current/encumbrances.parquet')
    kk = ['symbol', 'promoter_id', 'lender', 'event_type', 'event_from', 'shares']
    d = E[E.duplicated(kk, keep=False)].sort_values(kk)
    c = ['symbol', 'event_type', 'event_from', 'event_to', 'shares', 'encumbered_shares', 'post_event_holding', 'pre_event_holding', 'reporting_date', 'broadcast_ts', 'encumbrance_type']
    print('\nencumbrances alike', len(d)); print(d[c].head(90).to_string(index=False))
    S = get(r2, 'clean/current/bse_sast.parquet')
    kk = ['symbol', 'acquirer_id', 'transaction_date', 'shares_acquired', 'shares_sold', 'post_stake_pct']
    S = S[S['held_back_reason'].isna()]
    d = S[S.duplicated(kk, keep=False)].sort_values(kk)
    c = ['symbol', 'transaction_date', 'broadcast_ts', 'mode', 'regulation', 'shares_acquired', 'shares_sold', 'shares_after', 'pct_acquired', 'pct_sold', 'post_stake_pct', 'on_nse', 'nse_event_id']
    print('\nbse_sast alike', len(d), 'same broadcast day:', int(d.duplicated(kk + ['broadcast_ts'], keep=False).sum())); print(d[c].head(60).to_string(index=False))
    return 0
