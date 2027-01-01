"""One company's facts, from the clean tables, for the pages of the 27 Dec 2026 design: This week, a company, My stocks. The rules on
them are insiders_clean/week.py, the sentences insiders_clean/plain_words.py; nothing is judged here. Built once per data day and shared:
`one(ctx, isin)` reads each table through an index by ISIN, so a page of forty companies does not scan the tables forty times."""
from __future__ import annotations

import re

import pandas as pd
import streamlit as st
from data import store
from screens import company_glance as cg
from screens import moves
from screens.ctx import issue_rows, lock_in_calendar, looking_from, with_flags

from insiders_clean import cards, ideas, signals, week
from insiders_clean import plain_words as w
from insiders_clean.bse_events import unread_pledges
from insiders_clean import owners_now, same_day
from insiders_clean.results import owners_profit, shares_apart, shares_by_eps

YEAR = 365
BUY_ROLE = {'director': 'director', 'kmp': 'senior officer'}
CHEAP_PCT = -20.0       # new shares issued this far under today's price in the last 12 months
_CO = re.compile(r'\b(limited|ltd|llp|private|pvt|trust|holdings?|investments?|ventures?|capital|enterprises?|industries|finance|corporation|company|co|properties|'
                 r'traders?|securities|consultan\w*|services|infra\w*|estates?|projects?)\b', re.I)


@st.cache_resource(ttl=3600, show_spinner=False, max_entries=24)
def _index(_df: pd.DataFrame, name: str, ref_key: str, n: int, by: str = 'isin') -> dict:
    """{isin: row positions} of a table, one build per data day."""
    return {} if _df is None or _df.empty or by not in _df else _df.groupby(by, sort=False).indices


def rows(df: pd.DataFrame | None, name: str, isin, ref_key: str, by: str = 'isin') -> pd.DataFrame:
    if df is None or df.empty or by not in df:
        return pd.DataFrame()
    at = _index(df, name, ref_key, len(df), by).get(isin)
    return df.iloc[at] if at is not None else df.iloc[0:0]


@st.cache_resource(ttl=3600, show_spinner=False, max_entries=2)
def _day(_ctx, ref_key: str) -> dict:
    """What is worked out for every company at once: decisions of the last 30 days on both sides, names, prices, lock-ins, unread
    pledge filings, trade flags."""
    ctx, ref = _ctx, pd.Timestamp(_ctx.ref)
    px, hold, names = moves.lookups(ctx)
    d = {s: ideas.decisions(ctx.eligible, ref, s, ctx.shareholding, week.WINDOW) for s in ('BUY', 'SELL')}
    lock = lock_in_calendar(ctx.preferential, ctx.prices, ref, store.table('preferential_lockins'))
    if not lock.empty:
        when = pd.to_datetime(lock['expires'], errors='coerce')
        on = max(ref.normalize(), looking_from(ctx))   # the last filing day is behind after a weekend (audit, 1 Jan 2027)
        lock = lock[(when >= ref.normalize()) & (when <= on + pd.Timedelta(days=week.LOCK_DAYS))]
    b = d['BUY']
    rounds = cards.back_and_forth(ctx.eligible, ctx.deals, ref, b['isin'].dropna().unique()) if not b.empty else {}
    iss = issue_rows(ctx.preferential, ctx.prices)
    if not iss.empty and {'allotment_date', 'vs_market'} <= set(iss):
        a = pd.to_datetime(iss['allotment_date'], errors='coerce')
        iss = iss[iss['stage'].eq('listing') & (a > ref - pd.Timedelta(days=YEAR)) & pd.to_numeric(iss['vs_market'], errors='coerce').le(CHEAP_PCT)]
    else:
        iss = pd.DataFrame()
    sec = ctx.securities
    syms = {}
    if sec is not None and not sec.empty and 'isin' in sec:
        code = sec['bse_code'] if 'bse_code' in sec else pd.Series(None, index=sec.index)
        syms = {i: (s if isinstance(s, str) and s else str(c).split('.')[0] if pd.notna(c) else None) for i, s, c in zip(sec['isin'], sec['nse_symbol'], code)}
    return {'px': px, 'hold': hold, 'names': names, 'syms': syms, 'isin_of': {str(v).upper(): k for k, v in syms.items() if v},
            'BUY': d['BUY'], 'SELL': d['SELL'], 'lock': lock, 'rounds': rounds, 'issues': iss,
            'owner_sales': owners_now.sales(ctx.deals, ctx.trades, ref), 'depository_sales': owners_now.depository_sales(store.table('depository_trades'), ctx.trades, ctx.deals, ref, shareholding=ctx.shareholding),
            'fund_month': fund_upto(), 'just_filed': just_filed(store.table('filed_stakes'), ref),
            'pledged_buys': owners_now.pledged_buys(ctx.encumbrances, ctx.eligible[ctx.eligible['side'].eq('BUY') & (pd.to_datetime(ctx.eligible['seen'], errors='coerce') > ref - pd.Timedelta(days=week.WINDOW))]) if not ctx.eligible.empty else {},
            'unread': unread_pledges(store.table('bse_reg31'), ctx.encumbrances, ctx.trades, ref),
            'has_flags': not store.table('tradability').empty, 'funds_known': not store.table('mf_stock_month').empty}


@st.cache_data(ttl=3600, show_spinner=False, max_entries=1)
def fund_upto() -> str | None:
    """The newest full month of the houses' portfolios, for every company alike."""
    return cg.full_month(store.table('mf_changes'))


def just_filed(stakes: pd.DataFrame | None, ref) -> dict:
    """{isin: {'side', 'pct', 'day'}}: the owners' largest market trade of the last 30 days in the filings read the same day."""
    if stakes is None or stakes.empty or not {'isin', 'is_promoter', 'is_market', 'percent_equity_traded', 'broadcast_date'} <= set(stakes.columns):
        return {}
    yes = lambda c: stakes[c].astype('boolean').fillna(False).astype(bool)  # noqa: E731
    x = stakes[yes('is_promoter') & yes('is_market') & (stakes['held_back_reason'].isna() if 'held_back_reason' in stakes else True)]
    x = x.assign(_d=pd.to_datetime(x['broadcast_date'], errors='coerce').dt.normalize(), _p=pd.to_numeric(x['percent_equity_traded'], errors='coerce'))
    x = x[(x['_d'] > ref - pd.Timedelta(days=30)) & x['isin'].notna() & x['_p'].abs().gt(0)].sort_values('_p', key=abs)
    return {r['isin']: {'side': 'BUY' if r['_p'] > 0 else 'SELL', 'pct': abs(r['_p']), 'day': r['_d'], 'scan': same_day.scanned(r)} for r in x.to_dict('records')}


SPLIT_FALL = 15   # % of sales: a smaller part leaving does not spoil the comparison (Hindustan Unilever's ice cream)


def split_off(actions, isin, period_end, sales_yoy) -> pd.Timestamp | None:
    """The day a part of the company was demerged, when it lies in the year to `period_end` and sales fell with it (Vedanta, 30 Apr 2026)."""
    if actions is None or actions.empty or not {'isin', 'purpose', 'ex_date'} <= set(actions.columns) or week.num(sales_yoy) is None or sales_yoy > -SPLIT_FALL:
        return None
    d = pd.to_datetime(actions.loc[actions['isin'].eq(isin) & actions['purpose'].eq('demerger'), 'ex_date'], errors='coerce').dropna()
    end = pd.Timestamp(period_end)
    d = d[(d <= end) & (d > end - pd.Timedelta(days=366))]
    return d.max() if len(d) else None


def year_profits(results) -> tuple[dict, dict]:
    """({(isin, consolidated): the sum of its last four quarters' profit}, {the same key: the last quarter's end}), for companies whose last four
    quarters are all held: the price in years of profit is the same on the Results page as on the company's own."""
    if results is None or results.empty or not {'isin', 'period_end', 'consolidated', 'quarter_profit', 'broadcast_at'} <= set(results.columns):
        return {}, {}
    r = results
    for c_ in ('superseded', 'ytd_disagrees'):
        if c_ in r:
            r = r[~r[c_].astype('boolean').fillna(False).astype(bool)]
    x = pd.DataFrame({'isin': r['isin'], 'cons': r['consolidated'].astype(str).str.strip().str.lower().str.startswith('consolidated'), 'end': pd.to_datetime(r['period_end'], errors='coerce'),
                      'p': owners_profit(r['quarter_profit'], r.get('quarter_profit_owners')), 'rev': pd.to_numeric(r['quarter_revenue'], errors='coerce') if 'quarter_revenue' in r else float('nan'), 'at': pd.to_datetime(r['broadcast_at'], errors='coerce', utc=True, format='mixed')}).dropna(subset=['isin', 'end'])
    x = x.sort_values(['end', 'at']).drop_duplicates(['isin', 'cons', 'end'], keep='last').groupby(['isin', 'cons']).tail(4)
    x['odd'] = x['p'].abs().gt(x['rev']) & x['rev'].gt(0)
    g = x.groupby(['isin', 'cons']).agg(odd=('odd', 'sum'), p=('p', 'sum'), n=('p', 'count'), a=('end', 'min'), b=('end', 'max'))
    g['p'] = g['p'].where(g['odd'].isin([0, 4]), 0.0)   # a one-off among the four (a business sold): no year of profit to price
    full = g[g['n'].eq(4) & (g['b'] - g['a']).dt.days.lt(300)]
    return {(i, bool(k)): float(v) for (i, k), v in full['p'].items()}, {(i, bool(k)): v for (i, k), v in full['b'].items()}


def owners_locks(ctx) -> set:
    """The allotments (`app_id`) made to owners only. Their lock also covers what the owner held before, so its end is no new supply:
    HDFC Life, 14 Jan 2027, 50% of the company, is HDFC Bank's old holding."""
    x = ctx.preferential
    return set() if x is None or x.empty or not {'app_id', 'allottee_category'} <= set(x) else set(x.loc[x['allottee_category'].eq('PROMOTER'), 'app_id'].dropna())


def owners_lock(g: pd.DataFrame, mine: set) -> bool:
    """Whether every locked line of one day is the owners' own."""
    who = g['who'].eq('Promoters') if 'who' in g else pd.Series(False, index=g.index)
    return bool((who | g['app_id'].isin(mine)).all()) if 'app_id' in g else bool(who.all())


def shared(ctx) -> dict:
    return _day(ctx, str(ctx.ref))


def who(g: pd.DataFrame) -> str:
    """'Three owner companies', 'Two of the owners', 'A director' from a company's decision rows of one side."""
    people = list(dict.fromkeys(str(p) for v in g['people'] for p in (v if isinstance(v, (list, tuple)) else [])))
    pg = bool(g['promoter_group'].any()) or bool(g['owner'].any())
    n = len(people)
    if pg:
        firms = [p for p in people if _CO.search(p)]
        if n and len(firms) == n:
            return 'An owner company' if n == 1 else w.count(n, 'owner company', 'owner companies')
        return 'An owner' if n <= 1 else f'{w.count(n, "owner")} and their companies' if firms else w.count(n, 'owner')
    roles = {r for v in g['roles'] for r in v}
    word = BUY_ROLE.get(next(iter(roles)) if len(roles) == 1 else '', 'director or officer')
    return ('A ' + word) if n <= 1 else w.count(n, word.replace('director or officer', 'director and officer'), 'directors and officers' if ' or ' in word else word + 's')


def _side(d: pd.DataFrame, isin) -> pd.DataFrame:
    return d[d['isin'] == isin] if d is not None and not d.empty else pd.DataFrame()


def _watch(flags) -> tuple[str | None, str | None]:
    """(surveillance list, daily price limit) from today's trade flags."""
    flags = [str(x) for x in flags] if isinstance(flags, list) else []
    s = next((x for x in flags if any(k in x.upper() for k in cg.SURVEILLANCE)), None)
    b = next((x.split('%')[0] + '%' for x in flags if 'band' in x), None)
    return s, b


@st.cache_data(ttl=3600, show_spinner=False, max_entries=600)
def _one(_ctx, ref_key: str, isin: str) -> dict:
    ctx, ref, d = _ctx, pd.Timestamp(_ctx.ref), _day(_ctx, ref_key)
    get = lambda df, name, by='isin', k=isin: rows(df, name, k, ref_key, by)  # noqa: E731
    p, h = d['px'].get(isin) or {}, d['hold'].get(isin) or {}
    t = get(ctx.trades, 'trades')
    name = d['names'].get(isin) or (t['company'].iloc[-1] if len(t) and 'company' in t else isin)
    f = {'isin': isin, 'symbol': d['syms'].get(isin) or p.get('symbol'), 'name': str(name), 'close': week.num(p.get('latest_close')), 'mcap': week.num(p.get('market_cap')),
         'adv': week.num(p.get('adv_20d')), 'size': p.get('mcap_bucket') if isinstance(p.get('mcap_bucket'), str) else ''}
    off = week.num(p.get('pct_off_high'))
    f['off_high'] = off * 100 if off is not None else None
    ind = store.industry_of(isin) or {}
    f['industry'] = ind.get('basic_industry') or ind.get('industry') or ind.get('vr_industry') or ind.get('sector') or ''
    f['sector'] = ind.get('sector') or ''
    # prices: how long, and a sharp fall
    hist = store.price_history().get(isin)
    if hist is not None and len(hist[0]):
        hf = pd.DataFrame({'isin': isin, 'date': hist[0], 'close': hist[1]})
        f['fell'] = cards.sharp_fall(hf).get(isin)
        f['months'] = cards.listed_months(hf, ref).get(isin)
    # flags, pledge
    fl = with_flags(pd.DataFrame({'isin': [isin]}))
    f['watch_list'], f['band'] = _watch(fl['trade_flags'].iloc[0] if 'trade_flags' in fl else None)
    pl, ph = week.num(h.get('promoter_pledge_pct')), week.num(h.get('promoter_holding_pct'))
    f['pledge'], f['owners_pct'] = pl, ph
    f['pledged_company'] = week.num(h.get('pledge_company')) if week.num(h.get('pledge_company')) is not None else pl * ph / 100 if pl is not None and ph is not None else None
    f['pledge_day'], f['pledge_was'], f['pledged_buy'] = h.get('pledge_day'), week.num(h.get('pledge_filed_pct')), week.num(d['pledged_buys'].get(isin))
    # tied up in some other way: an agreement not to sell, or a pledge the filing puts under "other" (NR Agarwal: 0% pledged, 99% encumbered)
    en = week.num(h.get('promoter_encumbered_pct'))
    f['tied'] = en if en is not None and en >= 5 and en - (week.num(h.get('pledge_filed_pct') if 'pledge_filed_pct' in h else pl) or 0) >= 5 else None
    f['tied_day'] = h.get('tied_day')
    f['ref'], f['just_filed'] = ref, d['just_filed'].get(isin)
    f['owner_sold'] = d['depository_sales'].get(isin) or d['owner_sales'].get(isin)     # the first is given only where it is clearly the larger
    f['unread'] = d['unread'].get(isin)
    # insiders: the last 30 days both ways, 12 months net
    b, s = _side(d['BUY'], isin), _side(d['SELL'], isin)
    if len(b) and float(b['value'].sum()) > 0:
        r = b.sort_values('value', ascending=False).iloc[0]
        f.update(value=float(b['value'].sum()), money=w.rupees(b['value'].sum()), pct=week.num(b['pct_of_company'].sum(min_count=1)), who=who(b), last=b['last'].max(),
                 first=b['first'].min(), trade_from=b['trade_from'].min(), trade_to=b['trade_to'].max(), days=int(b['days'].max()), filings=int(b['filings'].sum()),
                 owner=bool(b['owner'].any() or b['promoter_group'].any()), officer=bool((~b['owner'].astype(bool)).any()),
                 past_bar=bool(ideas._qualifies(b).any()))
        q = pd.to_numeric(b['shares'], errors='coerce')
        priced = b[q.gt(0) & b['avg_price'].notna()] if 'avg_price' in b else b.iloc[0:0]
        if len(priced):
            n = pd.to_numeric(priced['shares'], errors='coerce')
            f['paid'] = float((priced['avg_price'] * n).sum() / n.sum())
            if f['close'] and r.get('price_basis') == 'today':
                f['move'] = (f['close'] / f['paid'] - 1) * 100
        had = float(b['before_other_shares'].sum()) if 'before_other_shares' in b else 0.0
        if had:
            f['before_sold'] = float(b['before_other_value'].sum())
            f['net_seller'] = float(q.sum()) + float(b['before_same_shares'].sum()) < had
        if isin in d['rounds']:
            f['round_trip'], f['since'] = d['rounds'][isin], ref - pd.Timedelta(days=cards.ROUND_DAYS)
        f['trustee'] = any(cards._lender(x) for x in b.to_dict('records'))
        f['family'] = any(cards._family(x) for x in b.to_dict('records'))
    if len(s) and float(s['value'].sum()) > 0:
        f.update(money_sold=float(s['value'].sum()), pct_sold=week.num(s['pct_of_company'].sum(min_count=1)), who_sold=who(s), last_sold=s['last'].max())
    e = get(ctx.eligible, 'eligible')
    # the Government's sale by offer for sale is no insider's view, but the page must not say that nobody sold (SAIL, Dec 2026)
    gv = signals.government_sales(t)
    gv = gv[pd.to_datetime(gv['seen'], errors='coerce') > ref - pd.Timedelta(days=YEAR)] if len(gv) else gv
    if len(gv):
        q, n = pd.to_numeric(gv['quantity'], errors='coerce').sum(), week.num(h.get('total_shares'))
        f['gov_sold'] = {'value': float(pd.to_numeric(gv['value'], errors='coerce').sum()), 'pct': q / n * 100 if n and q else None, 'day': pd.to_datetime(gv['seen']).max(), 'left': None}
        if f['owner_sold'] and not f['owner_sold']['value'] and (f['gov_sold']['pct'] or 0) >= .75 * f['owner_sold']['pct']:
            f['owner_sold'] = None      # the same sale, in the depositories' record
        f['gov_sold']['after_mix'] = pd.to_datetime(gv['trade_date_to'], errors='coerce').max()
    y = cg.insider_flow(e, ref, YEAR)
    f['year_net'], f['year_buy'], f['year_sell'] = y['net'], y['buy'], y['sell']
    if len(t) and 'insider_filed_late' in t:
        tp = t[t['is_primary'].astype('boolean').fillna(False) & (pd.to_datetime(t['broadcast_date'], errors='coerce') > ref - pd.Timedelta(days=YEAR))]
        f['late'] = int(((tp['insider_filed_late'] == True) | (tp['company_filed_late'] == True)).sum())  # noqa: E712
    # everyone else
    f['funds_known'] = d['funds_known']
    fm = cg.fund_month(get(store.table('mf_stock_month'), 'mf_stock_month'), isin, d['fund_month'])
    if fm and fm['latest']:   # a stock last held in an older month is not held now
        f['funds'], f['funds_month'] = fm, pd.Period(fm['month'], 'M').strftime('%B')
    sh = get(ctx.shareholding, 'shareholding')
    mix = cg.ownership_mix(sh)
    dl = cg.mix_delta(mix)
    if not dl.empty:
        x = dl.set_index('group')
        f['fpi_pts'], f['fpi_now'], f['fpi_before'] = (float(x.loc['FPI', k]) for k in ('pts', 'now', 'before'))
        f['mix_day'] = dl['quarter'].iloc[0]
    deals = get(ctx.deals, 'deals')
    if len(deals):
        real = deals[deals['is_primary'].astype('boolean').fillna(False) & ~deals['client_is_market_maker'].astype('boolean').fillna(False)]
        if len(real):
            real = real[~signals.deals_also_filed(real, t).astype(bool)] if len(t) else real
        if 'client_is_promoter' in real:   # the owner's own sale is said as the owner's, not as "others" (APL Apollo, 23 Nov 2026)
            real = real[~real['client_is_promoter'].astype('boolean').fillna(False).astype(bool)]
        fl90 = cg.deal_flow(real, ref)
        f['sold_deals'], f['bought_deals'], f['deals_net'] = fl90['sell'], fl90['buy'], fl90['net']
        f['sold_deals_pct'] = -fl90['net_pct'] if week.num(fl90.get('net_pct')) is not None and fl90['net_pct'] < 0 else None
        if f['sold_deals_pct'] is not None:
            f['sold_deals'] = -fl90['net'] if fl90['net'] < 0 else fl90['sell']
    # the business
    res = get(ctx.results, 'results')
    g, basis = cg.growth(res, isin)
    if len(g):
        last = g.iloc[-1]
        pr = [float(v) for v in g['profit'] if week.num(v) is not None]
        f.update(sales_yoy=week.num(last['rev_yoy']), profit_yoy=week.num(last['profit_yoy']), margin=week.num(last['margin']), loss=(week.num(last['profit']) or 0) < 0,
                 profits=pr, quarter=f'{pd.Timestamp(last["period_end"]) - pd.DateOffset(months=2):%B} to {pd.Timestamp(last["period_end"]):%B}', basis=basis,
                 period_end=last['period_end'])
        gone = split_off(ctx.actions, isin, last['period_end'], f['sales_yoy'])
        if gone is not None:   # a part of the company left: last year's quarter was a larger company, and so were the quarters before the split
            f.update(sales_yoy=None, profit_yoy=None, split_off=gone)
            g = g[pd.to_datetime(g['period_end']) > gone]
            pr = [float(v) for v in g['profit'] if week.num(v) is not None]
            f['profits'] = pr
        f['profit_falls'] = 2 if len(pr) >= 3 and pr[-1] < pr[-2] < pr[-3] else 1 if len(pr) >= 2 and pr[-1] < pr[-2] else 0
        ends = pd.to_datetime(g['period_end'])
        full = len(pr) >= 4 and len(pr) == len(g) and (ends.iloc[-1] - ends.iloc[-4]).days < 300
        one_off = [abs(a) > b for a, b in zip(g['profit'].tail(4), g['revenue'].tail(4)) if week.num(a) is not None and week.num(b)]
        if any(one_off) and not all(one_off):   # a business sold or written back (Raymond, June 2025): no year of profit to price
            pr = []
        pr = [float(v) for v in g['owners_profit'] if week.num(v) is not None] if pr else pr   # the price buys the owners' share of the profit
        f['profit_year'], f['profit_basis'] = (sum(pr[-4:]), 'four quarters') if full and pr else (pr[-1] * 4 if pr else None, 'the last quarter, times four')
        apart = shares_apart(shares_by_eps(res).get((isin, basis == 'consolidated')), f['mcap'], f['close'])
        if apart and (f['profit_year'] or 0) > 0:   # a merger's profit without its shares (NDL Ventures): no price in years of profit, and said why
            f['profit_year'], f['shares_apart'] = None, apart
    bf = get(store.table('bse_results_filed'), 'bse_results_filed')
    if len(bf) and 'broadcast_date' in bf:
        at = pd.to_datetime(bf['broadcast_date'], errors='coerce').max()
        if pd.notna(at) and (not len(g) or at > pd.Timestamp(g['period_end'].iloc[-1]) + pd.Timedelta(days=100)):
            f['results_unread'] = at
    # supply to come
    tot = week.num(h.get('total_shares'))
    lk = d['lock'][d['lock']['isin'] == isin] if not d['lock'].empty and 'isin' in d['lock'] else pd.DataFrame()
    if len(lk):
        lk = lk.assign(_s=pd.to_numeric(lk['shares_now'] if 'shares_now' in lk else lk['shares'], errors='coerce'), _d=pd.to_datetime(lk['expires']).dt.normalize())
        mine = owners_locks(ctx)
        own = {k: owners_lock(g, mine) for k, g in lk.groupby('_d')}
        x = lk.groupby('_d').agg(s=('_s', lambda v: v.sum(min_count=1)), v=('at_market', 'sum'))
        f['locks'] = [{'day': k, 'pct': lock_pct(r.s, r.v, tot, f['mcap']), 'value': r.v, 'owners': own[k]} for k, r in x.iterrows()]
    ch = d['issues'][d['issues']['isin'] == isin] if not d['issues'].empty else pd.DataFrame()
    if len(ch):
        r = ch.iloc[0]
        n = pd.to_numeric(ch.get('shares_allotted'), errors='coerce').sum() if 'shares_allotted' in ch else None
        f['cheap'] = (f'{w.pct(n / tot * 100)} of the company was' if tot and n else 'New shares were') + f' issued to chosen buyers at {abs(r["vs_market"]):.0f}% below today’s price, last on {w.day(ch["allotment_date"].max())}.'
    return f


def lock_pct(shares, value, total, mcap) -> float | None:
    """% of the company in a lock-in: its value at today's price over the company's. The share count filed for the last quarter is not today's
    after a split or a bonus (audit, 1 Jan 2027: 40% of a company read as 4%), so it is used only where there is no value."""
    v, m, s, t = (week.num(x) for x in (value, mcap, shares, total))
    return v / m * 100 if v and m and s else s / t * 100 if s and t else None


def one(ctx, isin: str) -> dict:
    return _one(ctx, str(ctx.ref), isin)


def symbol_isin(ctx, sym) -> str | None:
    s = str(sym or '').strip().upper()
    return shared(ctx)['isin_of'].get(s) or (s if s in shared(ctx)['names'] else None)


# ---- This week ------------------------------------------------------------------------------------------------------------

@st.cache_data(ttl=3600, show_spinner=False, max_entries=2)
def _week(_ctx, ref_key: str) -> dict:
    ctx, ref, d = _ctx, pd.Timestamp(_ctx.ref), _day(_ctx, ref_key)
    b = d['BUY']
    if b.empty:
        cand = []
    else:
        b = b[ideas._qualifies(b) & (b['last'] > ref - pd.Timedelta(days=week.FRESH))]
        cand = list(dict.fromkeys(b['isin']))
    p = week.pick([_one(ctx, ref_key, i) for i in cand])
    nm = lambda i, alt=None: d['names'].get(i) or alt or i  # noqa: E731
    base = lambda i, alt=None: {'isin': i, 'name': nm(i, alt), 'symbol': d['syms'].get(i)}  # noqa: E731
    big = lambda i: (week.num((d['px'].get(i) or {}).get('market_cap')) or 0) >= week.MIN_MCAP  # noqa: E731
    locks = []
    if not d['lock'].empty:
        for i in d['lock']['isin'].dropna().unique():
            if big(i):
                locks += [{**base(i), 'pct': x['pct'], 'when': w.day(x['day']), 'owners': x['owners']} for x in _one(ctx, ref_key, i).get('locks') or []]
    # new pledges, netted per company over NEW_PLEDGE_DAYS
    pledges, en = [], ctx.encumbrances
    if en is not None and not en.empty and {'symbol', 'event_type', 'pct_of_company', 'broadcast_date'} <= set(en):
        when = pd.to_datetime(en['broadcast_date'], errors='coerce')
        x = en[(when > ref - pd.Timedelta(days=week.NEW_PLEDGE_DAYS)) & (when <= ref + pd.Timedelta(days=1))].assign(_w=when)
        x = owners_now.pledge_events(x)    # each event once (one pledge is filed again for a second lender), and no other undertaking
        x = x.assign(_n=pd.to_numeric(x['pct_of_company'], errors='coerce') * x['event_type'].map(owners_now.SIGN).fillna(0)) if len(x) else x
        for i, g in x.groupby('isin') if len(x) else []:
            if big(i) and g['_n'].sum() >= week.NEW_PLEDGE_PCT:
                made = g[g['event_type'] == 'Creation'].sort_values('_n', ascending=False)
                pledges.append({**base(i), 'pct': float(g['_n'].sum()), 'when': w.day(g['_w'].max()), 'lender': w.lender(made['lender'].iloc[0]) if len(made) and isinstance(made['lender'].iloc[0], str) else ''})
    # price now against a large deal of the last weeks
    below, dl = [], ctx.deals
    if dl is not None and not dl.empty:
        from screens.ctx import split_since
        x = dl[(dl['date'] > ref - pd.Timedelta(days=week.DEAL_DAYS)) & dl['side'].eq('BUY') & dl['is_primary'].astype('boolean').fillna(False)
               & ~dl['client_is_market_maker'].astype('boolean').fillna(False) & pd.to_numeric(dl['pct_of_mcap'], errors='coerce').ge(0.5)]
        if len(x):
            x = x.assign(_p=pd.to_numeric(x['price'], errors='coerce') * split_since(x, ctx.prices, 'date'), _c=x['isin'].map(lambda i: (d['px'].get(i) or {}).get('latest_close')))
            x = x.assign(_d=(pd.to_numeric(x['_c'], errors='coerce') / x['_p'] - 1) * 100).sort_values('_d').drop_duplicates('isin')
            for r in x[x['_d'].le(week.BELOW_DEAL_PCT)].to_dict('records'):
                if big(r['isin']):
                    below.append({**base(r['isin'], r['company']), 'drop': r['_d'], 'when': w.day(r['date']), 'paid': w.rs(r['_p']), 'now': w.rs(r['_c'])})
    p['careful'] = week.careful([x for x in p['stopped'] if big(x['isin'])], locks, pledges, below)
    p['from'], p['to'] = ref - pd.Timedelta(days=week.FRESH - 1), ref
    return p


def this_week(ctx) -> dict:
    return _week(ctx, str(ctx.ref))
