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


def more(r2) -> int:
    """Findings on the other tables: trustees in the stake filings, the depository trades called covered, notices read as buybacks, pledges counted
    twice on Home, an old symbol with the right ISIN, half a fund month, open offers missing from Dates."""
    import clean_writer as cw
    from insiders_clean import depository, sast as S
    pd.set_option('display.width', 220)

    def get(t):
        try:
            return pd.read_parquet(io.BytesIO(r2.get_object(Bucket=cw.BUCKET, Key=f'clean/current/{t}.parquet')['Body'].read()))
        except Exception as exc:  # noqa: BLE001
            print('no', t, type(exc).__name__)
            return pd.DataFrame()
    for t in ('sast', 'bse_sast'):
        d = get(t)
        if d.empty:
            continue
        x = d[d['held_back_reason'].eq('lender_or_trustee')]
        nm = x['acquirer_name'].astype(str)
        fam = nm.str.contains(r'family|\bhuf\b|\btrust\b', case=False, regex=True) & ~nm.str.contains(r'trusteeship|debenture|lender|catalyst|vistra|beacon|idbi|axis|sbicap|glas|agent|security', case=False, regex=True)
        pr = x[B(x['is_promoter']) | B(x['promoter_as_filed'])]
        print(f'\n== 5 {t}: held as a lender {len(x)}, filed as a promoter {len(pr)}, a family trust by name {int(fam.sum())}')
        show(x[fam].assign(pct=x['percent_equity_traded'] if 'percent_equity_traded' in x else None), ['symbol', 'transaction_date', 'trade_date_to', 'mode', 'pct', 'pct_acquired', 'pct_sold', 'post_stake_pct', 'is_promoter'], 30)
        show(pr[~fam.reindex(pr.index)], ['symbol', 'trade_date_to', 'mode', 'pct_acquired', 'pct_sold', 'post_stake_pct'], 20)
    dep = get('depository_trades')
    f = [get('sast'), get('bse_sast')]
    d = depository.disclosures(dep[dep['isin'].notna()].assign(in_group=False)) if 'in_group' not in dep else depository.disclosures(dep)
    c = depository.covered(d, *f)
    strict = depository.covered.__globals__
    y = d[c]
    fl = depository._filings(*f)
    g = {k: v for k, v in fl.groupby(['issuer', 'side'])}
    far = []
    for i, r in y.iterrows():
        k = g[(str(r['isin'])[:7], r['side'])]
        k = k[(k['day'] - r['trade_date']).abs() <= depository.NEAR]
        near = ((k['shares'] - abs(r['moved'])).abs() <= abs(r['moved']) * .25) | (k['after'] - r['pct_after']).abs().le(.3) | (k['shares'] - r['shares']).abs().le(r['shares'] * .25)
        far.append(not near.any())
    far = pd.Series(far, index=y.index, dtype=bool)
    print(f'\n== 6 depository moves {len(d)}, covered {int(c.sum())}, of them by name only and another size {int(far.sum())}')
    z = y[far]
    show(z, ['company', 'trade_date', 'side', 'shares', 'moved', 'pct_of_company', 'pct_after', 'route', 'is_promoter'], 40)
    o = get('coming_offers')
    print('\n== 11 offers by kind and state'); print(o.groupby(['kind', 'state']).size().to_string())
    show(o[o['kind'].eq('buyback') & ~o['state'].eq('over')], ['symbol', 'state', 'announced_on', 'record_date', 'route', 'price', 'reason'], 30)
    # Home and Warnings: the raw sum beside each event once
    e = get('encumbrances')
    last = D(e['broadcast_date']).max()
    w = e[D(e['broadcast_date']) > last - pd.Timedelta(days=30)]
    k = {'Creation': 1, 'Release': -1, 'Invocation': -1}
    raw = (N(w['pct_of_company']) * w['event_type'].map(k).fillna(0)).groupby(w['symbol']).sum()
    one = owners_now.pledge_events(w)
    once = (N(one['pct_of_company']) * one['event_type'].map(k).fillna(0)).groupby(one['symbol']).sum()
    t = pd.DataFrame({'page': raw, 'once': once}).fillna(0).round(2)
    print('\n== B3 pledged in 30 days, as summed on the page and each event once'); print(t[(t['page'] - t['once']).abs() > .3].to_string())
    # symbols that are not today's
    sec = get('securities')
    now = sec.drop_duplicates('isin').set_index('isin')['nse_symbol'].to_dict()
    print('\n== B10 rows whose symbol is not the one in use for the ISIN')
    for tb in ('encumbrances', 'bse_encumbrances', 'sast', 'preferential', 'rights', 'meetings', 'buybacks', 'tenders', 'results', 'shareholding', 'insider_trades', 'deals', 'qip'):
        q = get(tb)
        if {'isin', 'symbol'} <= set(q.columns):
            n = q['isin'].map(now)
            bad = q[n.notna() & q['symbol'].notna() & n.astype(str).ne(q['symbol'].astype(str))]
            print(tb, len(bad), list(dict.fromkeys(f'{a}>{now[b]}' for a, b in zip(bad['symbol'], bad['isin'])))[:12])
    m = get('mf_stock_month')
    mc = next((x for x in ('month', 'as_of') if x in m), None)
    print('\n== B12 houses per month', m.groupby(mc)['amc' if 'amc' in m else 'house'].nunique().tail(3).to_dict() if mc and ('amc' in m or 'house' in m) else list(m.columns))
    t, b = get('tenders'), get('buybacks')
    today = pd.Timestamp('2027-01-01')
    print('\n== B4/5 open now'); show(t[D(t['offer_close']) >= today], ['symbol', 'offer_type', 'status', 'offer_open', 'offer_close'])
    show(b[D(b['offer_close']) >= today], ['symbol', 'route', 'record_date', 'offer_open', 'offer_close'])
    return 0
