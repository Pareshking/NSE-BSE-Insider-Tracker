"""Evidence pages, who is buying and selling and what can hurt: Insiders, Funds, Foreign, Big deals, Warnings, Stakes (design of 27 Dec
2026). Each has a function that works its facts out once a data day, the headline that says the finding, and the page. The tables behind
each stay whole at the same address with "-full"."""
from __future__ import annotations

import re

import pandas as pd
import streamlit as st
from data import store
from screens import dashboard as dash
from screens import buybacks, facts, fpi_logic
from screens import funds_logic as fl
from screens.plain import common as c
from ui import plain as p

from insiders_clean import ideas, owners_now, participants, same_day, signals, week
from insiders_clean import plain_words as w

num, esc = c.num, p.esc
CR = 1e7
TINY = 450e7          # under this a company is listed with the tiny or risky ones
CASE_ROWS = 60        # rows whose company facts are read for the caution beside them


def frame(rows: list[dict], csv: list[str] | None = None) -> pd.DataFrame:
    x = pd.DataFrame(rows)
    x.attrs['csv'] = csv or []
    return x


def plural(n: int, one: str, many: str | None = None) -> str:
    return f'{n:,} {one if n == 1 else many or one + "s"}'


def mon(x, fmt: str = '%b %y') -> str:
    """'Nov 26' from a month in any form ('2026-11', a period, a day)."""
    return (x if hasattr(x, 'strftime') else pd.Period(str(x), 'M')).strftime(fmt)


def short(v_cr) -> str:
    """₹ Cr on a chart, signed: 1,230 or –45."""
    return w.inr(v_cr)


# ---- Insiders ----------------------------------------------------------------------------------------------------------------

@st.cache_data(ttl=3600, show_spinner=False, max_entries=2)
def _insiders(_ctx, ref_key: str) -> dict:
    ctx, ref = _ctx, pd.Timestamp(_ctx.ref)
    out = {}
    for tag, side, days in (('buy', 'BUY', 7), ('sell', 'SELL', 7), ('month', 'BUY', 30), ('month_sell', 'SELL', 30)):
        d = ideas.decisions(ctx.eligible, ref, side, ctx.shareholding, days)
        if not d.empty:
            d = d.assign(_all=d['value'])
            pg = d['promoter_group'].astype(bool)
            out[tag + '_total'] = float(d['value'].sum())
            keep = ideas._qualifies(d) if side == 'BUY' else (pg & ideas._qualifies(d)) | (~pg & d['value'].ge(ideas.BIG_VALUE))
            out[tag + '_small'] = int((~keep).sum())
            d = d[keep]
            px = d['isin'].map(lambda i: c.close(ctx, i))
            d = d.assign(move=((pd.to_numeric(px, errors='coerce') / pd.to_numeric(d['avg_price'], errors='coerce') - 1) * 100).where(d['price_basis'].eq('today')))
            # one row a company: two owners of one company who both bought are one story
            d = d.sort_values('value', ascending=False)
        out[tag] = d
    e = dash._decision_rows(ctx.eligible, ref)
    if not e.empty:
        v = pd.to_numeric(e['value'], errors='coerce').fillna(0) * e['side'].map({'BUY': 1, 'SELL': -1}).fillna(0) / CR
        day, when = v.groupby(pd.to_datetime(e['seen']).dt.normalize()).sum(), pd.to_datetime(e['seen']).dt.to_period('M')
        out['days'] = [(w.day(k), x) for k, x in day.tail(22).items()]
        out['months'] = [(mon(k), x) for k, x in v.groupby(when).sum().tail(12).items()]
        s = e[e['side'].eq('SELL') & (pd.to_datetime(e['seen']) > ref - pd.Timedelta(days=30))]
        by = pd.to_numeric(s['value'], errors='coerce').groupby(s['isin']).sum().sort_values(ascending=False)
        out['top5'] = float(by.head(5).sum() / by.sum()) if by.sum() > 0 and len(by) > 9 else None
    return out


def insiders_head(ctx) -> str:
    b = _insiders(ctx, c.key(ctx)).get('buy')
    if b is None or b.empty:
        return 'No insider put in a real sum this week'
    m = b.dropna(subset=['move']).groupby('isin')['move'].first()
    if not len(m):
        return f'{plural(b["isin"].nunique(), "company", "companies")} had insiders buying this week'
    n = int(m.lt(0).sum())
    return f'{n} of {len(m)} share{"s" * (len(m) != 1)} now cost{"s" * (len(m) == 1)} less than insiders paid'


ROLE = {'promoter': 'Owner', 'promoter_group': 'Owner', 'director': 'Director', 'kmp': 'Senior officer'}
DAYS = {'main': 7, 'sell': 7, 'month': 30, 'month_sell': 30}


def _insider_legs(ctx, r: dict, tag: str) -> str:
    """A line for each person who traded, as on the deals page. What the same people did the other way is on its own line: the row's own
    figures are net of it."""
    sold, ref = r['side'] == 'SELL', pd.Timestamp(ctx.ref)
    me, them = ('Sell', 'Buy') if sold else ('Buy', 'Sell')
    e = facts.rows(ctx.eligible, 'eligible', r['isin'], c.key(ctx))
    e = e[e['side'].eq(r['side']) & e['person_role'].isin(signals.DECISION_ROLES) & (e['seen'] <= ref) & (e['seen'] > ref - pd.Timedelta(days=DAYS[tag])) & e['person_name'].isin(list(r['people']))] if len(e) else e
    if len(e) and 'is_token' in e and not sold:
        e = e[~e['is_token'].astype('boolean').fillna(False)]
    other = num(r.get('other_value')) or 0
    num_ = lambda k, d: pd.to_numeric(e[k], errors='coerce') if k in e else pd.Series(d, index=e.index)  # noqa: E731
    f = num_('split_factor', 1.0)
    g = e.assign(_v=num_('value', None), _q=num_('quantity', None) / f, _paid=num_('value', None) * num_('price_factor', 1.0).fillna(f) / f).groupby('person_name').agg(
        v=('_v', 'sum'), q=('_q', lambda s: s.sum(skipna=False)), paid=('_paid', lambda s: s.sum(skipna=False)), role=('person_role', 'last')).sort_values('v', ascending=False) if len(e) else pd.DataFrame()
    if not len(g) or abs(g['v'].sum() - other - r['value']) > .01 * max(r['value'], 1):   # the lines must add up to the row, or the row is said whole
        at = f'{w.shares(r["shares"])} at {w.rs(r["avg_price"])}' if num(r.get('shares')) and num(r['avg_price']) else ''
        return p.legs([p.leg(me, _names(r['people'], bool(r['promoter_group'])), at, w.rupees(r['value']))])
    out = []
    for k, x in g.head(LEGS).iterrows():
        at = f'{w.shares(x["q"])} at {w.rs(x["paid"] / x["q"])}' if num(x['q']) and num(x['paid']) else ''
        out.append(p.leg(me, w.person(k, 110), ' · '.join(z for z in (ROLE.get(x['role'], ''), at) if z), w.rupees(x['v'])))
    if len(g) > LEGS:
        out.append(p.rest(len(g) - LEGS, w.rupees(g['v'].iloc[LEGS:].sum())))
    if other > 0:
        out.append(p.leg(them, 'The same owners' if r['promoter_group'] else 'The same person', 'taken off the figures of this row', w.rupees(other)))
    return p.legs(out)


def _names(people, group: bool = False) -> str:
    """'Vinod Holdings and 2 others', not yet made safe for the page (`p.leg` does that)."""
    x = [w.person(n, 60) for n in people if str(n).strip()]
    return 'Owners’ family and companies' if not x and group else 'Not named' if not x else x[0] + ('' if len(x) == 1 else f' and {x[1]}' if len(x) == 2 else f' and {len(x) - 1} others')


def _insider_row(ctx, r: dict, tag: str, warn: str = '') -> dict:
    sold = r['side'] == 'SELL'
    who = c.who_line(r['people'], bool(r['promoter_group']))
    days = f'{r["days"]} day{"s" * (r["days"] != 1)}'
    det = [('Who', who), ('Last ' + ('sold' if sold else 'bought'), w.day(r['last'])), ('Company size', w.rupees(c.mcap(ctx, r['isin']))), ('Filings', plural(int(r['filings']), 'filing'))]
    adv = num((facts.shared(ctx)['px'].get(r['isin']) or {}).get('adv_20d'))
    if adv and num(r['value']):
        det.append(('Against a normal day', f'{r["value"] / adv:.1f} times a day’s trade'))
    if num(r.get('own_change')) is not None:
        det.append(('Their holding', f'{"Down" if sold else "Up"} {abs(r["own_change"]):.0f}% in shares held'))
    if not sold and r.get('prior_months') == 0:
        det.append(('First', 'No buy in the 12 months before'))
    if num(r.get('before_other_value')):
        det.append(('Before that', f'The same people {"bought" if sold else "sold"} {w.rupees(r["before_other_value"])} in 90 days'))
    h = c.href(ctx, r['isin'], r.get('nse_symbol'))
    nm = c.name(ctx, r['isin'], r['company'])
    return {'tag': tag, 'isin': r['isin'], 'sym': r.get('nse_symbol'), 'name': nm, 'right': w.pct(r['pct_of_company']) + (' sold' if sold else ' bought'), 'mid': _insider_legs(ctx, r, tag),
            'a': (f'Price {w.chg(r["move"])} now, ' if num(r['move']) is not None else '') + ('sold' if sold else 'bought') + (' over ' if r['days'] != 1 else ' in ') + days, 'b': esc(warn), 'warn': warn != 'First buy in a year', 'det': p.grid(det) + (p.btn(h, 'Open ' + nm) if h else ''),
            'date': r['last'], 'Company': r['company'], 'Symbol': r.get('nse_symbol'), 'Who': ', '.join(str(x) for x in r['people'][:6]), 'Side': 'Sold' if sold else 'Bought', 'Value (Rs)': r['value'], 'Average price': r['avg_price'],
            '% of company': r['pct_of_company'], 'Price now against theirs, %': r['move'], 'Made public': w.day(r['last'], True)}


@st.cache_data(ttl=3600, show_spinner=False, max_entries=2)
def _insider_rows(_ctx, ref_key: str) -> list[dict]:
    ctx, d = _ctx, _insiders(_ctx, ref_key)
    rows = []
    for k, r in enumerate(d['buy'].to_dict('records') if len(d.get('buy', [])) else []):
        f = facts.one(ctx, r['isin']) if k < CASE_ROWS else {}
        stop = bool(week.stops(f)) if f else False
        first = 'First buy in a year' if r.get('prior_months') == 0 and (num(f.get('months')) or 99) > 12 else ''
        cap = c.mcap(ctx, r['isin'])
        x = _insider_row(ctx, r, 'main', (w.head(f) if f else '') or ('Very small company' if cap and cap < TINY else first))
        x['tag'] = 'held' if stop or not cap or cap < TINY else 'main'
        rows.append(x)
        if num(r['move']) is not None and r['move'] < 0:
            rows.append({**x, 'tag': 'below'})
    for tag, k in (('sell', 'sell'), ('month', 'month'), ('month_sell', 'month_sell')):
        rows += [_insider_row(ctx, r, tag) for r in (d[k].to_dict('records') if len(d.get(k, [])) else [])]
    # an owner's sale that only the large deals show: they filed no insider form
    ref = pd.Timestamp(ctx.ref)
    for tag, n in (('sell', 7), ('month_sell', 30)):
        for i, r in owners_now.sales(ctx.deals, ctx.trades, ref, n).items():
            h, nm = c.href(ctx, i), c.name(ctx, i)
            rows.append({'tag': tag, 'isin': i, 'sym': facts.shared(ctx)['syms'].get(i), 'name': nm, 'right': w.pct(r['pct']) + ' sold', 'mid': p.legs([p.leg('Sell', _names(r['names'], True), 'Owner · in large deals', w.rupees(r['value']))]), 'a': w.day(r['day']), 'b': 'No insider filing', 'warn': False,
                         'det': p.grid([('Who', c.who_line(r['names'], True)), ('Last sold', w.day(r['day'])), ('Company size', w.rupees(c.mcap(ctx, i)))]) + (p.btn(h, 'Open ' + nm) if h else ''), 'date': r['day'],
                         'Company': facts.shared(ctx)['names'].get(i), 'Symbol': facts.shared(ctx)['syms'].get(i), 'Who': ', '.join(r['names'][:6]), 'Side': 'Sold', 'Value (Rs)': r['value'], '% of company': r['pct'], 'Made public': w.day(r['day'], True)})
    rows += _just_filed(ctx)
    agree, win = dash.convergence(ctx.eligible, ctx.ref, store.table('mf_stock_month'), _with_isin(ctx, ctx.sast), ctx.deals, facts.shared(ctx)['names'])
    for r in agree.to_dict('records') if len(agree) else []:
        with_ = [x for x in (f'funds {w.cr(r["mf_cr"])}' if r['mf'] else '', f'{w.person(r["holder_name"], 28)} raised its stake' if r['holder'] and isinstance(r['holder_name'], str) else '',
                             f'{w.person(r["deal_name"], 28)} in a large deal' if r['deal'] and isinstance(r['deal_name'], str) else '') if x]
        rows.append({'tag': 'agree', 'isin': r['isin'], 'sym': r['symbol'], 'name': c.name(ctx, r['isin'], r['company']), 'right': '', 'mid': p.legs([p.leg('Buy', 'Owners and officers', 'net of what they sold', w.cr(r['insider_cr']))] + ([p.leg('Buy', 'Mutual funds', '', w.cr(r['mf_cr']))] if r['mf'] else [])
                     + ([p.leg('Buy', w.person(r['holder_name'], 60), 'raised its stake')] if r['holder'] and isinstance(r['holder_name'], str) else []) + ([p.leg('Buy', w.person(r['deal_name'], 60), 'in a large deal')] if r['deal'] and isinstance(r['deal_name'], str) else [])), 'href': c.href(ctx, r['isin'], r['symbol']),
                     'Company': r['company'], 'Symbol': r['symbol'], 'Side': 'Bought', 'Value (Rs)': r['insider_cr'] * CR, 'Who': 'Owners and ' + ', '.join(with_)})
    return rows


SCAN = 'A scanned letter. Two readings gave the same figures; check it against the filing'

NO_NAME = ('acquirer', 'acquirers', 'the acquirer', 'promoter', 'promoters', 'promoter group', 'seller', 'sellers')   # the form's word, read where the name should be (Transindia, 29 Dec 2026)


def _just_filed(ctx) -> list[dict]:
    """Owners' trades on the market read from the document filed the same day, that the exchanges' insider list does not have yet."""
    rows = []
    x = same_day.owners_not_listed(ctx.filed, ctx.trades, ctx.ref)
    px = x['isin'].map(lambda i: num(c.close(ctx, i)))
    x = x.assign(_v=pd.to_numeric(px, errors='coerce') * x['shares']).sort_values('_v', ascending=False, na_position='last')
    for r in x.to_dict('records'):
        r['people'] = [n for n in r['people'] if str(n).strip().lower() not in NO_NAME]
        sold, h, nm = r['side'] == 'SELL', c.href(ctx, r['isin'], r['symbol']), c.name(ctx, r['isin'], r['company'])
        when = w.day(r['last']) if r['first'] == r['last'] else f'{w.day(r["first"])} to {w.day(r["last"])}'
        det = [('Who', c.who_line(r['people'], True)), ('Traded', when), ('Shares', w.inr(r['shares'])), ('They hold after it', f'{r["after_pct"]:.2f}% of the company'), ('Filings', plural(int(r['filings']), 'filing')), ('Company size', w.rupees(c.mcap(ctx, r['isin'])))] + ([('Read from', SCAN)] if r['scan'] else [])
        link = str(r['link'] or '')
        rows.append({'tag': 'filed', 'isin': r['isin'], 'sym': r['symbol'], 'name': nm, 'right': w.pct(r['pct']) + (' sold' if sold else ' bought'), 'mid': p.legs([p.leg('Sell' if sold else 'Buy', _names(r['people'], True), f'Owner · {w.shares(r["shares"])}', f'about {w.rupees(r["_v"])}' if num(r['_v']) else '')]), 'a': 'Valued at today’s price' if num(r['_v']) else 'No price', 'b': f'Filed {w.day(r["seen"])}', 'warn': sold,
                     'det': p.grid(det) + (p.btn(h, 'Open ' + nm) if h else '') + (f'<a class="btn alt" href="{esc(link)}" target="_blank" rel="noopener">Open the filing</a>' if link.startswith('https://') else ''), 'date': r['seen'],
                     'Company': r['company'], 'Symbol': r['symbol'], 'Who': ', '.join(r['people'][:6]), 'Side': 'Sold' if sold else 'Bought', 'Value (Rs)': r['_v'], '% of company': r['pct'], 'Made public': w.day(r['seen'], True)})
    return rows


CSV_INSIDER = ['Company', 'Symbol', 'Side', 'Who', 'Value (Rs)', 'Average price', '% of company', 'Price now against theirs, %', 'Made public']


def insiders():
    ctx = c.ready()
    if ctx is None:
        return
    d, k = _insiders(ctx, c.key(ctx)), c.key(ctx)
    ref = pd.Timestamp(ctx.ref)
    with p.page():
        left, right = p.two()
        with left:
            p.show(p.h1(insiders_head(ctx), f'Filings made public {w.span(ref - pd.Timedelta(days=6), ref)}, largest first. On the right, how much of the company.'))
            p.listing('ins', [('Main', 'main', 'This week’s buys in companies of ₹450 Cr or more'), ('Just filed', 'filed', 'Owners’ trades read from the company’s own letter, before the exchanges list them. The letters give no price'), ('Cheaper now', 'below', 'The price is now under what they paid'), ('Tiny or risky', 'held', 'Very small, or with a serious warning'),
                              ('Sales', 'sell', 'This week’s sales'), ('Funds bought too', 'agree', 'Insiders’ net buying since the funds’ last month began'), ('30 days', 'month', 'Every sizeable buy of 30 days'), ('30 days, sales', 'month_sell', 'Every sizeable sale of 30 days')],
                      frame(_insider_rows(ctx, k), CSV_INSIDER), 'Company, symbol or person', c.meta(ctx), csv='insider-trades')
            n = d.get('buy_small', 0) + d.get('sell_small', 0)
            big = sum(x['value'] for x in owners_now.sales(ctx.deals, ctx.trades, ref, 30).values())
            p.show((p.note(f'Owners also sold {w.rupees(big)} in large deals in 30 days without an insider filing. Those sales are in the two lists of sales, not in the bars.') if big else '') + (p.note(f'{plural(n, "small trade")} this week {"is" if n == 1 else "are"} in the bars, not in the list. The full page has them.') if n else '') + p.full('insiders-full'))
        with right:
            t5 = d.get('top5')
            body = p.h2('Bought or sold overall?', 'On the market, ₹ Cr.') + p.divbars([('Bought this week', d.get('buy_total', 0) / CR), ('Sold this week', -d.get('sell_total', 0) / CR), ('Bought in 30 days', d.get('month_total', 0) / CR), ('Sold in 30 days', -d.get('month_sell_total', 0) / CR)])
            body += p.note(f'Five companies make up {t5 * 100:.0f}% of the 30 days’ selling.') if t5 and t5 > .5 else ''
            if d.get('days'):
                body += p.h2('Net, day by day', '₹ Cr, the last 22 days with filings.') + p.columns(d['days'], 'Insiders net by day, crore', short)
                body += p.h2('Net, month by month', '₹ Cr. This month is not over.') + p.columns(d['months'], 'Insiders net by month, crore', short)
            p.show(body)


# ---- Funds ---------------------------------------------------------------------------------------------------------------------

def _with_isin(ctx, sa):
    """NSE's stake filings carry a symbol only."""
    if sa is None or sa.empty:
        return sa
    by = facts.shared(ctx)['isin_of']
    got = sa['symbol'].astype(str).str.upper().map(by)
    return sa.assign(isin=sa['isin'].fillna(got) if 'isin' in sa else got)


def _why(ctx, isin, m: pd.Period) -> tuple[str, str] | None:
    """What else happened to the share that month: new shares sold to institutions, or a large holder selling on the exchange."""
    lo, hi = m.start_time, m.end_time
    q = store.table('qip')
    if not q.empty and 'allotment_date' in q:
        a = pd.to_datetime(q['allotment_date'], errors='coerce')
        x = q[q['isin'].eq(isin) & (a >= lo) & (a <= hi)]
        if len(x):
            r = x.iloc[-1]
            at = num(r.get('issue_price'))
            return 'New shares sold', 'The company sold new shares to institutions that month' + (f', at {w.rs(at)}.' if at else '.')
    d = facts.rows(ctx.deals, 'deals', isin, c.key(ctx))
    if len(d):
        x = dash.real_deals(d)
        x = x[(x['date'] >= lo) & (x['date'] <= hi) & x['side'].eq('SELL') & ~x['client_type'].eq('mutual_fund')]
        pc = pd.to_numeric(x['pct_of_mcap'], errors='coerce')
        if len(x) and pc.sum() >= .5:
            top = pc.groupby(x['client_name']).sum().sort_values(ascending=False)
            owner = bool(x.loc[x['client_name'].eq(top.index[0]), 'client_is_promoter'].astype('boolean').fillna(False).any()) if 'client_is_promoter' in x else False
            return ('Owner sold' if owner else 'Large holder sold'), f'{w.person(top.index[0])} sold {w.pct(top.iloc[0])} of the company in large deals that month.'
    return None


@st.cache_data(ttl=3600, show_spinner=False, max_entries=2)
def _funds(_ctx, ref_key: str) -> dict:
    ctx, ch, stock = _ctx, store.table('mf_changes'), store.table('mf_stock_month')
    if ch.empty or stock.empty:
        return {}
    ch, stock = fl.by_kind(ch, 'mf'), fl.by_kind(stock, 'mf')
    m = fl.default_month(ch)
    if not m:
        return {}
    hr = fl.house_rows(ch, stock, [m], None, True)
    hold = facts.shared(ctx)['hold']
    sw = fl.stock_window(hr, fl.month_total_shares(stock, m, {i: v.get('total_shares') for i, v in hold.items()}))
    ls, per = fl.lists(sw), pd.Period(m, 'M')
    buys, sells = fl.by_pct(ls['bought'], 'buy'), fl.by_pct(ls['sold'], 'sell')
    total = int(ch.loc[ch['month'].eq(m), 'amc'].nunique())
    rows = []
    def row(r, tag, reason=False):
        a, b, v = int(r['houses_adding']), int(r['houses_cutting']), num(r['net_cr'])
        why = _why(ctx, r['isin'], per) if reason else None
        det = [('Why', esc(why[1]) if why else 'Not known. We found no share sale in our files.')] if reason else []
        det += [('Money', f'{w.cr(v)} {"bought" if (v or 0) >= 0 else "sold"}, net'), ('Houses holding', str(int(r['houses_holding'])))]
        bb = buybacks.tendered(store.table('buybacks'), r['isin'], facts.shared(ctx)['syms'].get(r['isin'])) if b else []
        bb = bb[bb['month'].eq(m)] if len(bb) else bb
        if len(bb):
            det += [('Buyback', esc(buyback_note(bb['price'].iloc[-1])))]
        h = c.href(ctx, r['isin'])
        nm = c.name(ctx, r['isin'], r['name'])
        return {'tag': tag, 'isin': r['isin'], 'sym': facts.shared(ctx)['syms'].get(r['isin']), 'name': nm, 'right': w.pct(r['pct_of_company']) if num(r['pct_of_company']) is not None else w.cr(v), 'mid': p.houses(a, b, total),
                'a': f'<b>{a or "None"} bought</b>, <b>{b or "none"} sold</b>', 'b': esc(why[0]) if why else 'Company bought back shares' if len(bb) else '', 'warn': True, 'det': p.grid(det) + (p.btn(h, 'Open ' + nm) if h else ''), 'Company': r['name'], 'Month': m, 'Net (Rs Cr)': v, '% of company': r['pct_of_company'],
                'Houses buying': a, 'Houses selling': b, 'Houses holding': int(r['houses_holding'])}
    for k, r in enumerate(buys.to_dict('records')):
        rows.append(row(r, 'buy', k < 25))
    rows += [row(r, 'sell', False) for r in sells.to_dict('records')]
    rows += [row(r, 'new') for r in ls['new'].to_dict('records')] + [row(r, 'exit') for r in ls['exits'].to_dict('records')]
    said = sum(bool(x['b']) for x in rows[:10] if x['tag'] == 'buy')
    ms = sorted(ch['month'].unique())
    val = fl.house_rows(ch, stock, [m], None, True)
    net = float(sw['net_cr'].sum())
    es = fl.every_scheme(stock)
    months = [(mon(x), float(pd.to_numeric(es.loc[es['month'].eq(x), 'active_net_cr'], errors='coerce').sum())) for x in ms][-12:]
    by = val.groupby('amc')['net_cr'].sum().sort_values(key=abs, ascending=False)
    sec, _ = dash.mf_by_sector(es, {i: v[1] for i, v in c.meta(ctx).items() if v[1]}, m, 10)
    size = fl.bucket_rollup(sw, {i: v[0] for i, v in c.meta(ctx).items() if v[0]})
    return {'month': m, 'rows': rows, 'total': total, 'net': net, 'reasons': said, 'months': months, 'houses': by, 'sector': [(r['sector'], r['net_cr']) for r in sec.to_dict('records')],
            'size': [('Size not known' if r['bucket'] == 'No size' else r['bucket'], r['net_cr']) for r in size.to_dict('records')] if len(size) and 'net_cr' in size and 'bucket' in size else []}


def funds_head(ctx) -> str:
    d = _funds(ctx, c.key(ctx))
    if not d:
        return 'No fund portfolio in our data yet'
    if d['reasons'] >= 4:
        return 'Funds’ biggest buys were often shares someone was selling'
    return f'Mutual funds {"bought" if d["net"] >= 0 else "sold"} {w.cr(d["net"])} net in {mon(d["month"], "%B")}'


@st.fragment
def _house(ctx) -> None:
    """One fund house: everything it holds, what it changed, and how it bought over the months."""
    from screens.company import _house_names
    from screens.company_glance import house_label
    ch, names = fl.by_kind(store.table('mf_changes'), 'mf'), _house_names()
    keys = {house_label(k, names).replace(' Mutual Fund', ''): k for k in ch['amc'].dropna().unique()}
    got = st.selectbox('One fund house', sorted(keys), index=None, placeholder='Pick a fund house', key='fund_house')
    if not got:
        return
    x = ch[ch['amc'].eq(keys[got])]
    m = x['month'].max()
    stock = fl.by_kind(store.table('mf_stock_month'), 'mf')
    px = fl._prices(stock).set_index(['month', 'isin'])['price']
    v = pd.to_numeric(x['change'], errors='coerce') * pd.Series(pd.MultiIndex.from_frame(x[['month', 'isin']]).map(px), index=x.index).astype(float) / CR
    by = v.groupby(x['month']).sum().tail(12)
    now = x[x['month'].eq(m)]
    val = pd.to_numeric(now['shares'], errors='coerce') * now['isin'].map(lambda i: px.get((m, i))).astype(float) / CR
    now = now.assign(_v=val).sort_values('_v', ascending=False)
    tot = val.sum()
    rows = []
    for r in now.to_dict('records'):
        ch_, held = num(r['change']) or 0, (num(r['shares']) or 0) > 0
        rows.append({'tag': 'out' if not held else 'hold', 'isin': r['isin'], 'name': c.name(ctx, r['isin'], r['name']), 'right': w.cr(r['_v']) if held else 'none now', 'a': f'{r["_v"] / tot * 100:.1f}% of its shares by value' if held and tot and num(r['_v']) else '',
                     'b': 'New' if r.get('kind') == 'new' else 'Sold out' if not held else 'No change' if not ch_ else f'{"Bought" if ch_ > 0 else "Sold"} {w.shares(ch_)}', 'warn': ch_ < 0, 'href': c.href(ctx, r['isin']),
                     'Fund house': got, 'Month': m, 'Company': r['name'], 'Shares': r['shares'], 'Change in shares': ch_, 'Value (Rs Cr)': r['_v']})
        if held and ch_:
            rows.append({**rows[-1], 'tag': 'up' if ch_ > 0 else 'down'})
    p.show(p.h2(esc(got), f'{mon(m, "%B %Y")}: {plural(int(pd.to_numeric(now["shares"]).gt(0).sum()), "company", "companies")}, {w.cr(tot)}.') + '<p class="cap">Net buying by month, ₹ Cr</p>' + p.columns([(mon(k), q) for k, q in by.items()], f'{got} net by month', short, 130))
    p.listing('fh_' + keys[got], [('All it holds', 'hold', 'Largest first'), ('Bought', 'up', ''), ('Sold', 'down', ''), ('Sold out', 'out', '')], frame(rows, ['Fund house', 'Month', 'Company', 'Shares', 'Change in shares', 'Value (Rs Cr)']), 'Company', c.meta(ctx), csv=f'{keys[got]}-{m}')


def sebi_basis(month: str) -> tuple | None:
    """(net Rs Cr traded, Rs Cr of shares got in new issues, Rs Cr given in placements) from the houses we read, on what SEBI counts: shares as
    filed, bought or sold in the market. None until the fund tables carry the columns."""
    st_ = store.table('mf_stock_month')
    if st_.empty or not {'filed_net_cr', 'new_issue'} <= set(st_.columns):
        return None
    x = fl.by_kind(st_, 'mf')
    x = x[x['month'].eq(month)]
    new = x['new_issue'].fillna(False).astype(bool)
    placed = float(pd.to_numeric(x.loc[~new, 'placed_cr'], errors='coerce').sum()) if 'placed_cr' in x else None
    return float(x.loc[~new, 'filed_net_cr'].sum()) - (placed or 0.0), float(x.loc[new, 'filed_net_cr'].sum()), placed


def buyback_note(price) -> str:
    """Why a fall in the funds' shares may be no sale in the market."""
    at = num(price)
    return 'The company bought back its own shares that month' + (f' at {w.rs(at)}' if at else '') + '. Shares funds gave to it count here as sold.'


def gone_said(gone: list) -> str:
    """Which houses' buying is missing from the month."""
    if not gone:
        return 'Every house’s file is read.'
    some = ' and '.join(gone[:2])
    return f'{w.count(len(gone), "house’s file", "houses’ files")} we cannot read, {some}{" among them" if len(gone) > 2 else ""}, so their buying is missing.'


def thin_days(sebi: pd.DataFrame, month: str) -> list:
    """Weekdays SEBI's page gives almost nothing for: under a quarter of the usual day's buying and selling (31 July 2026: 84 Cr bought, where a
    day is 13,000)."""
    if sebi.empty or not {'buy_cr', 'sell_cr'} <= set(sebi.columns):
        return []
    t = sebi['buy_cr'] + sebi['sell_cr']
    return [d for d in sebi.loc[t.lt(.25 * t.median()) & sebi['date'].dt.strftime('%Y-%m').eq(month), 'date'] if d.weekday() < 5]


def sebi_note(m: pd.Period, v: float, ours: tuple | None, blank: list, thin: list = ()) -> str:
    """The regulator's figure beside ours on the same basis, and the days it has no figure for."""
    side = lambda q: f'{w.cr(q)} net {"bought" if q >= 0 else "sold"}'  # noqa: E731
    t = f'SEBI’s own figure for {mon(m, "%B")}, every fund house: {side(v)} in the market.'
    if ours:
        t += f' The houses we read, counted the same way: {side(ours[0])}.'
        if ours[1] >= 1:
            t += f' Shares of newly listed companies, got in the offer, added {w.cr(ours[1])}; SEBI leaves those out.'
        if len(ours) > 2 and ours[2] is not None:
            t += f' Shares listed companies sold straight to funds added {w.cr(ours[2])}, by the companies’ own filings; SEBI leaves those out too.' if ours[2] >= 1 else ''
        else:
            t += ' SEBI also leaves out shares a listed company sells straight to funds; the files do not mark those, so they are in ours.'
        t += ' What is still between the two we cannot name: some houses are not read, and index funds can take shares in for new units without a trade.'
        t += ' The total above also leaves out hedged shares.'
    else:
        t += ' Ours is worked out from what each house held, with hedged shares left out, so the two never match exactly.'
    days = [pd.Timestamp(x) for x in blank if pd.Period(x, 'M') == m and pd.Timestamp(x).weekday() < 5]
    if days:
        t += f' SEBI shows no figure for {", ".join(w.day(x) for x in days)}.'
    if thin:
        t += f' It shows almost nothing for {", ".join(w.day(x) for x in thin)}, an ordinary trading day, so its figure is short.'
    return t


def funds():
    ctx = c.ready()
    if ctx is None:
        return
    d = _funds(ctx, c.key(ctx))
    with p.page():
        if not d:
            p.show(p.h1(funds_head(ctx), 'The monthly fund run fills this page.') + p.full('funds-full'))
            return
        m = pd.Period(d['month'], 'M')
        left, right = p.two()
        with left:
            gone = fl.unread_now(store.table('mf_scheme_coverage'), d['month'])
            body = p.h1(funds_head(ctx), f'{mon(m, "%B %Y")}. One bar is one of {d["total"]} fund houses.')
            body += f'<p class="t">Overall, mutual funds {"bought" if d["net"] >= 0 else "sold"} {w.cr(d["net"])} more than they {"sold" if d["net"] >= 0 else "bought"} in the portfolios we read. {gone_said(gone)}</p>'
            sebi = dash.flow_days(store.table('market_flows'), 'sebi', 'mf', ('equity',))   # the regulator's own total beside ours, so a fault in ours shows
            thin = thin_days(sebi, d['month'])
            sebi = sebi[sebi['date'].dt.strftime('%Y-%m').eq(d['month'])] if len(sebi) else sebi
            if len(sebi):
                body += p.note(sebi_note(m, float(sebi['net_cr'].sum()), sebi_basis(d['month']), dash.blank_days(store.table('market_flows'), 'sebi', 'mf', 'equity', dash.trading_days(store.price_history())), thin))
            if len(d['months']) > 1:
                body += p.h2('Month by month', 'All houses we read, net, ₹ Cr.') + p.columns(d['months'], 'Mutual funds net by month, crore', short)
            body += p.h2('Into which sectors?', f'{mon(m, "%B")}, net.') + p.divbars(d['sector']) if d['sector'] else ''
            body += p.h2('Into which sizes?', f'{mon(m, "%B")}, net.') + p.divbars(d['size']) if d['size'] else ''
            p.show(body)
        with right:
            p.listing('fun', [('Bought most', 'buy', 'By share of the company'), ('Sold most', 'sell', 'By share of the company'), ('New to a fund', 'new', 'A house that held none now holds it'), ('Sold out', 'exit', 'A house that held it now has none')],
                      frame(d['rows'], ['Company', 'Month', 'Net (Rs Cr)', '% of company', 'Houses buying', 'Houses selling', 'Houses holding']), 'Company', c.meta(ctx), csv=f'mutual-funds-{d["month"]}',
                      head='<div class="lh" style="grid-template-columns: 1fr auto"><span>Tall blue bought, short orange sold</span><span>Of the company</span></div>')
            p.show(p.h2('One fund house', 'Everything it holds and what it changed.'))
            _house(ctx)
            p.show(p.full('funds-full'))


# ---- Foreign ------------------------------------------------------------------------------------------------------------------

@st.cache_data(ttl=3600, show_spinner=False, max_entries=2)
def _foreign(_ctx, ref_key: str) -> dict:
    ctx, ref = _ctx, pd.Timestamp(_ctx.ref)
    flows = store.table('market_flows')
    last, sec = dash.fpi_sectors(store.table('fpi_sector_flows'))
    out = {'sector': [(str(r['sector']).replace('Automobile and Auto Components', 'Cars and parts'), r['net_equity_cr']) for r in sec.to_dict('records')], 'fortnight': last,
           'from': pd.to_datetime(sec['period_start']).iloc[0] if len(sec) and 'period_start' in sec else None}
    fd = dash.flow_days(flows, 'nsdl', 'fpi', ('equity',))
    md = dash.flow_days(flows, 'sebi', 'mf', ('equity',))
    tot = lambda x, a: float(x.loc[x['date'] > a, 'net_cr'].sum()) if len(x) else None  # noqa: E731
    if len(fd):
        end = pd.Timestamp(fd['date'].max())
        first = pd.Timestamp(fd['date'].min())
        out['end'] = end
        out['periods'] = [(t, tot(fd, end - pd.DateOffset(months=k))) for t, k in (('Last month', 1), ('3 months', 3), ('6 months', 6), ('1 year', 12)) if first <= end - pd.DateOffset(months=k) + pd.Timedelta(days=10)]
        out['months'] = [(mon(r['month']), r['net_cr']) for r in dash.flow_months(fd).tail(12).to_dict('records')]
        # one month for both, up to the last day both have: a day of January stood beside all of December (audit, 1 Jan 2027)
        both = min(end, pd.Timestamp(md['date'].max())) if len(md) else end
        part = lambda x: float(x.loc[(x['date'] >= both.replace(day=1)) & (x['date'] <= both), 'net_cr'].sum())  # noqa: E731
        out['mtd'] = [('Foreign funds', part(fd))] + ([('Mutual funds', part(md))] if len(md) else [])
        out['mtd_to'] = both
    snap = store.snapshot()
    q = fpi_logic.reference_quarter(snap)
    rows = []
    if q:
        mv = fpi_logic.movers(snap, q['quarter'])
        ls = fpi_logic.lists(mv)
        out.update(quarter=q['quarter'], added=ls['n_added'], trimmed=ls['n_trimmed'], size=[(f'{r["bucket"]}, {r["companies"]:,} companies', r['net_cr']) for r in fpi_logic.by_size(mv).to_dict('records')])
        smap = {i: v[1] for i, v in c.meta(ctx).items() if v[1]}
        x = fpi_logic.sector_input(mv)
        x = x.assign(s=x['isin'].map(smap)).dropna(subset=['s']).groupby('s')['net_cr'].sum().sort_values(ascending=False)
        out['held_sector'] = list(x.items())
        for tag, k in (('up', 'added'), ('down', 'trimmed')):
            for r in ls[k].to_dict('records'):
                rows.append({'tag': tag, 'isin': r['isin'], 'sym': r['symbol'], 'name': c.name(ctx, r['isin'], r['company']), 'right': f'{"+" if r["fpi_change_pts"] > 0 else "–"}{abs(r["fpi_change_pts"]):.1f} points', 'a': f'Now {r["fpi"]:.1f}%', 'b': f'about {w.cr(r["approx_cr"])}' if num(r['approx_cr']) else '',
                             'href': c.href(ctx, r['isin'], r['symbol']), 'Company': r['company'], 'Foreign funds hold, %': r['fpi'], 'Change, points': r['fpi_change_pts'], 'About (Rs Cr)': r['approx_cr']})
        ch = fpi_logic.named_changes(store.table('public_holders'), q['quarter'], prices=ctx.prices)
        for r in ch.to_dict('records'):
            i = r.get('isin') if isinstance(r.get('isin'), str) else facts.shared(ctx)['isin_of'].get(str(r['symbol']).upper())
            rows.append({'tag': 'who', 'isin': i, 'sym': r['symbol'], 'name': esc(w.person(r['holder_name'])), 'right': f'{"+" if r["pct_change"] > 0 else "–"}{abs(r["pct_change"]):.1f} points', 'a': c.name(ctx, i, str(r['symbol'])), 'b': 'now under 1%' if r['change'] == 'exited' else f'now {w.pct(r["pct_of_company"])}',
                         'href': f'/entity?id={r["holder_key"]}', 'Investor': r['holder_name'], 'Company': r['symbol'], 'Change, points': r['pct_change']})
        for r in fpi_logic.by_holder(ch).to_dict('records'):
            rows.append({'tag': 'busy', 'name': esc(w.person(r['holder'])), 'right': plural(r['up'] + r['down'], 'company', 'companies'), 'a': f'Raised {r["up"]}, cut {r["down"]}', 'b': f'Largest: {esc(str(r["largest_symbol"]))} {r["largest_pts"]:+.1f}'.replace('-', '–'), 'href': f'/entity?id={r["holder_key"]}', 'Investor': r['holder']})
    dl = fl.deal_rows(ctx.deals, ref - pd.Timedelta(days=30), ref, ('fpi',))
    if len(dl):
        g = dl.groupby('isin').agg(n=('_v', 'sum'), b=('_v', lambda v: v.clip(lower=0).sum()), s=('_v', lambda v: (-v).clip(lower=0).sum()), co=('company', 'last'), sym=('nse_symbol', 'last'), d=('date', 'max'))
        for i, r in g.reindex(g['n'].abs().sort_values(ascending=False).index).iterrows():
            rows.append({'tag': 'deal', 'isin': i, 'sym': r['sym'], 'name': c.name(ctx, i, r['co']), 'right': ('+' if r['n'] > 0 else '–') + w.rupees(r['n']), 'a': f'Bought {w.rupees(r["b"]) if r["b"] else "none"}, sold {w.rupees(r["s"]) if r["s"] else "none"}', 'b': f'last {w.day(r["d"])}', 'href': c.href(ctx, i, r['sym']),
                         'Company': r['co'], 'Net in deals (Rs)': r['n']})
        day = pd.Timestamp(dl['date'].max())
        out['deal_day'], out['deal_net'], out['deal_days'] = day, float(dl['_v'].sum()) / CR, [(w.day(r['date']), r['net_cr']) for r in fpi_logic.daily_net(dl, 22).to_dict('records')]
        for r in fpi_logic.day_rows(dl, day).to_dict('records'):
            rows.append({'tag': 'day', 'isin': r['isin'], 'sym': r.get('nse_symbol'), 'name': esc(w.person(r['client_name'])), 'right': w.rupees(r['_v']), 'a': f'{"Bought" if r["_v"] > 0 else "Sold"} {c.name(ctx, r["isin"], r["company"])}', 'b': f'at {w.rs(r["price"])}', 'warn': r['_v'] < 0, 'href': c.href(ctx, r['isin'], r.get('nse_symbol')),
                         'Investor': r['client_name'], 'Company': r['company'], 'Net in deals (Rs)': r['_v']})
        m0 = ref.replace(day=1)
        cov = fpi_logic.coverage(flows, dl, fl.deal_rows(ctx.deals, ref - pd.Timedelta(days=30), ref, fpi_logic.DEAL_TYPES_WIDE), m0, ref) if ref.day > 5 else None
        out['cover'] = cov
    out['rows'] = rows
    return out


def foreign_head(ctx) -> str:
    s = _foreign(ctx, c.key(ctx))['sector']
    if not s:
        return 'No sector figures from NSDL yet'
    a, b = max(s, key=lambda x: x[1]), min(s, key=lambda x: x[1])
    t = lambda x: esc(w.sector(x))  # noqa: E731
    return f'Foreign money went into {t(a[0])}' + (f' and out of {t(b[0])}' if b[1] < 0 else '') if a[1] > 0 else f'Foreign money left every sector, {t(b[0])} most'


def foreign():
    ctx = c.ready()
    if ctx is None:
        return
    d = _foreign(ctx, c.key(ctx))
    with p.page():
        left, right = p.two()
        with left:
            s = d['sector']
            top = s if len(s) <= 7 else s[:4] + s[-3:]
            body = p.h1(foreign_head(ctx), f'Net, {w.span(d["from"], d["fortnight"])}. Sector figures from NSDL.' if d['fortnight'] is not None else '') + p.divbars(top)
            if len(s) > 7:
                body += f'<details class="row mo"><summary>Show all {len(s)} sectors</summary>{p.divbars(s)}</details>'
            if d.get('months'):
                body += p.h2('Month by month', f'Net foreign buying of Indian shares, ₹ Cr, to {w.day(d["end"])}.') + p.columns(d['months'], 'Foreign net by month, crore', short)
                body += p.h2('Has it turned?', 'Each period includes the shorter ones.') + p.divbars(d['periods'])
                body += p.h2(f'{mon(d["mtd_to"], "%B")} to {w.day(d["mtd_to"])}', 'Net, ₹ Cr. The last day both have figures for.') + p.divbars(d['mtd'])
            if d.get('size'):
                body += p.h2('Who they favour', f'Change in holding by company size in the quarter to {w.day(d["quarter"])}, at today’s prices.') + p.divbars(d['size'])
                body += p.note(f'Foreign funds raised their share in {d["added"]:,} companies and cut it in {d["trimmed"]:,}.')
            if d.get('held_sector'):
                hs = d['held_sector']
                body += p.h2('Which sectors they hold more of', 'The same quarter, from each company’s own filing.') + p.divbars(hs if len(hs) <= 8 else hs[:4] + hs[-4:])
            p.show(body)
        with right:
            p.show(p.h2('Look closer', f'Holdings are filed once a quarter, so they are {max((pd.Timestamp(ctx.ref) - pd.Timestamp(d["quarter"])).days // 7, 0)} weeks old.' if d.get('quarter') is not None else ''))
            p.listing('fii', [('Raised', 'up', 'Change in the share of the company foreign funds hold, last quarter'), ('Cut', 'down', 'Change in the share of the company foreign funds hold, last quarter'), ('Named funds', 'who', 'Named foreign holders above 1%, last quarter'),
                              ('Most active', 'busy', 'Named foreign holders by companies changed'), ('Large deals', 'deal', 'Net in large deals, 30 days'), (f'Deals of {w.day(d.get("deal_day"))}' if d.get('deal_day') is not None else 'Last day', 'day', 'Each foreign deal of the last day with one')],
                      frame(d['rows'], ['Company', 'Investor', 'Foreign funds hold, %', 'Change, points', 'About (Rs Cr)', 'Net in deals (Rs)']), 'Company or fund', c.meta(ctx), csv='foreign-investors')
            if d.get('deal_days'):
                p.show(p.h2('Their large deals, day by day', f'Net {w.cr(d["deal_net"])} {"bought" if d["deal_net"] >= 0 else "sold"} in 30 days, ₹ Cr. Named deals only: most foreign buying is in small orders no one has to name.') + p.columns(d['deal_days'], 'Foreign net in large deals by day', short, 130))
            p.show(p.full('foreign-investors-full'))


# ---- Big deals -----------------------------------------------------------------------------------------------------------------

KINDS = [('Indian mutual funds', ('mutual_fund',)), ('Insurers and pension funds', ('insurer', 'pension')), ('Owners', ('_own',)), ('Foreign funds', ('fpi',)), ('Everyone else', ())]


@st.cache_data(ttl=3600, show_spinner=False, max_entries=2)
def _deals(_ctx, ref_key: str) -> dict:
    ctx, ref = _ctx, pd.Timestamp(_ctx.ref)
    d = dash.real_deals(ctx.deals)
    if d.empty:
        return {'rows': [], 'who': []}
    own = d['client_is_promoter'].astype('boolean').fillna(False).astype(bool) if 'client_is_promoter' in d else pd.Series(False, index=d.index)
    known = {t for _, ts in KINDS for t in ts}
    typ = d['client_type'].where(~own, '_own')
    d = d.assign(_k=[next((n for n, ts in KINDS if t in ts), 'Everyone else') if t in known else 'Everyone else' for t in typ], _v=pd.to_numeric(d['value'], errors='coerce').fillna(0) / CR, _p=pd.to_numeric(d['pct_of_mcap'], errors='coerce'), _own=own)
    end = pd.Timestamp(d['date'].max())
    wk = d[d['date'] > end - pd.Timedelta(days=7)]
    who = [(n, float(wk.loc[wk['_k'].eq(n) & wk['side'].eq('BUY'), '_v'].sum()), float(wk.loc[wk['_k'].eq(n) & wk['side'].eq('SELL'), '_v'].sum())) for n, _ in KINDS]
    # an owner selling to an owner of the same company moves nothing in or out (Network18, 23 Dec 2026: Reliance's own companies)
    def owners_inside(x7):
        ow = x7[x7['_own']].groupby(['isin', 'side'])['_v'].sum().unstack(fill_value=0.0).reindex(columns=['BUY', 'SELL'], fill_value=0.0).min(axis=1)
        return ow[ow > 0]
    inside = owners_inside(wk)
    who = [(n, b - inside.sum(), s - inside.sum()) if n == 'Owners' else (n, b, s) for n, b, s in who]
    big = max([x for x in who[:-1] if x[1] or x[2]] or who, key=lambda x: abs(x[1] - x[2]))   # 'Everyone else' is no finding
    x = wk[wk['_k'].eq(big[0]) & wk['side'].eq('SELL' if big[2] > big[1] else 'BUY')]
    by = x.groupby('isin')['_v'].sum().sort_values(ascending=False)
    main = (c.name(ctx, by.index[0], None), float(by.iloc[0]), float(by.iloc[0] / by.sum())) if len(by) and by.sum() else None
    from screens.ctx import split_since
    wk = wk.assign(_adj=pd.to_numeric(wk['price'], errors='coerce') * split_since(wk, ctx.prices, 'date'))
    def lines(x7, inside) -> list:   # (row, its tags) a company, from the deals given
        out, g = [], x7.groupby('isin')
        # by the figure shown, a company's whole buying or selling: one with four sellers stood below smaller ones (Shalimar Paints, 28 Dec 2026)
        order = x7.groupby(['isin', 'side'])['_v'].sum().groupby('isin').max().sort_values(ascending=False).index
        for i in order:
            x = g.get_group(i)
            b, s = x[x['side'].eq('BUY')], x[x['side'].eq('SELL')]
            v = max(b['_v'].sum(), s['_v'].sum())
            pick = lambda q: q.groupby('client_name')['_v'].sum().sort_values(ascending=False)  # noqa: E731
            bb, ss = pick(b), pick(s)
            nm = lambda q: (w.person(q.index[0], 40) + (f' and {len(q) - 1} other{"s" * (len(q) > 2)}' if len(q) > 1 else '')) if len(q) else ''  # noqa: E731
            px, now = (b if len(b) else s), c.close(ctx, i)
            paid = float((px['_adj'] * px['_v']).sum() / px['_v'].sum()) if px['_v'].sum() else None
            mv = (now / paid - 1) * 100 if paid and now else None
            fund = b.loc[b['_k'].isin(('Indian mutual funds', 'Insurers and pension funds')), '_v'].sum() >= .5 * max(b['_v'].sum(), .01)
            t = x['company'].iloc[-1]
            h = c.href(ctx, i, x['nse_symbol'].iloc[-1])
            pc = max(b['_p'].sum(), s['_p'].sum())
            det = [('Bought by', esc(', '.join(f'{w.person(k, 34)} {w.cr(q)}' for k, q in bb.head(5).items()) or 'not named')), ('Sold by', esc(', '.join(f'{w.person(k, 34)} {w.cr(q)}' for k, q in ss.head(5).items()) or 'not named'))]
            det += [('Price', f'{w.rs(paid)}, now {w.rs(now)}')] if paid else []
            base = {'isin': i, 'sym': x['nse_symbol'].iloc[-1], 'name': c.name(ctx, i, t), 'right': w.cr(v), 'mid': _legs(b, s), 'a': (f'{w.pct(pc)} of the company' + ('' if _same(b['_v'].sum(), s['_v'].sum()) else ' bought' if b['_v'].sum() > s['_v'].sum() else ' sold') if num(pc) else '') + (', between its own owners' if v and inside.get(i, 0) >= .8 * v else ''), 'b': f'Price {w.chg(mv)} now' if mv is not None else '', 'warn': (mv or 0) > 3,
                    'det': p.grid(det) + (p.btn(h, 'Open ' + c.name(ctx, i, t)) if h else ''), 'date': x['date'].max(), 'Company': t, 'Day': w.day(x['date'].max(), True), 'Value (Rs Cr)': v, 'Bought by': '; '.join(bb.head(5).index), 'Sold by': '; '.join(ss.head(5).index), 'Price': paid, 'Price now against it, %': mv}
            tags = ['all'] + (['fund'] if fund and len(b) else []) + (['own'] if s['_own'].any() else []) + (['ownb'] if b['_own'].any() else []) + (['fii'] if s['_k'].eq('Foreign funds').any() and s.loc[s['_k'].eq('Foreign funds'), '_v'].sum() >= .5 * s['_v'].sum() else [])
            out.append((base, tags))
        return out

    # the latest day first, from that day's deals alone: the week's list is by size, and a day's deals sat far down it (28 Dec 2026: 20 of 76 names)
    last = wk[pd.to_datetime(wk['date']).dt.normalize().eq(end.normalize())]
    rows = [{**r, 'tag': 'day'} for r, _ in lines(last, owners_inside(last))]
    rows += [{**r, 'tag': t_} for r, tags in lines(wk, inside) for t_ in tags]
    # they disagree: owners bought in 90 days while others sold more in large deals
    q = ideas.decisions(ctx.eligible, ref, 'BUY', ctx.shareholding, 90)
    if len(q):
        q = q[ideas._qualifies(q)].groupby('isin')['value'].sum() / CR
        nn = d[(d['date'] > ref - pd.Timedelta(days=90)) & ~d['_own'] & d['isin'].isin(q.index)]
        net = nn['_v'].where(nn['side'].eq('BUY'), -nn['_v']).groupby(nn['isin']).sum()
        for i, v in net[net < 0].sort_values().items():
            if -v > q[i] and -v >= 5:
                rows.append({'tag': 'split', 'isin': i, 'sym': facts.shared(ctx)['syms'].get(i), 'name': c.name(ctx, i), 'right': w.cr(v), 'mid': f'<p class="t">Others sold {w.cr(v)} net in 90 days</p>', 'a': f'while owners or officers bought {w.cr(q[i])}', 'href': c.href(ctx, i), 'Company': facts.shared(ctx)['names'].get(i), 'Value (Rs Cr)': v})
    n = facts.shared(ctx)
    for i, g90 in d[d['date'] > ref - pd.Timedelta(days=90)].groupby('isin'):
        s90 = g90.loc[g90['side'].eq('BUY')]
        if s90['_p'].sum() >= 2:
            rows.append({'tag': 'q', 'isin': i, 'sym': n['syms'].get(i), 'name': c.name(ctx, i, g90['company'].iloc[-1]), 'right': w.pct(s90['_p'].sum()), 'a': f'{w.cr(s90["_v"].sum())} changed hands', 'b': f'last {w.day(g90["date"].max())}', 'href': c.href(ctx, i), 'Company': g90['company'].iloc[-1], 'Value (Rs Cr)': s90['_v'].sum(), '_o': s90['_p'].sum()})
    rows = [r for r in rows if r['tag'] != 'q'] + sorted((r for r in rows if r['tag'] == 'q'), key=lambda r: -r['_o'])
    return {'rows': rows, 'who': who, 'big': big, 'main': main, 'inside': [(c.name(ctx, i, None), float(v)) for i, v in inside.sort_values(ascending=False).items()], 'from': wk['date'].min(), 'to': end}


WHO = {'mutual_fund': 'Mutual fund', 'insurer': 'Insurer', 'pension': 'Pension fund', 'fpi': 'Foreign fund', 'pms_aif': 'PMS or AIF', 'fund_other': 'Fund', 'bank': 'Bank', 'broker': 'Broker or trader', 'trust': 'Trust', 'corporate': 'Company'}
MANAGER = re.compile(r'(?i)\b(asset|portfolio|wealth|investment) (management|managers?|advisors?|advisers?)\b')   # a company whose business is others' money (Carnelian, 31 Dec 2026)
LEGS = 3   # lines shown a side; the rest open with the row


def _legs(b: pd.DataFrame, s: pd.DataFrame) -> str:
    """A line for each name: Buy or Sell, who, what kind, how many shares at what price, and the amount (owner, 1 Jan 2027: a table like the
    day's deal lists, not a sentence). A side the exchanges do not name says so, and a kind we only guessed is left out."""
    out = []
    for side, x in (('Buy', b), ('Sell', s)):
        if not len(x):
            out.append(p.leg(side, ''))
            continue
        kind = x['client_type'].where(~x['client_type_confidence'].eq('low') | x['client_type'].eq('fund_other')) if 'client_type_confidence' in x else x['client_type']
        g = x.assign(_q=pd.to_numeric(x['quantity'], errors='coerce'), _t=kind).groupby('client_name').agg(v=('_v', 'sum'), q=('_q', 'sum'), t=('_t', 'last'), own=('_own', 'any')).sort_values('v', ascending=False)
        for k, r in g.head(LEGS).iterrows():
            at = f'{w.shares(r["q"])} at {w.rs(r["v"] * CR / r["q"])}' if r['q'] and r['q'] > 0 else ''
            out.append(p.leg(side, w.person(k, 110), ' · '.join(z for z in ('Owner' if r['own'] else 'Money manager' if r['t'] == 'corporate' and MANAGER.search(str(k)) else WHO.get(r['t'], ''), at) if z), w.cr(r['v'])))
        if len(g) > LEGS:
            out.append(p.rest(len(g) - LEGS, w.cr(g['v'].iloc[LEGS:].sum())))
    return p.legs(out)


def _same(bought: float, sold: float) -> bool:
    """The two sides are one trade: their amounts are within 5%."""
    return bool(bought and sold) and abs(bought - sold) <= .05 * max(bought, sold)


def deals_head(ctx) -> str:
    d = _deals(ctx, c.key(ctx))
    if not d['who']:
        return 'No large deal in our data'
    n, b, s = d['big']
    m = d['main']
    return f'{n} {"sold" if s > b else "bought"} {w.cr(b - s)} net' + (', mostly one stock' if m and m[2] >= .6 else '')


def _sides(who) -> str:
    """Bought to the right and sold to the left of one line, on one scale, both figures written."""
    mb, ms = max([b for _, b, _ in who] + [0]), max([s for _, _, s in who] + [0])
    if not mb + ms:
        return ''
    z = max(18, min(82, ms / (mb + ms) * 100))
    k = min((100 - z) / mb if mb else 1e9, z / ms if ms else 1e9)
    out = f'<div class="lh" style="grid-template-columns: {z:.1f}% 1fr; max-width: 472px"><span style="text-align: right; padding-right: 8px">Sold</span><span style="text-align: left; padding-left: 8px">Bought</span></div><div class="db">'
    for n, b, s in who:
        net = b - s
        out += (f'<div class="l1"><b>{n}</b><b class="n">{"+" if net > 0 else "–" if net < 0 else ""}{w.cr(net)}</b></div><div class="dt2">' + (f'<i style="left:{z - s * k:.1f}%;width:{max(.6, s * k):.1f}%;background:{p.W}"></i>' if s else '')
                + (f'<i style="left:{z:.1f}%;width:{max(.6, b * k):.1f}%;background:{p.B}"></i>' if b else '') + f'<u style="left:{z:.1f}%"></u></div><p class="sm" style="margin: 2px 0 6px">Sold {w.cr(s) if s else "none"}, bought {w.cr(b) if b else "none"}</p>')
    return out + '</div>'


def deals():
    """The day's deals first, a line for each name; who bought and sold over the week beside them (under them on a phone)."""
    ctx = c.ready()
    if ctx is None:
        return
    d = _deals(ctx, c.key(ctx))
    day = sum(r['tag'] == 'day' for r in d['rows'])
    with p.page():
        left, right = p.two()
        with left:
            p.show(p.h1(f'Large deals, {w.day(d["to"])}', f'{w.count(day, "company", "companies")}, largest first. Traders who bought and sold the same shares in a day are left out.') if d['who'] else p.h1('Large deals'))
            p.listing('dea', [('Latest day', 'day', ''), ('This week', 'all', 'This week, largest first'), ('Funds bought', 'fund', 'Mutual funds or insurers took half or more'), ('Owners sold', 'own', 'An owner is among the sellers'), ('Owners bought', 'ownb', 'An owner is among the buyers'), ('Foreign sold', 'fii', 'Foreign funds were half the sellers or more'),
                              ('They disagree', 'split', 'Owners bought, and others sold more, in 90 days'), ('90 days', 'q', '2% of the company or more changed hands')], frame(d['rows'], ['Company', 'Day', 'Value (Rs Cr)', 'Bought by', 'Sold by', 'Price', 'Price now against it, %']), 'Company or investor', c.meta(ctx), csv='large-deals')
            p.show(p.full('deals-full'))
        with right:
            m = d.get('main')
            p.show(p.h2(deals_head(ctx), f'{w.span(d["from"], d["to"])}, ₹ Cr. The number on the right is bought less sold.' if d['who'] else '') + (_sides(d['who']) if d['who'] else '')
                   + (p.note(f'{m[0]} alone is {w.cr(m[1])}, {m[2] * 100:.0f}% of that side.') if m and m[2] >= .3 else '')
                   + (p.note(f'Left out of the owners’ line: {w.cr(sum(v for _, v in d["inside"]))} that owners sold to owners of the same company' + (f', mostly {d["inside"][0][0]}.' if len(d['inside']) > 1 else f' ({d["inside"][0][0]}).')) if d.get('inside') else ''))


# ---- Warnings ------------------------------------------------------------------------------------------------------------------

@st.cache_data(ttl=3600, show_spinner=False, max_entries=2)
def _warnings(_ctx, ref_key: str) -> dict:
    from screens import more_pages
    ctx, ref, s = _ctx, pd.Timestamp(_ctx.ref), store.snapshot()
    rows, n90, own = [], 0, {}
    if not s.empty:
        x = s.assign(_pl=pd.to_numeric(s['pledge'], errors='coerce'), _own=pd.to_numeric(s['promoter'], errors='coerce'))
        hold = facts.shared(ctx)['hold']   # pledges made and released since the quarter end are in it
        since = {i: hold[i]['promoter_pledge_pct'] for i in x['isin'] if 'pledge_filed_pct' in (hold.get(i) or {})}
        x['_pl'] = x['isin'].map(since).fillna(x['_pl'])
        own = {i: (a, b) for i, a, b in zip(x['isin'], x['_pl'], x['_own'])}
        n90 = int(x['_pl'].ge(90).sum())
        for r in x[x['_pl'] >= 5].sort_values('_pl', ascending=False).to_dict('records'):
            co = r['_pl'] * r['_own'] / 100 if num(r['_own']) else None
            rows.append({'tag': 'pledge', 'isin': r['isin'], 'sym': r['symbol'], 'name': c.name(ctx, r['isin'], r['company']), 'right': f'{r["_pl"]:.0f}%', 'mid': p.bar(r['_pl']), 'a': f'Company worth {w.rupees(r["market_cap"])}' if num(r['market_cap']) else 'Size not known', 'b': f'{w.pct(co)} of the company' if co else '',
                         'href': c.href(ctx, r['isin'], r['symbol']), 'Company': r['company'], 'Symbol': r['symbol'], 'Pledged, % of owners’ shares': r['_pl'], 'Owners hold, %': r['_own'], 'Warnings': 'Pledge'})
    d = ideas.decisions(ctx.eligible, ref, 'SELL', ctx.shareholding, 90)
    if len(d):
        d = d[d['promoter_group'].astype(bool)].groupby('isin').agg(v=('value', 'sum'), q=('pct_of_company', 'sum'), co=('company', 'last'), last=('last', 'max'), sym=('nse_symbol', 'last')).sort_values('q', ascending=False)
        top = max(12.0, float(d['q'].iloc[min(2, len(d) - 1)])) if len(d) else 12
        for i, r in d[d['q'] >= .25].iterrows():
            pl = num(own.get(i, (None, None))[0]) or 0
            rows.append({'tag': 'sold', 'isin': i, 'sym': r['sym'], 'name': c.name(ctx, i, r['co']), 'right': w.pct(r['q']), 'mid': p.bar(r['q'], top), 'a': f'Sold {w.rupees(r["v"])}, last {w.day(r["last"])}', 'b': f'{pl:.0f}% pledged' if pl >= 10 else '', 'warn': True, 'href': c.href(ctx, i, r['sym']),
                         'Company': r['co'], 'Symbol': r['sym'], 'Owners sold, % of company in 90 days': r['q'], 'Warnings': 'Owners sold'})
    # the depositories' record, where it shows clearly more than the filings and the deals, as far as the owners' quarterly holding bears it out
    dep = owners_now.depository_sales(store.table('depository_trades'), ctx.trades, ctx.deals, ref, 90, ctx.shareholding)
    for i, r in sorted(dep.items(), key=lambda z: -z[1]['pct']):
        rows = [q for q in rows if not (q['tag'] == 'sold' and q['isin'] == i)]
        rows.append({'tag': 'sold', 'isin': i, 'sym': facts.shared(ctx)['syms'].get(i), 'name': c.name(ctx, i), 'right': w.pct(r['pct']), 'mid': p.bar(r['pct'], 12.0), 'a': f'In the depositories’ record, last {w.day(r["day"])}',
                     'b': '' if r['sure'] else 'May have gone to another owner', 'warn': False, 'href': c.href(ctx, i), 'Company': facts.shared(ctx)['names'].get(i), 'Symbol': facts.shared(ctx)['syms'].get(i), 'Owners sold, % of company in 90 days': r['pct'],
                     'Warnings': 'Owners sold, depositories’ record'})
    # owners who sold in a large deal and filed no insider form (APL Apollo, 23 Nov 2026: 9.99% of the company)
    for i, r in sorted(owners_now.sales(ctx.deals, ctx.trades, ref, 90).items(), key=lambda z: -z[1]['pct']):
        if i in dep:
            continue
        rows.append({'tag': 'sold', 'isin': i, 'sym': facts.shared(ctx)['syms'].get(i), 'name': c.name(ctx, i), 'right': w.pct(r['pct']), 'mid': p.bar(r['pct'], 12.0), 'a': f'Sold {w.rupees(r["value"])} in large deals, last {w.day(r["day"])}',
                     'b': '', 'warn': False, 'href': c.href(ctx, i), 'Company': facts.shared(ctx)['names'].get(i), 'Symbol': facts.shared(ctx)['syms'].get(i), 'Owners sold, % of company in 90 days': r['pct'], 'Warnings': 'Owners sold in large deals'})
    en, by = ctx.encumbrances, facts.shared(ctx)['isin_of']
    if en is not None and not en.empty and {'symbol', 'event_type', 'pct_of_company', 'broadcast_date'} <= set(en):
        when = pd.to_datetime(en['broadcast_date'], errors='coerce')
        x = en[(when > ref - pd.Timedelta(days=30)) & (when <= ref + pd.Timedelta(days=1))].assign(_w=when)
        # each pledge once, as the company's page counts it (audit, 1 Jan 2027: one filed again for a second lender was added twice), and by company,
        # as a symbol can have changed
        x = owners_now.pledge_events(x)
        x = x if len(x) else en.iloc[0:0].assign(_w=pd.NaT, isin=None)
        x = x.assign(_scan=x['from_scan'].astype(str).eq('True') if 'from_scan' in x else False, _n=pd.to_numeric(x['pct_of_company'], errors='coerce') * x['event_type'].map(owners_now.SIGN).fillna(0))
        g = x.groupby('isin').agg(sym=('symbol', 'last'), n=('_n', 'sum'), day=('_w', 'max'), co=('company', 'last') if 'company' in x else ('symbol', 'last'), inv=('event_type', lambda v: (v == 'Invocation').any()), scan=('_scan', 'any'))
        for i, r in g.reindex(g['n'].abs().sort_values(ascending=False).index).iterrows():
            sy = facts.shared(ctx)['syms'].get(i) or r['sym']
            if abs(r['n']) < .1 and not r['inv']:
                continue
            lend = x[(x['isin'] == i) & x['event_type'].eq('Creation')]
            to = w.lender(lend['lender'].iloc[0]) if len(lend) and 'lender' in lend and isinstance(lend['lender'].iloc[0], str) and r['n'] > 0 else ''
            rows.append({'tag': 'new', 'isin': i, 'sym': sy, 'name': c.name(ctx, i, r['co']), 'right': f'{w.pct(r["n"])} {"pledged" if r["n"] > 0 else "released"}', 'mid': p.bar(abs(r['n']), 100, p.W if r['n'] > 0 else p.B),
                         'a': ('To ' + esc(to)) if to else 'Of the company', 'b': ('The lender took shares' if r['inv'] else w.day(r['day'])) + (', from a scan' if r['scan'] else ''), 'warn': bool(r['inv']), 'href': c.href(ctx, i, sy), 'Company': r['co'], 'Symbol': sy, 'Pledge change, % of company in 30 days': r['n'], 'Warnings': 'Pledge changed'})
    rf = more_pages.red_flags(ctx, ref_key)
    for r in rf.to_dict('records') if len(rf) else []:
        f = [str(x).replace('promoters sold', 'owners sold').replace('promoter shares', 'owners’ shares').replace('shares to promoters', 'new shares to owners').replace('insider filings', 'filings') for x in r['flags']]
        rows.append({'tag': 'two', 'isin': r['isin'], 'sym': r['symbol'], 'name': c.name(ctx, r['isin'], r['company']), 'right': plural(r['n'], 'warning'), 'a': esc('; '.join(f)), 'href': c.href(ctx, r['isin'], r['symbol']), 'Company': r['company'], 'Symbol': r['symbol'], 'Warnings': '; '.join(f)})
    from screens.plain import evidence_more as em
    for r in em._coming(ctx, ref_key)['sale']:
        rows.append({'tag': 'sale', 'isin': r['isin'], 'sym': r['sym'], 'name': r['name'], 'right': r['right'], 'a': r['a'], 'b': r['last'] or r['b'], 'warn': bool(r['floor'] and r['paid'] and r['floor'] < r['paid']), 'href': r['href'], 'Company': r['Company'], 'Symbol': r['sym'], 'Warnings': 'New shares on sale to institutions'})
    for i, day in sorted(facts.shared(ctx)['unread'].items(), key=lambda x: x[1], reverse=True):
        rows.append({'tag': 'unread', 'isin': i, 'sym': facts.shared(ctx)['syms'].get(i), 'name': c.name(ctx, i), 'right': w.day(day), 'a': 'A filing of the kind used for pledges, on BSE', 'b': '', 'href': c.href(ctx, i), 'Company': facts.shared(ctx)['names'].get(i), 'Warnings': 'Pledge filing not read'})
    le = more_pages.lenders(ctx, 30)
    lend = [(esc(w.lender(r['lender'])), plural(int(r['companies']), 'company', 'companies') + (f', took shares {r["invoked"]} time{"s" * (r["invoked"] != 1)}' if r['invoked'] else '') + '. ' + ', '.join(c.name(ctx, by.get(y.strip().upper()), y.strip()) for y in str(r['names']).split(','))) for r in le.head(12).to_dict('records')] if len(le) else []
    return {'rows': rows, 'n90': n90, 'lenders': lend, 'unread': len(facts.shared(ctx)['unread']), 'snap': not s.empty}


def warnings_head(ctx) -> str:
    n = _warnings(ctx, c.key(ctx))['n90']
    if not n and not _warnings(ctx, c.key(ctx))['snap']:
        return 'The list of pledged companies did not load'      # a missing file is no all-clear (audit, 1 Jan 2027)
    return f'{w.count(n, "company has", "companies have")} owners who pledged over 90% of their shares' if n else 'No owner we can see has pledged over 90%'


def warnings():
    ctx = c.ready()
    if ctx is None:
        return
    d = _warnings(ctx, c.key(ctx))
    with p.page():
        left, right = p.two()
        with left:
            p.show(p.h1(warnings_head(ctx), 'Worst first. If the price falls, the lender can sell pledged shares.')
                   + p.note(f'{plural(d["unread"], "company has", "companies have")} a pledge filing on BSE that nobody has read yet, so a company missing here is not proven clean.' if d['unread'] else '')
                   + (p.h2('Who lends against owners’ shares?', 'Pledge filings of 30 days, by lender.') + p.grid(d['lenders'], one=True) if d['lenders'] else ''))
        with right:
            p.listing('war', [('Pledged', 'pledge', 'Share of the owners’ holding that is pledged, of 100%, at the last quarter end, plus the pledges and releases filed since'), ('Owners sold', 'sold', 'Share of the company owners sold on the market in 90 days'), ('Changed lately', 'new', 'Pledges made or released in 30 days'), ('Two or more', 'two', 'Two or more warnings at once'), ('New shares on sale', 'sale', 'On sale to institutions now: each share owns a little less after it. Orange when the lowest price is below what the last buyers paid'), ('Not read', 'unread', 'Pledge filings on BSE we have not read')],
                      frame(d['rows'], ['Company', 'Symbol', 'Warnings', 'Pledged, % of owners’ shares', 'Owners hold, %', 'Owners sold, % of company in 90 days', 'Pledge change, % of company in 30 days']), 'A stock you own', c.meta(ctx), first=10, csv='warnings')
            p.show(p.full('risks', 'Every warning, the full page') + p.full('stakes-full', 'Every pledge filing'))


# ---- Stakes --------------------------------------------------------------------------------------------------------------------

LEVELS = (5, 10, 15, 20, 25, 50, 75)


@st.cache_data(ttl=3600, show_spinner=False, max_entries=2)
def _stakes(_ctx, ref_key: str) -> dict:
    ctx, ref = _ctx, pd.Timestamp(_ctx.ref)
    x = dash.sast_moves(_with_isin(ctx, ctx.sast), ref, 30)
    if x.empty:
        return {'rows': [], 'cross': [], 'up': 0, 'down': 0}
    x = x.dropna(subset=['before', 'after'])
    x = x.assign(_k=[(r['isin'] or r['symbol'], round(float(r['before']), 1), round(float(r['after']), 1)) for r in x.to_dict('records')], _m=(x['after'] - x['before'])).drop_duplicates('_k')
    if {'shares_acquired', 'shares_sold', 'trade_date_to'} <= set(x.columns):   # one move filed twice, its stake before typed another way
        n = pd.to_numeric(x['shares_sold'], errors='coerce').fillna(pd.to_numeric(x['shares_acquired'], errors='coerce'))
        x = x[~(x.assign(_n=n, _u=x['_m'].gt(0), _r=x['_m'].round(1))[['isin', 'symbol', 'trade_date_to', '_n', '_u', '_r', 'after']].duplicated() & n.gt(0))]
    x = x.reindex(x['_m'].abs().sort_values(ascending=False).index)
    rows, cross = [], []
    # an owner's holding that moved off the exchange is most often a gift or a family trust, not a view (Ginni Filaments, Dec 2026)
    passed = lambda r: r.get('passed_to_owner') is True or str(r.get('passed_to_owner')) == 'True'  # noqa: E731
    own = lambda r: passed(r) or r.get('is_promoter') is True and r.get('is_market') is False and bool(str(r.get('mode') or '').strip())  # noqa: E731
    for r in x.to_dict('records'):
        lender = ideas.is_lender(r['acquirer_name'])
        why = 'May be loan security, not a purchase' if lender else 'Off the exchange' if 'is_market' in r and not r['is_market'] and str(r.get('mode') or '').strip() else ''
        base = {'isin': r['isin'], 'sym': r['symbol'], 'name': c.name(ctx, r['isin'], r['company']), 'right': f'{r["before"]:.1f}% to {r["after"]:.1f}%', 'mid': p.move(r['before'], r['after']), 'a': esc(w.person(r['acquirer_name'], 36)), 'b': why, 'warn': lender, 'href': c.href(ctx, r['isin'], r['symbol']), 'date': r['_f'],
                'Company': r['company'], 'Holder': r['acquirer_name'], 'Before, %': r['before'], 'After, %': r['after'], 'How': r.get('mode'), 'Made public': w.day(r['_f'], True), 'scan': same_day.scanned(r)}
        if own(r):
            rows.append({**base, 'tag': 'own', 'b': 'Passed to an owner, off the exchange' if passed(r) else 'Owner, off the exchange'})
            continue
        rows.append({**base, 'tag': 'up' if r['up'] else 'down'})
        if r['cross']:
            rows.append({**base, 'tag': 'cross', 'b': f'Went {"above" if r["up"] else "below"} {r["cross"]}'})
    for row in rows:
        if row.pop('scan'):
            row['b'] = f'{row["b"]}, from a scan' if row['b'] else 'From a scan'
    x = x[[not own(r) for r in x.to_dict('records')]]
    for t in LEVELS:
        a, b = int(((x['before'] < t) & (x['after'] >= t)).sum()), int(((x['after'] < t) & (x['before'] >= t)).sum())
        if a or b:
            cross.append((f'{t}%', f'{a or "None"} went above, {b or "none"} fell below'))
    return {'rows': rows, 'cross': cross, 'up': int(x['up'].astype(bool).sum()), 'down': int((~x['up'].astype(bool)).sum())}


def stakes_head(ctx) -> str:
    d = _stakes(ctx, c.key(ctx))
    if not d['rows']:
        return 'No large holder filed a change in 30 days'
    a, b = (d['down'], d['up']) if d['down'] >= d['up'] else (d['up'], d['down'])
    cut = d['down'] >= d['up']
    return f'{a} large holder{"s" * (a != 1)} {"cut" if cut else "added"}, {b} {"added" if cut else "cut"}'


def stakes():
    ctx = c.ready()
    if ctx is None:
        return
    d, ref = _stakes(ctx, c.key(ctx)), pd.Timestamp(ctx.ref)
    with p.page():
        left, right = p.two()
        with left:
            p.show(p.h1(stakes_head(ctx), f'{w.span(ref - pd.Timedelta(days=29), ref)}. Holders above 5% must report. Owners’ moves off the exchange are listed apart: most are gifts or family trusts.')
                   + (p.h2('Lines crossed', 'A holder passing these shares of a company.') + p.grid(d['cross']) if d['cross'] else ''))
        with right:
            p.listing('sta', [('Cut', 'down', 'Largest first, 30 days'), ('Added', 'up', 'Largest first, 30 days'), ('Crossed a line', 'cross', '5, 10, 15, 20, 25, 50 or 75% of the company'), ('Owners, off the exchange', 'own', 'Gifts, trusts and transfers by owners, largest first')], frame(d['rows'], ['Company', 'Holder', 'Before, %', 'After, %', 'How', 'Made public']), 'Company or holder', c.meta(ctx), csv='stake-changes',
                      head='<div class="lh" style="grid-template-columns: 1fr auto"><span>Ring before, dot after</span><span>0 to 100% of the company</span></div>')
            p.show(p.full('stakes-full'))
