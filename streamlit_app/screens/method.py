"""Method: where the data comes from, what is counted and what is left out, in plain language (28 Nov 2026; benchmark:
docs/BENCHMARK_TIPSHEET.md, "a glossary and one method page"; the figures and dates come from the code that applies them).

Reading-width questions and answers drawn with ui/v4.py. Every number is a constant the pages use (ui/dates.PRODUCT_START,
signals.TOKEN_*, ideas.MIN_VALUE, evidence.MIN_CASES); every source line is in docs/DATA_TO_PAGES.md. What is not here is said in
"What is not here yet", not left out."""
from __future__ import annotations

from ui import v4
from ui.dates import PRODUCT_START
from ui.kit import esc

from insiders_clean import evidence, ideas, signals

# (what, from, when, not covered): docs/DATA_TO_PAGES.md, Step 1
SOURCES = [
    ('Insider trades', 'NSE and BSE disclosures under SEBI\'s insider trading rules', 'Every night',
     'BSE gives the day of broadcast, not the time'),
    ('Bulk and block deals', 'NSE and BSE daily deal lists', 'Every night', 'The type of a client is read from its name'),
    ('Takeover disclosures and pledges', 'SAST Regulations 29 and 31 filings on NSE and BSE (pledges: NSE)', 'Every night',
     'A disclosure filed on both exchanges is shown once'),
    ('Shareholding patterns', 'The companies\' quarterly filings on NSE', 'After each quarter',
     'Quarter-end only; BSE-only companies are not read for holders over 1%'),
    ('Quarterly results', 'NSE and BSE integrated-filing XBRL', 'As filed', 'A filing with no data file is named, not read'),
    ('Prices and market cap', 'NSE and BSE daily files, adjusted for splits, bonuses, filed demergers and rights issues', 'Every night', ''),
    ('Mutual fund and pension fund portfolios', 'Each fund house\'s own month-end portfolio disclosure', 'Monthly, from about the 11th',
     'Equity lines only'),
    ('Foreign investor flows', 'NSDL (daily and fortnightly, by reporting date) and NSE\'s provisional FII/DII figure', 'Every night',
     'NSE\'s figure has no history before we began saving it'),
    ('Corporate actions and board meetings', 'NSE and BSE', 'Every night', 'Board meetings: NSE, up to 60 days ahead'),
]


def _sources_html() -> str:
    cols = [('what', 'Data', 'l'), ('from', 'Where from', 'l'), ('when', 'How often', 'l'), ('gap', 'What it does not cover', 'l')]
    rows = [dict(what=f'<b>{esc(a)}</b>', **{'from': esc(b), 'when': esc(c), 'gap': esc(d)}) for a, b, c, d in SOURCES]
    return '<div class="v4-prose-table">' + v4.table_html(cols, rows) + '</div>'


def sections() -> list[tuple[str, str, str, str]]:
    """(anchor, question, answer_html, why): built on call so the numbers read the constants."""
    token_max, token_cap = signals.TOKEN_MAX_VALUE / 1e5, signals.TOKEN_MIN_MCAP / 1e7
    start = f'{PRODUCT_START.day} {PRODUCT_START:%B %Y}'
    return [
        ('what', 'What is this site?',
         'A reader for the disclosures NSE and BSE already publish, with the noise taken out and each figure sized against the company.',
         'The exchanges publish every row for free; a copy of their tables is worth nothing. What this site adds is leaving out what is not '
         'a decision, joining one person\'s trades into one story, and putting the price next to them.'),
        ('sources', 'Where does the data come from?',
         'The exchanges, the depository, the companies\' filings and the fund houses\' own reports.',
         'Each page names its own source. Data health shows each source\'s last fetch and what was removed. The one outside list is an exported company list, used only for the industry of a company the exchanges leave blank.'),
        ('window', 'How far back does it go?',
         f'Trades made public from {start}. Older filings are not shown, even where the exchange still has them.',
         'Everything fetched is kept as filed. Rows are filtered in a separate step, with a counted reason for each removal, so a figure '
         'on a page can always be traced back to a filing.'),
        ('decision', 'What counts as an insider decision?',
         'An open-market buy or sale by a promoter, a member of the promoter group, a director or a key managerial person.',
         f'Gifts, transfers inside a family, ESOP exercises, pledges, schemes, preferential allotments and offers for sale are filed like '
         f'trades but are not decisions, so they are kept and shown in Filings, not counted. A promoter\'s buy under ₹{token_max:.0f} lakh in a '
         f'company worth more than ₹{token_cap:,.0f} crore is a token buy and is left out of buying. Decisions under '
         f'₹{ideas.MIN_VALUE / 1e5:.0f} lakh are clubbed into a count. The same filing on NSE and on BSE is one row.'),
        ('size', 'How is a trade sized?',
         'As a share of the company\'s market value, as a change in the person\'s own holding, and against a day\'s trading in the stock.',
         'A rupee figure alone says little: ₹1 crore is a stake in one company and a rounding error in another. Prices are from the '
         'exchanges\' own daily files, adjusted for splits, bonuses and rights issues, so changes are not distorted by them.'),
        ('evidence', 'What does the evidence label mean?',
         'It says whether acting on the same kind of signal has paid off before, never what a stock will do next.',
         f'The result is the average return after costs against shares that traded about as much that day, bought at the first close after '
         f'the filing was public. A stock that stopped trading stays in at its last price, and a company counts by its size on the day, '
         f'not today. Where ten years of filings cover the signal, it must hold in 2016 to 2021 and again in 2022 to 2025. The rest rest on our '
         f'own year of filings: a likely range wholly on one side of zero makes an early read. Fewer than {evidence.MIN_CASES} cases is "too few".'),
        ('missing', 'What is not here yet?',
         'Holders over 1% for BSE-only companies, results for BSE-only companies, any holding between two quarter ends, and the debt and '
         'other non-equity lines of a mutual fund portfolio.',
         'A part of a page waits for its data and says so, rather than showing a guess. A "—" means the data does not have the value and '
         'the line under it says why; it never means zero.'),
        ('advice', 'Is this investment advice?',
         'No. It is a way to read public filings. It does not know your finances, your timeline or your risk.',
         'Check the filing before acting on any figure, and treat an early read on a signal as one input among many.'),
    ]


def page_html() -> str:
    secs = sections()
    body = ''
    for anchor, q, ans, why in secs:
        body += v4.question_html(q, esc(ans), why, anchor)
        if anchor == 'sources':
            body += _sources_html()
    jump = v4.jump_html([(a, q) for a, q, _, _ in secs])
    head = v4.head_html('Method', 'How the figures are made',
                        'Where each number comes from, what is counted, and what is left out. The same rules apply on every page.')
    return head + jump + body


def render():
    import streamlit as st
    st.html(page_html())
