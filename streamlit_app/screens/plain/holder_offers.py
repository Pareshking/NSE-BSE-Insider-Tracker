"""Rights issues and offers to leave the exchange on the main pages (insiders_clean/holder_offers.py): the Offers page's two sections, the
company page's block, the dates.

A holder can lose by doing nothing in both, so each says what happens then, in rupees a share where the price and the terms are known. The
sums are arithmetic on today's price, never a forecast: the share moves, and a right can sell for less than its worth."""
from __future__ import annotations

import pandas as pd
import streamlit as st
from data import store
from screens import ctx as cx
from screens import facts
from screens.ctx import looking_from
from screens.filings_read import filing_link
from screens.plain import common as c
from ui import plain as p

from insiders_clean import plain_words as w
from insiders_clean.holder_offers import COLUMNS

num, esc = c.num, p.esc
RIGHTS = 'New shares offered to people who already hold. When they are cheaper than the market, each old share loses a little, so doing nothing costs you: apply, or sell the right in your broker’s app.'
LEAVING = 'The owners buy out the other holders and the share stops trading. Early on, the price shown is only the lowest allowed: the final one is set by the bids, and the offer can fail.'
AFTER = 'The share no longer trades. This is the last way out at a known price.'
SHUT = 45     # a closed rights issue is shown until its new shares are in, this many days at most


def table() -> pd.DataFrame:
    x = store.table('holder_offers')
    return x if {'state', 'kind'} <= set(x) else pd.DataFrame(columns=COLUMNS)


def worth(price, issue, new, held, before: bool) -> dict:
    """What the terms mean at today's price. `before`: the price still carries the right (until the last day to buy).
    after: the price to expect once the right is off; right: what one right (for one new share) is worth; lose: what a holder who does
    nothing gives up on each old share."""
    if not (price and issue and new and held):
        return {}
    after = (held * price + new * issue) / (held + new) if before else price
    right = after - issue
    return {'after': after, 'right': right, 'lose': right * new / held} if right > 0 else {'after': after, 'right': 0.0, 'lose': 0.0}


def _when(r, ref) -> tuple[str, bool]:
    """(the day that matters next, whether it is a warning)."""
    buy, o, s, e = (pd.to_datetime(r[k], errors='coerce') for k in ('last_day_to_buy', 'opens', 'sell_by', 'closes'))
    if pd.notna(e) and e < ref:
        return f'closed {w.day(e)}', False
    if pd.notna(buy) and buy >= ref:
        return f'buy by {w.day(buy)} to get it', False
    if pd.notna(s) and s >= ref:
        return f'sell the right by {w.day(s)}, or apply by {w.day(e)}', pd.notna(o) and o <= ref
    if pd.notna(e):
        return f'apply by {w.day(e)}', True
    if pd.notna(buy):
        return f'last day to buy was {w.day(buy)}', False
    return 'dates not set yet', False


def _file(r) -> str:
    return f'<p class="t"><a href="{esc(filing_link(r["file_url"], r.get("filed_on")))}" target="_blank" rel="noopener">The filing</a></p>' if isinstance(r.get('file_url'), str) and r['file_url'] else ''


def _say(r, name) -> str:
    return esc(str(r[name])[:1].upper() + str(r[name])[1:])


def _right(ctx, r, ref) -> dict | None:
    i, issue, new, held = r['isin'], num(r['price']), num(r['new']), num(r['held'])
    now, buy, rec, e = c.close(ctx, i), *(pd.to_datetime(r[k], errors='coerce') for k in ('last_day_to_buy', 'record_date', 'closes'))
    if pd.notna(e) and e < ref - pd.Timedelta(days=SHUT):
        return None
    stale = now is not None and bool(c.old_price(ctx, i))
    priced = pd.Timestamp(ctx.ref)     # the price is of the last trading day we hold: that day decides whether it still carries the right
    before = priced <= buy if pd.notna(buy) else not (pd.notna(rec) and rec < priced)
    z = worth(now, issue, new, held, before) if not stale else {}
    shut = pd.notna(e) and e < ref
    when, warn = _when(r, ref)
    first, last = pd.to_datetime(r['opens'], errors='coerce'), pd.to_datetime(r['sell_by'], errors='coerce')
    det = []
    if new and held:
        det += [('You are offered', f'{new:,.0f} new for every {held:,.0f} you hold')]
    if num(r['pay_now']):
        det += [('Pay', f'{w.rs(r["pay_now"])} now, the rest of {w.rs(issue)} when the company asks')]
    if z and not shut:
        if z['right'] > 0:
            det += [('Price to expect after', f'About {w.rs(z["after"])}: the new shares come in cheaper')] if before and pd.notna(rec) else []
            det += [('If you do nothing', f'You give up about {w.rs(z["lose"])} on each share you hold')]
            det += [('One right is worth', f'About {w.rs(z["right"])} at today’s price. It can sell for less')]
        else:
            det += [('Worth it?', 'No: the new shares cost more than the market price')]
    det += [('Own it by', f'{w.day(buy)}: the last day to buy and still get the right')] if pd.notna(buy) else []
    det += [('Open', f'{w.day(first)} to {w.day(e)}')] if pd.notna(first) and pd.notna(e) else []
    det += [('Sell the right by', w.day(last))] if pd.notna(last) else []
    det += [('The company raises', w.rupees(r['amount']))] if num(r['amount']) else []
    det += [('Announced', w.day(r['announced_on'], True)), ('Last filing', w.day(r['last_filed_on'], True))]
    det += [('Not known yet', _say(r, 'reason'))] if isinstance(r['reason'], str) and r['reason'] else []
    gap = (issue / now - 1) * 100 if now and issue and not stale else None
    a = (f'Now {w.rs(now)}{c.old_price(ctx, i)}' + (f', the new shares are {w.pct(abs(gap))} {"cheaper" if gap < 0 else "dearer"}' if gap is not None and abs(gap) >= .5 and not shut else '')) if now else ''
    planned = not issue and pd.isna(rec)
    return {'right': w.rs(issue) if issue else w.rupees(r['amount']) if num(r['amount']) else 'no price yet', 'a': a, 'b': when, 'warn': warn, 'det': det, 'rank': 3 if shut else 2 if planned else 0 if pd.notna(first) and first <= ref else 1, 'on': not shut and not planned,
            'open': pd.notna(first) and first <= ref and not shut, 'next': min([d for d in (buy, last, e) if pd.notna(d) and d >= ref], default=pd.Timestamp('2200-01-01')), 'z': z}


NAMED = {'exit': 'exit price', 'counter': 'the buyer’s second price', 'fixed': 'fixed price', 'indicative': 'the buyer’s first price, not final', 'floor': 'lowest allowed, not final'}


def _leave(ctx, r, ref) -> dict | None:
    i, price, kind = r['isin'], num(r['price']), str(r['price_is'] or '')
    o, e, last = (pd.to_datetime(r[k], errors='coerce') for k in ('opens', 'closes', 'last_filed_on'))
    now, state = c.close(ctx, i), r['state']
    if state == 'exit':
        if pd.notna(e) and e < ref:
            return None
        b, det, a = f'sell to the buyer by {w.day(e, True)}', [('If you still hold', f'The buyer pays {w.rs(price) if price else "the exit price"} a share until {w.day(e, True)}'), ('If you do nothing', 'You keep a share no exchange trades')], 'Left the exchange, or about to'
    else:
        if state == 'open' and pd.notna(e) and e < ref:
            state = 'closed'
        gap = (price / now - 1) * 100 if price and now else None
        a = (f'Now {w.rs(now)}{c.old_price(ctx, i)}' + (f', {NAMED[kind]}' if kind in NAMED else '')) if now else NAMED.get(kind, '')
        b = {'failed': 'the offer failed, the share stays', 'succeeded': 'it went through, the share is leaving', 'closed': f'bids closed {w.day(e)}' if pd.notna(e) else 'bids closed', 'open': f'bid by {w.day(e)}', 'dates_set': f'opens {w.day(o)}, closes {w.day(e)}'}.get(state, 'dates not set yet')
        det = [('Price', f'{w.rs(price)}, {NAMED.get(kind, "as filed")}' + (f': {w.pct(abs(gap))} {"above" if gap > 0 else "below"} today’s' if gap is not None and abs(gap) >= .5 else ''))] if price else []
        if state in ('planned', 'dates_set', 'open'):
            det += [('It goes through', 'Only if the owners end up with 90 of every 100 shares'), ('If it does not', 'The share stays listed, and the price can fall back')]
    det += [('If you still hold', 'Once it has left, the buyer must buy at the same price for at least a year')] if state == 'succeeded' else []
    det += [('Last filing', w.day(last, True))]
    det += [('Not known yet', _say(r, 'reason'))] if isinstance(r['reason'], str) and r['reason'] else []
    return {'right': w.rs(price) if price else 'no price yet', 'a': a, 'b': b, 'warn': state == 'open', 'det': det, 'rank': {'open': 0, 'exit': 1, 'dates_set': 2, 'succeeded': 2, 'planned': 3, 'closed': 4, 'failed': 5}.get(state, 6), 'on': state in ('open', 'dates_set', 'exit'),
            'open': state == 'open', 'next': e if pd.notna(e) else pd.Timestamp('2200-01-01'), 'z': {}}


@st.cache_data(ttl=3600, show_spinner=False, max_entries=2)
def rows(_ctx, ref_key: str) -> list[dict]:
    """Every one a holder can still act on or should know of, the nearest day first."""
    ctx, ref = _ctx, looking_from(_ctx)
    x, out = table(), []
    for r in x[x['state'] != 'finished'].to_dict('records'):
        y = (_right if r['kind'] == 'rights' else _leave)(ctx, r, ref)
        if y is None:
            continue
        name, href = c.name(ctx, r['isin'], r['company']), c.href(ctx, r['isin'], r['symbol'])
        href = href if r['state'] != 'exit' or r['isin'] in facts.shared(ctx)['names'] else ''     # no page for a share that has left
        g, f = p.grid(y.pop('det')), _file(r)
        out.append({**y, 'kind': r['kind'], 'isin': r['isin'], 'sym': r['symbol'], 'name': name, 'href': href, 'grid': g, 'file': f, 'det': g + f + (p.btn(href, 'Open ' + name) if href else ''), 'state': r['state']})
    return sorted(out, key=lambda r: (r['rank'], r['next']))


def _list(x: list[dict], n: int) -> str:
    return p.more([p.row(r['name'], r['right'], '', r['a'], r['b'], r['warn'], det=r['det']) for r in x], n)


def section(ctx, key: str) -> str:
    x = rows(ctx, key)
    r, d = [q for q in x if q['kind'] == 'rights'], [q for q in x if q['kind'] == 'delisting']
    live, plans = [q for q in r if q['rank'] != 2], [q for q in r if q['rank'] == 2]
    out = p.h2('Rights issues', RIGHTS)
    out += _list(live, 6) if live else '<p class="t">None has its price or dates set among companies of ₹100 Cr and more.</p>'
    if plans:
        out += f'<details class="row mo"><summary>{w.count(len(plans), "more is", "more are") if live else w.count(len(plans), "is", "are")} planned, no price yet</summary>{_list(plans, 99)}</details>'
    out += p.h2('Leaving the exchange', LEAVING) + (_list(d, 6) if d else '<p class="t">None on now among companies of ₹100 Cr and more.</p>')
    return out + p.note('From the companies’ own filings with BSE and NSE. Sums are at today’s price, before tax and costs. Companies below ₹100 Cr are left out, except those that have left the exchange: they have no market size.')


def block(ctx, isin, key: str) -> str:
    """The company page: a rights issue or a delisting that is on for this company, or nothing."""
    out = ''
    for r in [q for q in rows(ctx, key) if q['isin'] == isin and q['state'] != 'failed']:
        head = ('Rights issue' if r['kind'] == 'rights' else 'Leaving the exchange') + (f' at {r["right"]}' if r['right'].startswith('₹') and r['rank'] != 2 else '')
        why = RIGHTS if r['kind'] == 'rights' else AFTER if r['state'] == 'exit' else LEAVING
        out += p.h2(head, (f'{r["a"]}. ' if r['a'] else '') + f'{r["b"][:1].upper()}{r["b"][1:]}.') + r['grid'] + f'<p class="t">{why}</p>' + r['file']
    return out


DAYS = {'rights': (('last_day_to_buy', 'Last day to buy for the rights issue'), ('opens', 'Rights issue opens'), ('sell_by', 'Last day to sell the right'), ('closes', 'Last day to apply in the rights issue')),
        'delisting': (('opens', 'Bids open to leave the exchange'), ('closes', 'Last day to bid in the offer to leave the exchange'))}


def days(ref, end) -> list[dict]:
    """The calendar's rows."""
    out = []
    for r in table().to_dict('records'):
        if r['state'] == 'finished':
            continue
        for k, said in DAYS[r['kind']] if r['state'] != 'exit' else (('closes', 'Last day to sell to the buyer after leaving the exchange'),):
            d = pd.to_datetime(r[k], errors='coerce')
            if pd.notna(d) and ref <= d <= end:
                out.append({'kind': 'offer', 'date': d, 'isin': r['isin'], 'sym': r['symbol'], 'what': said, 'more': '', 'alt': r['company']})
    return out


def finished(ctx, since, ref) -> list[dict]:
    """Rights issues whose new shares are in, which NSE's list does not have: for the list of new shares against today's price."""
    x, out = table(), []
    x = x[x['state'].eq('finished')]
    for r in x.to_dict('records'):
        d, paid = pd.to_datetime(r['allotted_on'], errors='coerce'), num(r['price'])
        if pd.isna(d) or not since <= d <= ref or not paid:
            continue
        paid *= float(cx.split_since(pd.DataFrame({'isin': [r['isin']], 'd': [d]}), ctx.prices, 'd').iloc[0])
        now, new, held = c.close(ctx, r['isin']), num(r['new']), num(r['held'])     # the two can be missing: a finished issue whose letter of offer we have not read (Shraddha Prime, Nov 2026)
        out.append({'isin': r['isin'], 'sym': r['symbol'], 'company': r['company'], 'paid': paid, 'now': now, 'mv': (now / paid - 1) * 100 if now else None, 'amount': num(r['amount']), 'ratio': f'{new:.0f}:{held:.0f}' if new and held else '', 'date': d})
    return out
