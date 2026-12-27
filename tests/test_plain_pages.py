"""The plain pages (design of 27 Dec 2026): every one draws on invented companies, says what the data says, and drops nothing."""
from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest
from test_ui_pages import APP_PATHS, data_dir  # noqa: F401  (data_dir is the module fixture)

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'streamlit_app'), str(ROOT)]


@pytest.fixture(scope='module')
def site(data_dir, tmp_path_factory):  # noqa: F811
    import site_sample
    root = tmp_path_factory.mktemp('plain') / 'site'
    shutil.copytree(data_dir, root)
    return site_sample.write(root)


def text(at) -> str:
    out = ''.join(e.proto.body for e in at.main.get('html')) + ''.join(m.value for m in at.markdown)
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', out))


def draw(site, monkeypatch, module: str, fn: str, **q) -> tuple[AppTest, str]:
    monkeypatch.setenv('INSIDERS_LOCAL_DATA', str(site))
    monkeypatch.setenv('INSIDERS_NO_INAPP_LINKS', '1')
    import streamlit as st
    st.cache_data.clear()
    st.cache_resource.clear()
    at = AppTest.from_string(APP_PATHS + f'from screens.plain import {module} as m\nm.{fn}()\n', default_timeout=90)
    for k, v in q.items():
        at.query_params[k] = v
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    return at, text(at)


PAGES = [('home', 'render', ['One case stands out this week', 'Charlie Homes', 'Be careful with these', 'Echo Solar', 'Golf Projects']),
         ('hub', 'render', ['The evidence, one finding a page', '40% of Golf Projects can be sold from 6 Jan', 'Who is buying and selling']),
         ('mine', 'render', ['Add the stocks you own']),
         ('evidence', 'insiders', ['shares now cost less than insiders paid', 'Net, day by day', 'Trade by trade']),
         ('evidence', 'funds', ['Mutual funds bought', 'Month by month', 'One fund house']),
         ('evidence', 'foreign', ['Foreign money went into', 'Month by month', 'Which sectors they hold more of', 'Their large deals, day by day']),
         ('evidence', 'deals', ['Good Mutual Fund bought from', 'Who bought from whom']),
         ('evidence', 'warnings', ['owners who pledged over 90%', 'Echo Solar 94%']),
         ('evidence', 'stakes', ['2 large holders cut, 1 added', 'Lines crossed']),
         ('evidence_more', 'investors', ['Find an investor', 'Good Mutual Fund']),
         ('evidence_more', 'sectors', ['Insiders bought most in consumer discretionary']),
         ('evidence_more', 'dates', ['40% of Golf Projects can be sold from 6 Jan']),
         ('evidence_more', 'offers', ['No offer is open to you today', 'New shares: up or down since?']),
         ('evidence_more', 'ideas', ['We checked', 'Open question']),
         ('evidence_more', 'results', ['big companies sold more but earned less', 'Across every company that filed']),
         ('evidence_more', 'filings', ['filings and deals in 30 days']),
         ('evidence_more', 'about', ['What we have, and what is still missing', 'Debt and cash are not collected', 'What the words mean'])]


@pytest.mark.parametrize('module,fn,want', PAGES, ids=[f'{m}-{f}' for m, f, _ in PAGES])
def test_a_plain_page_draws_and_says_its_finding(site, monkeypatch, module, fn, want):
    _, t = draw(site, monkeypatch, module, fn)
    for x in want:
        assert x in t, (x, t[:900])
    assert not re.search(r'\bnan\b|\bNone\b(?! (went|bought))|\bNaT\b|Period\(', t), re.findall(r'.{30}(?:nan|None|NaT).{20}', t)
    # past tests are set aside on the new pages (owner, 27 Dec 2026)
    assert not re.search(r'backtest|in our record|6 months\)|\bedge\b', t, re.I) or fn in ('render', 'about')


def test_the_company_page_has_both_sides(site, monkeypatch):
    _, t = draw(site, monkeypatch, 'company', 'render', symbol='ALPHAP')
    for x in ('Alpha Pipes', 'What can go wrong', 'What is good', 'Check before you decide', 'If you put in ₹1 lakh', 'Who owns it'):
        assert x in t, x
    _, t = draw(site, monkeypatch, 'company', 'render', symbol='HOTELL')
    assert 'sold ₹40 Cr on the market in 30 days' in t and 'none of it in the last 30 days' not in t and 'Owners sold' in t


def test_a_list_filters_searches_and_downloads(site, monkeypatch):
    at, t = draw(site, monkeypatch, 'evidence', 'insiders')
    at.text_input(key='ins_q').set_value('charlie').run()
    t = text(at)
    assert not at.exception and 'found' in t and 'Charlie Homes' in t and 'Bravo Tiles' not in t.split('found', 1)[1]


def test_a_fund_house_shows_all_it_holds(site, monkeypatch):
    at, _ = draw(site, monkeypatch, 'evidence', 'funds')
    box = at.selectbox(key='fund_house')
    box.set_value(box.options[0]).run()
    t = text(at)
    assert not at.exception and 'Net buying by month' in t and 'of its shares by value' in t


def test_every_drawing_goes_through_markdown_and_every_old_page_stays():
    # Streamlit's html block removes <svg>: the charts were blank until 27 Dec 2026
    from ui import plain
    src = (ROOT / 'streamlit_app' / 'ui' / 'plain.py').read_text(encoding='utf-8')
    assert "if '<svg' in body:\n        st.markdown(" in src
    app = (ROOT / 'streamlit_app' / 'app.py').read_text(encoding='utf-8')
    paths = set(re.findall(r"url_path='([a-z-]+)'", app))
    for a in ('insiders', 'funds', 'foreign-investors', 'deals', 'stakes', 'results', 'ideas', 'investors', 'sectors', 'filings-all', 'company'):
        assert {a, a + '-full'} <= paths, a
    assert {'dashboard', 'today', 'situations', 'calendar', 'risks', 'raises', 'watchlist', 'track-record', 'data-health', 'glossary', 'method', 'ownership', 'investor-flows'} <= paths
    assert {a for _, g in plain.GROUPS for a, _ in g} | {a for a, _ in plain.MAIN if a} <= paths


def test_the_plain_words_for_a_card_leave_past_tests_out():
    from screens.plain.evidence_more import still_open
    assert still_open('the stock fell 27% within 5 sessions: find out why first; this kind is not measured ahead in our record (not measured)', 'research') == 'the stock fell 27% within 5 sessions: find out why first'
    assert still_open('this kind is not measured ahead in our record (thin)', 'research').startswith('Nothing open in the filings')
    assert still_open('', 'buy') == ''


def test_columns_keep_labels_inside_the_picture():
    from ui import plain
    svg = plain.columns([(f'{m} 26', v) for m, v in (('Jan', -17000), ('Feb', -200), ('Mar', -19973))], 'x')
    xs = [float(x) for x in re.findall(r'<text x="([\d.]+)"', svg)]
    assert xs and min(xs) > 5 and max(xs) < 345
    assert '₹0' in plain.divbars([('a', 0.0), ('b', 5)]) and plain.divbars([('a', 0.0), ('b', 5)]).count('<i ') == 1
