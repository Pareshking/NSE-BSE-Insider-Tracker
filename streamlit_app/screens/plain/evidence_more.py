"""Evidence pages, the look-ups and what is coming: Investors, Sectors, Dates, Offers, All ideas, Results, Filings and About the data
(design of 27 Dec 2026). Same shape as evidence.py: the facts once a data day, a headline that says the finding, the page."""
from __future__ import annotations

import re

import pandas as pd
import streamlit as st
from data import store
from screens import dashboard as dash
from screens import facts
from screens.ctx import looking_from
from screens.filings_read import filing_link
from screens.plain import common as c, holder_offers, takeovers
from screens.plain.evidence import frame, plural
from ui import plain as p
from ui.theme import C

from insiders_clean import plain_words as w
from insiders_clean.coming import COLUMNS as COMING_COLUMNS, hand_in_end

num, esc = c.num, p.esc
CR = 1e7


# ---- Investors -----------------------------------------------------------------------------------------------------------------

INVESTORS = [('Mutual funds', ('mutual_fund',), 0, 'Largest first'), ('Foreign', ('fpi',), 0, 'Largest first'), ('Insurers', ('insurer', 'pension'), 0, 'Insurers and pension funds, largest first'), ('Individuals', ('individual',), 10e7, '₹10 Cr and over'),
             ('Companies', ('corporate', 'trust'), 10e7, 'Companies and trusts, ₹10 Cr and over'), ('Private funds', ('pms_aif',), 0, 'AIF and PMS'), ('Other funds', ('fund_other',), 0, 'The name does not say whether it is foreign or Indian'), ('Banks', ('bank',), 0, 'Largest first')]


@st.cache_data(ttl=3600, show_spinner=False, max_entries=2)
def _investors(_ctx, ref_key: str) -> dict:
    d, ref = _ctx.deals, pd.Timestamp(_ctx.ref)
    if d is None or d.empty or 'client_type' not in d:
        return {'rows': [], 'net': []}
    flag = lambda k: d[k].astype('boolean').fillna(False).astype(bool) if k in d else pd.Series(False, index=d.index)  # noqa: E731
    d = d[(pd.to_datetime(d['date']) > ref - pd.Timedelta(days=365)) & flag('is_primary') & ~flag('client_is_market_maker') & ~flag('client_is_promoter')]
    v = pd.to_numeric(d['value'], errors='coerce').fillna(0)
    gid = d['investor_group_id'].fillna(d['client_id']) if 'investor_group_id' in d else d['client_id']
    nm = d['investor_group'].fillna(d['client_name']) if 'investor_group' in d else d['client_name']
    d = d.assign(_g=gid, _n=nm, _b=v.where(d['side'].eq('BUY'), 0), _s=v.where(d['side'].eq('SELL'), 0))
    g = d.groupby('_g')
    first = lambda s: s.mode().iloc[0] if not s.mode().empty else s.iloc[0]  # noqa: E731
    t = pd.DataFrame({'name': g['_n'].agg(first), 'type': g['client_type'].agg(first), 'b': g['_b'].sum(), 's': g['_s'].sum(), 'n': g.size(), 'co': g['isin'].nunique(), 'last': g['date'].max()}).reset_index()
    t['net'], t['gross'] = t['b'] - t['s'], t['b'] + t['s']
    rows, net = [], []
    for title, types, floor, _ in INVESTORS:
        x = t[t['type'].isin(types)]
        if len(x):
            net.append((title, float(x['net'].sum()) / CR))
        for r in x[x['gross'] >= floor].sort_values('gross', ascending=False).to_dict('records'):
            rows.append({'tag': title, 'name': esc(w.person(r['name'], 46)), 'right': ('+' if r['net'] > 0 else '–' if r['net'] < 0 else '') + w.rupees(abs(r['net'])), 'a': plural(int(r['co']), 'company', 'companies') + f', bought {w.rupees(r["b"]) if r["b"] else "none"}',
                         'b': f'last {w.day(r["last"], True)}', 'href': f'/entity?id={r["_g"]}', 'sym': r['name'], 'Investor': r['name'], 'Kind': title, 'Bought (Rs)': r['b'], 'Sold (Rs)': r['s'], 'Net (Rs)': r['net'], 'Companies': r['co'], 'Deals': r['n'], 'Last deal': w.day(r['last'], True)})
    return {'rows': rows, 'net': net}


def investors_head(ctx) -> str:
    n = dict(_investors(ctx, c.key(ctx))['net'])
    if not n:
        return 'No named investor in large deals yet'
    home, away = sum(n.get(k, 0) for k in ('Mutual funds', 'Insurers')), n.get('Foreign', 0)
    if home > 0 > away:
        return 'Indian funds bought about what foreigners sold' if .8 <= home / -away <= 1.25 else 'Indian funds bought and foreigners sold'
    return f'Indian funds {"bought" if home >= 0 else "sold"} {w.cr(home)}, foreigners {"bought" if away >= 0 else "sold"} {w.cr(away)}'


def investors():
    ctx = c.ready()
    if ctx is None:
        return
    d, ref = _investors(ctx, c.key(ctx)), pd.Timestamp(ctx.ref)
    with p.page():
        left, right = p.two()
        with left:
            p.show(p.h1(investors_head(ctx), f'One year of large deals, to {w.day(ref)}. Net.') + p.divbars(d['net']) + p.note('Large deals only. This is not anyone’s whole portfolio.'))
        with right:
            p.show(p.h2('Find an investor', f'{len(d["rows"]):,} names. Tap one for everything it traded.'))
            p.listing('inv', [(t, t, note_) for t, _, _, note_ in INVESTORS], frame(d['rows'], ['Investor', 'Kind', 'Bought (Rs)', 'Sold (Rs)', 'Net (Rs)', 'Companies', 'Deals', 'Last deal']), 'Type a name', first=10, csv='investors')
            p.show(p.full('investors-full'))


# ---- Sectors -------------------------------------------------------------------------------------------------------------------

def _latest(ctx):
    """The latest quarter most companies have filed: (rows, the months in words, counts)."""
    from screens import results as r
    x, _ = r._rows(ctx)
    if x.empty:
        return x, '', {}
    per = r.default_period({k: g['isin'].nunique() for k, g in x.groupby(['fy', 'q'])})
    later = x[(x['fy'] > per[0]) | ((x['fy'] == per[0]) & (x['q'] > per[1]))]
    x = x[(x['fy'] == per[0]) & (x['q'] == per[1])]
    k = r.kpis(x)
    if len(later):      # the first to file for the next quarter, before the page moves on to it
        new = later.sort_values(['fy', 'q']).iloc[-1]
        new = later[(later['fy'] == new['fy']) & (later['q'] == new['q'])]
        k = {**k, 'newer': (r.quarter_months(new['fy'].iloc[0], new['q'].iloc[0]).replace('–', ' to '), new)}
    return x, r.quarter_months(*per).replace('–', ' to '), k


@st.cache_data(ttl=3600, show_spinner=False, max_entries=2)
def _sectors(_ctx, ref_key: str) -> dict:
    from screens import more_pages
    from screens import results as r
    out, rows = {'net': [], 'growth': [], 'months': '', 'top': None}, []
    for days, tag in ((7, 'ins'), (30, 'ins30')):
        x = more_pages.by_sector(_ctx, ref_key, days, every=True)
        if x.empty:
            continue
        x = x[(x['bought'] > 0) | (x['sold'] > 0) | (x['funds'] != 0)]
        if days == 7:
            out['net'] = [(esc(a), v / CR) for a, v in zip(x['sector'], x['net']) if v]
            known = x[x['sector'].ne(more_pages.NO_SECTOR)]
            out['top'] = known['sector'].iloc[0] if len(known) and known['net'].iloc[0] > 0 else None
            out['any'] = bool(((known['bought'] > 0) | (known['sold'] > 0)).any())
        for q in x.to_dict('records'):
            if q['bought'] or q['sold']:
                rows.append({'tag': tag, 'name': esc(q['sector']), 'right': ('+' if q['net'] > 0 else '–' if q['net'] < 0 else '') + w.rupees(abs(q['net'])), 'a': f'Bought {w.rupees(q["bought"]) if q["bought"] else "none"}, sold {w.rupees(q["sold"]) if q["sold"] else "none"}',
                             'b': ('Most: ' + esc(w.person(q['top'], 26))) if isinstance(q.get('top'), str) else '', 'Sector': q['sector'], 'Days': days, 'Insiders net (Rs)': q['net'], 'Largest buy': q.get('top')})
        for q in x.reindex(x['funds'].abs().sort_values(ascending=False).index).to_dict('records') if days == 7 else []:
            if q['funds']:
                rows.append({'tag': 'fund', 'name': esc(q['sector']), 'right': ('+' if q['funds'] > 0 else '–') + w.rupees(abs(q['funds'])), 'a': 'Named buyers and sellers in large deals', 'Sector': q['sector'], 'Days': days, 'Large deals net (Rs)': q['funds']})
    x, months, _ = _latest(_ctx)
    if len(x):
        for lv, tag in (('sector', 'gr'), ('industry', 'gi')):
            for q in r.rollup(x, lv).to_dict('records') if lv in x else []:
                if tag == 'gr':
                    out['growth'].append((q['group'], q['rev_median'], q['profit_median']))
                rows.append({'tag': tag, 'name': esc(q['group']), 'right': f'Sales {w.signed(q["rev_median"])}', 'a': f'Profit {w.signed(q["profit_median"])}' if num(q['profit_median']) is not None else 'Profit not comparable', 'b': f'{q["rev_up"]} grew sales', 'Sector': q['group'], 'Sales growth, middle company, %': q['rev_median'], 'Profit growth, middle company, %': q['profit_median']})
    out.update(rows=rows, months=months)
    return out


def sectors_head(ctx) -> str:
    d = _sectors(ctx, c.key(ctx))
    return f'Insiders bought most in {esc(w.sector(d["top"]))}' if d['top'] else 'Insiders sold more than they bought in every sector they traded' if d.get('any') else 'No insider put in a real sum in any sector this week'


def sectors():
    ctx = c.ready()
    if ctx is None:
        return
    d, ref = _sectors(ctx, c.key(ctx)), pd.Timestamp(ctx.ref)
    with p.page():
        left, right = p.two()
        with left:
            p.show(p.h1(sectors_head(ctx), f'{w.span(ref - pd.Timedelta(days=6), ref)}, net.') + p.divbars(d['net']))
        with right:
            if d['growth']:
                rows = [p.row(esc(a), '', p.pair(s, q)) for a, s, q in d['growth']]
                p.show(p.h2('Which sectors are growing?', f'Middle company in each sector, {d["months"]} against a year ago.') + p.more(rows, 6))
            p.show(p.h2('Every sector'))
            p.listing('sec', [('Insiders', 'ins', 'Net bought by insiders, one week'), ('Insiders, 30 days', 'ins30', 'Net bought by insiders, 30 days'), ('Large deals', 'fund', 'Net in large deals, one week'), ('Growth', 'gr', 'Middle company in each sector'), ('Growth by industry', 'gi', 'Middle company in each industry')],
                      frame(d['rows'], ['Sector', 'Days', 'Insiders net (Rs)', 'Largest buy', 'Large deals net (Rs)', 'Sales growth, middle company, %', 'Profit growth, middle company, %']), 'Find a sector', csv='sectors')
            p.show(p.full('sectors-full'))


# ---- Dates ---------------------------------------------------------------------------------------------------------------------

def dates_head(ctx) -> str:
    x = c.ahead(ctx, c.key(ctx))
    x = x[(x['kind'] == 'lock') & x['pct'].notna() & ~x['owners'].eq(True)] if len(x) else x   # an owner's own holding is no news (HDFC Life)
    if not len(x) or x['pct'].max() < 1:
        return 'No large block of shares comes free in 30 days'
    r = x.loc[x['pct'].idxmax()]
    q = f'{r["pct"]:.0f}%' if r['pct'] >= 10 else w.pct(r['pct'])
    return f'{q} of {r["name"]} can be sold from {w.day(r["date"])}'


def dates():
    ctx = c.ready()
    if ctx is None:
        return
    x, ref = c.ahead(ctx, c.key(ctx)), looking_from(ctx)
    rows = []
    for r in x.to_dict('records'):
        big = num(r['pct'])
        rows.append({'tag': r['kind'], 'isin': r['isin'], 'sym': r['sym'], 'name': r['name'], 'right': w.day(r['date']), 'a': (f'{w.pct(big)} of the company can be sold' if big else esc(r['what'])) + (', the owners’ own shares' if r['owners'] is True else ''), 'b': (w.rupees(r['value']) if big and num(r['value']) else ''), 'warn': bool(big and big >= 10 and r['owners'] is not True), 'href': c.href(ctx, r['isin'], r['sym']), 'date': r['date'],
                     'Date': w.day(r['date'], True), 'Company': facts.shared(ctx)['names'].get(r['isin']) or r['alt'], 'What': r['what'], 'More': r['more'], '% of company': big, 'Value (Rs)': r['value']})
    with p.page():
        left, right = p.two()
        with left:
            top = x[(x['kind'] == 'lock') & x['pct'].ge(5)].sort_values('pct', ascending=False).head(5) if len(x) else x
            p.show(p.h1(dates_head(ctx), f'{w.span(ref, ref + pd.Timedelta(days=c.AHEAD))}.') + c.ribbon(ctx, x)
                   + (p.h2('Largest blocks coming free', 'These holders could not sell until that day. It does not mean they will.') + ''.join(p.row(r['name'], w.pct(r['pct']), p.bar(r['pct']), f'From {w.day(r["date"])}' + (', the owners’ own shares' if r['owners'] is True else ''), w.rupees(r['value']) if num(r['value']) else '', href=c.href(ctx, r['isin'], r['sym'])) for r in top.to_dict('records')) if len(top) else ''))
        with right:
            p.listing('dat', [('Shares coming free', 'lock', 'In date order'), ('Board meetings', 'meet', 'On raising money or a buyback, in date order'), ('Results', 'results', 'In date order'), ('Offers', 'offer', 'In date order'), ('Dividends and splits', 'other', 'The day the share trades without it')],
                      frame(rows, ['Date', 'Company', 'What', '% of company', 'Value (Rs)', 'More']), 'Find a company', c.meta(ctx), first=10, csv='dates')
            p.show(p.full('calendar', 'The full calendar'))


# ---- Offers --------------------------------------------------------------------------------------------------------------------

@st.cache_data(ttl=3600, show_spinner=False, max_entries=2)
def _offers(_ctx, ref_key: str) -> dict:
    from screens import ctx as cx
    ctx, ref = _ctx, looking_from(_ctx)
    t, bb = store.table('tenders'), store.table('buybacks')
    since = ref - pd.Timedelta(days=90)
    rows, back, live = [], [], []
    rec = {}
    for b in bb.dropna(subset=['record_date']).to_dict('records') if len(bb) and 'record_date' in bb else []:
        for k in {b.get('isin'), str(b['symbol']).upper()}:   # by the company first: a symbol can have changed since (audit, 1 Jan 2027)
            if isinstance(k, str):
                rec.setdefault(k, []).append(pd.Timestamp(b['record_date']))
    if len(t):
        t = t.assign(_c=pd.to_datetime(t['offer_close'], errors='coerce'), _o=pd.to_datetime(t['offer_open'], errors='coerce')).sort_values('_c', ascending=False)
        for r in t.to_dict('records'):
            on = r.get('status') == 'active' and pd.notna(r['_c']) and r['_c'].normalize() >= ref
            if not on and not (pd.notna(r['_c']) and r['_c'] >= since):
                continue
            kind = {'buyback': 'Buyback', 'delisting': 'Leaving the exchange'}.get(r.get('offer_type'), 'Takeover offer')
            floor = r.get('offer_type') == 'delisting' and num(r.get('accepted_price')) is None
            offer = num(r.get('accepted_price')) if r.get('offer_type') == 'delisting' and not floor else num(r.get('offer_price'))
            now, times = c.close(ctx, r.get('isin')), num(r.get('times_tendered'))
            on_today = offer * float(cx.split_since(pd.DataFrame({'isin': [r.get('isin')], 'd': [r['_o']]}), ctx.prices, 'd').iloc[0]) if offer else None
            prem = (on_today / now - 1) * 100 if on_today and now and on_today == on_today else None
            took = min(1.0, 1 / times) if times and times > 0 and r.get('offer_type') != 'delisting' else None
            nm = c.name(ctx, r.get('isin'), r.get('company'))
            days = [d for d in rec.get(r.get('isin')) or rec.get(str(r.get('symbol')).upper(), []) if pd.notna(r['_o']) and d <= r['_o'] and (r['_o'] - d).days <= 60]
            late = bool(days) and r.get('offer_type') == 'buyback'
            x = {'isin': r.get('isin'), 'sym': r.get('symbol'), 'name': nm, 'right': w.rs(offer) if offer else 'no price', 'a': kind + (', lowest price' if floor else '') + (f', now {w.rs(now)}{c.old_price(ctx, r.get("isin"))}' if now else ''), 'b': f'{"closes" if on else "closed"} {w.day(r["_c"])}', 'href': c.href(ctx, r.get('isin'), r.get('symbol')), 'date': r['_c'],
                 'Company': r.get('company'), 'Kind': kind, 'Offer price': offer, 'Price now': now, 'Offer above price now, %': prem, 'Share of tenders accepted, %': took * 100 if took else None, 'Closes': w.day(r['_c'], True), 'open': on, 'late': late, 'prem': prem}
            rows.append({**x, 'tag': 'open' if on else 'closed'})
            if on:
                live.append(x)
            elif prem and prem > 0 and took and r.get('offer_type') == 'buyback':
                back.append((nm, prem, prem * took, x['href']))
    for tag, tab, fn, price_, to in (('q', 'qip', cx.qip_rows, 'issue_price', 'Institutions'), ('p', 'preferential', cx.issue_rows, 'offer_price', ''), ('r', 'rights', cx.rights_rows, 'offer_price', 'Shareholders')):
        x = store.table(tab)
        x = fn(x, ctx.prices) if len(x) else x
        if not len(x):
            continue
        x = x[x['stage'].eq('listing')].assign(_a=pd.to_datetime(x['allotment_date'], errors='coerce'))
        x = x[(x['_a'] >= since) & (x['_a'] <= ref)].sort_values('_a', ascending=False)
        for r in x.to_dict('records'):
            paid, now, mv, amt = num(r.get(price_)), num(r.get('latest_close')), num(r.get('vs_market')), num(r.get('amount_raised'))
            # `vs_market` is the issue price against today's; the page says today's against the issue price (Hubtown, 27 Dec 2026: 219 then, 159 now, is 27% lower)
            mv = (100 / (100 + mv) - 1) * 100 if mv is not None and mv > -100 else None
            who = to or {'PROMOTER': 'Owners', 'NON_PROMOTER': 'Chosen buyers', 'MIXED': 'Owners and others'}.get(r.get('allottee_category'), 'Chosen buyers')
            rows.append({'tag': tag, 'isin': r['isin'], 'sym': r['symbol'], 'name': c.name(ctx, r['isin'], r['company']), 'right': w.rs(paid) if paid else 'no price', 'mid': p.ladder(mv, 40) if mv is not None else '', 'a': (f'{who}' + (f', raised {w.rupees(amt)}' if amt else '')) if tag != 'r' else f'{esc(r.get("ratio") or "")} new for old' + (f', raised {w.rupees(amt)}' if amt else ''),
                         'b': w.day(r['_a']), 'href': c.href(ctx, r['isin'], r['symbol']), 'date': r['_a'], 'mv': mv, 'Company': r['company'], 'Kind': {'q': 'Sold to institutions', 'p': 'Sold to chosen buyers', 'r': 'Rights issue'}[tag], 'Issue price': paid, 'Price now': now, 'Price now against it, %': mv, 'Raised (Rs)': amt, 'To': who, 'Allotted': w.day(r['_a'], True)})
    for r in holder_offers.finished(ctx, since, ref):     # rights issues on BSE alone
        mv = r['mv']
        rows.append({'tag': 'r', 'isin': r['isin'], 'sym': r['sym'], 'name': c.name(ctx, r['isin'], r['company']), 'right': w.rs(r['paid']), 'mid': p.ladder(mv, 40) if mv is not None else '', 'a': ', '.join(v for v in (f'{r["ratio"]} new for old' if r['ratio'] else 'To its holders', f'raised {w.rupees(r["amount"])}' if r['amount'] else '') if v), 'b': w.day(r['date']),
                     'href': c.href(ctx, r['isin'], r['sym']), 'date': r['date'], 'mv': mv, 'Company': r['company'], 'Kind': 'Rights issue', 'Issue price': r['paid'], 'Price now': r['now'], 'Price now against it, %': mv, 'Raised (Rs)': r['amount'], 'To': 'Shareholders', 'Allotted': w.day(r['date'], True)})
    q = [r['mv'] for r in rows if r['tag'] == 'q' and r['mv'] is not None]
    return {'rows': rows, 'back': back, 'live': live, 'qn': len(q), 'qb': sum(v < 0 for v in q)}


CLEARED_DAYS = 8     # a sale to institutions closes within a week of opening


def _hand_in_dates(ref) -> tuple[dict, set]:
    """(ISIN -> the first and last day to hand in shares, from the company's filing at BSE or NSE's list; the ISINs NSE's own list already
    shows as open or just closed)."""
    bb, t = store.table('buybacks'), store.table('tenders')
    got, listed = {}, set()
    if len(bb) and {'isin', 'route', 'offer_open', 'offer_close'} <= set(bb):
        b = bb[bb['route'].eq('tender offer') & bb['isin'].notna()].assign(_o=lambda d: pd.to_datetime(d['offer_open'], errors='coerce'), _c=lambda d: pd.to_datetime(d['offer_close'], errors='coerce'))
        got = {r['isin']: (r['_o'].normalize(), r['_c'].normalize()) for r in b.dropna(subset=['_o', '_c']).sort_values('_o').to_dict('records')}
    if len(t) and {'isin', 'offer_type', 'offer_close'} <= set(t):
        listed = set(t.loc[t['offer_type'].eq('buyback') & (pd.to_datetime(t['offer_close'], errors='coerce') >= ref - pd.Timedelta(days=14)), 'isin'].dropna())
    return got, listed


@st.cache_data(ttl=3600, show_spinner=False, max_entries=2)
def _coming(_ctx, ref_key: str) -> dict:
    """Offers read from the companies' own filings (insiders_clean/coming.py): `soon` buybacks before their record date, `hand` those
    past it, where holders hand in their shares, `buying` from the market now, `sale` new shares on sale to institutions now."""
    ctx, ref = _ctx, looking_from(_ctx)
    x = store.table('coming_offers')
    out = {'soon': [], 'hand': [], 'buying': [], 'sale': [], 'can': 0, 'wait': 0, 'now': 0}
    if 'record_date' not in x:     # the table did not load: the offers known from their own dates, or from NSE's clearance, are still shown
        x = pd.DataFrame(columns=COMING_COLUMNS)
    q = store.table('qip')
    q = q[q['stage'].eq('listing')].assign(_a=pd.to_datetime(q['allotment_date'], errors='coerce')).sort_values('_a') if len(q) else q
    x = x.assign(_r=pd.to_datetime(x['record_date'], errors='coerce'), _l=pd.to_datetime(x['last_day_to_buy'], errors='coerce'), _o=pd.to_datetime(x['announced_on'], errors='coerce'))
    dates, listed = _hand_in_dates(ref)
    said_open = set()
    for r in x.sort_values(['_r', '_o'], na_position='last').to_dict('records'):
        now, i = c.close(ctx, r['isin']), r['isin']
        base = {'isin': i, 'sym': r['symbol'], 'name': c.name(ctx, i, r['company']), 'href': c.href(ctx, i, r['symbol'])}
        size = ', '.join(z for z in (w.rupees(r['amount']) if num(r['amount']) else '', f'{w.pct(r["pct_of_company"])} of the company' if num(r['pct_of_company']) else '') if z)
        file = f'<p class="t"><a href="{esc(filing_link(r["file_url"], r.get("filed_on")))}" target="_blank" rel="noopener">The company’s filing</a></p>' if r.get('file_url') else ''
        go = p.btn(base['href'], 'Open ' + base['name']) if base['href'] else ''
        if r['kind'] == 'qip':
            if r['state'] != 'open' or (ref - r['_o']).days > 14:
                continue
            said_open.add(i)
            floor, old = num(r['floor_price']), q[q['isin'].eq(i)] if len(q) else q
            paid, when = (num(old['issue_price'].iloc[-1]), old['_a'].iloc[-1]) if len(old) else (None, None)
            last = f'The last buyers paid {w.rs(paid)} on {w.day(when)}' if paid else ''
            det = [('Opened', w.day(r['_o']))] + ([('Lowest price', w.rs(floor) + (f', and up to {r["max_discount"]:.0f}% less if the company chooses' if num(r['max_discount']) else ''))] if floor else []) + ([('Last time', last)] if last else []) + ([('Price now', w.rs(now) + c.old_price(ctx, i))] if now else [])
            out['sale'].append({**base, 'right': f'from {w.rs(floor)}' if floor else 'price not read', 'a': f'Price now {w.rs(now)}{c.old_price(ctx, i)}' if now else '', 'b': f'opened {w.day(r["_o"])}', 'last': last, 'det': p.grid(det) + file + go, 'floor': floor, 'now': now, 'paid': paid, 'date': r['_o'], 'Company': r['company']})
            continue
        if r['kind'] != 'buyback' or r['state'] not in ('coming', 'buying', 'hand_in'):
            continue
        market = r['route'] == 'market'
        price = num(r['max_price']) if market else num(r['price']) or num(r['max_price'])
        hand = r['state'] == 'hand_in' or (not market and pd.notna(r['_r']) and r['_r'] < ref)
        first, last_ = dates.get(i, (None, None)) if hand else (None, None)
        if first is not None and pd.notna(r['_r']) and first < r['_r']:   # the dates of an earlier buyback of the same company
            first, last_ = None, None
        if hand and (i in listed or (last_ is not None and last_ < ref) or (first is None and r['state'] != 'hand_in' and pd.notna(r['_r']) and ref > hand_in_end(r['_r']))):
            continue   # NSE's own list has it, under "Open now" or "Closed offers", or its last day has passed
        off = (now / price - 1) * 100 if price and now else None   # today's price against the offer
        late = pd.notna(r['_l']) and r['_l'] < ref
        b = ((f'open {w.day(first)} to {w.day(last_)}' if first is not None and last_ is not None else 'dates not in yet') + ', only if you held it' + (f' on {w.day(r["_r"])}' if pd.notna(r['_r']) else ' on the record date')) if hand else ('' if r['state'] == 'buying' else 'from the market, not begun') if market else f'last day to buy was {w.day(r["_l"])}' if late else f'buy by {w.day(r["_l"])}' if pd.notna(r['_l']) else 'record date not set'
        vote = str(r.get('needs_holders_vote')) == 'True'
        own = str(r.get('owners_take_part'))
        det = [('Record date', w.day(r['_r']) if pd.notna(r['_r']) else 'Not set yet' + (', the shareholders vote first' if vote else ''))] if not market else [('Highest price', (w.rs(price) + ', it may pay less') if price else 'Not read')] + ([] if r['state'] == 'buying' else [('Begins', 'After the shareholders vote' if vote else 'After the company’s public announcement')])
        det += ([('Size', size)] if size else []) + ([('Owners', 'They sell into it too, so less is left for you' if own == 'True' else 'They do not sell into it')] if own in ('True', 'False') else []) + [('Announced', w.day(r['_o']))]
        det += [('Not read', esc(str(r['reason'])[:1].upper() + str(r['reason'])[1:]))] if isinstance(r.get('reason'), str) and r['reason'] else []
        out['hand' if hand else 'buying' if r['state'] == 'buying' else 'soon'].append({**base, 'right': (f'up to {w.rs(price)}' if market else w.rs(price)) if price else 'price not read', 'a': (f'Now {w.rs(now)}{c.old_price(ctx, i)}' + (f', {w.pct(abs(off))} {"below" if off < 0 else "above"} {"that" if market else "the offer"}' if off is not None and abs(off) >= .5 else '')) if now else '', 'b': b, 'warn': late and not hand, 'det': p.grid(det) + file + go, 'date': r['_o'], 'Company': r['company']})
        if hand:
            out['now'] += first is not None and first <= ref   # said to be open only where its dates say so
            continue
        if not market:
            out['can'] += pd.notna(r['_l']) and not late and off is not None and off < 0   # an offer below today's price is no reason to buy
            out['wait'] += pd.isna(r['_r'])
        elif r['state'] == 'coming':
            out['wait'] += 1
    row = lambda i, sym, co: {'isin': i, 'sym': sym, 'name': c.name(ctx, i, co), 'href': c.href(ctx, i, sym), 'Company': co, 'Symbol': sym}  # noqa: E731
    # an offer whose own dates include today is open, whether or not the filing that announced it was read (audit, 1 Jan 2027)
    bb, have = store.table('buybacks'), {x['isin'] for x in out['hand']} | listed
    for i, (first, last_) in dates.items():
        if i in have or not first <= ref <= last_:
            continue
        r = bb[bb['isin'].eq(i) & bb['route'].eq('tender offer')].sort_values('offer_open').iloc[-1]
        price, now, rd = num(r.get('offer_price')), c.close(ctx, i), pd.to_datetime(r.get('record_date'), errors='coerce')
        out['hand'].append({**row(i, r.get('symbol'), r.get('company')), 'right': w.rs(price) if price else 'price not read', 'a': f'Now {w.rs(now)}{c.old_price(ctx, i)}' if now else '', 'warn': False,
                            'b': f'open {w.day(first)} to {w.day(last_)}, only if you held it on ' + (w.day(rd) if pd.notna(rd) else 'the record date'),
                            'det': p.grid([('Record date', w.day(rd) if pd.notna(rd) else 'Not in our files')]) + (p.btn(c.href(ctx, i, r.get('symbol')), 'Open ' + c.name(ctx, i, r.get('company'))) or '')})
        out['now'] += 1
    # NSE clears a sale to institutions the day it opens, in most cases (19 of the 20 of Oct to Dec 2026; one was cleared 17 days before). Eight of
    # those 20 were never shown while open, as the company's own letter could not be read: the clearance says it without the letter.
    z = store.table('qip')
    if len(z) and {'stage', 'posted_on', 'isin'} <= set(z):
        z = z.assign(_p=pd.to_datetime(z['posted_on'], errors='coerce').dt.normalize())
        sold = z[z['stage'].eq('listing')].groupby('isin')['_p'].max()
        over = x[x['kind'].eq('qip') & x['state'].eq('over')].groupby('isin')['_o'].max()
        k = z[z['stage'].eq('in_principle') & (z['_p'] > ref - pd.Timedelta(days=CLEARED_DAYS)) & (z['_p'] <= ref) & ~z['isin'].isin(said_open)].sort_values('_p').drop_duplicates('isin', keep='last')
        for r in k.to_dict('records'):
            i, day = r['isin'], r['_p']
            if (i in sold.index and sold[i] >= day) or (i in over.index and over[i] >= day - pd.Timedelta(days=3)):
                continue
            now = c.close(ctx, i)
            out['sale'].append({**row(i, r.get('symbol'), r.get('company')), 'right': 'price not read', 'a': f'Price now {w.rs(now)}{c.old_price(ctx, i)}' if now else '', 'b': f'NSE cleared it on {w.day(day)}', 'last': '', 'floor': None, 'now': now, 'paid': None, 'warn': True,
                                'det': p.grid([('Cleared by NSE', w.day(day)), ('Opens', 'Most open that day and close within a week')])})
    return out


def offers_head(ctx) -> str:
    d, take, own = _offers(ctx, c.key(ctx)), takeovers.rows(ctx, c.key(ctx)), holder_offers.rows(ctx, c.key(ctx))
    can = _not_twice(d['live'], take, own)
    k = sum(not x['late'] for x in can) + sum(x['state'] == 'open' for x in take) + sum(x['open'] and x['kind'] == 'delisting' for x in own)   # a rights issue that is open is for those who already held
    if k:
        return f'{w.count(k, "offer is", "offers are")} open today'
    e = _coming(ctx, c.key(ctx))
    if e['can']:
        return f'You can still buy into {plural(e["can"], "buyback")}'
    if d['live'] or e['now']:
        return 'The offers open today are only for people who already held the share'
    if e['wait']:
        return f'No offer is open to you today, {w.count(e["wait"], "buyback is", "buybacks are")} on the way'
    if take:
        return f'No offer is open to you today, {w.count(len(take), "takeover offer is", "takeover offers are")} on the way'
    return 'No offer is open to you today'


def _not_twice(live: list[dict], take: list[dict], leave: list[dict] = ()) -> list[dict]:
    """NSE's list of open offers without the takeovers and delistings the sections below already show."""
    have = {('Takeover offer', x['isin']) for x in take} | {('Leaving the exchange', x['isin']) for x in leave if x['kind'] == 'delisting'}
    return [x for x in live if (x['Kind'], x['isin']) not in have]


def offers():
    ctx = c.ready()
    if ctx is None:
        return
    d, e = _offers(ctx, c.key(ctx)), _coming(ctx, c.key(ctx))
    live = _not_twice(d['live'], takeovers.rows(ctx, c.key(ctx)), holder_offers.rows(ctx, c.key(ctx)))
    line = lambda x: p.row(x['name'], x['right'], '', x['a'], x['b'], x.get('warn', False), det=x['det'])  # noqa: E731
    with p.page():
        left, right = p.two()
        with left:
            body = p.h1(offers_head(ctx), 'Buybacks, takeovers, rights issues and new shares, 90 days.')
            if e['soon']:
                body += p.h2('Coming up', 'Buybacks announced and not begun. For an offer to holders, own the share by the record date; only part of your shares may be taken.') + p.more([line(x) for x in e['soon']], 6)
            if e['sale']:
                body += p.h2('New shares on sale now', 'To institutions only. More shares means each one owns a little less.') + ''.join(line({**x, 'b': x['last'] or x['b']}) for x in e['sale'])
            if live:
                body += p.h2('Open now') + ''.join(p.row(x['name'], x['right'], '', x['a'], x['b'] + (', only if you held it on the record date' if x['late'] else ''), href=x['href']) for x in live)
            body += takeovers.section(ctx, c.key(ctx)) + holder_offers.section(ctx, c.key(ctx))
            if e['hand']:
                body += p.h2('For holders: hand in your shares', 'The record date has passed. Buying now does not get you in. Your broker’s app takes the request.') + p.more([line(x) for x in e['hand']], 4)
            if e['buying']:
                body += p.h2('Buying from the market now', 'The company buys its own shares like anyone else, up to this price. There is no form to fill.') + p.more([line(x) for x in e['buying']], 4)
            if e['soon'] or e['hand'] or e['buying'] or e['sale']:
                body += p.note('From each company’s own filing on NSE, or on BSE where it files only there.')
            if d['back']:
                body += p.h2('What a buyback really paid', 'The offer looks large. Only part of your shares is taken.')
                body += p.more([p.row(n, '', _prem(a, g), href=h) for n, a, g, h in d['back']], 6)
                body += p.note('Offer: how far the offer price is above today’s price. Gained: what a holder made on all their shares, once only part was taken. Small holders may have a separate share, which we do not have.')
            p.show(body)
        with right:
            sub = f'{d["qb"]} of {d["qn"]} sales to institutions are now below the price they paid.' if d['qn'] else ''
            p.show(p.h2('New shares: up or down since?', sub))
            p.listing('off', [('To institutions', 'q', 'Price now against the price they paid'), ('To chosen buyers', 'p', 'Price now against the price they paid'), ('To shareholders', 'r', 'Rights issues: price now against the price paid'), ('Closed offers', 'closed', 'Buybacks, takeovers and delistings')],
                      frame([r for r in d['rows'] if r['tag'] != 'open'], ['Company', 'Kind', 'To', 'Issue price', 'Offer price', 'Price now', 'Price now against it, %', 'Offer above price now, %', 'Share of tenders accepted, %', 'Raised (Rs)', 'Allotted', 'Closes']), 'Find a company', c.meta(ctx), csv='offers', head=p.ladhead('Below', 'They paid', 'Above'))
            p.show(p.full('situations'))


def _prem(a: float, g: float) -> str:
    k = 200 / max(a, 60)
    return p.svg(38, p.T(0, 13, 'Offer', 'start', 400, p.M) + f'<rect x="66" y="3" width="{a * k:.0f}" height="11" rx="3" fill="{p.B2}"></rect>' + p.T(72 + a * k, 13, f'{a:.0f}%', 'start', 600) + p.T(0, 31, 'Gained', 'start', 400, p.M)
                 + f'<rect x="66" y="21" width="{max(1, g * k):.0f}" height="11" rx="3" fill="{p.B}"></rect>' + p.T(72 + g * k, 31, f'{g:.0f}%', 'start', 600), f'Offer {a:.0f}% above the price, holders gained {g:.0f}%')


# ---- All ideas -----------------------------------------------------------------------------------------------------------------

IDEAS = [('Worth reading', 'buy', 'Nothing open', 'p-blue'), ('Open question', 'research', 'What is still open is under the name', 'p-blue2'), ('Avoid', 'avoid', 'Why to avoid is under the name', 'p-warn'), ('Not a signal', 'not_a_signal', 'Big sales with an ordinary reason', 'p-grey'),
         ('Routine', 'also_bought', 'Ordinary buying, for reference', 'p-grey2')]


PAST = re.compile(r'in our record|6[- ]month|not measured|routine \(', re.I)


def still_open(text, group: str) -> str:
    """A card's question in the page's words. Parts that only speak of past tests are left out (owner, 27 Dec 2026: past tests are set
    aside); a card with no other part says so."""
    parts = [x.strip() for x in str(text or '').split('; ') if x.strip()]
    keep = [x for x in parts if not PAST.search(x)]
    if group == 'also_bought':
        return 'They buy most months' if any('routine' in x for x in parts) else 'Nothing open in the filings, but this kind of buying is common'
    if parts and not keep:
        return 'A director or senior officer sold' if any('KMP' in x for x in parts) else 'Nothing open in the filings. Held back because past tests of this kind of buying are weak or missing'
    return '; '.join(keep).replace('a director or KMP', 'a director or senior officer').replace('promoter group', 'owners').replace('promoters', 'owners').replace('promoter', 'owner')


@st.cache_data(ttl=3600, show_spinner=False, max_entries=2)
def _ideas(_ctx, ref_key: str) -> dict:
    from screens import ideas_page as ip
    x = ip._cards(_ctx, ref_key)
    rows, n = [], {}
    for word, v, _, _ in IDEAS:
        g = x[x['verdict'].eq(v)] if len(x) else x
        n[v] = len(g)
        for r in g.to_dict('records'):
            q = still_open(r.get('open'), v)
            mv, val, pc = num(r.get('move_since')), num(r.get('value')), num(r.get('pct_of_company'))
            why = [esc(str(z)) for z in ip._list(r.get('why')) if z and not PAST.search(str(z))]
            chk = [esc(str(z)) for z in ip._list(r.get('check')) if z]
            det = (f'<p class="t">{esc(str(r.get("what") or ""))}</p>' if r.get('what') else '') + ('<ul class="t">' + ''.join(f'<li>{z}</li>' for z in why) + '</ul>' if why else '') + ('<p class="t"><b>Check first.</b> ' + ' '.join(chk) + '</p>' if chk else '')
            h = c.href(_ctx, r['isin'], r.get('nse_symbol'))
            nm = c.name(_ctx, r['isin'], r['company'])
            rows.append({'tag': v, 'isin': r['isin'], 'sym': r.get('nse_symbol'), 'name': nm, 'right': w.chg(mv) if mv is not None else '', 'mid': f'<p class="t">{esc(q[:1].upper() + q[1:]) if q else "Nothing open"}</p>', 'a': ', '.join(q_ for q_ in (w.rupees(val) if val else '', f'{w.pct(pc)} of the company' if pc else '') if q_), 'det': det + (p.btn(h, 'Open ' + nm) if h else ''), 'date': r.get('last_seen'),
                         'Company': r['company'], 'Symbol': r.get('nse_symbol'), 'Group': word, 'Why': q, 'What': r.get('what'), 'Value (Rs)': val, '% of company': pc, 'Price now against theirs, %': mv})
    return {'rows': rows, 'n': n, 'total': int(x['isin'].nunique()) if len(x) else 0}


def ideas_head(ctx) -> str:
    d = _ideas(ctx, c.key(ctx))
    k = d['n'].get('buy', 0)
    return f'We checked {plural(d["total"], "company", "companies")}. {w.count(k, "has", "have") + " no open question" if k else "Each still has an open question"}'


def ideas():
    ctx = c.ready()
    if ctx is None:
        return
    d = _ideas(ctx, c.key(ctx))
    with p.page():
        left, right = p.two()
        with left:
            tot = sum(d['n'].values()) or 1
            parts = [(t, d['n'][v], C[k]) for t, v, _, k in IDEAS if d['n'].get(v)]
            bar_ = '<div class="stk" role="img" aria-label="' + ', '.join(f'{t} {n}' for t, n, _ in parts) + '">' + ''.join(f'<i style="flex:{max(n, tot * .012):.2f} 0 0;background:{k}"></i>' for _, n, k in parts) + '</div><div class="lg2">' + ''.join(f'<span><i style="background:{k}"></i>{t}<b>{n}</b></span>' for t, n, k in parts) + '</div>'
            p.show(p.h1(ideas_head(ctx), 'Insider filings of 30 days, large deals of 14.') + (bar_ if parts else '') + p.note('These are fixed rules, run over every company. This week’s page goes further: it reads price, warnings, sales and funds for each, and keeps at most four.') + p.btn('/', 'See this week', True))
        with right:
            p.listing('ide', [(f'{t} {d["n"].get(v, 0)}', v, s) for t, v, s, _ in IDEAS], frame(d['rows'], ['Company', 'Symbol', 'Group', 'Why', 'What', 'Value (Rs)', '% of company', 'Price now against theirs, %']), 'Find a company', c.meta(ctx), first=10, csv='ideas', head='<div class="lh" style="grid-template-columns: 1fr auto"><span></span><span>Price now against theirs</span></div>')
            p.show(p.full('ideas-full', 'The full cards'))


# ---- Results -------------------------------------------------------------------------------------------------------------------

BIG = 400     # the marks on the picture: the largest companies with both figures


@st.cache_data(ttl=3600, show_spinner=False, max_entries=2)
def _results(_ctx, ref_key: str) -> dict:
    from screens import results as r
    ctx = _ctx
    x, months, k = _latest(ctx)
    if x.empty:
        return {}
    ok = x[x['doubt'].eq('') & ~x['half']].sort_values('market_cap', ascending=False, na_position='last')
    both = ok.dropna(subset=['rev_yoy_', 'profit_yoy', 'market_cap'])
    big = both.head(BIG)
    act = facts.this_week(ctx)
    busy = {}
    for f in ([act['first']] if act.get('first') else []) + list(act.get('look') or []) + list(act.get('weak') or []):
        busy[f['isin']] = 'Owners bought'
    from insiders_clean import ideas as sig
    b = sig.decisions(ctx.eligible, pd.Timestamp(ctx.ref), 'BUY', ctx.shareholding, 30)
    if len(b):
        busy |= {i: 'Owners or officers bought' for i in b.loc[sig._qualifies(b), 'isin']}
    from screens.plain import evidence
    for q in evidence._funds(ctx, ref_key).get('rows', []):
        if q['tag'] == 'buy' and (num(q['% of company']) or 0) >= .5:
            busy[q['isin']] = f'Funds bought {w.pct(q["% of company"])}' + (' too' if q['isin'] in busy else '')
    whole, ends = facts.year_profits(ctx.results)
    from insiders_clean.results import owners_profit, shares_apart, shares_by_eps
    spread, close = shares_by_eps(ctx.results), ctx.prices.drop_duplicates('isin').set_index('isin')['latest_close'] if not ctx.prices.empty and 'latest_close' in ctx.prices else {}
    ok = ok.assign(_own=owners_profit(ok['profit'], ok.get('quarter_profit_owners')))
    both = both.assign(_own=ok['_own'].reindex(both.index))
    rows = []
    def row(q, tag):
        year = whole.get((q['isin'], bool(q['_cons'])), (num(q['_own']) or 0) * 4) if q.get('_end') == ends.get((q['isin'], bool(q['_cons']))) else (num(q['_own']) or 0) * 4
        yrs = num(q['market_cap']) / year if num(q['market_cap']) and year > 0 and num(q['profit']) is not None else None
        # the profit is spread over far more shares than the market value holds: no price in years of it
        apart = shares_apart(spread.get((q['isin'], bool(q['_cons']))), q['market_cap'], close.get(q['isin'])) if yrs else None
        yrs = None if apart else yrs
        mg = num(q['margin'])
        return {'tag': tag, 'isin': q['isin'], 'sym': q['symbol'], 'name': c.name(ctx, q['isin'], q.get('company')), 'right': f'{yrs:.0f} years' if yrs else 'shares unclear' if apart else 'at a loss' if num(q['profit']) is not None and q['profit'] <= 0 else '', 'mid': p.pair(q['rev_yoy_'], q['profit_yoy']),
                'a': (f'Keeps ₹{mg:.0f} of every ₹100 sold' if mg >= 0 else f'Loses ₹{-mg:.0f} on every ₹100 sold') if mg is not None and abs(mg) <= 100 else '', 'b': busy.get(q['isin'], '') if tag == 'act' else 'Back to profit' if q['to_profit'] else 'Now at a loss' if q['to_loss'] else '', 'warn': bool(q['to_loss']), 'href': c.href(ctx, q['isin'], q['symbol']),
                'Company': q.get('company') or q['symbol'], 'Symbol': q['symbol'], 'Months': months, 'Sales (Rs)': q['rev'], 'Sales against a year ago, %': q['rev_yoy_'], 'Profit (Rs)': q['profit'], 'Profit against a year ago, %': q['profit_yoy'], 'Kept of every 100 sold': mg, 'Price in years of profit': yrs, 'Years not shown because': f'Its profit is spread over {apart:.0f} times the shares we count' if apart else '', '_y': yrs}
    rec = lambda d: d.to_dict('records')  # noqa: E731
    rows += [row(q, 'down') for q in rec(both[(both['rev_yoy_'] >= 0) & (both['profit_yoy'] < 0)])]
    rows += [row(q, 'act') for q in rec(both[both['isin'].isin(busy)].sort_values('profit_yoy', ascending=False))]
    up = [row(q, 'up') for q in rec(both[(both['rev_yoy_'] >= 15) & (both['profit_yoy'] > both['rev_yoy_']) & (both['profit_yoy'] < 150)])]
    rows += [q for q in up if q['_y'] and q['_y'] < 25]
    rows += [row(q, 'turn') for q in rec(ok[ok['to_profit']])] + [row(q, 'loss') for q in rec(ok[ok['to_loss']])] + [row(q, 'all') for q in rec(ok)]
    g, s = r.movers(x, 3)
    nm = lambda d: ', '.join(c.name(ctx, i, a) for i, a in zip(d['isin'], d.get('company', d['symbol'])))  # noqa: E731
    facts_ = [('Sales grew', f'{k["rev_up"]:,} of {k["rev_n"]:,} with a year-ago quarter.' + (f' The middle company {w.signed(k["rev_median"])}.' if k['rev_median'] is not None else '')), ('Profit grew', f'{k["profit_up"]:,} of {k["profit_n"]:,} that made a profit a year ago.'),
              ('Back to profit', plural(k['to_profit'], 'company', 'companies') + '.'), ('Into loss', plural(k['to_loss'], 'company', 'companies') + '.')] + ([('Fastest growth', nm(g) + '.')] if len(g) else []) + ([('Fell most', nm(s) + '.')] if len(s) else []) + ([('Held back', f'{plural(k["held"], "company", "companies")} whose figures cannot be right as filed.')] if k['held'] else [])
    nx = k.get('newer')
    first_ = [(c.name(ctx, q['isin'], q.get('company')), c.href(ctx, q['isin'], q['symbol']), num(q.get('rev_yoy_')), num(q.get('profit_yoy'))) for q in rec(nx[1].sort_values('market_cap', ascending=False, na_position='last'))] if nx else []
    return {'newer': (nx[0], first_) if first_ else None, 'months': months, 'marks': list(zip(big['rev_yoy_'].astype(float), big['profit_yoy'].astype(float))), 'rows': rows, 'facts': facts_, 'n': k['reported']}


def results_head(ctx) -> str:
    d = _results(ctx, c.key(ctx))
    if not d:
        return 'No results in our data yet'
    m = d['marks']
    return f'{sum(a >= 0 > b for a, b in m)} of {len(m)} big companies sold more but earned less'


def _scatter(m) -> str:
    X, Y = lambda v: 20 + (max(-40, min(100, v)) + 40) / 140 * 322, lambda v: 8 + (200 - max(-100, min(200, v))) / 300 * 260
    g = f'<rect x="{X(0):.1f}" y="{Y(0):.1f}" width="{342 - X(0):.1f}" height="{268 - Y(0):.1f}" fill="{p.W}" fill-opacity=".09"></rect>' + p.ln(X(0), 8, X(0), 268, p.G) + p.ln(20, Y(0), 342, Y(0), p.G)
    for a, b in m:
        g += f'<circle cx="{X(a):.1f}" cy="{Y(b):.1f}" r="3" fill="{p.B if a >= 0 else p.G}" fill-opacity=".5"></circle>' if b >= 0 else f'<path d="M{X(a) - 3.5:.1f} {Y(b) - 3:.1f}h7l-3.5 6z" fill="{p.W}" fill-opacity=".65"></path>'
    up, dn = sum(a >= 0 and b >= 0 for a, b in m), sum(a >= 0 > b for a, b in m)
    big = lambda y, n, t: f'<g stroke="{C["bg"]}" stroke-width="5" paint-order="stroke">{p.T(338, y, n, "end", 700, p.I, 28)}{p.T(338, y + 17, t, "end", 600)}</g>'  # noqa: E731
    g += big(34, up, 'sales and profit up') + big(238, dn, 'sales up, profit down') + p.T(X(0), 286, '0', 'middle', 400, p.M) + p.T(X(50), 286, '+50%', 'middle', 400, p.M) + p.T(X(100), 286, '+100%', 'end', 400, p.M) + p.T(20, 286, 'Sales', 'start', 400, p.M) + p.T(20, 16, 'Profit', 'start', 400, p.M)
    return p.svg(292, g, f'{up} companies grew sales and profit; {dn} grew sales while profit fell')


def results():
    ctx = c.ready()
    if ctx is None:
        return
    d = _results(ctx, c.key(ctx))
    with p.page():
        if not d:
            p.show(p.h1(results_head(ctx)) + p.full('results-full'))
            return
        left, right = p.two()
        with left:
            nx = d.get('newer')
            p.show(p.h1(results_head(ctx), f'{d["months"]} against a year ago, for the biggest companies we could compare. One mark is one company.') + _scatter(d['marks']) + (p.h2(f'Already out for {nx[0]}', f'{w.count(len(nx[1]), "company has", "companies have")} filed. The pages move to these months once about a third of companies have.')
                   + p.more([p.row(n, 'Profit ' + w.signed(b) if b is not None else '', '', 'Sales ' + w.signed(a) + ' on a year ago' if a is not None else 'No year-ago quarter to compare', href=h) for n, h, a, b in nx[1]], 4) if nx else '') + p.h2('Across every company that filed', f'{plural(d["n"], "company", "companies")}.') + p.grid(d['facts']))
        with right:
            p.listing('res', [('Earned less', 'down', 'Sold more, earned less, largest first'), ('Someone is buying', 'act', 'Fastest profit first'), ('Growing, not dear', 'up', 'Profit grew faster than sales, under 25 years of profit'), ('Back to profit', 'turn', 'A loss a year ago'), ('Into loss', 'loss', 'A profit a year ago'), ('All', 'all', 'Largest first')],
                      frame(d['rows'], ['Company', 'Symbol', 'Months', 'Sales (Rs)', 'Sales against a year ago, %', 'Profit (Rs)', 'Profit against a year ago, %', 'Kept of every 100 sold', 'Price in years of profit', 'Years not shown because']), 'Find a company', c.meta(ctx), csv='results', head='<div class="lh" style="grid-template-columns: 1fr auto"><span></span><span>Price in years of profit</span></div>')
            nr = _not_read(ctx, c.key(ctx))
            p.show((p.note(f'{plural(nr, "company", "companies")} filed results only with BSE, as a document we have not read.') if nr else '') + p.full('results-full'))


# ---- Filings -------------------------------------------------------------------------------------------------------------------

@st.cache_data(ttl=3600, show_spinner=False, max_entries=2)
def _filings(_ctx, ref_key: str) -> dict:
    from screens import filings_all as fa
    x, _ = fa.build(_ctx, 30)
    if x.empty:
        return {'rows': [], 'kinds': [], 'n': 0}
    past = x[x['made_public'] <= pd.Timestamp(_ctx.ref) + pd.Timedelta(days=1)]
    kinds = [(t, int((past['group'] == g).sum()), h) for g, t, h in (('Insider market', 'Insiders on the market', 'insiders'), ('Insider other', 'Insiders, other changes', 'filings-all-full'), ('Deals', 'Large deals', 'deals'), ('SAST', 'Stake changes', 'stakes'), ('Pledges', 'Pledges', 'warnings'), ('Capital raises', 'New shares', 'offers'),
                                                                                                         ('Corporate actions', 'Dividends, splits and buybacks', 'dates'))]
    done = {'Insider market', 'Insider other', 'Deals', 'SAST', 'Pledges', 'Capital raises', 'Corporate actions', 'Upcoming'}
    rest = int((~past['group'].isin(done)).sum())
    kinds = sorted([k for k in kinds if k[1]], key=lambda k: -k[1]) + ([('Other filings', rest, 'filings-all-full')] if rest else []) + [('Dates ahead', int((x['group'] == 'Upcoming').sum()), 'dates')]
    rows = []
    held = past['held'].astype('boolean').fillna(False).astype(bool) if 'held' in past else pd.Series(False, index=past.index)
    for r in past[past['group'] != 'Upcoming'].assign(_held=held).to_dict('records'):
        s, own = r['side'] if isinstance(r['side'], str) else '', r['group'].startswith('Insider')
        v = num(r['value'])
        what = {'BUY': 'Bought by ', 'SELL': 'Sold by '}.get(s, '') + (w.person(r['who'], 34) if r['who'] else '')
        kind = str(r['what'] or '')
        tag = ('b' if s == 'BUY' else 's') if r['group'] == 'Insider market' and s else 'd' if r['group'] == 'Deals' else 'st' if r['group'] in ('SAST', 'Pledges') else 'o'
        rows.append({'tag': tag, 'isin': r['isin'], 'sym': r['nse_symbol'], 'name': c.name(_ctx, r['isin'], r['company']), 'right': w.rupees(v) if v and v > 0 else '', 'a': esc(what or kind), 'b': w.day(r['made_public']) + (f', {esc(w.low(kind))}' if tag in ('o', 'st') and what and kind else '') + (', held back: a figure in it looks wrong' if r['_held'] else ''), 'href': c.href(_ctx, r['isin'], r['nse_symbol']), 'date': r['made_public'], 'Held back': 'yes' if r['_held'] else '',
                     'Made public': w.day(r['made_public'], True), 'Company': r['company'], 'Symbol': r['nse_symbol'], 'Who': r['who'], 'What': kind, 'Side': s, 'Value (Rs)': v})
        _ = own
    return {'rows': rows, 'kinds': kinds, 'n': len(rows)}


def filings_head(ctx) -> str:
    return f'{_filings(ctx, c.key(ctx))["n"]:,} filings and deals in 30 days'


def filings():
    ctx = c.ready()
    if ctx is None:
        return
    d, ref = _filings(ctx, c.key(ctx)), pd.Timestamp(ctx.ref)
    with p.page():
        left, right = p.two()
        with left:
            top = max([n for _, n, _ in d['kinds']] or [1])
            p.show(p.h1(filings_head(ctx), f'{w.span(ref - pd.Timedelta(days=29), ref)}. Tap a kind to see what it means.')
                   + ''.join(f'<a class="lnk" href="/{h}" target="_self"><span style="flex: 1">{t}{p.bar(n, top, p.B, 6)}</span><b style="width: 56px; text-align: right">{n:,}</b></a>' for t, n, h in d['kinds']))
        with right:
            p.show(p.h2('Look one up'))
            p.listing('fil', [('Owners bought', 'b', 'Insiders on the market, newest first'), ('Owners sold', 's', 'Insiders on the market, newest first'), ('Large deals', 'd', 'Newest first'), ('Stakes and pledges', 'st', 'Newest first'), ('Other', 'o', 'Newest first')], frame(d['rows'], ['Made public', 'Company', 'Symbol', 'Who', 'What', 'Side', 'Value (Rs)']),
                      'Company or person', c.meta(ctx), first=10, csv='filings')
            p.show(p.full('filings-all-full'))


# ---- About the data ------------------------------------------------------------------------------------------------------------

HELD = {'insider_trades': 'Insider trades', 'deals': 'Large deals', 'sast': 'Stake changes', 'encumbrances': 'Pledges', 'shareholding': 'Who owns what', 'results': 'Results', 'tenders': 'Offers', 'preferential': 'Shares to chosen buyers', 'rights': 'Rights issues', 'qip': 'Shares to institutions', 'meetings': 'Board meetings',
        'actions': 'Dividends and splits'}
MADE = [('Where it comes from', 'NSE and BSE filings every night. Fund portfolios monthly, from about the 11th. Foreign flows from NSDL. Holdings once a quarter.'), ('How far back', 'Trades from 8 October 2025. Owners’ yearly totals from 2016.'),
        ('What counts as an insider trade', 'A market buy or sale by an owner, their family or companies, a director or a senior officer. Gifts, transfers, staff shares and new shares are kept apart.'), ('How we size it', 'As a share of the company, of the person’s own holding, and of a normal day’s trade.'),
        ('What it is not', 'Investment advice. Read the filing before you act.')]


@st.cache_data(ttl=3600, show_spinner=False, max_entries=2)
def _not_read(_ctx, ref_key: str) -> int:
    """Companies we follow that filed results with BSE in the last 200 days and have no result in our tables."""
    b = store.table('bse_results_filed')
    if b.empty or not {'isin', 'broadcast_date'} <= set(b):
        return 0
    b = b[pd.to_datetime(b['broadcast_date'], errors='coerce').ge(pd.Timestamp(_ctx.ref) - pd.Timedelta(days=200))]
    read = set(_ctx.results['isin'].dropna()) if _ctx.results is not None and 'isin' in _ctx.results else set()
    return len((set(b['isin'].dropna()) & set(facts.shared(_ctx)['names'])) - read)


def _month_gaps(cov: pd.DataFrame) -> list[str]:
    """['Baroda BNP Paribas (Oct 2025 to Sep 2026)', ...]: mutual fund houses with month-ends missing from the months we hold."""
    from screens.company import _house_names
    if cov is None or cov.empty or 'house_kind' not in cov:
        return []
    cov = cov[cov['house_kind'].eq('mf')]
    months, names, out = sorted(cov['month'].astype(str).unique()), _house_names(), []
    word = lambda m: pd.Period(m, 'M').strftime('%b %Y')  # noqa: E731
    for amc, have in cov.groupby('amc')['month'].agg(lambda x: set(x.astype(str))).items():
        runs, last = [], None
        for i, m in enumerate(months):
            if m not in have:
                runs[-1:] = [(runs[-1][0], m)] if last == i - 1 else [*runs[-1:], (m, m)]
                last = i
        if runs:
            out.append(f'{names.get(amc, amc)} (' + ', '.join(word(a) if a == b else f'{word(a)} to {word(b)}' for a, b in runs) + ')')
    return sorted(out)


DIFFERS = {'shares': 'a different number of shares', 'side': 'a sale where we read a purchase, or the other way', 'day': 'another day', 'market': 'a different answer on whether it was in the market', 'owner': 'an owner, where we read an outsider', 'lost': 'more such trades than we kept'}


def checked(t: pd.DataFrame, since=None) -> str:
    """What we read from documents beside the exchanges' own lists, and every difference (insiders_clean/filed_check.py)."""
    if t is None or t.empty:
        return ''
    n = t['result'].value_counts()
    same, other = int(n.get('same', 0)), t[t['result'].eq('differs')].sort_values('filed', ascending=False)
    rows = [p.row(esc(r['company'] if isinstance(r['company'], str) else r['symbol']), w.day(r['day']), '', f'We read {r["shares"]:,.0f} shares' + (', from a scan' if str(r['from_scan']) == 'True' else '') +
                  f'. The {r["source"]} has ' + esc(' and '.join(DIFFERS.get(x, x) for x in r['what'].split(', '))) + (f': {r["data_shares"]:,.0f}' if 'shares' in r['what'] else f': {w.day(r["data_day"])}' if r['what'] == 'day' else '')) for r in other.to_dict('records')]
    return (p.h2('Read from documents, then checked', 'Every night, against the exchanges’ own lists.')
            + p.row('The same on the lists', f'{same:,}') + p.row('Different', f'{len(other):,}', '', 'The list wins where the shares differ' if len(other) else '') + p.row('Not listed yet', f'{int(n.get("waiting", 0)):,}', '', 'Nothing to check them against so far')
            + p.more(rows, 5))


def tables_agree(t: pd.DataFrame, ref) -> str:
    """How many places two of our own tables disagree, and how many began this week (insiders_clean/cross_check.py)."""
    if t is None or 'first_seen' not in t:
        return ''
    def line(name, rows, note=''):
        new = int((pd.to_datetime(rows['first_seen'], errors='coerce') > pd.Timestamp(ref) - pd.Timedelta(days=7)).sum())
        return p.row(name, f'{len(rows):,}', '', note + (f'{new:,} of them first seen this week' if new else 'None new this week'))
    old = t['check'].eq('one_company_one_name_and_symbol') if 'check' in t else pd.Series(False, index=t.index)    # a renamed company: the pages go by ISIN
    gap = t['kind'].eq('missing') & ~old if 'kind' in t else pd.Series(False, index=t.index)
    return (p.h2('Our tables against each other', 'Every evening: one event in two tables must read the same.') + line('They say different things', t[~gap & ~old])
            + (line('In one table and not the other', t[gap], 'Not always a fault: the two lists need not hold the same trades. ') if gap.any() else '')
            + (line('Only an older symbol of the same company', t[old], 'The pages know both. ') if old.any() else ''))


def about():
    from screens import funds_logic as fl
    from screens import glossary, proto
    ctx = c.ready()
    if ctx is None:
        return
    ref, tabs = pd.Timestamp(ctx.ref).normalize(), (store.report() or {}).get('tables', {})
    held = ''
    for _, name, col, what in [(a, n, 'ex_date' if n == 'actions' else q, h) for a, n, q, h in proto.SOURCES]:
        try:
            t = store.table(name)
        except Exception:  # noqa: BLE001  a table not published yet: said, not a broken page
            t = pd.DataFrame()
        cols = [q for q in ((col,) if isinstance(col, str) else (col or ())) if len(t) and q in t]
        last = None
        if cols:
            v = pd.to_datetime(t[cols[0]], errors='coerce', format='mixed', utc=cols[0].endswith('_at'))
            last = (v.dt.tz_convert('Asia/Kolkata').dt.tz_localize(None) if cols[0].endswith('_at') else v).max()
        age = (ref - last.normalize()).days if last is not None and pd.notna(last) and what not in ('quarter or event',) else 0
        gone = tabs.get(name, {}).get('removed') if isinstance(tabs.get(name), dict) else None
        n = sum(q.get('count', 0) for q in gone.values() if isinstance(q, dict)) if isinstance(gone, dict) else 0
        held += p.row(HELD.get(name, name), (w.day(last) if last is not None and pd.notna(last) else 'No date') + (f', {age} days old' if age > 3 else ''), '', f'{len(t):,} records', f'{n:,} removed: repeats, replaced or outside our dates' if n else '')
    unread = len(facts.shared(ctx)['unread'])
    gone = fl.unread_now(store.table('mf_scheme_coverage'))
    gaps = ([(f'{plural(unread, "company has", "companies have")} a BSE pledge filing nobody has read', 'So “no pledge” is never proven for them.')] if unread else []) + [
        *([(f'{plural(nr, "company", "companies")} filed results only with BSE, as a document we have not read', 'The company’s page says so where it applies.')] if (nr := _not_read(ctx, c.key(ctx))) else []), (f'{len(gone)} fund houses’ portfolios are not read: {", ".join(gone)}', 'Their buying is missing from every fund count.'),
        *[(f'{plural(len(g), "fund house has", "fund houses have")} months we could not get', f'{esc(", ".join(g))}. No buying or selling is shown for them in those months.') for g in [_month_gaps(store.table('mf_scheme_coverage'))] if g],
        ('Debt and cash are not collected', 'You need them before you buy.'), ('What each company does is not written anywhere', 'Only its sector and industry.')]
    words = [p.row(esc(t['term']), det=f'<p class="t" style="margin: 0 0 12px">{esc(t["plain"])} {esc(t["here"])}</p>') for t in glossary._terms() if t['group'] != 'Evidence labels']
    with p.page():
        left, right = p.two()
        with left:
            p.show(p.h1('What we have, and what is still missing', f'Filings to {w.day(ref, True)}. Public filings, not advice.') + p.h2('Missing') + ''.join(f'<div class="row"><div class="s"><b style="font-weight: 600">{a}</b><span class="sm" style="display: block">{b}</span></div></div>' for a, b in gaps) + checked(store.table('filed_check')) + tables_agree(store.table('cross_check'), ref) + p.h2('How it is made') + p.grid(MADE, one=True))
        with right:
            p.show(p.h2('What we hold', 'Records, and the latest date in each.') + held + p.h2('What the words mean', 'Tap a word.') + p.more(words, 8) + p.lnk('/data-health', 'Data health', 'Every table, and the last nightly run') + p.lnk('/method', 'Method', 'How filings are cleaned') + p.lnk('/glossary', 'The full glossary', 'With the labels used on the older pages'))
