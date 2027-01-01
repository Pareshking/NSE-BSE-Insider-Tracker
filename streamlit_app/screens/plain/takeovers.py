"""Takeover offers on the main pages: the Offers page's section, the company page's block, the dates (insiders_clean/takeovers.py).

Two things a holder must know stand beside every price: the buyer wants only part of the company, so part of a holder's shares may come
back; and the money comes after the offer closes, which can be months away when approvals are needed."""
from __future__ import annotations

import pandas as pd
import streamlit as st
from data import store
from screens import ctx as cx
from screens.ctx import looking_from
from screens.filings_read import filing_link
from screens.plain import common as c
from ui import plain as p

from insiders_clean import plain_words as w
from insiders_clean.takeovers import COLUMNS

num, esc = c.num, p.esc
LIVE = ('open', 'dates_set', 'announced')
CAUTION = 'Anyone who owns the share by the last day can hand it in, even if bought after the announcement. But the buyer usually wants only 26% of the company, so only part of your shares may be taken, and the money comes after the offer closes. Approvals can take months.'


def table() -> pd.DataFrame:
    x = store.table('takeover_offers')
    return x if 'state' in x else pd.DataFrame(columns=COLUMNS)


def _public(isin) -> float | None:
    """Shares not held by the owners, from the newest shareholding filing."""
    s = store.table('shareholding')
    s = s[s['isin'].eq(isin)] if len(s) else s
    if not len(s):
        return None
    r = s.sort_values('quarter_end').iloc[-1]
    tot, pub = num(r.get('total_shares')), num(r.get('public_holding_pct'))
    return tot * pub / 100 if tot and pub else None


def lakh(least, gap) -> tuple[float, float | None] | None:
    """₹1 lakh put in today when everyone hands in, so the fewest shares are taken: (the gain on those taken, in rupees; how far the price of
    the shares that come back can fall, in %, before the gain is gone). Arithmetic on the filed terms, no forecast."""
    if not least or gap is None or gap <= 0:
        return None
    t = least / 100
    return 1e5 * t * gap / 100, t * gap / (1 - t) if t < .995 else None


def _dates(r, ref) -> str:
    a, b = pd.to_datetime(r['opens'], errors='coerce'), pd.to_datetime(r['closes'], errors='coerce')
    firm = str(r['dates_firm']) == 'True'
    if r.get('stage') == 'opening' and not firm:
        return 'its opening notice is out, but we could not read the days: see the filing'
    if pd.isna(a) or pd.isna(b):
        return 'dates not set yet'
    if firm:
        return f'open now, hand in by {w.day(b)}' if a <= ref <= b else f'opens {w.day(a)}, closes {w.day(b)}' if a > ref else f'closed {w.day(b)}'
    if a >= ref:
        return f'planned {w.day(a)} to {w.day(b)}, can move'
    if b >= ref:   # inside the planned days, and no opening notice among the filings: it may be late, or the notice is only in newspapers
        return f'was planned {w.day(a)} to {w.day(b)}, no opening notice found yet: ask your broker'
    return 'its planned dates have passed, new ones not filed'


@st.cache_data(ttl=3600, show_spinner=False, max_entries=2)
def rows(_ctx, ref_key: str) -> list[dict]:
    """Every offer that is on, in the order a holder needs them: open now, then dates set, then announced."""
    ctx, ref = _ctx, looking_from(_ctx)
    x = table()
    x = x[x['state'].isin(LIVE)]
    out = []
    for r in x.to_dict('records'):
        i, closes = r['isin'], pd.to_datetime(r['closes'], errors='coerce')
        firm = str(r['dates_firm']) == 'True'
        if firm and pd.notna(closes) and closes < ref:   # the table is from last night, the page looks from today
            continue
        price, now = num(r['price']), c.close(ctx, i)
        since = pd.to_datetime(r['filed_on'], errors='coerce')
        if price and pd.notna(since):   # a split after the filing: the offer in today's shares
            price *= float(cx.split_since(pd.DataFrame({'isin': [i], 'd': [since]}), ctx.prices, 'd').iloc[0])
        gap = (price / now - 1) * 100 if price and now else None
        shares, pct, pub = num(r['shares']), num(r['pct']), _public(i)
        least = min(1.0, shares / pub) * 100 if shares and pub else None
        name, href = c.name(ctx, i, r['company']), c.href(ctx, i, r['symbol'])
        buyer = r['buyer'] if isinstance(r['buyer'], str) else None
        many = int(num(r['buyers']) or 0)
        who = esc(buyer) + (f' and {many - 1} more' if many > 1 else '') if buyer else (f'{many} buyers, named in the filing' if many > 1 else 'Named in the filing')
        cond, app = str(r['conditional']), str(r['approvals'])
        det = [('The buyer', who)]
        det += [('Wants', f'{w.shares(shares)} shares, {w.pct(pct)} of the company')] if shares and pct else []
        det += [('If everyone sells to it', 'All your shares are taken' if least >= 99.5 else f'About {least:.0f} of every 100 you hand in are taken')] if least else []
        sum_ = lakh(least, gap) if not c.old_price(ctx, i) else None
        if sum_:
            det += [('₹1 lakh put in today', f'If everyone hands in, the shares taken gain about ₹{w.inr(round(sum_[0], -2))}' + (f'. The ones you get back can fall about {min(sum_[1], 100):.0f}% before that gain is gone' if sum_[1] else ''))]
        det += [('Hand in', (lambda s: s[:1].upper() + s[1:])(_dates(r, ref)))]
        det += [('Approvals', 'Needed before the money is paid' if app == 'True' else 'Not needed, the filing says')] if app in ('True', 'False') else []
        det += [('Could be dropped', 'Yes, if too few shares are handed in')] if cond == 'True' else []
        det += [('Announced', w.day(r['announced_on'], True))] if pd.notna(pd.to_datetime(r['announced_on'], errors='coerce')) else []
        det += [('Last filing', w.day(r['last_filed_on'], True))]
        det += [('Not read', esc(str(r['reason'])[:1].upper() + str(r['reason'])[1:]))] if isinstance(r['reason'], str) and r['reason'] else []
        file = f'<p class="t"><a href="{esc(filing_link(r["file_url"], r.get("filed_on")))}" target="_blank" rel="noopener">The filing</a></p>' if isinstance(r.get('file_url'), str) else ''
        a = (f'Now {w.rs(now)}{c.old_price(ctx, i)}' + (f', the offer is {w.pct(abs(gap))} {"higher" if gap > 0 else "lower"}' if gap is not None and abs(gap) >= .5 else '')) if now else ''
        out.append({'isin': i, 'sym': r['symbol'], 'name': name, 'href': href, 'right': w.rs(price) if price else 'price not read', 'a': a, 'b': _dates(r, ref), 'state': r['state'], 'gap': gap, 'price': price, 'now': now, 'least': least, 'closes': closes,
                    'firm': firm, 'opens': pd.to_datetime(r['opens'], errors='coerce'), 'grid': p.grid(det), 'det': p.grid(det) + file + (p.btn(href, 'Open ' + name) if href else ''), 'file': file, 'Company': r['company']})
    rank = {'open': 0, 'dates_set': 1, 'announced': 2}
    for r in out:   # the table's state is of last night
        if r['firm']:
            r['state'] = 'open' if r['opens'] <= ref else 'dates_set'
    return sorted(out, key=lambda r: (rank[r['state']], -(r['gap'] if r['gap'] is not None else -999)))


def section(ctx, key: str) -> str:
    x = rows(ctx, key)
    if not x:
        return p.h2('Takeover offers') + '<p class="t">None on now among companies of ₹100 Cr and more.</p>'
    quiet = int(table()['state'].eq('quiet').sum())
    up = sum(r['gap'] is not None and r['gap'] > 0 for r in x)
    line = lambda r: p.row(r['name'], r['right'], '', r['a'], r['b'], False, det=r['det'])  # noqa: E731
    return p.h2('Takeover offers', f'{w.count(len(x), "is", "are")} on. {w.count(up, "pays", "pay")} more than today’s price. '.replace('No pay', 'None pays') + CAUTION) + p.more([line(r) for r in x], 8) \
        + p.note('From the documents filed with NSE, BSE and SEBI, from the day each offer is announced. Planned dates often move. Companies below ₹100 Cr are left out.' + (f' {w.count(quiet, "offer has", "offers have")} gone quiet: the planned dates passed over four months ago and nothing was filed since.' if quiet else ''))


def block(ctx, isin, key: str) -> str:
    """The company page: an offer that is on for this company, or nothing."""
    x = [r for r in rows(ctx, key) if r['isin'] == isin]
    if not x:
        return ''
    r = x[0]
    return p.h2(f'Takeover offer at {r["right"]}' if r['price'] else 'Takeover offer', (f'{r["a"]}. ' if r['a'] else '') + f'{r["b"][:1].upper()}{r["b"][1:]}.') + r['grid'] + f'<p class="t">{CAUTION}</p>' + r['file']
