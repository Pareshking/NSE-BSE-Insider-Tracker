"""Insiders: NSE + BSE insider, deal and corporate-event disclosures, cleaned.

    streamlit run streamlit_app/app.py

Reads the clean tables from R2 (clean/current/, written nightly). For local
work, point INSIDERS_LOCAL_DATA at a folder with the same layout.
"""
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))  # insiders_clean, shared with the pipeline


def _reload_changed_pipeline_modules():
    """Streamlit Cloud re-runs the changed files under streamlit_app/ after a
    push but keeps modules imported from the repo root (insiders_clean) as
    first loaded, so a page calling a function added in the same push fails
    until the app restarts (12 Oct 2026: signals.with_tradability on every
    page with badges). Reload each one this process has not checked yet or
    whose file changed since; the dates live on `sys`, which outlives reruns."""
    import importlib
    import os
    seen = sys.__dict__.setdefault('_insiders_clean_mtimes', {})
    # 12 Nov 2026: the site's own modules too. PR 230 changed only screens/ and ui/ files, and the live site kept the old
    # ones (and the old stylesheet) an hour after the merge. The pipeline first, then ui/ (the tools), then screens/
    # (ctx first: the pages import it). ui.nav is left alone: it registers a component once per process.
    def order(n):
        top = n.split('.')[0]
        return ({'insiders_clean': 0, 'data': 1, 'ui': 2, 'screens': 3}[top], 0 if n in ('ui.theme', 'ui.kit', 'screens.ctx') else 1, n)
    names = [n for n in list(sys.modules) if n.split('.')[0] in ('insiders_clean', 'data', 'ui', 'screens') and n != 'ui.nav'
             and (getattr(sys.modules.get(n), '__file__', '') or '').startswith(str(HERE.parent))]
    for name in sorted(names, key=order):
        path = getattr(sys.modules.get(name), '__file__', None)
        if not path or not os.path.exists(path) or seen.get(name) == os.path.getmtime(path):
            continue
        try:
            importlib.reload(sys.modules[name])
        except Exception:  # noqa: BLE001 -- a file mid-update: tried again on the next run
            continue
        seen[name] = os.path.getmtime(path)


_reload_changed_pipeline_modules()

st.set_page_config(page_title='Insiders', page_icon='\U0001f4c8', layout='wide',
                   initial_sidebar_state='collapsed')   # the phone menu opened over every page (audit 22 Oct)

from ui import nav as inapp  # noqa: E402
from screens import (
    coming,
    company,
    dashboard,
    data_status,
    entity,
    filings_all,
    foreign_investors,
    funds,
    glossary,
    ideas_page,
    method,
    kit_gallery,
    investors,
    more_pages,
    pages,
    proto,
    track_record,
)
from screens.ctx import load
from screens.search import search_options
from data import store
from insiders_clean.freshness import update_late  # noqa: E402
from ui import kit, theme, v4

theme.inject()

M = lambda name: f':material/{name}:'  # noqa: E731 -- Material icon shortcode
# Redesign of 21 Oct 2026 (docs/REVAMP_PLAN.md): one page per question, each piece shown once. Market replaces
# Actions, Morning brief, Latest session, Screener and Shareholding & pledges; the filing pages follow into one
# Filings page next.
# Redesign of 12 Nov 2026 (owner: "redesign it from blank", "free to increase number of pages"): one page per question,
# each the same shape (screens/pages.py); Today shows the top of every one. Companies, Investors, Evidence and Filings follow.
# Redesign of 12 Nov 2026 (owner: "redesign it from blank", "free to increase number of pages", then "whatever possible
# without requiring AI API, do it"): one page per question. The top bar keeps the daily pages in sight and groups the rest.
# Redesign of 13 Nov 2026 (owner: dense tables, a Situations page, 9 pages; design synthesis of 12 Nov from the raw
# exchange data): the menu holds the 9 pages; the earlier pages stay reachable by their addresses.
SECTIONS = {
    '': [
        # Dashboard first and the default (owner, 19 Nov 2026: "Why don't we have a beautiful dashboard?"); Today stays as it is
        st.Page(dashboard.render, title='Dashboard', icon=M('dashboard'), url_path='dashboard', default=True),
        st.Page(proto.today, title='Today', icon=M('today'), url_path='today'),
        # Ideas beside Today (owner, 17 Dec 2026: "Which companies should I track? Why?"; "Existing pages stays, add new
        # page"): buy, research and avoid cards from insiders_clean/cards.py; Dashboard stays the default
        st.Page(ideas_page.render, title='Ideas', icon=M('lightbulb'), url_path='ideas'),
        st.Page(proto.insiders, title='Insiders', icon=M('person'), url_path='insiders'),
        st.Page(funds.render, title='Funds', icon=M('account_balance_wallet'), url_path='funds'),
        # Foreign investors beside Funds (owner, 28 Nov 2026: "what FII buying, like we did for Funds"): market flows, sectors,
        # quarterly holdings and large deals; no month-end portfolio exists for FPIs (screens/foreign_investors.py)
        st.Page(foreign_investors.render, title='Foreign investors', icon=M('public'), url_path='foreign-investors'),
        st.Page(proto.deals, title='Deals', icon=M('swap_horiz'), url_path='deals'),
        st.Page(proto.stakes, title='Stakes', icon=M('pie_chart'), url_path='stakes'),
        st.Page(proto.situations, title='Situations', icon=M('local_offer'), url_path='situations'),
    ],
    'More': [
        st.Page(proto.results, title='Results', icon=M('receipt_long'), url_path='results'),
        st.Page(proto.calendar, title='Calendar', icon=M('calendar_month'), url_path='calendar'),
        # Every filing, by day if wanted: in the menu from 19 Nov (owner could not find a day's insider buys; the
        # page was only reachable by its address)
        st.Page(filings_all.render, title='Filings', icon=M('list'), url_path='filings-all'),
        st.Page(company.render, title='Companies', icon=M('apartment'), url_path='company'),
        st.Page(proto.investors_directory, title='Investors', icon=M('account_balance'), url_path='investors'),
        st.Page(proto.data_health, title='Data health', icon=M('fact_check'), url_path='data-health'),
        # Words and units explained once (owner, 28 Nov 2026: the redesign's glossary; docs/BENCHMARK_TIPSHEET.md)
        st.Page(glossary.render, title='Glossary', icon=M('menu_book'), url_path='glossary'),
        st.Page(method.render, title='Method', icon=M('rule'), url_path='method'),
    ],
}
ALL_PAGES = [p for ps in SECTIONS.values() for p in ps]
def _search_picked():
    """The top search: remember where to go (a company or a person / fund), clear the box (so the next page does not
    jump again)."""
    pick = st.session_state.get('top_search')
    if pick:
        st.session_state['_go_search'] = _SEARCH_TARGETS.get(pick)
    st.session_state['top_search'] = None


_SEARCH_TARGETS: dict = {}


COMPANY_PAGE = next(p for p in ALL_PAGES if p.url_path == 'company')
# Reachable by address and from the footer, not in the menu: they are about the data, not a signal.
DATA_PAGE = st.Page(data_status.render, title='Data quality', icon=M('fact_check'), url_path='data', visibility='hidden')
ENTITY_PAGE = st.Page(entity.render, title='People & funds', icon=M('person_search'), url_path='entity', visibility='hidden')
HIDDEN = [DATA_PAGE, ENTITY_PAGE, st.Page(kit_gallery.render, title='Kit', icon=M('widgets'), url_path='kit', visibility='hidden'), st.Page(coming.render, title='Coming next', icon=M('hourglass_top'), url_path='coming', visibility='hidden'),
          # The pages of 12 Nov, out of the menu (13 Nov), still at their addresses
          st.Page(more_pages.watchlist, title='Watchlist', icon=M('star'), url_path='watchlist', visibility='hidden'),
          st.Page(more_pages.screener, title='Screener', icon=M('filter_list'), url_path='screener', visibility='hidden'),
          st.Page(pages.raises, title='Raises', icon=M('payments'), url_path='raises', visibility='hidden'),
          st.Page(pages.ownership, title='Holders', icon=M('pie_chart'), url_path='ownership', visibility='hidden'),
          st.Page(more_pages.sectors, title='Sectors', icon=M('category'), url_path='sectors', visibility='hidden'),
          st.Page(pages.risks, title='Risks', icon=M('warning'), url_path='risks', visibility='hidden'),
          st.Page(investors.render, title='Investor flows', icon=M('account_balance'), url_path='investor-flows', visibility='hidden'),
          st.Page(track_record.render, title='Evidence', icon=M('query_stats'), url_path='track-record', visibility='hidden')]
ALL = ALL_PAGES + HIDDEN
# Old addresses keep working.
MOVED = {'confluence_screener': 'Today', 'entity_tracker': 'People & funds', 'transactions': 'Filings', 'promoter_activity': 'Filings',
         'bulk_block_concentration': 'Filings', 'data_quality': 'Data quality', 'sast': 'Filings', 'transfers': 'Filings',
         'filings': 'Today',   # AI filing cards off the site (owner, 21 Oct); the reader code is kept
         'market': 'Today', 'actions': 'Today', 'brief': 'Today', 'shareholding': 'Today',
         'insider-trades': 'Insiders', 'other-filings': 'Filings', 'capital-raises': 'Raises',
         'proto-today': 'Today', 'proto-insiders': 'Insiders', 'proto-deals': 'Deals', 'proto-stakes': 'Stakes',
         'proto-situations': 'Situations', 'proto-results': 'Results', 'proto-calendar': 'Calendar', 'proto-data': 'Data health'}


def _redirect(path: str, target: str):
    def go():
        st.switch_page(next(p for p in ALL if p.title == target))
    go.__name__ = f'moved_{path}'
    return st.Page(go, title=f'moved {path}', url_path=path, visibility='hidden')


st.logo(str(HERE / 'ui' / 'logo.svg'), size='large', link=None)
nav = st.navigation({**SECTIONS, '': SECTIONS[''] + HIDDEN + [_redirect(p, t) for p, t in MOVED.items()]}, position='top')   # top bar, no side menu (owner, 21 Oct)

ctx = load()

if not ctx.trades.empty:
    e = ctx.eligible
    parts = []   # the index line (Nifty 500, Smallcap 250, Microcap 250 vs 200D) is off the site (owner, 22 Oct)
    # The latest day only (owner, 22 Oct): what was made public that day, each filing and deal once (NSE and BSE
    # copies and market-maker legs are not counted, audit W1, W2). Deals carry their own last session.
    day = pd.Timestamp(ctx.ref).normalize() if ctx.ref is not None else None
    prim = ctx.trades['is_primary'].astype('boolean').fillna(False)
    on_day = pd.to_datetime(ctx.trades['broadcast_date'], errors='coerce').dt.normalize().eq(day)
    mkt = e['is_market'].astype('boolean').fillna(False) & pd.to_datetime(e['seen'], errors='coerce').dt.normalize().eq(day)
    dl = ctx.deals
    real = (dl['is_primary'].astype('boolean').fillna(False) & ~dl['client_is_market_maker'].astype('boolean').fillna(False)
            if not dl.empty else pd.Series(dtype=bool))
    when = pd.to_datetime(dl['date'], errors='coerce').dt.normalize() if not dl.empty else pd.Series(dtype='datetime64[ns]')
    deal_day = when[real].max() if real.any() else None
    n_deals = int((real & when.eq(deal_day)).sum()) if deal_day is not None and pd.notna(deal_day) else 0
    other_day = deal_day is not None and pd.notna(deal_day) and deal_day != day
    deals_word = 'deals' + (f' on {kit.day(deal_day, with_year=False)}' if other_day else '')
    parts += [f'<span><b>{int((prim & on_day).sum()):,}</b> filings</span>',   # short now: shown on a phone too
              f'<span><b>{int(mkt.sum()):,}</b> on the market</span>',
              f'<span><b>{n_deals:,}</b> {deals_word}</span>']
    parts.insert(0, f'Data to <b>{kit.day(ctx.ref)}</b>' if ctx.ref is not None else 'No clean data yet')
    # 8 Dec 2026: "Data to" is the newest filing, never compared with the clock, so a dropped nightly looked current.
    ran = (ctx.latest or {}).get('date')
    if ctx.ref is not None and update_late(ran):
        parts.insert(1, f'<em class="down">Nightly update late: last ran {kit.day(ran)}</em>')
    # One row under the top bar, as on screener.in: the data line on the left, a company search on the right.
    left, right = st.columns([4, 3], vertical_alignment='center', gap='small')
    with left:
        kit.strip(parts)
    with right:
        options, targets = search_options(ctx)
        _SEARCH_TARGETS.clear()
        _SEARCH_TARGETS.update(targets)
        st.selectbox('Search a company, code or person', options, index=None, placeholder='Search a company, symbol or person',
                     key='top_search', label_visibility='collapsed', on_change=_search_picked)
    go = st.session_state.pop('_go_search', None)
    if go and go[0] == 'company':
        st.switch_page(COMPANY_PAGE, query_params={'symbol': go[1]})
    elif go and go[0] == 'entity':
        st.switch_page(ENTITY_PAGE, query_params={'id': go[1]})

# A link the pages draw (a company, a person, Filings) switches page in this session, with its own address.
inapp.links({**{p.url_path: p for p in ALL}, '': SECTIONS[''][0]})
inapp.apply_query()

nav.run()

# The page foot (28 Nov 2026): the words and the method, the state of the data, and what the figures are. The charts' credit, which their
# licence asks for, is on the Data quality page.
v4.footer([('glossary', 'Glossary'), ('method', 'Method'), ('data-health', 'Data health'), ('data', 'How clean is the data?')],
          'Public disclosures from NSE, BSE, NSDL, the companies and the fund houses, cleaned and sized here. A reading aid, not investment advice.')
