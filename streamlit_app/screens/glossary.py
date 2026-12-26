"""Glossary: the words this site uses, in plain language (28 Nov 2026; benchmark: docs/BENCHMARK_TIPSHEET.md, "a glossary and one
method page instead of jargon inline"; units such as lakh and crore are explained once, here).

Each entry is a term, a plain definition, how this site uses it, and where to see it. Every number in the text comes from the code
that applies it (signals.TOKEN_*, ideas.MIN_VALUE, evidence.MIN_CASES, proto.THRESHOLDS), so the glossary cannot drift from the
pages. Drawn with ui/v4.py."""
from __future__ import annotations

from ui import v4
from ui.kit import esc

from insiders_clean import evidence, ideas, signals
from screens import proto


def _terms() -> list[dict]:
    """(group, id, term, plain, here, see) as dicts; built on call so the numbers read the constants."""
    token_max, token_cap = signals.TOKEN_MAX_VALUE / 1e5, signals.TOKEN_MIN_MCAP / 1e7
    lines = ', '.join(f'{t}%' for t in proto.THRESHOLDS[:-1]) + f' and {proto.THRESHOLDS[-1]}%'
    return [
        # ---- Who
        dict(group='Who', id='promoter', term='Promoter and promoter group',
             plain='The people and companies that control a listed company: usually the founders, their family and the group companies they hold shares through, as the company itself files them.',
             here='Each company\'s promoter group is read from its own shareholding filing. A promoter\'s open-market buy counts as an insider decision unless it is a token buy.',
             see=('company', 'A company page')),
        dict(group='Who', id='insider', term='Insider',
             plain='A promoter, a member of the promoter group, a director or a key managerial person. They must tell the exchange when they trade the company\'s shares (SEBI\'s insider trading regulations, 2015).',
             here='"Insider" here means exactly those four. Designated persons such as employees are not counted as decisions.',
             see=('insiders', 'Insiders')),
        dict(group='Who', id='fpi', term='FPI (foreign portfolio investor)',
             plain='A foreign fund or institution investing in Indian listed shares through SEBI\'s registration, in Category I (the larger, regulated funds) or Category II.',
             here='"Foreign investors" on the Foreign investors page means FPIs of Category I and II in the shareholding filings. Foreign direct investment, foreign sovereign funds and depositories (ADRs, GDRs) are filed in other lines and are not counted.',
             see=('foreign-investors', 'Foreign investors')),
        dict(group='Who', id='dii', term='DII and mutual funds',
             plain='Domestic institutions: mutual funds, insurers, pension funds and others that invest Indian money. A mutual fund house runs many schemes, each with its own portfolio.',
             here='Mutual funds are read from the fund houses\' own month-end portfolios (Funds). "DII" in the market flow figure is the exchanges\' own category.',
             see=('funds', 'Funds')),
        # ---- Trades and filings
        dict(group='Trades and filings', id='insider-trade', term='Insider trade',
             plain='A buy or a sale by an insider, disclosed to the exchange within days of the trade.',
             here='Shown by the day it was made public. NSE and BSE copies of the same filing are merged into one.',
             see=('insiders', 'Insiders')),
        dict(group='Trades and filings', id='open-market', term='Open-market trade',
             plain='A trade on the stock exchange at the market price, as against a gift, a transfer inside the family, an ESOP exercise, a preferential allotment or a rights issue.',
             here='Only open-market buys and sales are called decisions. The other kinds are kept and shown in Filings, not counted as buying or selling.',
             see=('filings-all', 'Filings')),
        dict(group='Trades and filings', id='token', term='Token buy',
             plain=f'A promoter\'s open-market buy of less than ₹{token_max:.0f} lakh in a company worth more than ₹{token_cap:,.0f} crore.',
             here='Too small to say anything about a company that size, so it is left out of buying everywhere on the site.',
             see=('insiders', 'Insiders')),
        dict(group='Trades and filings', id='bulk-block', term='Bulk deal and block deal',
             plain='A bulk deal is one client trading 0.5% or more of a company\'s shares in a day. A block deal is a single large trade in the exchange\'s block window. Both are published with the client\'s name.',
             here='Most big investors\' trading is neither, so deals show a floor, not everything an investor did. The type of a client (mutual fund, foreign investor, AIF ...) is read from its name and never confirmed.',
             see=('deals', 'Deals')),
        dict(group='Trades and filings', id='sast', term='SAST (takeover rules)',
             plain='SEBI\'s takeover regulations. Regulation 29 asks a holder to disclose when it crosses 5% of a company and then each time it moves 2% or more; Regulation 31 covers promoters\' pledges and similar encumbrances.',
             here=f'Stakes shows the crossings of {lines} and the pledges, netted per day.',
             see=('stakes', 'Stakes')),
        dict(group='Trades and filings', id='pledge', term='Pledge',
             plain='Shares a promoter has put up as security for a loan. If the loan goes wrong, the lender can sell them.',
             here='Shown as a share of the promoter\'s own shares (on a company\'s holding) and as shares and a share of the company (in Stakes).',
             see=('stakes', 'Stakes')),
        dict(group='Trades and filings', id='clubbed', term='Clubbed',
             plain='Counted, not listed. Small items are added to one count at the foot of a page instead of one row each.',
             here=f'Insider decisions under ₹{ideas.MIN_VALUE / 1e5:.0f} lakh and a market maker\'s legs are clubbed; the count says how many.',
             see=('insiders', 'Insiders')),
        # ---- Holdings
        dict(group='Holdings', id='shp', term='Shareholding pattern',
             plain='The table every listed company files after each quarter: who holds what percentage of it, by type of holder.',
             here='Quarter-end only. No source shows an investor\'s holding in a stock between quarter ends, so changes are between two filings.',
             see=('ownership', 'Holders')),
        dict(group='Holdings', id='points', term='Points (percentage points)',
             plain='The difference between two percentages: 12.0% to 13.5% is 1.5 points, not 1.5%.',
             here='A holding\'s change is in points of the company, so a split or a bonus issue does not move it.',
             see=('foreign-investors', 'Foreign investors')),
        dict(group='Holdings', id='public-holders', term='Holders over 1%',
             plain='Every shareholder named in the filing as holding more than 1% of a company. A holder below 1% is not named at all.',
             here='Read for NSE-listed companies; BSE-only companies are not read yet. "Left the list" can mean it sold out or fell below 1%: the filing does not say which.',
             see=('foreign-investors', 'Foreign investors')),
        # ---- Money, time and size
        dict(group='Money, time and size', id='lakh-crore', term='Lakh and crore',
             plain='₹1 lakh = 1,00,000. ₹1 crore = 100 lakh = 1,00,00,000. ₹1 lakh crore = 1,00,000 crore, which is one trillion rupees.',
             here='Written "L" and "Cr". Figures above a thousand crore are shown without decimals.',
             see=None),
        dict(group='Money, time and size', id='net-gross', term='Net and gross',
             plain='Gross is everything bought and everything sold. Net is bought minus sold.',
             here='NSDL gives both for foreign investors. The Foreign investors page compares large deals with gross purchases, because net can be small even when a lot traded.',
             see=('foreign-investors', 'Foreign investors')),
        dict(group='Money, time and size', id='reporting-date', term='Reporting date and trading date',
             plain='A figure can be dated by the day the trades happened or by the day it was reported, which is usually a day later.',
             here='NSDL\'s foreign investor figures are by reporting date (the custodians report the day after). NSE\'s FII/DII figure is for the trading day and provisional. Each part of a page names its own date.',
             see=('foreign-investors', 'Foreign investors')),
        dict(group='Money, time and size', id='size', term='Large, mid, small and micro',
             plain='A company\'s size by market-cap rank on the latest day: the top 100 are Large, 101 to 250 Mid, 251 to 500 Small, the rest Micro.',
             here='Used for the size filters and roll-ups.',
             see=('funds', 'Funds')),
        # ---- Evidence labels
        dict(group='Evidence labels', id='ev-not-measured', term='Not measured',
             plain='Our track record has no result for this signal yet.',
             here='A figure is still a fact (a filing says it). The label is about whether acting on it has paid off, which we have not measured.',
             see=('track-record', 'Evidence')),
        dict(group='Evidence labels', id='ev-few', term='Too few cases',
             plain=f'Fewer than {evidence.MIN_CASES} past cases have a 3-month result, which is too few to judge.',
             here='The number of cases is shown next to the label.',
             see=('track-record', 'Evidence')),
        dict(group='Evidence labels', id='ev-early', term='Early read: ahead, behind or no edge',
             plain='The average result after costs against shares that trade about as much, for past cases of this signal. Ahead or behind '
                   'only when its whole likely range is on that side of zero.',
             here='From about a year of our own filings, so a hint, not proof. It is a label on what happened, never a forecast.',
             see=('track-record', 'Evidence')),
        dict(group='Evidence labels', id='ev-ten', term='Ten years: ahead, behind or not shown to work',
             plain='The same measure on filings and deals from 2016 to 2025, companies since gone included.',
             here='Ahead or behind only when it held in 2016 to 2021 and again in 2022 to 2025. It outranks the early read.',
             see=('track-record', 'Evidence')),
        dict(group='Evidence labels', id='ev-context', term='Context, not a stock signal',
             plain='A market-wide figure, such as foreign investors\' flows. It says what money did, not what to do with one stock.',
             here='Shown beside flows and sector figures.',
             see=('', 'Dashboard')),
        dict(group='Evidence labels', id='ev-filed', term='Filed figures',
             plain='Numbers as the company filed them, such as quarterly results.',
             here='Accurate to the filing; not a judgement about the company.',
             see=('results', 'Results')),
        dict(group='Evidence labels', id='ev-exploratory', term='Exploratory: not measured',
             plain='A combination of signals shown so you can look at it. Its record has not been measured.',
             here='The "where the smart money agrees" list on the Dashboard.',
             see=('', 'Dashboard')),
    ]


def entry_html(t: dict) -> str:
    see = t.get('see')
    link = (f'<a href="/{esc(see[0], quote=True)}" target="_self">{esc(see[1])} →</a>' if see else '')
    return (f'<div class="v4-term" id="{esc(t["id"], quote=True)}"><h3>{esc(t["term"])}</h3>'
            f'<p class="plain">{esc(t["plain"])}</p><p class="here"><b>On this site.</b> {esc(t["here"])}</p>'
            + (f'<p class="see">{link}</p>' if link else '') + '</div>')


def page_html(terms: list[dict] | None = None) -> str:
    terms = terms or _terms()
    groups: dict[str, list[dict]] = {}
    for t in terms:
        groups.setdefault(t['group'], []).append(t)
    body = ''.join(f'<h2 class="v4-q" id="{esc(g.lower().replace(" ", "-").replace(",", ""), quote=True)}">{esc(g)}</h2>'
                   + ''.join(entry_html(t) for t in ts) for g, ts in groups.items())
    jump = v4.jump_html([(g.lower().replace(' ', '-').replace(',', ''), g) for g in groups])
    head = v4.head_html('Glossary', 'The words this site uses', 'Each term in plain language, how this site uses it, and where to see it. '
                        'Every number here is the one the pages apply.')
    return head + jump + body


def render():
    import streamlit as st
    st.html(page_html())
