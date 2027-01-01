"""A company on one page (design of 27 Dec 2026): what happened, what can go wrong first, what is good, what to check, then the price with
owners' trades, sales and profit, who owns it, the funds that hold it, owners' years and every filing. Every table and chart of the page
before it stays at /company-full."""
from __future__ import annotations

import pandas as pd
import streamlit as st
from data import store
from screens import company as old
from screens import company_glance as cg
from screens import buybacks, company_past, facts
from screens.ctx import issue_rows, qip_rows, rights_rows
from screens.plain import common as c, holder_offers, takeovers
from screens.plain import mine
from screens.plain.home import paid
from ui import plain as p

from insiders_clean import plain_words as w
from insiders_clean import public_holders, signals, week

KIND = {'Insider buy': 'own', 'Insider sell': 'own', 'Offer for sale': 'own', 'Pledge': 'own', 'Bulk deal': 'deal', 'Block deal': 'deal', 'SAST': 'deal', 'Results': 'res', 'Staff trade': 'staff', 'Other insider filing': 'staff'}
Q = lambda d: f'{pd.Timestamp(d):%b %y}'  # noqa: E731


def _top(ctx, f: dict) -> str:
    size = ' '.join(x for x in ((f'{w.rupees(f["mcap"])}.' if f.get('mcap') else 'Size not known.'), (f'{f["industry"]}.' if f.get('industry') else '')) if x)
    old = c.old_price(ctx, f['isin'])
    old = f' The price is old{old}.' if old else ''
    body = f'<div class="l1 xl"><h1>{p.esc(f["name"])}</h1><b class="n" style="font-size: 26px">{w.rs(f.get("close"))}</b></div><p class="as">{p.esc(size + old)}</p><p class="big-say">{p.esc(w.say(f))}</p>'
    if f.get('money') and paid(f):
        body += paid(f)
    elif f.get('locks') and c.num(f['locks'][0].get('pct')):
        x = f['locks'][0]
        body += p.bar(x['pct']) + f'<p class="sm">{w.pct(x["pct"])} of the company can be sold from {w.day(x["day"])}.</p>'
    return body + '<div style="height: 18px"></div>' + (p.six(week.checks(f)) if f.get('money') else '')


def _case(f: dict) -> str:
    bad, good, ask, lk = w.bad(f), w.good(f), w.ask(f), w.lakh(f)
    pairs = lambda xs: p.grid([(a, p.esc(b)) for a, b in xs])  # noqa: E731
    out = p.h2('What can go wrong') + (pairs(bad) if bad else '<p class="t">Nothing in our files. We do not collect debt, court cases or news.</p>')
    out += p.h2('What is good') + (pairs([(a, b) for a, b in good if a != 'Business' or c.num(f.get('sales_yoy')) is None]) if good else '<p class="t">Nothing stands out in our files.</p>')
    if c.num(f.get('sales_yoy')) is not None:
        out += p.h2('Sales and profit on a year ago', p.esc(f.get('quarter') or '') + '.') + p.pair(f.get('sales_yoy'), f.get('profit_yoy'))
    out += p.h2('Check before you decide') + '<ol>' + ''.join(f'<li>{p.esc(x)}</li>' for x in ask) + '</ol>'
    return out + (p.h2('If you put in ₹1 lakh') + f'<p class="t">{p.esc(lk)}</p>' if lk else '')


def _price(ctx, f, e) -> str:
    hist = store.price_history().get(f['isin'])
    if hist is None:
        return p.h2('The price') + '<p class="t">No price for this share in our files.</p>'
    m = e[e['person_role'].isin(signals.DECISION_ROLES)] if len(e) and 'person_role' in e else e
    marks = list(zip(m['seen'], m['side'])) if len(m) else []
    return p.h2('The price, and when owners traded', 'Marked on the day it was made public.') + p.price(hist[0], hist[1], marks)


def _business(ctx, isin) -> str:
    g, basis = cg.growth(ctx.results, isin)
    if g.empty:
        filed = old._bse_results_filed(isin, 2)
        said = (f'Filed only with BSE, last on {w.day(filed[0][0], True)}. We have not read them.' + ''.join(f' <a href="{p.esc(u)}" target="_blank" rel="noopener">Open the filing of {w.day(d)}</a>.' for d, _, u in filed if isinstance(u, str) and u.startswith('http'))
                if filed else 'No results in our data.')
        return p.h2('Sales and profit by quarter') + f'<p class="t">{said}</p>'
    f = lambda v: w.inr(v) if abs(v) >= 100 else f'{v:.0f}' if abs(v) >= 10 else f'{v:.1f}'.replace('-', '–')  # noqa: E731
    out = p.h2('Sales and profit by quarter', f'₹ Cr, {basis}.')
    for k, t in (('revenue', 'Sales'), ('profit', 'Profit')):
        out += f'<p class="cap">{t}</p>' + p.columns([(Q(r['period_end']), r[k] / 1e7) for r in g.to_dict('records') if c.num(r[k]) is not None], t + ' by quarter, crore', f, 130)
    return out


def _owners(ctx, f, sh, e) -> str:
    mix = cg.ownership_mix(sh)
    if mix.empty:
        own = f.get('owners_pct')
        return p.h2('Who owns it') + f'<p class="t">{"Owners hold " + w.pct(own) + ". The rest is not split in our data." if c.num(own) is not None else "No holding filing in our data."}</p>'
    last = mix['quarter'].max()
    now = mix[mix['quarter'] == last].set_index('group')['pct']
    out = p.h2('Who owns it', f'{w.day(last, True)}.') + p.stack([(t, now.get(k, 0), col) for k, t, col in p.OWN])
    g = f.get('gov_sold')
    if g and pd.notna(g['after_mix']) and g['after_mix'] > pd.Timestamp(last) and c.num(g.get('pct')):
        out += f'<p class="t">Since then the Government sold {w.pct(g["pct"])} of the company, so owners now hold less than this.</p>'
    d = cg.mix_delta(mix)
    big = d[d['pts'].abs() >= .2].sort_values('pts', key=abs, ascending=False) if len(d) else d
    if len(big):
        nm = {k: t.lower().replace('indian', 'Indian') for k, t, _ in p.OWN}
        out += '<p class="t" style="margin-top: 10px">Moved in the last quarter: ' + ', '.join(f'{nm.get(r["group"], r["group"])} {"+" if r["pts"] > 0 else "–"}{abs(r["pts"]):.1f}' for r in big.head(4).to_dict('records')) + ' points.</p>'
    shr = signals.latest_shareholding(sh).head(1)
    room = old._headroom(ctx, e, shr, sh) if len(e) and len(shr) else None
    if room and 'creeping room' in str(room.note) and 'no creeping' not in str(room.note):
        left = c.num(str(room.note).split('%')[0])
        if left is not None:
            out += '<p class="t">' + ('Owners may not buy more before April without making an offer to everyone.' if left == 0 else f'Owners may buy {left:g}% more before April without making an offer to everyone.') + '</p>'
    return out


def _holders(isin, sym, prices=None) -> str:
    ph = store.table('public_holders')
    x = ph[ph['isin'].eq(isin) | ph['symbol'].astype(str).str.upper().eq(sym)] if not ph.empty else ph
    if x.empty:
        return ''
    ch = public_holders.changes(x, prices)
    ch = ch[ch['quarter_end'] == ch['quarter_end'].max()]
    rows = []
    for r in ch.to_dict('records'):
        said = public_holders.diluted(r) or {'new': 'New above 1%', 'exited': 'Left the list', 'same': 'No change', 'unknown': f'Was {w.pct(r.get("prev_pct"))}. New shares came in between'}.get(r.get('change')) or \
            (f'{"Added" if r.get("change") == "added" else "Cut"} {w.shares(r.get("shares_change"))} shares' if c.num(r.get('shares_change')) else '')
        rows.append(p.row(p.esc(w.person(r.get('holder_name'))), w.pct(r.get('pct_of_company')) if r.get('change') != 'exited' else 'under 1%', '', p.esc(public_holders.TYPE_LABELS.get(r.get('type'), str(r.get('type') or ''))), said,
                          r.get('change') in ('cut', 'exited'), href=f'/entity?id={r["holder_key"]}' if isinstance(r.get('holder_key'), str) else ''))
    q = pd.Timestamp(ch['quarter_end'].max())
    return p.h2('Outside holders over 1%', w.day(q, True) + '.') + p.more(rows, 4)


def _members(isin, sym) -> str:
    pg = store.table('promoter_group')
    if pg.empty or 'symbol' not in pg:
        return ''
    x = pg[pg['symbol'].astype(str).str.upper().eq(sym) | (pg['isin'].eq(isin) if 'isin' in pg else False)]
    if x.empty:
        return ''
    x = x[x['quarter_end'] == x['quarter_end'].max()].sort_values('shares', ascending=False)
    held = x[pd.to_numeric(x['shares'], errors='coerce').gt(0)]
    rows = [p.row(p.esc(w.person(r.get('member_name'))), w.pct(r.get('pct_of_company')), '', '', 'Has pledged shares' if (c.num(r.get('pledged_shares')) or 0) > 0 else '', True) for r in held.to_dict('records')]
    return p.h2('Who the owners are', f'{len(x)} in the owner group, {len(held)} hold shares.') + p.more(rows, 3) if rows else ''


def _funds(f, isin, sh, sym=None) -> str:
    fm = f.get('funds')
    ch = facts.rows(store.table('mf_changes'), 'mf_changes', isin, str(len(store.table('mf_changes'))))
    tot = pd.to_numeric(sh['total_shares'], errors='coerce').dropna() if len(sh) and 'total_shares' in sh else pd.Series(dtype=float)
    houses, trend = cg.fund_houses(ch, isin, float(tot.iloc[-1]) if len(tot) else None, old._house_names(), upto=facts.fund_upto())
    if not fm or houses.empty:
        return p.h2('Funds that hold it') + '<p class="t">None of the fund houses we read.</p>'
    rows = []
    for r in houses.to_dict('records'):
        v = c.num(r['change']) or 0
        rows.append(p.row(p.esc(str(r['house']).replace(' Mutual Fund', '')), w.pct(r['pct']) if (r['shares'] or 0) > 0 else 'none now', '', f'{w.shares(r["shares"])} shares', 'No change' if not v else f'{"Bought" if v > 0 else "Sold"} {w.shares(v)}', v < 0))
    m = pd.Period(fm['month'], 'M')
    out = p.h2('Funds that hold it', f'{m.end_time.day} {m.strftime("%B")}. {w.count(fm["holding"], "house")} hold{"s" if fm["holding"] == 1 else ""} it.') + p.more(rows, 4)
    if len(trend) and trend['month'].nunique() > 2 and 'pct' in trend:
        t = trend.groupby('month')['pct'].sum()
        out += '<p class="cap">Share of the company the largest eight hold, by month</p>' + p.columns([(pd.Period(k, "M").strftime('%b %y'), v) for k, v in t.items()], 'Funds’ share by month', lambda v: f'{v:.1f}%', 120)
        for r in buybacks.tendered(store.table('buybacks'), isin, sym).to_dict('records'):
            if r['month'] in t.index:
                at = f' at {w.rs(r["price"])}' if c.num(r['price']) else ''
                out += p.note(f'{pd.Period(r["month"], "M").strftime("%B %Y")}: the company bought back its own shares{at}. Shares funds gave to it count here as sold.')
    said = old._unread_text(old._unread(isin))
    return out + (p.note(f'{said[0]}. {said[1]}') if said else '')


def _years(ctx, isin, e) -> str:
    y = company_past.yearly(store.past('years', isin) if store.has_past() else pd.DataFrame(), e)
    y = [(r['label'], r['value'] / 1e7) for r in y if r['value']]
    if not y:
        return p.h2('Owners’ buying and selling by year') + '<p class="t">No market trade by an owner, director or officer in any year we hold.</p>'
    return p.h2('Owners’ buying and selling by year', 'On the market, net.') + p.divbars(y)


def _deal_legs(facts_) -> str:
    """A block's buyers and sellers, a line each, as on the deals page: from its own facts ('Bought: NAME', '₹27 Cr · 8.3 lakh shares')."""
    out = []
    for side, word in (('Buy', 'Bought: '), ('Sell', 'Sold: ')):
        x = [(a[len(word):], *str(b).partition(' · ')[::2]) for a, b in facts_ if str(a).startswith(word)]
        out += [p.leg(side, w.person(n, 60), q, v.replace('.00 ', ' ')) for n, v, q in x[:3]] or [p.leg(side, '')]
        out += [p.rest(len(x) - 3)] if len(x) > 3 else []
    return p.legs(out)


def _filings(ctx, sym, t, d, raises, isin=None) -> pd.DataFrame:
    """Every filing as rows of the plain list, newest first."""
    tl = old._timeline(ctx, sym, t, d, raises, isin)
    rows = []
    for r in tl.to_dict('records') if len(tl) else []:
        k, who = str(r['what']), w.person(r['who'], 60)
        v, px = c.num(r['value']), c.num(r['price'])
        buy = 'buy' in k or str(r['text']).startswith('bought')   # a block's text is "sold … · bought by …"
        title = f'{who} {"bought" if buy else "sold"}' if k in ('Insider buy', 'Insider sell', 'Staff trade', 'Bulk deal', 'Block deal') and who else 'Results, ' + str(r['who']).replace('Quarter to', 'quarter to') if k == 'Results' else \
            f'{who}: stake change' if k == 'SAST' else who if k == 'Corporate action' else f'{k}: {who}' if who else k
        sold_to = False
        if k in ('Bulk deal', 'Block deal') and ' to ' in who and who.endswith(('buyer', 'buyers')):
            title, sold_to = f'{w.person(who.rpartition(" to ")[0], 60)} sold to {who.rpartition(" to ")[2]}', True
        if k == 'SAST' and 'security' in str(r.get('sub') or ''):   # a lender's trustee: a pledge, not a purchase
            title = f'{who}: shares held as loan security'
        if k == 'Staff trade':
            title = f'{who}, staff'
        if k == 'Results' and r.get('sub'):   # two filings of one quarter, told apart
            title += ', whole group' if r['sub'] == 'consolidated' else ', the company alone'
        note = ' '.join(x for x in (f'at {w.rs(px)}' if px else '', {'Bulk deal': 'in a large deal', 'Block deal': 'in a large deal'}.get(k, ''), str(r['text']).replace('quarter: ', '').replace(' · ', ', ') if k not in ('Bulk deal', 'Block deal') else '') if x)
        deal = k in ('Bulk deal', 'Block deal')
        block = deal and any(str(a).startswith(('Bought: ', 'Sold: ')) for a, _ in r['_facts'])
        det = [(a, p.esc(b)) for a, b in r['_facts'] if str(b).strip() and str(b) != '—'] + ([('Shares', w.shares(r['qty']))] if c.num(r['qty']) and not any(a == 'Shares' for a, _ in r['_facts']) else [])
        det += [('Filing', f'<a href="{p.esc(u)}" target="_blank" rel="noopener">Open it</a>') for _, u in r['_links']]
        rows.append({'tag': KIND.get(k, 'co'), 'name': p.tag('Buy' if buy else 'Sell') + p.esc(who) if deal and who and not block and not sold_to else p.esc(title), 'mid': _deal_legs(r['_facts']) if block else '', 'right': w.rupees(v) if v else w.pct(r['pct']) if k == 'SAST' and c.num(r['pct']) else '', 'a': p.esc(note), 'b': w.day(r['date'], pd.Timestamp(r['date']).year != pd.Timestamp(ctx.ref).year),
                     'det': p.grid(det) if det else '', 'date': r['date'], 'Filing': k, 'Who': r['who'], 'Value': r['value'], 'Shares': r['qty'], 'Price': r['price'], 'Detail': r['text'], 'Day': pd.Timestamp(r['date']).date()})
    x = pd.DataFrame(rows)
    if len(x):
        top = x[x['tag'] != 'staff'].assign(tag='all')
        x = pd.concat([top, x], ignore_index=True)
    x.attrs['csv'] = ['Day', 'Filing', 'Who', 'Value', 'Shares', 'Price', 'Detail']
    return x


def _raises(ctx, sym, isin=None) -> dict:
    out = {}
    for label, recs, build in (('Shares to chosen buyers', ctx.preferential, issue_rows), ('Rights issue', ctx.rights, rights_rows), ('Shares to institutions', store.table('qip'), qip_rows)):
        if recs is not None and not recs.empty and 'symbol' in recs:
            x = old.of_company(recs, sym, isin)
            if len(x):
                out[label] = build(x, ctx.prices)
                if label == 'Shares to institutions':
                    out[label] = out[label].assign(offer_price=lambda r: r.get('issue_price'))
    return out


def render():
    ctx = c.ready()
    if ctx is None:
        return
    sym = str(st.query_params.get('symbol') or '').strip().upper()
    isin = facts.symbol_isin(ctx, sym) if sym else None
    with p.page():
        if not isin:
            p.show(p.h1('No company with this code' if sym else 'Pick a company', f'“{p.esc(sym)}” is not in our data.' if sym else 'Search by name or code.') + p.btn('/my-stocks', 'Find a stock') + p.lnk('/company-full', 'Every company we hold', 'The full list'))
            return
        f = facts.one(ctx, isin)
        k = c.key(ctx)
        t, e, sh = facts.rows(ctx.trades, 'trades', isin, k), facts.rows(ctx.eligible, 'eligible', isin, k), facts.rows(ctx.shareholding, 'shareholding', isin, k)
        d = facts.rows(ctx.deals, 'deals', isin, k)
        if len(d):
            d = d[~d['client_is_market_maker'].astype('boolean').fillna(False) & d['is_primary'].astype('boolean').fillna(False)]
            d = d.assign(also_filed=signals.deals_also_filed(d, ctx.trades))
        left, right = p.two()
        with left:
            p.show(_top(ctx, f))
            if f.get('symbol'):
                mine.button(f['symbol'])
        with right:
            p.show(takeovers.block(ctx, isin, k) + holder_offers.block(ctx, isin, k) + _case(f) + _price(ctx, f, e) + _business(ctx, isin) + _owners(ctx, f, sh, e) + _holders(isin, sym, ctx.prices) + _members(isin, sym) + _funds(f, isin, sh, sym) + _years(ctx, isin, e))
            x = _filings(ctx, sym, t, d, _raises(ctx, sym, isin), isin)
            p.show(p.h2('Every filing', f'{int((x["tag"] == "all").sum()) if len(x) else 0:,} in our files, newest first.'))
            p.listing(f'co_{isin}', [('All', 'all', 'Staff trades, gifts and transfers are under Staff'), ('Owners', 'own', 'Owners, directors and senior officers'), ('Big deals', 'deal', 'Large deals and stake changes'), ('Results', 'res', ''),
                                     ('Company', 'co', 'New shares, payouts and meetings'), ('Staff', 'staff', 'Staff trades, gifts and transfers')], x, 'Find a name in these filings', first=6, csv=f'{sym.lower()}-filings')
            p.show(p.full(f'company-full?symbol={sym}', 'The full page before this one'))
