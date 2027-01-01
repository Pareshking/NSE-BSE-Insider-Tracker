"""How many stored rows each finding of the code audit hits (1 Jan 2027). `AUDIT_COUNT` in Clean peek. Nothing is written; companies, dates and
figures only, never a person's name."""
from __future__ import annotations

import io


import pandas as pd

from insiders_clean import insider, owners_now, pipeline

N = lambda s: pd.to_numeric(s, errors='coerce').astype(float)  # noqa: E731
B = lambda s: s.astype('boolean').fillna(False).astype(bool)  # noqa: E731
D = lambda s: pd.to_datetime(s, errors='coerce')  # noqa: E731


class Done(Exception):
    pass


def insider_rows(r2):
    import clean_trial
    import clean_writer as cw
    got = {}
    real, roles = pipeline.clean_insider, insider._fill_missing_roles

    def keep_all(*a, **k):
        k['drop_held'] = False
        got['rows'] = real(*a, **k)
        raise Done

    def before(df, report):
        out = roles(df, report)
        got['raw'] = out.copy()
        return out
    pipeline.clean_insider, insider._fill_missing_roles = keep_all, before
    cw.r2_client = lambda: clean_trial.ReadOnly(r2)
    try:
        cw.main()
    except Done:
        pass
    finally:
        pipeline.clean_insider, insider._fill_missing_roles = real, roles
    return got['rows'], got['raw']


def lots_add_up(d):
    """Rows of one filing giving the overall holding before and after on every lot, whose lots add up to the change."""
    key = ['isin', 'person_id', 'exchange', 'broadcast_date', 'holding_before', 'holding_after']
    x = d[N(d['holding_before']).notna() & N(d['holding_after']).notna() & d['side'].isin(['BUY', 'SELL'])].copy()
    x['_q'] = N(x['quantity']) * x['side'].map({'BUY': 1, 'SELL': -1})
    g = x.groupby(key, dropna=False)['_q']
    move = N(x['holding_after']) - N(x['holding_before'])
    ok = g.transform('size').gt(1) & (g.transform('sum') - move).abs().le((move.abs() * .01).clip(lower=1))
    return ok.reindex(d.index, fill_value=False)


def show(d, cols, n=25, say=print):
    say(d[[c for c in cols if c in d]].head(n).to_string(index=False, max_colwidth=40))


def run(r2) -> int:
    import clean_writer as cw
    pd.set_option('display.width', 220)
    get = lambda t: pd.read_parquet(io.BytesIO(r2.get_object(Bucket=cw.BUCKET, Key=f'clean/current/{t}.parquet')['Body'].read()))  # noqa: E731
    rows, raw = insider_rows(r2)
    print('\n######## AUDIT COUNT')
    p = rows[B(rows['is_primary'])].copy()
    p['cr'] = (N(p['value']) / 1e7).round(2)
    f = p['flags'].astype('string').fillna('')
    held = p[f.ne('')]
    print('insider rows', len(rows), 'primary', len(p), 'held', len(held), 'of them market', int(B(held['is_market']).sum()))
    print(held.groupby(f[f.ne('')]).agg(n=('cr', 'size'), market=('is_market', 'sum'), cr=('cr', 'sum')).sort_values('n', ascending=False).head(40).to_string())
    C = ['symbol', 'kind', 'side', 'quantity', 'price', 'cr', 'pct_of_mcap', 'trade_date_to', 'broadcast_date', 'holding_before', 'holding_after', 'exchange', 'price_check', 'flags']
    ok = lots_add_up(p) & f.str.contains('holding_change_differs|against_side')
    a = p[ok]
    print(f'\n== 1 several lots, overall holdings repeated, adding up: {len(a)} rows, market {int(B(a["is_market"]).sum())}, Rs Cr {a["cr"].sum():.1f}')
    show(a[B(a['is_market'])].sort_values('cr', ascending=False), C)
    for n, k in ((2, 'value_over_25pct_of_mcap'), (15, 'mode_contradicts_side')):
        a = p[f.str.contains(k)]
        good = a['holding_check'].eq('match')
        print(f'\n== {n} {k}: {len(a)}, holdings confirm {int(good.sum())}, market among them {int(B(a.loc[good, "is_market"]).sum())}')
        show(a[good].sort_values('cr', ascending=False), C)
    for k in ('holding_change_differs', 'dates_out_of_order', 'disclosed_before_trade', 'holding_jump', 'missing_quantity'):
        a = p[f.str.contains(k) & B(p['is_market']) & ~ok].sort_values('cr', ascending=False)
        print(f'\n== held market rows, {k}: {len(a)}, Rs Cr {a["cr"].sum():.1f}'); show(a, C, 12)
    # 9: the number of a replaced filing used by another company's filing
    prev = raw.loc[raw['prev_app_id'].notna() & raw['prev_app_id'].ne(''), ['prev_app_id', 'isin', 'person_id']]
    j = raw[raw['app_id'].notna() & raw['app_id'].ne('')].merge(prev, left_on='app_id', right_on='prev_app_id', suffixes=('', '_new'))
    bad = j[j['isin'].ne(j['isin_new'])]
    print(f'\n== 9 replaced by number: {j["source_id"].nunique()} rows; another company {bad["source_id"].nunique()}; same company, another person {j[j["isin"].eq(j["isin_new"]) & j["person_id"].ne(j["person_id_new"])]["source_id"].nunique()}')
    # 3: invoked pledges after the quarter
    enc, hold = get('encumbrances') if True else None, get('shareholding')
    e = owners_now.pledge_events(enc)
    h = hold.assign(_q=D(hold['quarter_end'])).sort_values('_q').drop_duplicates('isin', keep='last').set_index('isin')
    i = e[e['event_type'].eq('Invocation')]
    i = i[i['_on'] > i['isin'].map(h['_q'])]
    i = i.assign(pct=(i['_n'] / i['isin'].map(N(h['total_shares'])) * 100).round(2), own=i['isin'].map(N(h['promoter_holding_pct'])))
    print(f'\n== 3 pledges invoked since the quarter: {len(i)}'); show(i.sort_values('pct', ascending=False), ['symbol', '_on', '_n', 'pct', 'own'])
    # 4, 5: trustees
    deals = get('deals')
    t = deals[B(deals['is_primary']) & deals['client_name'].astype(str).str.contains('trustee', case=False)]
    fund = t['client_name'].astype(str).str.contains(r'mutual|a/c|fund|scheme|etf', case=False, regex=True)
    print(f'\n== 4 deals naming a trustee: {len(t)}, that look like a fund {int(fund.sum())}, Rs Cr {N(t.loc[fund, "value"]).sum() / 1e7:.0f}')
    show(t.assign(fund=fund, cr=(N(t['value']) / 1e7).round(1)), ['symbol', 'date', 'side', 'cr', 'pct_of_mcap', 'fund'])
    sast = get('sast') if True else None
    for c in ('not_counted', 'excluded', 'why_not', 'left_out', 'skip_reason'):
        if c in sast:
            print('sast', c, sast[c].value_counts().to_dict())
    print('sast columns', list(sast.columns))
    # the depository record's owner sales the page does not tell
    dep, trades = get('depository_trades'), get('insider_trades')
    ref = D(trades['broadcast_date']).max()
    told = owners_now.depository_sales(dep, trades, deals, ref)
    x = dep[B(dep['is_promoter']) & dep['route'].eq('market') & dep['side'].isin(['BUY', 'SELL'])]
    x = x[D(x['trade_date']) > ref - pd.Timedelta(days=365)]
    net = (N(x['pct_of_company']) * x['side'].map({'SELL': 1, 'BUY': -1})).groupby(x['isin']).sum()
    last = D(x['trade_date']).where(x['side'].eq('SELL')).groupby(x['isin']).max()
    shown = owners_now.sales(deals, trades, ref)
    ins = trades[B(trades['is_market']) & B(trades['is_primary']) & trades['person_role'].isin(['promoter', 'promoter_group'])]
    ins = ins[D(ins['broadcast_date']) > ref - pd.Timedelta(days=365)]
    filed = (N(ins['pct_of_mcap']) * ins['side'].map({'SELL': 1, 'BUY': -1})).groupby(ins['isin']).sum()
    dl = owners_now.deal_rows(deals, trades)
    dl = dl[dl['_day'] > ref - pd.Timedelta(days=365)].groupby('isin')['_s'].sum()
    sym = trades.drop_duplicates('isin').set_index('isin')['symbol'].to_dict() | deals.drop_duplicates('isin').set_index('isin')['symbol'].to_dict()
    o = pd.DataFrame({'dep': net, 'last': last}).assign(filed=filed, deals=dl).fillna({'filed': 0, 'deals': 0})
    o['short'] = o['dep'] - o['filed'] - o['deals']
    o = o[(o['dep'] > 1) & (o['short'] > 1)].assign(page=lambda d: d.index.isin(list(told)), sale_told=lambda d: d.index.isin(list(shown)))
    o.insert(0, 'symbol', [sym.get(k, k) for k in o.index])
    print(f'\n== owners\' market sales at the depositories over 1% more than filings and deals: {len(o)}, told from the record {int(o["page"].sum())}')
    print(o.sort_values('short', ascending=False).round(2).head(60).to_string(index=False))
    # 13: two events in one line
    act = get('actions')
    c = next((k for k in ('purpose_raw', 'subject', 'subject_raw', 'purpose_text') if k in act), None)
    print('\nactions columns', list(act.columns))
    if c:
        s = act[c].astype(str).str.lower()
        two = s.str.contains('dividend').astype(int) + s.str.contains('bonus').astype(int) + s.str.contains(r'spli?t|sub-?division', regex=True).astype(int) + s.str.contains(r'right', regex=True).astype(int)
        print(f'== 13 two events in one line: {int(two.gt(1).sum())}'); show(act[two.gt(1)], ['symbol', 'ex_date', 'purpose', c], 40)
    # 7: conversions of warrants and the approval they came from
    pr = get('preferential')
    print('\npreferential columns', list(pr.columns))
    cv = pr[pr['stage'].eq('listing')]
    app = pr[pr['stage'].ne('listing')]
    a = D(app['posted_on'] if 'posted_on' in app else app['broadcast_ts'])
    age = []
    for _, r in cv.iterrows():
        g = a[app['isin'].eq(r['isin'])]
        day = D(pd.Series([r['allotment_date']]))[0]
        g = (day - g).dt.days
        g = g[g >= 0]
        age.append(g.min() if len(g) else None)
    age = pd.Series(age, index=cv.index, dtype=float)
    print(f'== 7 listings {len(cv)}: latest approval within 180 days {int(age.le(180).sum())}, 181 to 600 {int(age.between(181, 600).sum())}, none held {int(age.isna().sum())}')
    return 0

def owners(r2) -> int:
    """Owners' net market sales in the depositories' record beside the fall in their holding in the quarterly filings."""
    import clean_writer as cw
    pd.set_option('display.width', 220)
    get = lambda t: pd.read_parquet(io.BytesIO(r2.get_object(Bucket=cw.BUCKET, Key=f'clean/current/{t}.parquet')['Body'].read()))  # noqa: E731
    dep, trades, deals, hold = (get(t) for t in ('depository_trades', 'insider_trades', 'deals', 'shareholding'))
    ref = D(trades['broadcast_date']).max(); a = ref - pd.Timedelta(days=365)
    x = dep[B(dep['is_promoter']) & dep['side'].isin(['BUY', 'SELL'])].assign(d=lambda t: D(t['trade_date']), s=lambda t: N(t['pct_of_company']) * t['side'].map({'SELL': 1, 'BUY': -1}))
    x = x[x['d'] > a]
    m = x[x['route'].eq('market')]
    o = pd.DataFrame({'net': m.groupby('isin')['s'].sum(), 'sold': m[m['s'] > 0].groupby('isin')['s'].sum(), 'other': x[x['route'].ne('market') & x['route'].ne('pledge')].groupby('isin')['s'].sum(), 'last': m[m['s'] > 0].groupby('isin')['d'].max()})
    ins = trades[B(trades['is_primary']) & trades['side'].isin(['BUY', 'SELL']) & ~trades['kind'].astype(str).str.startswith('pledge') & trades['person_role'].isin(['promoter', 'promoter_group'])]
    ins = ins[D(ins['broadcast_date']) > a]
    o['filed'] = (N(ins['pct_of_mcap']) * ins['side'].map({'SELL': 1, 'BUY': -1})).groupby(ins['isin']).sum()
    any_ = trades[trades['side'].eq('SELL') & trades['person_role'].isin(['promoter', 'promoter_group', 'director', 'kmp']) & (D(trades['broadcast_date']) > a)]
    o['anyfiled'] = o.index.isin(any_['isin'])
    dl = owners_now.deal_rows(deals, trades); dl = dl[dl['_day'] > a]
    o['deals'] = dl.groupby('isin')['_s'].sum()
    h = hold.assign(q=D(hold['quarter_end']), p=N(hold['promoter_holding_pct'])).dropna(subset=['p']).sort_values('q').drop_duplicates(['isin', 'q'], keep='last')
    o['was'] = h[h['q'] <= a + pd.Timedelta(days=5)].groupby('isin')['p'].last()
    o['now'] = h.groupby('isin')['p'].last(); o['nowq'] = h.groupby('isin')['q'].last()
    o = o.fillna({'filed': 0, 'deals': 0, 'other': 0}); o['fall'] = o['was'] - o['now']
    o.insert(0, 'name', [str(c)[:18] for c in hold.drop_duplicates('isin').set_index('isin')['company'].reindex(o.index)])
    o = o[o['net'].ge(.1)]; print('companies whose owners sold 0.1% or more net on the market in the record', len(o))
    o['gap'] = o['net'] - o['filed'].clip(lower=0) - o['deals'].clip(lower=0)
    print('gap of 0.1 or more', int(o['gap'].ge(.1).sum()), '1 or more', int(o['gap'].ge(1).sum()), 'of 0.1+, page silent because someone filed any sale', int((o['gap'].ge(.1) & o['anyfiled']).sum()))
    print(o[o['gap'].ge(.5)].sort_values('gap', ascending=False).round(2).to_string(index=False))
    return 0
