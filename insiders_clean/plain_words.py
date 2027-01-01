"""The site's plain sentences (design of 27 Dec 2026: "simple words, one thought a line"). Money, prices and shares with only the
figures that matter, and what one company's facts say: the summary, what can go wrong, what is good, what to check, one line for the
home page and for My stocks. Every sentence is built from a figure in the facts (screens/facts.py); a figure we lack is said to be
missing, never left to look like a zero. Pure functions, no Streamlit; text only, no HTML."""
from __future__ import annotations

import re

import pandas as pd

from .week import CHECKS, FPI_MIN_PTS, FUND_MIN_CR, PLEDGE_COMPANY, PLEDGE_HIGH, THIN_MARGIN, WINDOW, num

NUMBERS = 'No One Two Three Four Five Six Seven Eight Nine Ten'.split()


# ---- figures ---------------------------------------------------------------------------------------------------------------

def inr(v) -> str:
    """1,23,456: the Indian grouping."""
    n = int(round(abs(v)))
    s = str(n)
    h, t = s[:-3], s[-3:]
    while len(h) > 2:
        t = h[-2:] + ',' + t
        h = h[:-2]
    return ('–' if v < 0 and n else '') + (h + ',' if h else '') + t


def cr(v_cr) -> str:
    """Rs crore as the reader says it: ₹1,230 Cr, ₹46.3 Cr, ₹42 lakh. No sign: the words around it say bought or sold."""
    v = num(v_cr)
    if v is None:
        return 'not known'
    v = abs(v)
    if v >= 99.95:
        return f'₹{inr(v)} Cr'
    if v >= 0.995:
        return f'₹{v:.1f}'.replace('.0', '') + ' Cr'
    if v >= 0.01:
        return f'₹{v * 100:.0f} lakh'
    return f'₹{inr(v * 1e7)}'


def rupees(v) -> str:
    x = num(v)
    return 'not known' if x is None else cr(x / 1e7)


def rs(v) -> str:
    """A price: ₹2,892, ₹57.57."""
    x = num(v)
    return 'no price' if x is None else f'₹{inr(x)}' if x >= 100 else f'₹{x:.2f}'


def pct(v) -> str:
    """A share of a company: under 0.1%, 0.15%, 1.4%, 40%."""
    x = num(v)
    if x is None:
        return 'not known'
    x = abs(x)
    return 'under 0.1%' if x < 0.095 else f'{x:.2f}%' if x < 0.295 else f'{x:.1f}%' if x < 9.95 else f'{x:.0f}%'


def chg(v) -> str:
    """A price against another: 12% higher, 3% lower, about the same."""
    x = num(v)
    return 'not known' if x is None else 'about the same' if abs(x) < 1 else f'{abs(x):.0f}% ' + ('higher' if x > 0 else 'lower')


def signed(v, unit: str = '%') -> str:
    x = num(v)
    return 'not known' if x is None else ('+' if x > 0 else '–' if x < 0 else '') + f'{abs(x):.0f}{unit}'


def shares(v) -> str:
    x = num(v)
    if x is None:
        return 'not known'
    a = abs(x)
    f = lambda y: f'{y:.1f}'.replace('.0', '')  # noqa: E731
    return f'{f(a / 1e7)} crore' if a >= 1e7 else f'{f(a / 1e5)} lakh' if a >= 1e5 else inr(a)


def day(v, year: bool = False) -> str:
    d = pd.to_datetime(v, errors='coerce')
    return '' if pd.isna(d) else f'{d.day} {d:%b}' + (f' {d.year}' if year else '')


def span(a, b) -> str:
    a, b = pd.to_datetime(a, errors='coerce'), pd.to_datetime(b, errors='coerce')
    if pd.isna(b):
        return ''
    if pd.isna(a) or a.normalize() == b.normalize():
        return day(b)
    return f'{a.day} to {day(b)}' if (a.month, a.year) == (b.month, b.year) else f'{day(a)} to {day(b)}'


def count(n: int, one: str, many: str | None = None) -> str:
    """'Three owner companies', 'One holder', '14 funds': at the start of a sentence."""
    n = int(n)
    w = NUMBERS[n] if 0 <= n <= 10 else f'{n:,}'
    return f'{w} {one if n == 1 else many or one + "s"}'


def low(s: str) -> str:
    return s[:1].lower() + s[1:]


def sector(s: str) -> str:
    """A sector's name inside a sentence: 'Financial Services' as 'financial services', FMCG as it is."""
    return ' '.join(x if x.isupper() else x.lower() for x in str(s).split())


def cap(s: str) -> str:
    return s[:1].upper() + s[1:]


KEEP = {'LLP', 'HUF', 'SBI', 'LIC', 'HDFC', 'ICICI', 'UTI', 'DSP', 'BNP', 'JM', 'ITI', 'NPS', 'UBS', 'LVF', 'II', 'III', 'IV', 'VI', 'VII', 'FPI', 'ODI', 'AIF', 'PMS',
        'HSBC', 'PGIM', 'IDFC', 'IIFL', 'USA', 'UK', 'UAE', 'GQG', 'BOFA', 'IFC', 'IDBI', 'NTPC', 'ONGC', 'REC', 'IRFC'}


# a company's registration number (U65923MH2010PTC202488) or a tax number (five letters, four figures, a letter) typed into the name's own box
NUMBER_IN_NAME = re.compile(r'(?i)[\s,(:-]*(?:\b(?:cin|pan)\b[\s:.-]*(?:no\b[\s:.-]*)?)?\b(?:[LU]\d{5}[A-Z]{2}\d{4}[A-Z]{3}\d{6}|[A-Z]{5}\d{4}[A-Z])\b\s*\)?')


def person(name, n: int = 44) -> str:
    """A name as filed, without a registration or tax number typed after it, out of capitals and with Limited shortened."""
    s = re.sub(r'(?i)\bprivate(?=(ltd|limited)\b)', 'Private ', ' '.join(NUMBER_IN_NAME.sub(' ', str(name or '')).split()))
    if s.isupper() or s.islower():
        s = ' '.join(w if w.strip('.,()').upper() in KEEP and w.isupper() else w.title() for w in s.split())
    for a, b in (('Private Limited', 'Pvt Ltd'), ('Private Ltd', 'Pvt Ltd'), ('Pvt. Ltd.', 'Pvt Ltd'), ('Limited', 'Ltd')):
        s = s.replace(a, b)
    return s if len(s) <= n else s[:n - 1].rstrip() + '…'


def lender(name) -> str:
    """Who holds the pledge: 'CTL Trusteeship Limited Lender - Poonawalla Fincorp Limited' is 'CTL Trusteeship Ltd for Poonawalla Fincorp Ltd'."""
    if str(name or '').strip().lower() == 'not named':
        return 'Lender not named in the filing'
    if re.search(r'(?i)\b(are|is|was|were|have|has) (been )?pledged\b', str(name or '')):
        return 'Lender not named clearly in the filing'
    a, sep, b = re.sub(r'\s*[-,(]*\s*\blenders?\b\s*[-:)]+\s*', '\0', ' '.join(str(name or '').split()), count=1, flags=re.I).partition('\0')
    return f'{person(a)} for {person(b)}' if sep and a and b else person(a or b, 60)


# ---- what one company's facts say -------------------------------------------------------------------------------------------

def bought(f: dict) -> str:
    """'Three owner companies bought ₹55 Cr, last on 18 Dec': the buying of the last WINDOW days; '' when there was none."""
    return f'{f["who"]} bought {f["money"]}' + (f', last on {day(f["last"])}' if f.get('last') is not None else '') if f.get('money') else ''


def funds_said(f: dict) -> str:
    x = f.get('funds')
    if not x:
        return ''
    net, m = num(x.get('net_cr')) or 0.0, f.get('funds_month', '')
    if abs(net) < FUND_MIN_CR:
        return f'{count(x.get("holding") or 0, "fund house")} hold{"s" if x.get("holding") == 1 else ""} it. Little changed in {m}.' if x.get('holding') else ''
    a, c = x.get('adding') or 0, x.get('cutting') or 0
    n = lambda k: 'none' if not k else (NUMBERS[k].lower() if k <= 10 else str(k))  # noqa: E731
    return f'{"Bought" if net > 0 else "Sold"} {cr(net)} net in {m}: {n(a)} {"house" if a == 1 else "houses"} added, {n(c)} cut.'.replace('none houses', 'no house')


def business(f: dict) -> str:
    s, p = num(f.get('sales_yoy')), num(f.get('profit_yoy'))
    if s is None:
        return ''
    a = f'Sales {"up" if s >= 0 else "down"} {abs(s):.0f}%'
    if p is None:
        return f'{a} on a year ago' + (', and it makes a loss.' if f.get('loss') else '.')
    return f'{a}, profit {"up" if p >= 0 else "down"} {abs(p):.0f}% on a year ago.'


def years(f: dict) -> float | None:
    """The price in years of profit: the company's worth over its last four quarters' profit; None at a loss."""
    m, p = num(f.get('mcap')), num(f.get('profit_year'))
    return m / p if m and p and p > 0 else None


def gov_said(f: dict) -> str:
    g = f['gov_sold']
    return f'The Government sold {rupees(g["value"])} of its shares' + (f', {pct(g["pct"])} of the company' if num(g.get('pct')) else '') + f', in an offer for sale filed on {day(g["day"])}.'


def owner_said(f: dict) -> str:
    """An owner's sale that only the large deals, or the depositories, show: no insider filing repeats it."""
    o = f['owner_sold']
    if o.get('sure') is False:
        return (f'The depositories’ record shows an owner selling {pct(o["pct"])} of the company on the market, last on {day(o["day"])}. '
                'Whether it left the owners is not known until the next quarter’s filing.')
    much = f'{rupees(o["value"])} of shares, {pct(o["pct"])} of the company,' if num(o.get('value')) else f'{pct(o["pct"])} of the company'
    return f'{"An owner" if len(o.get("names") or []) < 2 else "Owners"} sold {much} {"in large deals" if num(o.get("value")) else "on the market"} in 12 months, last on {day(o["day"])}.'


def owner_sold_more(f: dict) -> bool:
    """Whether that sale is larger than what the insider filings add up to, either way."""
    o = f.get('owner_sold')
    return bool(o) and (not num(o.get('value')) or o['value'] > max(abs(num(f.get('year_net')) or 0), num(f.get('money_sold')) or 0))


def just_filed_said(f: dict) -> str:
    """A filing read the same day that the exchanges' own lists do not hold yet, so no sentence says nobody traded while the Insiders page shows it."""
    x = f.get('just_filed')
    if not x:
        return ''
    return f'A filing of {day(x["day"])} says an owner {"bought" if x["side"] == "BUY" else "sold"}' + (f' {pct(x["pct"])} of the company' if num(x.get('pct')) else ' shares') + '. The exchanges’ own insider list does not show it yet.' + (' It is a scanned letter: check the figure against the filing.' if x.get('scan') else '')


def sold_lately(f: dict) -> str:
    """What owners sold in the last WINDOW days that the insider filings do not show: in large deals, at the depositories, or the Government."""
    ref = pd.Timestamp(f['ref']) if f.get('ref') is not None else None
    fresh = lambda d: ref is not None and d is not None and not pd.isna(d) and (ref - pd.Timestamp(d)).days < WINDOW  # noqa: E731
    o, g = f.get('owner_sold'), f.get('gov_sold')
    if o and fresh(o.get('day')) and owner_sold_more(f):
        return owner_said(f)
    return gov_said(f) if g and fresh(g.get('day')) else ''


def say(f: dict) -> str:
    """The two or three sentences under the name."""
    out = []
    if f.get('fell'):
        out.append(f'The price fell {abs(f["fell"][0]):.0f}% within a week, to {day(f["fell"][1])}.')
    if bought(f):
        out.append(bought(f) + '.' + ('' if num(f.get('pct')) is None else f' That is {pct(f["pct"])} of the company.'))
    elif owner_sold_more(f):
        out.append(owner_said(f))
    elif num(f.get('money_sold')):
        out.append(f'{f.get("who_sold") or "Owners"} sold {rupees(f["money_sold"])} on the market in {WINDOW} days, last on {day(f.get("last_sold"))}.')
    elif num(f.get('year_net')):
        v = f['year_net']
        out.append(f'Owners and officers {"bought" if v > 0 else "sold"} {rupees(v)} net on the market in 12 months, none of it in the last {WINDOW} days.')
    elif f.get('gov_sold'):
        out.append(gov_said(f) + ' No other owner, director or senior officer has traded on the market in 12 months.')
    else:
        out.append(just_filed_said(f) or 'No owner, director or senior officer has bought or sold on the market in 12 months.')
    if bought(f) and owner_sold_more(f):
        out.append('But ' + low(owner_said(f)))
    elif f.get('round_trip'):
        out.append('But the owners and one client keep buying from and selling to each other.')
    elif f.get('net_seller'):
        out.append(f'But the same people sold {rupees(f.get("before_sold"))} in the 90 days before.')
    elif f.get('unread'):
        out.append(f'One pledge filing, of {day(f["unread"])}, is on BSE and we have not read it.')
    elif (num(f.get('pledge')) or 0) >= PLEDGE_HIGH:
        out.append(f'{f["pledge"]:.0f}% of the owners’ shares are pledged.')
    elif business(f) and len(out) < 3:
        out.append(business(f))
    return ' '.join(out)


def bad(f: dict) -> list[tuple[str, str]]:
    """What can go wrong, worst first: (word, sentence)."""
    o = []
    if f.get('fell'):
        o.append(('The fall', f'{abs(f["fell"][0]):.0f}% within a week, to {day(f["fell"][1])}. Our files give no reason. Do not buy until you know why.'))
    pl, co = num(f.get('pledge')), num(f.get('pledged_company'))
    if pl and pl >= 1:
        was, at = num(f.get('pledge_was')), f.get('pledge_day')
        o.append(('Pledged', f'{pl:.0f}% of the owners’ shares' + (f', {pct(co)} of the company' if co else '') + ', as security for loans. If the price falls, the lender can sell them.'
                  + (f' It was {was:.0f}% at the last quarter end; the change was filed on {day(at)}.' if was is not None and at is not None and abs(pl - was) >= 1 else '')))
    if num(f.get('pledged_buy')):
        o.append(('Bought, then pledged', f'{shares(f["pledged_buy"])} of the shares they bought were pledged to a lender within a month. The money may be borrowed.'))
    if num(f.get('tied')):
        o.append(('Tied up', f'{f["tied"]:.0f}% of the owners’ shares are under some agreement or charge, says ' + ('the shareholding filing. It does not call it a pledge or say why.' if f.get('tied_day') is None else f'a filing on BSE of {day(f["tied_day"])}. It may be a pledge.')))
    if f.get('round_trip'):
        o.append(('Same two sides', f'The owners and {person(f["round_trip"])} have bought from and sold to each other since {day(f.get("since"))}.'))
    if f.get('net_seller'):
        o.append(('Sold before', f'The same people sold {rupees(f.get("before_sold"))} in the 90 days before this buying.'))
    elif num(f.get('before_sold')):
        o.append(('Sold before', f'The same people also sold {rupees(f["before_sold"])} in the 90 days before.'))
    if num(f.get('money_sold')) and (num(f.get('pct_sold')) or 0) >= 0.1:
        o.append(('Owners sold', f'{f.get("who_sold") or "Owners"} sold {rupees(f["money_sold"])}, {pct(f["pct_sold"])} of the company, in {WINDOW} days.'))
    if f.get('owner_sold'):
        o.append(('Owner sold', owner_said(f)))
    if f.get('gov_sold'):
        o.append(('Owner sold', gov_said(f) + ' It is raising money, not judging the company, but more can follow.'))
    if f.get('unread'):
        o.append(('Unread filing', f'A filing of the kind used for pledges reached BSE on {day(f["unread"])}. We have not read it. If shares were pledged to pay for the buying, the signal is much weaker.'))
    for x in (f.get('locks') or [])[:2]:
        o.append(('Coming free', f'{pct(x["pct"])} of the company can be sold from {day(x["day"])}.' + (' These are the owners’ own shares, so a sale is less likely.' if x.get('owners') else '') if num(x.get('pct')) else f'Locked shares can be sold from {day(x["day"])}. How many is not filed.'))
    if f.get('watch_list'):
        o.append(('Watch list', f'On the exchange’s {f["watch_list"]} list, kept for shares it is worried about.'))
    if f.get('band'):
        o.append(('Trapped', f'The price can move only {f["band"]} a day. On a bad day you may not find a buyer.'))
    mg = num(f.get('margin'))
    if num(f.get('sales_yoy')) is not None and f['sales_yoy'] < 0:
        o.append(('Sales', f'Down {abs(f["sales_yoy"]):.0f}% on a year ago.'))
    if num(f.get('profit_yoy')) is not None and f['profit_yoy'] < 0:
        o.append(('Profit', f'Down {abs(f["profit_yoy"]):.0f}% on a year ago.'))
    elif (f.get('profit_falls') or 0) >= 2 and len(f.get('profits') or []) >= 3:
        o.append(('Profit', ', then '.join(cr(x / 1e7) if x >= 0 else f'a loss of {cr(x / 1e7)}' for x in f['profits'][-3:]) + '. It has fallen two quarters running.'))
    if mg is not None and mg < 0:
        o.append(('Loss', f'It lost money in {f.get("quarter", "the last quarter")}.'))
    elif mg is not None and mg < THIN_MARGIN + 0.5:
        o.append(('Thin profit', f'It keeps ₹{mg:.1f} of every ₹100 sold. A small bad surprise removes much of it.'))
    y = years(f)
    if y and y >= 30:
        o.append(('Price', f'About {y:.0f} years of profit. If growth slows, it can fall a long way.' if y < 500 else 'Hundreds of years of its present profit.'))
    elif num(f.get('shares_apart')):
        o.append(('Price', f'We cannot say how dear it is: its profit is spread over {f["shares_apart"]:.0f} times the shares we count.'))
    if num(f.get('move')) is not None and f['move'] > 3:
        o.append(('Dearer now', f'You pay {f["move"]:.0f}% more than they did.'))
    if num(f.get('pct')) is not None and f['pct'] < 0.3:
        o.append(('Size of bet', f'{f["money"]} is only {pct(f["pct"])} of the company.'))
    x = f.get('funds') or {}
    if (num(x.get('net_cr')) or 0) <= -FUND_MIN_CR:
        o.append(('Funds', funds_said(f)))
    if num(f.get('fpi_pts')) is not None and f['fpi_pts'] <= -FPI_MIN_PTS:
        o.append(('Foreign funds', f'Went from {f["fpi_before"]:.1f}% to {f["fpi_now"]:.1f}% of the company in the last quarter filed.'))
    if num(f.get('sold_deals')) and (num(f.get('sold_deals_pct')) or 0) >= 1 and not num(f.get('net_deals_pos')):
        o.append(('Big sellers', f'Others sold {rupees(f["sold_deals"])}, {pct(f["sold_deals_pct"])} of the company, in large deals in 90 days.'))
    if f.get('cheap'):
        o.append(('Cheap shares', f['cheap']))
    if num(f.get('off_high')) is not None and f['off_high'] <= -20 and not f.get('fell'):
        o.append(('Below its high', f'{abs(f["off_high"]):.0f}% below its highest price in a year.'))
    if f.get('results_unread'):
        o.append(('Results', f'Filed only with BSE, on {day(f["results_unread"])}. We have not read them.'))
    elif f.get('split_off') is not None:
        o.append(('Business', f'A part of the company became a separate one on {day(f["split_off"])}, so last year’s sales are not comparable.'))
    elif num(f.get('sales_yoy')) is None:
        o.append(('Business', 'We cannot say if sales are growing: no quarter of a year ago in our data.'))
    if f.get('months') and f['months'] < 11:
        o.append(('Short history', f'Our prices cover only {f["months"]} month{"s" if f["months"] != 1 else ""}.'))
    if (f.get('late') or 0) >= 1:
        o.append(('Late filings', (NUMBERS[f['late']] if f['late'] <= 10 else str(f['late'])) + f' late filing{"s" if f["late"] > 1 else ""} in 12 months.'))
    share = 1e5 / f['adv'] * 100 if num(f.get('adv')) and f['adv'] > 0 else None
    if share is not None and share > 5:
        o.append(('Hard to sell', f'Only about {rupees(f["adv"])} of shares trade on a normal day.'))
    return o


def good(f: dict) -> list[tuple[str, str]]:
    o = []
    if num(f.get('pct')) is not None and f['pct'] >= 0.3:
        o.append(('Size of bet', f'{f["money"]}, {pct(f["pct"])} of the company' + (f', on {f["days"]} days.' if (f.get('days') or 1) > 1 else '.')))
    s, p = num(f.get('sales_yoy')), num(f.get('profit_yoy'))
    if s is not None and s > 0 and (p is None or p > 0):
        mg = num(f.get('margin'))
        o.append(('Business', business(f) + (f' It keeps ₹{mg:.0f} of every ₹100 sold.' if mg is not None and mg >= THIN_MARGIN + 0.5 else '')))
    if num(f.get('move')) is not None and f['move'] <= 3 and not f.get('fell'):
        o.append(('Price', 'You pay about what they paid.' if abs(f['move']) < 1 or f['move'] > 0 else f'You pay {abs(f["move"]):.0f}% less than they did.'))
    y = years(f)
    if y and y < 20:
        o.append(('Not dear', f'About {y:.0f} years of profit.' + (' So low often means the market doubts it will last.' if y < 8 else '')))
    x = f.get('funds') or {}
    if (num(x.get('net_cr')) or 0) >= FUND_MIN_CR or ((x.get('holding') or 0) and abs(num(x.get('net_cr')) or 0) < FUND_MIN_CR):
        o.append(('Funds', funds_said(f)))
    if num(f.get('fpi_pts')) is not None and f['fpi_pts'] >= FPI_MIN_PTS:
        o.append(('Foreign funds', f'Went from {f["fpi_before"]:.1f}% to {f["fpi_now"]:.1f}% of the company in the last quarter filed.'))
    if num(f.get('pledge')) == 0 and not num(f.get('tied')) and not f.get('unread') and not f.get('watch_list') and not f.get('late'):
        o.append(('Warnings', 'No pledge, watch list or late filing found.'))
    if num(f.get('adv')) and f['adv'] >= 2e6:
        o.append(('Easy to sell', f'About {rupees(f["adv"])} of shares trade on a normal day.'))
    return o


def ask(f: dict) -> list[str]:
    """Up to four things to check before deciding, the ones the facts leave open."""
    o = []
    if f.get('fell'):
        o.append(f'Why the price fell to {day(f["fell"][1])}.')
    if f.get('unread'):
        o.append(f'Open the {day(f["unread"])} filing on BSE and see whether shares were pledged.')
    if f.get('round_trip'):
        o.append('Why do the owners and one client buy from and sell to each other within weeks?')
    if (num(f.get('pledge')) or 0) >= 10:
        o.append('What was the pledged money used for?')
    if any(not x.get('owners') for x in f.get('locks') or []):
        o.append('Who holds the shares that come free: owners, lenders or outsiders?')
    if f.get('results_unread'):
        o.append(f'Read the results filed on BSE on {day(f["results_unread"])}: sales, profit and debt.')
    if num(f.get('profit_yoy')) is not None and f['profit_yoy'] < 0:
        o.append('Why did profit fall, and is it over?')
    elif (f.get('profit_falls') or 0) >= 2:
        o.append('Why has profit slipped two quarters running?')
    if f.get('loss'):
        o.append('Why is it losing money, and when does that end?')
    elif num(f.get('margin')) is not None and f['margin'] < THIN_MARGIN + 0.5:
        o.append('Is the thin profit normal for this business?')
    if num(f.get('sold_deals')) and (num(f.get('sold_deals_pct')) or 0) >= 1:
        o.append('Who sold in the large deals, and are they finished?')
    if num(f.get('off_high')) is not None and f['off_high'] <= -25 and not f.get('fell'):
        o.append('Why is the price so far below its high?')
    if num(f.get('sales_yoy')) is None and not f.get('results_unread') and f.get('split_off') is None:
        o.append('Sales and profit against last year.')
    o.append('How much does it owe? We do not collect debt.')
    return o[:4]


def lakh(f: dict) -> str:
    """What Rs 1 lakh buys and whether it can be sold again."""
    c, adv = num(f.get('close')), num(f.get('adv'))
    if not c or c <= 0:
        return ''
    n = int(1e5 // c)
    if n < 1:
        return f'One share costs {rs(c)}, more than ₹1 lakh.'
    sell = ''
    if adv:
        s = 1e5 / adv * 100
        sell = (' That is far below a normal day’s trade, so selling is not a problem.' if s < 1 else f' That is about {s:.0f}% of a normal day’s trade.' if s < 20 else
                f' That is {s:.0f}% of a normal day’s trade, so it can take days to sell.')
    return f'You get {inr(n)} share{"" if n == 1 else "s"} at {rs(c)}.{sell}'


def head(f: dict) -> str:
    """The one worry named beside a row."""
    if f.get('unread'):
        return 'A pledge filing is unread'
    if (num(f.get('pledge')) or 0) >= 10:
        return f'{f["pledge"]:.0f}% of owners’ shares pledged'
    if f.get('fell'):
        return f'Fell {abs(f["fell"][0]):.0f}% within a week'
    if num(f.get('margin')) is not None and f['margin'] < 0:
        return 'Losing money'
    if num(f.get('margin')) is not None and f['margin'] < THIN_MARGIN + 0.5:
        return f'Keeps ₹{f["margin"]:.0f} of every ₹100'
    if num(f.get('profit_yoy')) is not None and f['profit_yoy'] < 0:
        return f'Profit fell {abs(f["profit_yoy"]):.0f}%'
    if num(f.get('sold_deals')) and (num(f.get('sold_deals_pct')) or 0) >= 1:
        return f'Others sold {rupees(f["sold_deals"])}'
    if num(f.get('off_high')) is not None and f['off_high'] <= -20:
        return f'{abs(f["off_high"]):.0f}% below its high'
    if num(f.get('pct')) is not None and f['pct'] < 0.3:
        return 'Small for the company'
    return ''


def mine(f: dict) -> tuple[str, str, str]:
    """('w' be careful / 'g' good news / 'n' nothing new, the line, the second line) for My stocks: the worst first."""
    b = dict(bad(f))
    for k in ('The fall', 'Coming free', 'Same two sides', 'Watch list'):
        if k in b and not (k == 'Coming free' and (num((f.get('locks') or [{}])[0].get('pct')) or 0) < 5):
            return 'w', ('The price fell ' if k == 'The fall' else '') + b[k], bought(f) and bought(f) + '.'
    if (num(f.get('pledge')) or 0) >= PLEDGE_HIGH and (num(f.get('pledged_company')) or 0) >= PLEDGE_COMPANY:
        return 'w', b['Pledged'], ''
    if num(f.get('money_sold')) and (num(f.get('pct_sold')) or 0) >= 0.1:
        return 'w', f'{f.get("who_sold") or "Owners"} sold {rupees(f["money_sold"])}, {pct(f["pct_sold"])} of the company, in {WINDOW} days.', funds_said(f) and 'Funds: ' + low(funds_said(f))
    if sold_lately(f):
        return 'w', sold_lately(f), funds_said(f) and 'Funds: ' + low(funds_said(f))
    if (num(f.get('profit_yoy')) or 0) <= -15:
        return 'w', f'Profit fell {abs(f["profit_yoy"]):.0f}% on a year ago.', funds_said(f) and 'Funds: ' + low(funds_said(f))
    if f.get('money') and not f.get('net_seller'):
        return 'g', bought(f) + '.', head(f)
    x = f.get('funds') or {}
    n = num(x.get('net_cr')) or 0.0
    if n >= 10 * FUND_MIN_CR and (x.get('adding') or 0) > (x.get('cutting') or 0):
        return 'g', 'Funds: ' + low(funds_said(f)), head(f)
    if n <= -10 * FUND_MIN_CR and (x.get('cutting') or 0) > (x.get('adding') or 0):
        return 'w', 'Funds: ' + low(funds_said(f)), business(f)
    small = f'{f.get("who_sold") or "Owners"} sold {rupees(f["money_sold"])}, a small part of the company, in {WINDOW} days.' if num(f.get('money_sold')) else ''
    return 'n', bought(f) + '.' if f.get('money') else small or just_filed_said(f) or 'No owner bought or sold in 30 days.', business(f) or head(f)


def words(checks: dict) -> list[tuple[str, int | None]]:
    return [(label, checks.get(k)) for k, label in CHECKS]
