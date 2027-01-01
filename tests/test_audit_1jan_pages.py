"""The page faults found in the audit of 1 January 2027, each drawn on invented companies. What they share: two pages answered one question from
different tables. So most of these draw every page that speaks of one company and compare the answers."""
from __future__ import annotations

import shutil

import pandas as pd
import pytest
import site_sample as s
from test_plain_pages import draw, site, text  # noqa: F401
from test_ui_pages import data_dir  # noqa: F401

CHARLIE, GOLF, DELTA = ('Charlie Homes', 'CHARLIEH'), ('Golf Projects', 'GOLFP'), ('Delta Stores', 'DELTAS')


@pytest.fixture()
def folder(site, tmp_path):  # noqa: F811
    shutil.copytree(site, tmp_path / 'x')
    return tmp_path / 'x'


def change(root, name, f):
    p = root / 'clean' / 'current' / f'{name}.parquet'
    f(pd.read_parquet(p)).to_parquet(p)


def chip(at, key, name):
    at.session_state[key] = name
    at.run()
    assert not at.exception
    return text(at)


def without(d, sym='CHARLIEH'):
    return d[~d['nse_symbol'].eq(sym)]


# ---- did an owner sell? ----

def test_my_stocks_and_the_company_page_agree_on_a_small_sale(folder, monkeypatch):
    change(folder, 'insider_trades', lambda d: s._frame(without(d), [s.trade(CHARLIE[0], 'C Builder', 'promoter', 'SELL', .9, '2026-12-22', 83)]))
    for module, q in (('mine', {'watch': CHARLIE[1]}), ('company', {'symbol': CHARLIE[1]})):
        t = draw(folder, monkeypatch, module, 'render', **q)[1]
        assert 'No owner has' not in t and 'no owner has' not in t, (module, t[:500])


def test_my_stocks_says_an_owners_sale_in_a_large_deal(folder, monkeypatch):
    x = s.deal(CHARLIE[0], 'Good Mutual Fund', 'mutual_fund', 'C Builder', 'individual', 93, '2026-12-22', 83)
    x[1]['client_is_promoter'] = True
    change(folder, 'insider_trades', without)
    change(folder, 'deals', lambda d: s._frame(d, x))
    for module, q in (('mine', {'watch': CHARLIE[1]}), ('company', {'symbol': CHARLIE[1]})):
        t = draw(folder, monkeypatch, module, 'render', **q)[1]
        assert 'sold' in t[:700] and 'o owner has sold' not in t, (module, t[:700])


def test_a_filing_made_today_is_known_to_every_page(folder, monkeypatch):
    change(folder, 'insider_trades', without)
    change(folder, 'filed_stakes', lambda d: d.assign(symbol=d['symbol'].replace(GOLF[1], CHARLIE[1]), isin=d['isin'].replace(s.ISIN[GOLF[0]], s.ISIN[CHARLIE[0]]),
                                                      percent_equity_traded=d['percent_equity_traded'] * 20, shares_traded=d['shares_traded'] * 20))
    for module, q in (('mine', {'watch': CHARLIE[1]}), ('company', {'symbol': CHARLIE[1]})):
        t = draw(folder, monkeypatch, module, 'render', **q)[1]
        assert 'filing of' in t and 'o owner has sold' not in t, (module, t[:700])


# ---- dates and offers ----

def test_an_open_takeover_is_on_the_dates_page_too(folder, monkeypatch):
    row = {'event_id': 'tt', 'symbol': DELTA[1], 'isin': s.ISIN[DELTA[0]], 'company': DELTA[0], 'offer_type': 'takeover', 'offer_price': 700., 'offer_open': pd.Timestamp('2026-12-28'),
           'offer_close': pd.Timestamp('2027-01-08'), 'status': 'active', 'accepted_price': None, 'times_tendered': None}
    pd.DataFrame([row]).to_parquet(folder / 'clean' / 'current' / 'tenders.parquet')
    assert DELTA[0] in draw(folder, monkeypatch, 'evidence_more', 'offers')[1]
    at, t = draw(folder, monkeypatch, 'evidence_more', 'dates')
    assert DELTA[0] in chip(at, 'dat_chip', 'Offers')


def test_an_open_buyback_is_shown_even_if_no_announcement_of_it_was_read(folder, monkeypatch):
    row = {'buyback_id': 'x', 'symbol': DELTA[1], 'isin': s.ISIN[DELTA[0]], 'company': DELTA[0], 'route': 'tender offer', 'offer_price': 700., 'record_date': pd.Timestamp('2026-12-12'),
           'offer_open': pd.Timestamp('2026-12-22'), 'offer_close': pd.Timestamp('2027-01-01')}
    change(folder, 'coming_offers', lambda d: d.iloc[0:0])
    change(folder, 'buybacks', lambda d: s._frame(d, [row]))
    t = draw(folder, monkeypatch, 'evidence_more', 'offers')[1]
    assert DELTA[0] in t and 'open 22 Dec to 1 Jan' in t


def test_a_split_after_the_issue_does_not_shrink_the_shares_that_come_free(folder, monkeypatch):
    i = s.ISIN[GOLF[0]]
    f = folder / 'artifacts' / 'prices_summary_slim.parquet'
    p = pd.read_parquet(f)
    p['last_split_date'], p['last_split_factor'] = pd.NaT, float('nan')
    p.loc[p['isin'].eq(i), ['n_splits', 'last_split_factor']] = [1, .1]
    p.loc[p['isin'].eq(i), 'last_split_date'] = pd.Timestamp('2026-08-10')
    p.to_parquet(f)
    change(folder, 'preferential_lockins', lambda d: d.assign(shares=d['shares'].where(~d['isin'].eq(i), d['shares'] / 10)))
    assert '40% of Golf Projects can be sold' in draw(folder, monkeypatch, 'evidence_more', 'dates')[1]


# ---- pledges ----

def test_a_promise_not_to_sell_is_not_a_pledge(folder, monkeypatch):
    change(folder, 'encumbrances', lambda d: d.assign(encumbrance_type=d['encumbrance_type'].where(~d['symbol'].eq('HOTELL'), 'Non-disposal undertaking')))
    change(folder, 'shareholding', lambda d: d.assign(promoter_pledge_pct=d['promoter_pledge_pct'].where(~d['symbol'].eq('HOTELL'), 0.)))
    assert 'Hotel Labs' not in draw(folder, monkeypatch, 'home', 'render')[1]


def test_a_missing_list_is_not_an_all_clear(folder, monkeypatch):
    (folder / 'artifacts' / 'company_snapshot.parquet').unlink()
    t = draw(folder, monkeypatch, 'evidence', 'warnings')[1]
    assert 'did not load' in t, t[:600]


# ---- filings ----

def test_a_row_we_hold_back_says_so_on_the_filings_page(folder, monkeypatch):
    x = s.trade(CHARLIE[0], 'C Builder', 'promoter', 'SELL', 5000, '2026-12-22', 83) | {'needs_review': True, 'flags': 'value_over_25pct_of_mcap'}
    change(folder, 'insider_trades', lambda d: s._frame(d, [x]))
    at, _ = draw(folder, monkeypatch, 'evidence_more', 'filings')
    t = chip(at, 'fil_chip', 'Owners sold')
    assert '5,000' not in t or 'held back: a figure in it looks wrong' in t


def test_a_new_symbol_keeps_the_companys_past(folder, site, monkeypatch):  # noqa: F811
    for n in ('sast', 'preferential', 'meetings', 'encumbrances'):
        change(folder, n, lambda d: d.assign(symbol=d['symbol'].replace({'GOLFP': 'OLDGOLF', 'HOTELL': 'OLDHOT'})))
    for sym in ('GOLFP', 'HOTELL'):
        a, b = (draw(x, monkeypatch, 'company', 'render', symbol=sym)[1] for x in (site, folder))
        i, j = a.find('Every filing'), b.find('Every filing')
        assert (i < 0) == (j < 0) and a[i:i + 600] == b[j:j + 600], sym


def test_a_half_filed_month_is_not_read_as_funds_leaving(folder, monkeypatch):
    g = s.ISIN[GOLF[0]]
    before = draw(folder, monkeypatch, 'company', 'render', symbol=GOLF[1])[1]
    for n in ('mf_changes', 'mf_stock_month'):   # the first file of a new month is from a house that never held it
        def add(d):
            x = d[d['month'].eq('2026-11') & d['isin'].ne(g)].assign(month='2026-12')
            return pd.concat([d, x[x['amc'].eq('sbi')] if 'amc' in x else x], ignore_index=True)
        change(folder, n, add)
    after = draw(folder, monkeypatch, 'company', 'render', symbol=GOLF[1])[1]
    cut = lambda t: t[t.find('Funds that hold it'):][:200]    # noqa: E731
    assert 'Funds that hold it' in before and cut(before) == cut(after)


def test_an_old_price_says_when_it_was(folder, monkeypatch):
    f = folder / 'artifacts' / 'prices_summary_slim.parquet'
    p = pd.read_parquet(f)
    p['last_date'] = pd.Timestamp('2026-12-28')
    p.loc[p['isin'].eq(s.ISIN[GOLF[0]]), 'last_date'] = pd.Timestamp('2026-11-03')
    p.to_parquet(f)
    assert 'The price is old, last traded 3 Nov' in draw(folder, monkeypatch, 'company', 'render', symbol=GOLF[1])[1]
    assert 'last traded' not in draw(folder, monkeypatch, 'company', 'render', symbol=CHARLIE[1])[1]


def test_about_keeps_contradictions_apart_from_rows_only_one_table_has():
    import pandas as pd
    from screens.plain import evidence_more as em
    t = pd.DataFrame({'check': ['rights', 'rights', 'rights', 'one_company_one_name_and_symbol'], 'kind': ['differs', 'missing', 'missing', 'differs'],
                      'first_seen': ['2026-12-01', '2027-01-01', '2026-12-01', '2026-12-01']})
    out = em.tables_agree(t, pd.Timestamp('2027-01-01'))
    said, gap = out.split('In one table and not the other')
    assert 'They say different things</b><b class="n">1<' in said and 'None new this week' in said
    assert '>2<' in gap and '1 of them first seen this week' in gap
