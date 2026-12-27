"""The clean rows behind the site errors listed in docs/TODO.md on 27 Dec 2026 (read-only; Clean peek with SYMBOLS=ERRORS_27DEC).

Prints only names the exchanges publish; no holder's PAN or address is in the clean tables. Writes nothing, calls no exchange.
"""
from __future__ import annotations

import pandas as pd

from clean_writer import read_parquet


def _t(r2, name):
    try:
        return read_parquet(r2, name if '/' in name else f'clean/current/{name}.parquet')
    except Exception as e:  # noqa: BLE001 -- a table that is not there is said, not fatal
        print(f'!! {name}: {type(e).__name__}')
        return None


def _show(title, df, cols, n=40):
    print(f'\n--- {title}: {0 if df is None else len(df)} rows')
    if df is not None and len(df):
        print(df[[c for c in cols if c in df]].head(n).to_string(index=False))


def run(r2) -> int:
    pd.set_option('display.width', 260)
    pd.set_option('display.max_columns', 40)
    pd.set_option('display.max_colwidth', 60)
    sec, tr, dl, sh = (_t(r2, n) for n in ('securities', 'insider_trades', 'deals', 'shareholding'))
    px = _t(r2, 'artifacts/prices_summary_slim.parquet')
    hist = _t(r2, 'artifacts/price_history.parquet')
    nm = sec['display_name'].astype(str)

    def ids(pattern):
        s = sec[nm.str.contains(pattern, case=False, regex=True)]
        _show(f'securities {pattern}', s, ['isin', 'nse_symbol', 'bse_code', 'display_name', 'market_cap', 'is_sme'])
        return set(s['isin'].dropna())

    T = ['broadcast_date', 'exchange', 'is_primary', 'person_name', 'person_role', 'person_category_raw', 'side', 'kind', 'is_market', 'quantity',
         'value', 'price', 'pct_of_mcap', 'trade_date_from', 'trade_date_to', 'holding_before', 'holding_after', 'cross_with', 'needs_review']
    D = ['date', 'exchange', 'client_name', 'side', 'quantity', 'price', 'value', 'market_cap_at_trade', 'market_cap_date', 'market_cap_basis',
         'pct_of_mcap', 'client_is_promoter', 'client_is_market_maker', 'matched_client', 'two_way_bought', 'two_way_sold']
    for pat, since in (('raghav prod', '2026-12-10'), ('onix solar', '2026-10-01'), ('hatsun', '2025-10-01'), ('hubtown', '2026-11-15'),
                       ('arihant capital', '2026-12-01'), ('healthcare global', '2026-06-01')):
        i = ids(pat)
        x = tr[tr['isin'].isin(i) & (tr['broadcast_date'].astype(str) >= since)].sort_values('broadcast_date')
        _show(f'insider {pat}', x, T, 70)
        _show(f'deals {pat}', dl[dl['isin'].isin(i) & (dl['date'].astype(str) >= since)].sort_values('date'), D, 60)
        _show(f'shareholding {pat}', sh[sh['isin'].isin(i)].sort_values('quarter_end').tail(3),
              ['quarter_end', 'total_shares', 'promoter_shares', 'promoter_holding_pct', 'promoter_pledge_pct', 'promoter_pledged_shares', 'xbrl_status'])
        if hist is not None:
            h = hist[hist['isin'].isin(i)].sort_values('date').tail(25)
            print('closes:', ' '.join(f'{str(d)[:10]}={c:.2f}' for d, c in zip(h['date'], h['close'])))
    for name in ('encumbrances', 'bse_reg31'):
        e = _t(r2, name)
        if e is None:
            continue
        print(f'\n{name} columns:', list(e.columns), len(e))
        for pat in ('healthcare global', 'varmora'):
            m = e[e['company'].astype(str).str.contains(pat, case=False)] if 'company' in e else e.iloc[:0]
            _show(f'{name} {pat}', m, [c for c in e.columns if c not in ('raw_json',)])
    for name in ('sast', 'bse_sast'):
        s = _t(r2, name)
        if s is None:
            continue
        print(f'\n{name} columns:', list(s.columns), len(s))
        co = s.get('company', pd.Series('', index=s.index)).astype(str) + ' ' + s.get('target_company', pd.Series('', index=s.index)).astype(str)
        C = ['event_id', 'company', 'acquirer_name', 'is_promoter', 'regulation', 'action_type', 'mode', 'trade_date_from', 'trade_date_to', 'shares_acquired',
             'shares_sold', 'shares_after', 'percent_equity_traded', 'post_stake_pct', 'broadcast_ts', 'application_no', 'attachment', 'instrument',
             'holder_kind', 'held_back_reason']
        for pat in ('niraj cement', 'vedanta power', 'talwandi', 'maruti'):
            m = s[co.str.contains(pat, case=False)]
            _show(f'{name} {pat}', m, C, 25)
            for a in m.get('attachment', pd.Series(dtype=str)).head(8):
                print('   ', a)
        big = s[pd.to_numeric(s['percent_equity_traded'], errors='coerce').abs().ge(5)] if 'percent_equity_traded' in s else s.iloc[:0]
        k = ['isin' if 'isin' in s else 'symbol', 'acquirer_id' if 'acquirer_id' in s else 'acquirer_name', 'percent_equity_traded', 'post_stake_pct']
        print(f'{name}: moves of 5+ points: {len(big)}; the same holder, move and stake after filed again: {int(big.duplicated(k).sum())}')
        lend = s['acquirer_name'].astype(str).str.contains(r'\bbank\b|finance corp|\brec\b|power finance|financial services|\bpfc\b|asset reconstruction', case=False)
        _show(f'{name} lenders by name not held back, 2+ points', s[lend & s.get('held_back_reason', pd.Series(None, index=s.index)).isna()
              & pd.to_numeric(s['percent_equity_traded'], errors='coerce').abs().ge(2)], C, 40)
    # the fund schemes at one month-end only
    m = _t(r2, 'mf_scheme_month')
    if m is not None:
        one = m[m['scheme_seen'].ne('both')]
        g = one.groupby(['month', 'amc', 'scheme_seen']).agg(n=('scheme', 'size'), cr=('net_cr', 'sum')).reset_index()
        _show('schemes at one month-end, per house (over 200 Cr)', g[g['cr'].abs().ge(200)], list(g.columns), 80)
        for a in one['amc'].unique():
            if 'hsbc' in str(a).lower():
                _show(f'{a}', one[one['amc'].eq(a)], ['month', 'scheme_key', 'scheme', 'scheme_seen', 'net_cr', 'holdings', 'exits', 'new'], 60)
        _show('SBI focused', m[m['scheme'].astype(str).str.contains('focus', case=False) & m['amc'].astype(str).str.contains('sbi', case=False)],
              ['month', 'scheme_key', 'scheme', 'scheme_seen', 'net_cr', 'holdings', 'new', 'exits'])
    # prices on the deals rows
    pid = set(px.loc[px['latest_close'].notna(), 'isin']) if px is not None else set()
    d30 = dl[dl['date'].astype(str) >= '2026-11-24']
    print(f'\ndeals of the last month: {len(d30)}; with a latest close in prices_summary_slim: {int(d30["isin"].isin(pid).sum())}')
    if px is not None:
        print('prices_summary_slim columns:', list(px.columns))
    # how long is each history
    first = hist.groupby('isin')['date'].min() if hist is not None else pd.Series(dtype=object)
    for pat in ('varmora', 'pranav con', 'ss retail', 'kovai'):
        for i in ids(pat):
            t0 = tr.loc[tr['isin'].eq(i), 'broadcast_date'].astype(str).min()
            print(i, 'first price', str(first.get(i))[:10], 'first insider filing', t0)
    new = first[pd.to_datetime(first) >= pd.Timestamp('2026-01-15')]
    print('ISINs whose prices start after 15 Jan 2026:', len(new), 'of', len(first))
    a = _t(r2, 'clean/current/results.parquet')
    i = ids('supreme industries')
    if a is not None:
        _show('results supreme', a[a['isin'].isin(i)].sort_values(['period_end', 'broadcast_at']),
              ['period_end', 'consolidated', 'broadcast_at', 'superseded', 'quarter_revenue', 'quarter_profit', 'app_id', 'filing_kind', 'revised', 'xbrl_url'], 60)
        b = a.assign(_p=pd.to_datetime(a['period_end'], errors='coerce'), _b=pd.to_datetime(a['broadcast_at'], errors='coerce', utc=True).dt.tz_localize(None))
        lag = (b['_b'] - b['_p']).dt.days
        print('results filed over 200 days after the period end:', int(lag.gt(200).sum()), 'of', len(b), '; by broadcast month:',
              b.loc[lag.gt(200), '_b'].dt.to_period('M').astype(str).value_counts().sort_index().to_dict())
    return 0


def after(r2) -> int:
    """The new rules run on the real tables, nothing written (SYMBOLS=ERRORS_AFTER): fund renames joined, stake rows held back or
    dropped, the cards, the pledge filings not read, Hubtown's closes."""
    import mf_portfolios
    from collectors.nse_events import parsers
    from insiders_clean import bse_events, cards, mf_holdings, sast
    pd.set_option('display.width', 260)
    pd.set_option('display.max_columns', 40)
    pd.set_option('display.max_colwidth', 170)

    sc = mf_portfolios._concat(r2, mf_portfolios.SCHEME_ARCHIVE)
    acts = pd.concat([a for a in (_t(r2, 'actions'), _t(r2, 'bse_actions')) if a is not None and len(a)], ignore_index=True)
    months = sorted(sc['month'].unique())
    fac = {b: mf_holdings.share_factors(acts, a, b) for a, b in zip(months, months[1:])}
    new, names = mf_holdings.join_renamed(sc, fac)
    print(f'\nfund renames joined: {len(names)} names of {sc.groupby("amc")["scheme_key"].nunique().sum()}, {len({a for a, _ in names})} houses, '
          f'{len(months)} months')
    stock = _t(r2, 'mf_stock_month')

    def one_end(x):
        p = [mf_holdings.scheme_changes(x[x['month'] == b], x[x['month'] == a], fac.get(b)) for a, b in zip(months, months[1:])]
        v = mf_holdings.value_scheme_changes(pd.concat(p, ignore_index=True), stock)
        v = v[v['scheme_seen'].ne('both') & ~v['passive'].astype(bool)]
        return v.groupby('month').agg(schemes=('scheme_key', lambda s: len(set(zip(v.loc[s.index, 'amc'], s)))), cr=('change_cr', lambda s: s.abs().sum()))
    print(one_end(sc).join(one_end(new), lsuffix='_before', rsuffix='_after').round(0).to_string())
    show = pd.DataFrame([(a, k, v) for (a, k), v in names.items()], columns=['house', 'was', 'is'])
    print(show[show['house'].str.contains('hsbc|hdfc|sbi', case=False)].head(70).to_string(index=False))
    odd = show[[len(set(str(a).split()) & set(str(b).split())) == 0 and len(str(a)) > 9 for a, b in zip(show['was'], show['is'])]]
    print('joined with no word in common (check by eye):\n' + odd.head(60).to_string(index=False))

    for name in ('sast', 'bse_sast'):
        s = _t(r2, name)
        x, n = parsers.drop_sast_refilings(s)
        y, c = sast.hold_back(x.drop(columns=['held_back_reason', 'holder_kind'], errors='ignore'))
        was = s.set_index('event_id')['held_back_reason'].notna()
        added = y[y['held_back_reason'].notna() & ~y['event_id'].map(was).fillna(False).astype(bool)]
        print(f'\n{name}: {len(s)} rows, {n} filed again dropped, held back {c}')
        print(added[['company', 'acquirer_name', 'mode', 'shares_acquired', 'pct_acquired', 'broadcast_ts']].head(30).to_string(index=False))
        lost = s[~s['event_id'].isin(x['event_id'])]
        print(lost[['company', 'acquirer_name', 'trade_date_from', 'shares_traded', 'percent_equity_traded']].head(40).to_string(index=False))
        print('mutual funds that had been marked promoter:', y.loc[y['promoter_as_filed'] & ~y['is_promoter'], ['company', 'acquirer_name']].values.tolist()[:20])

    clean = {t: _t(r2, t) for t in ('insider_trades', 'deals', 'universe', 'shareholding', 'bse_shareholding', 'securities', 'tradability', 'results',
                                    'bse_results_filed', 'bse_reg31', 'encumbrances')}
    px, hist = _t(r2, 'artifacts/prices_summary_slim.parquet'), _t(r2, 'artifacts/price_history.parquet')
    uni = set(clean['universe'].loc[clean['universe']['in_universe'].astype(bool), 'isin'])
    got = cards.from_tables({k: v for k, v in clean.items() if v is not None}, px, _t(r2, 'artifacts/track_summary.parquet'), uni, hist)
    print('\ncards', cards.counts(got))
    print(got[got['verdict'].isin(['buy', 'avoid', 'research'])][['verdict', 'nse_symbol', 'label', 'value', 'pct_of_company', 'open']].to_string(index=False))
    ref = pd.to_datetime(clean['insider_trades']['broadcast_date'], errors='coerce').max()
    un = bse_events.unread_pledges(clean['bse_reg31'], clean['encumbrances'], clean['insider_trades'], ref)
    print(f'\npledge filings on BSE not read, 90 days: {len(un)} companies; in the universe {len(set(un) & uni)}')
    sec = clean['securities']
    i = set(sec.loc[sec['display_name'].astype(str).str.contains('hubtown', case=False), 'isin'])
    h = hist[hist['isin'].isin(i)].sort_values('date').tail(8)
    print('hubtown closes:', ' '.join(f'{str(d)[:10]}={c:.2f}' for d, c in zip(h['date'], h['close'])), '| last session', str(hist['date'].max())[:10])
    return 0
