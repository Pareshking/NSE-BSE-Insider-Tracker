"""The plain pages (design of 27 Dec 2026): every one draws on invented companies, says what the data says, and drops nothing."""
from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

import pandas as pd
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
    yield site_sample.write(root)
    import streamlit as st     # the next module reads another folder: none of these tables may stay cached
    st.cache_data.clear()
    st.cache_resource.clear()


def text(at) -> str:
    out = ''.join(e.proto.body for e in at.main.get('html')) + ''.join(m.value for m in at.markdown)
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', out))


def draw(site, monkeypatch, module: str, fn: str, **q) -> tuple[AppTest, str]:
    monkeypatch.setenv('INSIDERS_LOCAL_DATA', str(site))
    monkeypatch.setenv('INSIDERS_NO_INAPP_LINKS', '1')
    monkeypatch.setattr('screens.ctx._now', lambda: pd.Timestamp('2026-12-29 10:00', tz='Asia/Kolkata'))   # the day the sample was drawn for: its offer closed on the real 30th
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
         ('evidence', 'insiders', ['shares now cost less than insiders paid', 'Net, day by day', 'largest first', 'C Builder Owner · 8.4 lakh at ₹82.00']),
         ('evidence', 'funds', ['Mutual funds bought', 'Month by month', 'One fund house']),
         ('fund_moves', 'render', ['Three fund houses new to Kilo Steel in November', 'the first time since April 2026', 'How we count', 'Bought by index funds only', 'Not compared: UTI']),
         ('evidence', 'foreign', ['Foreign money went into', 'Month by month', 'Which sectors they hold more of', 'Their large deals, day by day']),
         ('evidence', 'deals', ['Large deals, 23 Dec', 'Juliet Autos', 'bought less sold']),
         ('evidence', 'warnings', ['owners who pledged over 90%', 'Echo Solar 94%']),
         ('evidence', 'stakes', ['2 large holders cut, 1 added', 'Lines crossed']),
         ('evidence_more', 'investors', ['Find an investor', 'Good Mutual Fund']),
         ('evidence_more', 'sectors', ['Insiders bought most in consumer discretionary']),
         ('evidence_more', 'dates', ['40% of Golf Projects can be sold from 6 Jan']),
         ('evidence_more', 'offers', ['You can still buy into 1 buyback', 'Coming up', '7.7% below the offer', 'buy by 29 Dec', 'record date not set', 'New shares on sale now', 'Buying from the market now', 'New shares: up or down since?']),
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


def test_my_stocks_counts_one_stock_in_words(site, monkeypatch):
    _, t = draw(site, monkeypatch, 'mine', 'render', watch='ECHOS')
    assert 'Your one stock needs a look' in t and 'your 1 stocks' not in t, t[:600]
    _, t = draw(site, monkeypatch, 'mine', 'render', watch='ECHOS,HOTELL')
    assert re.search(r'of your 2 stocks needs? a look', t), t[:600]
    _, t = draw(site, monkeypatch, 'mine', 'render', watch='NOSUCH')
    assert 'None of your stocks is in our data' in t and '0 stocks' not in t, t[:600]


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


def test_new_and_exits_lists_by_kind_and_waits_for_its_table(site, monkeypatch, tmp_path):
    at, t = draw(site, monkeypatch, 'fund_moves', 'render')
    pick = at.main.get('button_group')[0]
    assert [o.content for o in pick.proto.options] == ['First buys', 'New listings', 'Sold all', 'Cut 70% or more']
    assert re.search('Kilo Steel .*SBI, Axis and HDFC|Kilo Steel .*SBI, HDFC and Axis', t) and 'We have this house only from July 2026' in t
    at.selectbox(key='ne_month').set_value('2026-09').run()
    t2 = text(at)
    assert not at.exception and 'end of September 2026' in t2 and 'Kilo Steel' not in t2
    root = tmp_path / 'none'
    shutil.copytree(site, root)
    (root / 'clean' / 'current' / 'mf_entries_exits.parquet').unlink()
    _, t = draw(root, monkeypatch, 'fund_moves', 'render')
    assert 'Fills after the next monthly fund run' in t


def test_an_offer_past_its_record_date_is_for_holders_and_not_over(site, monkeypatch, tmp_path):
    # Vedanta Aluminium, 1 Jan 2027: open 1 to 7 January, on no list of the page because NSE's own list had not reached it
    root = tmp_path / 'hand'
    shutil.copytree(site, root)
    cur = root / 'clean' / 'current'
    o = pd.read_parquet(cur / 'coming_offers.parquet')
    who = o['symbol'].eq('JULIETA')
    o.loc[who, 'state'], o.loc[who, 'record_date'], o.loc[who, 'last_day_to_buy'] = 'hand_in', pd.Timestamp('2026-12-24'), pd.Timestamp('2026-12-23')
    o.to_parquet(cur / 'coming_offers.parquet')
    bb = pd.read_parquet(cur / 'buybacks.parquet')
    def dates(first, last):
        row = {'buyback_id': 'x', 'symbol': 'JULIETA', 'isin': o.loc[who, 'isin'].iloc[0], 'company': 'Juliet Autos', 'route': 'tender offer', 'record_date': pd.Timestamp('2026-12-24'), 'offer_open': pd.Timestamp(first), 'offer_close': pd.Timestamp(last)}
        pd.concat([bb, pd.DataFrame([row])], ignore_index=True).to_parquet(cur / 'buybacks.parquet')
        return draw(root, monkeypatch, 'evidence_more', 'offers')[1]
    t = draw(root, monkeypatch, 'evidence_more', 'offers')[1]
    assert 'For holders: hand in your shares' in t and 'dates not in yet, only if you held it on 24 Dec' in t, t[:900]
    t = dates('2026-12-29', '2027-01-04')
    assert 'only for people who already held' in t and 'open 29 Dec to 4 Jan, only if you held it on 24 Dec' in t, t[:900]
    t = dates('2026-12-30', '2027-01-05')
    assert 'only for people who already held' not in t and 'open 30 Dec to 5 Jan' in t, t[:900]
    assert 'hand in your shares' not in dates('2026-12-26', '2026-12-28')


def test_takeover_offers_on_the_offers_page_the_dates_and_the_company(site, monkeypatch, tmp_path):
    # Yes Bank, 30 Dec 2026: an offer at 22.10 was announced and on no page; NSE's own list starts the day an offer opens
    _, t = draw(site, monkeypatch, 'evidence_more', 'offers')
    assert 'Three are on. One pays more than today’s price.' in t and 'only part of your shares may be taken' in t and 'Approvals can take months' in t, t[:1500]
    assert 'planned 5 Feb to 18 Feb, can move' in t and 'opens 5 Jan, closes 18 Jan' in t and 'Travel Holdings Limited' in t and '3 buyers, named in the filing' in t
    assert 'price not read' in t and 'The filing is a scan with no text we could read' in t and 'most takeover offers' not in t
    assert t.index('Hotel Labs') < t.index('Golf Projects', t.index('Takeover offers'))   # dates set before only announced
    at, _ = draw(site, monkeypatch, 'evidence_more', 'dates')
    at.pills[0].set_value('Offers').run()
    t = text(at)
    assert 'Takeover offer opens' in t and 'Last day of the takeover offer' in t and '5 Feb' not in t   # planned dates are on no calendar
    _, t = draw(site, monkeypatch, 'company', 'render', symbol='GOLFP')
    assert 'Takeover offer at ₹18' in t and 'If everyone sells to it' in t, t[:900]
    assert 'Takeover offer' not in draw(site, monkeypatch, 'company', 'render', symbol='ALPHAP')[1]
    root = tmp_path / 'open'
    shutil.copytree(site, root)
    f = root / 'clean' / 'current' / 'takeover_offers.parquet'
    x = pd.read_parquet(f)
    x.loc[x['symbol'].eq('HOTELL'), ['opens', 'closes']] = [pd.Timestamp('2026-12-22'), pd.Timestamp('2026-12-31')]
    x.to_parquet(f)
    _, t = draw(root, monkeypatch, 'evidence_more', 'offers')
    assert 'open now, hand in by 31 Dec' in t and 'open today' in t.split('Buybacks, takeovers')[0], t[:900]
    f.unlink()
    assert 'None on now' in draw(root, monkeypatch, 'evidence_more', 'offers')[1]


def test_rights_issues_and_delistings_say_what_doing_nothing_costs(site, monkeypatch):
    # a holder loses by doing nothing in both: 700 a share, 1 new at 350 for every 4, is 630 after, and the right for each old share is worth 70
    from screens.plain import holder_offers as ho
    assert ho.worth(700, 350, 1, 4, True) == {'after': 630, 'right': 280, 'lose': 70} and ho.worth(630, 350, 1, 4, False)['lose'] == 70 and ho.worth(45, 54, 2, 7, False)['lose'] == 0
    _, t = draw(site, monkeypatch, 'evidence_more', 'offers')
    r = t[t.index('Rights issues'):t.index('Leaving the exchange', t.index('Rights issues'))]
    assert 'buy by 4 Jan to get it' in r and 'You give up about ₹70.00 on each share you hold' in r and 'About ₹630' in r, r
    assert 'apply by 31 Dec' in r and 'No: the new shares cost more than the market price' in r and 'One more is planned, no price yet' in r, r
    d = t[t.index('Leaving the exchange', t.index('Rights issues')):]
    assert 'lowest allowed, not final' in d and 'opens 7 Jan, closes 13 Jan' in d and 'sell to the buyer by 4 Dec 2027' in d, d[:1500]
    at, _ = draw(site, monkeypatch, 'evidence_more', 'offers')
    next(q for q in at.pills if 'To shareholders' in q.options).set_value('To shareholders').run()
    assert '3:10 new for old' in text(at)     # an issue on BSE alone, once its shares are in
    at, _ = draw(site, monkeypatch, 'evidence_more', 'dates')
    at.pills[0].set_value('Offers').run()
    t = text(at)
    assert 'Last day to buy for the rights issue' in t and 'Last day to sell the right' in t and 'Last day to bid in the offer to leave the exchange' in t, t[:900]
    _, t = draw(site, monkeypatch, 'company', 'render', symbol='KILOS')
    assert 'Rights issue at ₹350' in t and 'If you do nothing' in t, t[:900]


def test_no_missing_figure_of_an_offer_breaks_the_page(site, tmp_path, monkeypatch):
    # 2 Jan 2027, live: a finished rights issue whose letter was not read had no ratio, and the whole Offers page stopped
    import shutil

    import pandas as pd
    root = tmp_path / 's'
    shutil.copytree(site, root)
    f = next(root.rglob('holder_offers.parquet'))
    x = pd.read_parquet(f)
    must = {'offer_id', 'kind', 'symbol', 'isin', 'company', 'state'}
    for cols in (['new', 'held'], ['price', 'price_is'], ['opens', 'closes'], ['last_day_to_buy', 'sell_by', 'record_date'], ['amount', 'file_url', 'filed_on', 'reason'], ['announced_on', 'last_filed_on', 'allotted_on'], [c for c in x if c not in must]):
        y = x.copy()
        y[cols] = None
        y = y.astype({c: x[c].dtype for c in cols if str(x[c].dtype).startswith(('float', 'datetime'))})
        y.to_parquet(f)
        _, t = draw(root, monkeypatch, 'evidence_more', 'offers')
        assert 'Leaving the exchange' in t and 'nan' not in t.lower().replace('finan', '') and 'NaT' not in t, (cols, t[-600:])


def test_a_share_that_has_left_the_exchange_keeps_its_last_way_out(site, tmp_path, monkeypatch):
    # 2 Jan 2027: no market size once it has left, so the Rs 100 Cr rule hid Elpro's and Hitech's exit price from the people still holding
    import shutil

    import pandas as pd
    root = tmp_path / 's'
    shutil.copytree(site, root)
    x = pd.read_parquet(root / 'clean' / 'current' / 'holder_offers.parquet')
    sec = pd.read_parquet(root / 'clean' / 'current' / 'securities.parquet')
    out = set(x.loc[x['state'].isin(['exit', 'dates_set']), 'isin'])
    assert len(out) == 2
    pd.DataFrame({'isin': sec['isin'], 'in_universe': ~sec['isin'].isin(out)}).to_parquet(root / 'clean' / 'current' / 'universe.parquet')
    _, t = draw(root, monkeypatch, 'evidence_more', 'offers')
    d = t[t.index('Leaving the exchange', t.index('Rights issues')):]
    assert 'sell to the buyer by 4 Dec 2027' in d and 'Echo Solar' in d and 'Juliet Autos' not in d, d[:900]


def test_one_lakh_in_a_takeover():
    from screens.plain import takeovers as tk
    gain, fall = tk.lakh(37, 47)
    assert round(gain) == 17390 and round(fall, 1) == 27.6 and tk.lakh(37, -3) is None and tk.lakh(100, 10)[1] is None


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


def test_the_price_since_an_issue_reads_from_the_price_paid(site, monkeypatch):
    # Hubtown, Dec 2026: sold to institutions at 219.40, 159.47 now, is 27% lower; the page said 38% higher
    import pandas as pd
    from screens import ctx as cx
    from screens.plain import evidence_more as m
    row = {'stage': 'listing', 'isin': 'X', 'symbol': 'X', 'company': 'X', 'allotment_date': '2026-12-11', 'issue_price': 219.4, 'latest_close': 159.47, 'amount_raised': 6e9, 'vs_market': (219.4 / 159.47 - 1) * 100}
    monkeypatch.setattr(m.store, 'table', lambda n: pd.DataFrame([row]) if n == 'qip' else pd.DataFrame())
    monkeypatch.setattr(cx, 'qip_rows', lambda x, _: x)
    monkeypatch.setattr(m.c, 'name', lambda *a: 'X')
    monkeypatch.setattr(m.c, 'href', lambda *a: '')
    ctx = type('C', (), {'ref': '2026-12-25', 'prices': None})()
    d = m._offers.__wrapped__(ctx, 'k')
    assert round(d['rows'][0]['mv'], 1) == -27.3 and (d['qb'], d['qn']) == (1, 1)


def test_an_owners_own_lock_is_not_a_warning():
    # HDFC Life, 14 Jan 2027: the 50% that comes free is HDFC Bank's old holding
    import pandas as pd
    from screens import facts
    from insiders_clean import week
    mine = facts.owners_locks(type('C', (), {'preferential': pd.DataFrame({'app_id': ['a', 'b'], 'allottee_category': ['PROMOTER', 'MIXED']})})())
    g = lambda i, who=None: pd.DataFrame({'app_id': [i], 'who': [who]})  # noqa: E731
    assert facts.owners_lock(g('a'), mine) and facts.owners_lock(g('b', 'Promoters'), mine) and not facts.owners_lock(g('b'), mine)
    lock = {'isin': 'H', 'name': 'H', 'pct': 50.0, 'when': '14 Jan'}
    assert week.careful([], [{**lock, 'owners': True}], [], []) == [] and len(week.careful([], [lock], [], [])) == 1


def test_the_governments_sale_is_said():
    # SAIL, Dec 2026: "no owner has sold" stood above a 4,510 Cr sale by the Government
    import pandas as pd
    from insiders_clean import plain_words as w
    f = {'gov_sold': {'value': 4510e7, 'pct': 6.95, 'day': pd.Timestamp('2026-12-15')}}
    assert w.say(f).startswith('The Government sold ₹4,510 Cr of its shares') and 'No other owner' in w.say(f)
    assert w.bad(f)[0][0] == 'Owner sold'
    assert w.lender('CTL Trusteeship Limited Lender - Poonawalla Fincorp Limited') == 'CTL Trusteeship Ltd for Poonawalla Fincorp Ltd'
    assert w.lender('Axis Trustee Services Limited') == 'Axis Trustee Services Ltd'
    assert w.lender('Equity Shares are pledged by promoter as an additional security') == 'Lender not named clearly in the filing'
    assert w.person('Jovial Investment And Trading Company PrivateLtd', 60) == 'Jovial Investment And Trading Company Pvt Ltd'


def test_an_insiders_row_names_each_person_and_what_was_taken_off(monkeypatch):
    from types import SimpleNamespace

    from screens.plain import evidence as e
    day = pd.Timestamp('2026-12-30')
    row = lambda n, side, v, q: {'isin': 'I', 'side': side, 'person_role': 'promoter', 'person_name': n, 'seen': day, 'value': v, 'quantity': q}  # noqa: E731
    t = pd.DataFrame([row('A B', 'BUY', 6e7, 6e5), row('C D', 'BUY', 4e7, 4e5), row('A B', 'SELL', 2e7, 2e5), {**row('A B', 'BUY', 9e7, 9e5), 'seen': pd.Timestamp('2026-11-01')}])
    monkeypatch.setattr(e.facts, 'rows', lambda *a: t)
    monkeypatch.setattr(e.c, 'key', lambda ctx: 'k')
    r = {'isin': 'I', 'side': 'BUY', 'people': ['A B', 'C D'], 'promoter_group': True, 'value': 8e7, 'other_value': 2e7, 'shares': 8e5, 'avg_price': 100.0}
    h = e._insider_legs(SimpleNamespace(eligible=t, ref=pd.Timestamp('2026-12-31')), r, 'main')
    assert h.count('tg buy') == 2 and '<b>₹6 Cr</b>' in h and '<b>₹4 Cr</b>' in h and 'Owner · 6 lakh at ₹100' in h
    assert 'The same owners' in h and '<b>₹2 Cr</b>' in h and h.count('tg sell') == 1
    whole = e._insider_legs(SimpleNamespace(eligible=t, ref=pd.Timestamp('2026-12-31')), {**r, 'value': 5e7}, 'main')   # the lines would not add up to the row
    assert whole.count('tg buy') == 1 and 'A B and C D' in whole and '<b>₹5 Cr</b>' in whole


def test_a_deal_is_a_line_for_each_name():
    """Kilburn and Shadowfax, 31 Dec 2026: "Carnelian… and 2 others bought" hid the others (owner, 1 Jan 2027: a list, not a sentence)."""
    from screens.plain import company, evidence as e
    row = lambda n, v, t, sure='high', own=False: {'client_name': n, '_v': v, 'quantity': v * 1e7 / 325.05, 'client_type': t, 'client_type_confidence': sure, '_own': own}  # noqa: E731
    buy = pd.DataFrame([row('HELIOS MUTUAL FUND', 27, 'mutual_fund'), row('AXIS MAX LIFE INSURANCE LIMITED', 25, 'insurer')])
    sell = pd.DataFrame([row('A B', 52, 'individual', 'low', True)])
    h = e._legs(buy, sell)
    assert h.count('class="tg buy"') == 2 and h.count('class="tg sell"') == 1 and 'Mutual fund · 8.3 lakh at ₹325' in h and 'Owner · 16 lakh at ₹325' in h
    firm = e._legs(pd.DataFrame([row('CARNELIAN ASSET MANAGEMENT & ADVISORS PRIVATE LIMITED A/C CARNELIAN CAPITAL COMPOUNDER FUND', 62, 'corporate')]), sell)
    assert 'Money manager' in firm and 'Compounder Fund' in firm
    guess = e._legs(pd.DataFrame([row(f'N{i}', 9 - i, 'broker', 'low') for i in range(5)]), sell.iloc[0:0])
    assert 'Seller not named' in guess and 'Broker' not in guess and 'and 2 more, ₹11 Cr' in guess
    b = company._deal_legs([('Buyers named', '2 buyers'), ('Bought: HELIOS MUTUAL FUND', '₹27 Cr · 8.3 lakh shares'), ('Sold: A B', '₹27 Cr · 8.3 lakh shares')])
    assert 'Helios Mutual Fund<small>8.3 lakh shares</small>' in b and '<b>₹27 Cr</b>' in b and 'not named' not in b


def test_sebi_note_compares_on_sebis_basis():
    """27 Dec 2026: SEBI counts trades in the market, so ours beside it is the shares as filed less new issues; a day SEBI left blank is named."""
    import pandas as pd
    from screens.plain.evidence import sebi_note
    m = pd.Period('2026-07', 'M')
    s = sebi_note(m, 11598.0, (21000.0, 7213.0), [pd.Timestamp('2026-07-24'), pd.Timestamp('2026-07-25'), pd.Timestamp('2026-11-06')])
    assert 'counted the same way' in s and '7,213' in s and 'no figure for 24 Jul' in s and '25 Jul' not in s and 'Nov' not in s
    old = sebi_note(m, -5.0, None, [])
    assert 'sold in the market' in old and 'counted the same way' not in old and 'no figure' not in old


def test_placements_and_thin_days_are_named_beside_sebis_figure():
    """28 Dec 2026: 11,952 Cr of July's fund buying was given in placements, and SEBI shows 84 Cr for 31 July."""
    import pandas as pd
    from screens.plain.evidence import sebi_note, thin_days
    f = pd.DataFrame({'date': pd.to_datetime(['2026-07-29', '2026-07-30', '2026-07-31', '2026-08-02', '2026-08-03']), 'buy_cr': [14301., 14905, 84, 90, 8597], 'sell_cr': [14080., 15677, 109, 90, 10014]})
    thin = thin_days(f, '2026-07')
    assert [str(d)[:10] for d in thin] == ['2026-07-31'] and thin_days(f, '2026-08') == []      # a Sunday session is short by nature
    s = sebi_note(pd.Period('2026-07', 'M'), 11598.0, (19298.0, 9878.0, 11952.0), [], thin)
    assert '11,952' in s and 'almost nothing for 31 Jul' in s and 'the files do not mark those' not in s


def test_pages_that_look_ahead_count_from_today_not_the_last_filing():
    """28 Dec 2026, a Monday: the last filing was Friday's, and the Calendar called Friday's events "today"."""
    from types import SimpleNamespace

    from screens.ctx import looking_from
    ctx = SimpleNamespace(ref=pd.Timestamp('2026-12-25'))
    assert looking_from(ctx, pd.Timestamp('2026-12-28 08:00', tz='Asia/Kolkata')) == pd.Timestamp('2026-12-28')
    assert looking_from(ctx, pd.Timestamp('2027-03-01', tz='Asia/Kolkata')) == pd.Timestamp('2026-12-25')     # a copy too old to look ahead from
    assert looking_from(ctx, pd.Timestamp('2026-12-01', tz='Asia/Kolkata')) == pd.Timestamp('2026-12-25')


def test_a_price_from_before_a_split_says_what_it_is_now():
    from screens.company import _since_split
    assert '250' in _since_split({'offer_price': 2500.0, 'price_now_basis': 250.0}) and 'after the split' in _since_split({'offer_price': 2500.0, 'price_now_basis': 250.0})
    assert _since_split({'offer_price': 2500.0, 'price_now_basis': 2500.0}) == '' == _since_split({'offer_price': None})


def test_shares_given_into_a_buyback_are_named():
    """28 Dec 2026: Infosys' buyback of November 2025 reads as Rs 8,435 Cr of fund selling in December."""
    import pandas as pd
    from screens.buybacks import tendered
    from screens.plain.evidence import buyback_note
    bb = pd.DataFrame({'symbol': ['INFY', 'INFY', 'TCI', 'INFY'], 'route': ['tender offer', 'open market', 'tender offer', 'tender offer'],
                       'offer_close': [pd.Timestamp('2025-11-26').date(), pd.Timestamp('2026-01-05').date(), pd.Timestamp('2026-10-22').date(), None], 'offer_price': [1800.0, 1500.0, 960.0, 1.0]})
    x = tendered(bb, 'INE009A01021', 'infy')
    assert x.to_dict('records') == [{'month': '2025-12', 'price': 1800.0}]
    assert tendered(bb, 'INE009A01021').empty and tendered(pd.DataFrame(), 'X').empty
    assert '1,800' in buyback_note(1800.0) and 'count here as sold' in buyback_note(None)


def test_the_latest_day_of_deals_comes_first(site, monkeypatch):
    # 28 Dec 2026: 20 of the week's 76 names had their deal that day, and the list by size hid them
    at, t = draw(site, monkeypatch, 'evidence', 'deals')
    assert at.pills[0].options[:2] == ['Latest day', 'This week'] and 'Good Mutual Fund' not in t
    at.pills[0].set_value('This week').run()
    assert 'Good Mutual Fund' in text(at)


def test_a_longer_list_is_not_held_to_the_first_lists_dates():
    """Insiders, 1 Jan 2027: the date box kept the week of the list it was first drawn for, so "30 days, sales" showed 4 names and hid the rest."""
    from streamlit.testing.v1 import AppTest

    def page():
        import pandas as pd
        from ui import plain as p
        days = [('week', d) for d in range(25, 32)] + [('month', d) for d in (None, *range(1, 32))]
        p.listing('zz', [('Week', 'week', 'w'), ('Month', 'month', 'm')], pd.DataFrame([{'tag': k, 'name': f'{k}{d}', 'right': '', 'date': pd.Timestamp(2026, 12, d) if d else pd.NaT} for k, d in days]), 'find', first=10)
    at = AppTest.from_function(page, default_timeout=30)
    at.run()
    assert not at.exception
    at.pills[0].set_value('Month').run()
    at.button[0].click().run()
    assert 'month1 ' in text(at) and 'monthNone' in text(at)


def test_a_share_sale_is_a_warning(site, monkeypatch):
    at, _ = draw(site, monkeypatch, 'evidence', 'warnings')
    at.pills[0].set_value('New shares on sale').run()
    assert 'from ₹13.41' in text(at) and 'opened 23 Dec' in text(at)


def test_a_dividend_is_shown_before_its_day(site, monkeypatch):
    at, _ = draw(site, monkeypatch, 'evidence_more', 'dates')
    at.pills[0].set_value('Dividends and splits').run()
    assert 'Rs 6 Per Share' in text(at) and '6.0000' not in text(at)


def test_owners_trades_read_from_the_letter_are_listed_apart(site, monkeypatch):
    """HFCL and Edelweiss, December 2026: owners bought for weeks before an exchange's list said so."""
    draw(site, monkeypatch, 'evidence', 'insiders')
    from screens.ctx import load
    from screens.plain import evidence
    got = {r['Company']: r for r in evidence._just_filed(load())}
    a, g = got['Alpha Pipes'], got['Golf Projects']
    assert a['right'].endswith('bought') and a['a'].startswith('Valued at today') and 'Open the filing' in a['det'] and 'Owner Person' in a['Who']
    assert g['right'].endswith('sold') and g['warn']
    assert 'Owner Person' in a['mid'] and 'about ₹' in a['mid'] and ' at ₹' not in a['mid'] and 'tg sell' in g['mid']   # no price in the letter, so none is shown


def test_a_number_typed_into_a_name_is_not_shown():
    from insiders_clean import plain_words as w
    assert w.person('Boon Investment and Trading Company Private Limited U65923MH2010PTC202488', 110) == 'Boon Investment and Trading Company Pvt Ltd'
    assert w.person('SOME HOLDER (PAN: ABCDE1234F)') == w.person('SOME HOLDER - ABCDE1234F') == 'Some Holder'
    assert w.person('Pan Asia Trust 2019') == 'Pan Asia Trust 2019'


def test_an_offer_inside_its_planned_days_is_not_said_to_have_passed():
    from screens.plain import takeovers as tk
    r = lambda a, b: {'opens': a, 'closes': b, 'dates_firm': False, 'stage': 'draft'}  # noqa: E731
    ref = pd.Timestamp('2027-01-01')
    assert tk._dates(r('2026-12-24', '2027-01-07'), ref) == 'was planned 24 Dec to 7 Jan, no opening notice found yet: ask your broker'
    assert 'have passed' in tk._dates(r('2026-12-14', '2026-12-28'), ref)
    assert 'can move' in tk._dates(r('2027-01-15', '2027-01-29'), ref)
