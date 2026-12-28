import pandas as pd
def run(read, keys):
    pd.set_option('display.width', 280, 'display.max_columns', 40)
    R = lambda t: read(f'clean/current/{t}.parquet')
    E = pd.concat([R('encumbrances').assign(src='n'), R('bse_encumbrances').assign(src='b')], ignore_index=True); print(list(E.columns))
    S = R('shareholding'); S['q'] = pd.to_datetime(S['quarter_end'])
    for s in ('AMBUJACEM', 'ACC', 'NUVAMA', 'INDOTECH', 'VEDPOWER', 'KRONOX', 'MOSCHIP', 'DEVX', 'LLOYDSENGG', 'MGEL', 'MPHASIS', 'SILGO', 'NRAIL', 'VEDL'):
        x = E[E['symbol'].eq(s)].copy(); x['p'] = pd.factorize(x['promoter_id'])[0]; x['ln'] = pd.factorize(x['lender'].astype(str))[0]
        x['f'] = pd.to_datetime(x['event_from'], errors='coerce'); x = x.sort_values('f').tail(14)
        print('=====', s); print(x[[c for c in ('src', 'p', 'ln', 'event_type', 'encumbrance_type', 'event_from', 'broadcast_date', 'shares', 'pct_of_company', 'encumbered_shares', 'encumbered_pct', 'post_event_holding_pct', 'post_event_holding_shares', 'reason') if c in x]].to_string(index=False, max_colwidth=26))
        h = S[S['symbol'].eq(s)].sort_values('q').tail(3); print(h[['quarter_end', 'total_shares', 'promoter_holding_pct', 'promoter_pledge_pct', 'promoter_encumbered_pct', 'promoter_pledged_shares', 'promoter_encumbered_shares']].to_string(index=False))
