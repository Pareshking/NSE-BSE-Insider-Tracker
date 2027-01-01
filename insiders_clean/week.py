"""This week: which companies are worth a look and which to be careful with, by fixed rules (owner, 27 Dec 2026, approving the design of
that day: "even 1 name is good if it's strong signal", "we need only good ideas not 20 ideas daily").

Six plain questions are asked of every company whose owners, directors or officers put net money in, each answered from filings
(CHECKS): 2 strong, 1 partly, 0 weak, None not known (never counted as good or bad).

  size    share of the company bought in WINDOW days            strong at SIZE_STRONG%, partly at SIZE_PARTLY%
  who     owners or their companies strong; a director or officer partly
  others  mutual funds' last month-end and foreign holders' last quarter: strong when one clearly added and the other did not cut
  price   today's price against what they paid                  strong up to PRICE_STRONG% above, partly to PRICE_PARTLY%
  biz     sales and profit against a year ago                   strong when both grew and profit has not fallen two quarters running
  sell    Rs 1 lakh against a normal day's trading              strong under SELL_STRONG% of it, partly under SELL_PARTLY%

A company is worth a look when nothing in STOPS holds, it is worth cards.BUY_MIN_MCAP (Rs 500 Cr) or more, and its points reach LOOK_MIN.
The one the page opens with also needs a known business and no pledge filing we have not read. No company reaching it is said as such.

These are reasons to read, not a forecast: the rule for picking has not been measured, and the page says so. Pure functions over plain
dicts; the site (screens/facts.py) fills the facts.
"""
from __future__ import annotations

import math

CHECKS = (('size', 'Size of bet'), ('who', 'Who bought'), ('others', 'Other buyers'), ('price', 'Price vs theirs'), ('biz', 'Business'), ('sell', 'Easy to sell'))
WORDS = {2: 'Strong', 1: 'Partly', 0: 'Weak', None: 'Not known'}
WINDOW = 30            # days of insider filings a company's buying is added up over
FRESH = 7              # ... of which at least one buy made public in the last FRESH days
SIZE_STRONG, SIZE_PARTLY = 0.5, 0.1
PRICE_STRONG, PRICE_PARTLY = 20.0, 35.0     # 3 and 15 until 28 Dec 2026 (owner: a strong signal may already have had a good run)
SELL_STRONG, SELL_PARTLY = 1.0, 5.0     # Rs 1 lakh as % of an average day's trading
FUND_MIN_CR = 1.0      # funds' net in the month under this is no move
FPI_MIN_PTS = 0.2      # foreign holders' change in the quarter under this is no move
LOOK_MIN = 8           # points of 12
MAX_LOOK, MAX_WEAK, MAX_CARE = 4, 6, 9
THIN_MARGIN = 3.0      # keeps under Rs 3 of every Rs 100 sold: listed with the weaker cases
PLEDGE_HIGH, PLEDGE_COMPANY = 50.0, 10.0     # as cards.PLEDGE_AVOID, cards.PLEDGED_COMPANY_MIN
MIN_MCAP = 500e7
LOCK_MIN_PCT, LOCK_DAYS = 10.0, 30       # shares coming free: % of the company, within so many days
NEW_PLEDGE_PCT, NEW_PLEDGE_DAYS = 10.0, 30
BELOW_DEAL_PCT, DEAL_DAYS = -20.0, 21    # price now against a large deal's price

RULE = (f'<b>Size of bet:</b> strong at {SIZE_STRONG}% of the company or more, partly from {SIZE_PARTLY}%. <b>Who bought:</b> strong when owners or their '
        'companies bought on the market, partly for a director or officer. <b>Other buyers:</b> strong when mutual funds or foreign investors clearly '
        f'added and the other did not cut. <b>Price vs theirs:</b> strong when you pay at most {PRICE_STRONG:.0f}% more than they did, partly up to {PRICE_PARTLY:.0f}%. <b>Business:</b> strong '
        'when sales and profit both grew on a year ago and profit has not fallen two quarters running. <b>Easy to sell:</b> strong when ₹1 lakh is under '
        f'{SELL_STRONG:.0f}% of a normal day’s trading.')


def num(v) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(x) or math.isinf(x) else x


def _others(f: dict) -> int | None:
    funds, fpi = f.get('funds'), num(f.get('fpi_pts'))
    if funds is None and fpi is None:
        return None if f.get('funds_known') is False else 0
    m = 0
    if funds:
        net, up, dn = num(funds.get('net_cr')) or 0.0, funds.get('adding') or 0, funds.get('cutting') or 0
        m = 1 if net >= FUND_MIN_CR and up > dn else -1 if net <= -FUND_MIN_CR and dn > up else 0
    g = 0 if fpi is None else 1 if fpi >= FPI_MIN_PTS else -1 if fpi <= -FPI_MIN_PTS else 0
    if max(m, g) == 1:
        return 2 if min(m, g) >= 0 else 1
    if min(m, g) == -1:
        return 0
    return 1 if funds and (funds.get('holding') or 0) else 0


def _biz(f: dict) -> int | None:
    s, p = num(f.get('sales_yoy')), num(f.get('profit_yoy'))
    if s is None or (p is None and not f.get('loss')):
        return None
    up = (s > 0) + (p is not None and p > 0)
    return 1 if up == 2 and (f.get('profit_falls') or 0) >= 2 else up


def checks(f: dict) -> dict:
    pct, move, adv = num(f.get('pct')), num(f.get('move')), num(f.get('adv'))
    share = 1e5 / adv * 100 if adv and adv > 0 else None
    return {'size': None if pct is None else 2 if pct >= SIZE_STRONG else 1 if pct >= SIZE_PARTLY else 0,
            'who': 2 if f.get('owner') else 1 if f.get('officer') else 0,
            'others': _others(f),
            # after a sharp fall "cheaper than they paid" is not a plus until the fall is explained
            'price': None if move is None or f.get('fell') else 2 if move <= PRICE_STRONG else 1 if move <= PRICE_PARTLY else 0,
            'biz': _biz(f),
            'sell': None if share is None else 1 if share <= SELL_STRONG and f.get('band') else 2 if share <= SELL_STRONG else 1 if share <= SELL_PARTLY else 0}


def points(c: dict) -> int:
    return sum(v for v in c.values() if v is not None)


def stops(f: dict) -> list[str]:
    """What keeps a company off the "worth a look" list however large the buy, as short phrases."""
    out = []
    pl, co = num(f.get('pledge')), num(f.get('pledged_company'))
    if pl is not None and co is not None and pl >= PLEDGE_HIGH and co >= PLEDGE_COMPANY:
        out.append(f'{pl:.0f}% of the owners’ shares are pledged')
    if f.get('round_trip'):
        out.append('the owners and one client keep buying from and selling to each other')
    if f.get('net_seller'):
        out.append('the same owners sold more than this in the 90 days before')
    if f.get('fell'):
        out.append(f'the price fell {abs(f["fell"][0]):.0f}% within a week')
    if f.get('watch_list'):
        out.append(f'on the exchange’s {f["watch_list"]} list')
    if f.get('trustee') or f.get('family'):
        out.append('the shares came from a lender or the owner’s own family, so nobody new put money in')
    return out


def judge(f: dict) -> dict:
    """The facts with `checks`, `points`, `stops`, `weak` (why it is only a weaker case) and `place`: look, weak, careful or none."""
    c, s = checks(f), stops(f)
    p, weak = points(c), []
    m = num(f.get('mcap'))
    if m is None or m < MIN_MCAP:
        weak.append('worth under ₹500 Cr' if m else 'company size not known')
    mg = num(f.get('margin'))
    if mg is not None and mg < THIN_MARGIN:
        weak.append('it is losing money' if mg < 0 else f'it keeps under ₹{math.floor(mg) + 1} of every ₹100 sold')
    if c['biz'] == 0:
        weak.append('sales fell and it makes a loss' if f.get('loss') and (num(f.get('profit_yoy')) is None or num(f.get('profit_yoy')) >= 0) else 'sales and profit both fell on a year ago')
    if c['price'] == 0:
        weak.append(f'you now pay {num(f.get("move")):.0f}% more than they did')
    if c['size'] == 0:
        weak.append('the bet is tiny for the company')
    if p < LOOK_MIN and not weak:
        weak.append(f'too little is strong ({p} of 12 points)')
    return {**f, 'checks': c, 'points': p, 'stops': s, 'weak': weak, 'place': 'careful' if s else 'weak' if weak else 'look'}


def pick(facts: list[dict]) -> dict:
    """{'first': the one to open with or None, 'look': the others, 'weak', 'stopped'}: strongest first (points, then share of the
    company). `first` needs a known business and no pledge filing we have not read."""
    j = sorted((judge(f) for f in facts), key=lambda x: (-x['points'], -(num(x.get('pct')) or 0)))
    look = [x for x in j if x['place'] == 'look']
    first = next((x for x in look if x['checks']['biz'] is not None and not x.get('unread')), None)
    rest = [x for x in look if x is not first][:MAX_LOOK - 1]
    over = [dict(x, weak=[f'{x["points"]} of 12 points, below the ones above']) for x in look if x is not first and not any(x is r for r in rest)]
    weak = over + [x for x in j if x['place'] == 'weak']
    return {'first': first, 'look': rest, 'weak': weak[:MAX_WEAK], 'weak_all': len(weak), 'stopped': [x for x in j if x['place'] == 'careful'],
            'counted': len(j)}


def careful(stopped: list[dict], locks: list[dict], pledges: list[dict], below: list[dict], n: int = MAX_CARE) -> list[dict]:
    """One row a company to be careful with, worst first: {'isin', 'name', 'symbol', 'kind', 'big', 'share' (of 100, for the bar), 'text', 'check'}.
    `locks`: shares coming free (share of the company, day); `pledges`: new pledges (share of the company, lender, day); `below`: price
    now against a large deal. A company in several lists is one row with the worst first and the others added to its text."""
    rows = []
    for x in locks:
        s = num(x.get('pct'))
        if s is not None and s >= LOCK_MIN_PCT and not x.get('owners'):   # an owner's own old holding is no new supply (HDFC Life)
            rows.append({**x, 'kind': 'lock', 'big': f'{s:.0f}%', 'share': s, 'weight': s, 'text': f'of the company can be sold from {x["when"]}.',
                         'check': 'Who holds the shares that come free: owners, lenders or outsiders?'})
    for x in stopped:
        pl, co = num(x.get('pledge')), num(x.get('pledged_company'))
        # the reason already in large type is not said again
        def said(skip: str = '\0') -> str:
            rest = '; '.join(s for s in x['stops'] if skip not in s)
            return f'Owners or officers bought {x["money"]} in {WINDOW} days' + (f', but {rest}.' if rest else '.')
        if pl is not None and co is not None and pl >= PLEDGE_HIGH and co >= PLEDGE_COMPANY:
            rows.append({**x, 'kind': 'pledged', 'big': f'{pl:.0f}%', 'share': pl, 'weight': 30 + co, 'text': f'of the owners’ shares are pledged. {said("pledged")}',
                         'check': 'What was the pledged money used for, and is this buying paid for with it?'})
        elif x.get('fell'):
            f = abs(x['fell'][0])
            rows.append({**x, 'kind': 'fell', 'big': f'{f:.0f}% fall', 'share': f, 'weight': 20 + f, 'text': f'within a week. {said("price fell")}', 'check': 'Why it fell. Our files give no reason.'})
        else:
            rows.append({**x, 'kind': 'doubt', 'big': 'Doubtful buy', 'share': None, 'weight': 20 + min(20, 4 * (num(x.get('pct')) or 0)), 'text': said(),
                         'check': 'Who really gained shares over the last six months?'})
    for x in pledges:
        s = num(x.get('pct'))
        if s is not None and s >= NEW_PLEDGE_PCT:
            rows.append({**x, 'kind': 'new_pledge', 'big': f'{s:.0f}%', 'share': s, 'weight': 15 + s, 'text': f'of the company was newly pledged by {x["when"]}'
                         + (f', to {x["lender"]}.' if x.get('lender') else '.'), 'check': 'What the money was for, and at what price the lender can sell.'})
    for x in below:
        d = num(x.get('drop'))
        if d is not None and d <= BELOW_DEAL_PCT:
            rows.append({**x, 'kind': 'below', 'big': f'{-d:.0f}% fall', 'share': -d, 'weight': 5 - d, 'text': f'since a large deal on {x["when"]} at {x["paid"]}; now {x["now"]}.',
                         'check': 'Who sold after that deal, and whether bad news came with it.'})
    rows.sort(key=lambda r: -r['weight'])
    out: dict = {}
    for r in rows:
        k = r['isin']
        if k in out:
            if r['kind'] not in out[k]['kinds']:
                out[k]['text'] += f' Also: {r["big"]} {r["text"]}'
                out[k]['kinds'].append(r['kind'])
        else:
            out[k] = {**r, 'kinds': [r['kind']]}
    return list(out.values())[:n]
