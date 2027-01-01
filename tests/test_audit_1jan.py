"""The cleaning rules changed by the audit of 1 January 2027, each stated as the real-world fact it stands for, and the nightly check of our own
tables against each other. (The pages' faults: test_audit_1jan_pages.py.)"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pandas as pd
from test_issues import IN_P, LIST, frame, pref

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / 'scripts'), str(Path(__file__).resolve().parents[1])]
import cross_check_run  # noqa: E402
import r2_writer  # noqa: E402

from insiders_clean import coming, cross_check, issues, sast  # noqa: E402


# ---- who holds as a lender, and who owns ----

def test_a_familys_trust_owns_and_a_lenders_trustee_does_not():
    for own in ('Sajjan Jindal Family Trust', 'Ravi Agrawal Trust', 'Sunrise Family Trust through its trustee Mr A B'):
        assert not sast.is_lender(own), own
    for lender in ('IDBI Trusteeship Services Limited', 'Catalyst Trusteeship Limited', 'Axis Trustee Services Ltd', 'Vistra ITCL (India) Limited'):
        assert sast.is_lender(lender), lender
    assert not sast.is_lender('HDFC Trustee Company Limited A/C HDFC Flexi Cap Fund')


def test_every_page_and_table_asks_the_same_question_about_lenders():
    root, own = Path(__file__).resolve().parents[1], 0
    for f in [*(root / 'insiders_clean').glob('*.py'), *(root / 'streamlit_app').rglob('*.py')]:
        own += f.name != 'sast.py' and 'def is_lender' in f.read_text(encoding='utf-8')
    assert own == 0


# ---- new shares and their approval ----

def listing_after(days, instrument, proposed=2_000_000, minimum=10.0):
    posted = pd.Timestamp('2026-10-12') - pd.Timedelta(days=days)
    df = issues.normalise(frame(pref('In-Principle', 1, posted=f'{posted:%d-%b-%Y}'.upper(), **IN_P), pref('Listing Stage', 2, posted='12-OCT-2026', **LIST)), 'preferential')
    ip = df['stage'].eq('in_principle')
    df['instruments'] = pd.Series(instrument, index=df.index).where(ip, None)
    df['securities_proposed'] = pd.Series(float(proposed), index=df.index).where(ip)
    df['icdr_min_price'] = pd.Series(minimum, index=df.index).where(ip)
    return issues.link_stages(df).set_index('stage').loc['listing', 'link_status']


def test_warrants_turn_into_shares_up_to_18_months_later():
    assert listing_after(400, 'Warrants') == 'linked'
    assert listing_after(400, 'Equity Shares') == 'no_in_principle_in_data'        # shares approved 400 days ago are another issue
    assert listing_after(700, 'Warrants') == 'no_in_principle_in_data'             # past the 18 months the law gives
    assert listing_after(400, 'Warrants', proposed=10) == 'no_in_principle_in_data'        # more shares than the warrants could give
    assert listing_after(400, 'Warrants', minimum=1e6) == 'no_in_principle_in_data'        # under the lowest price allowed
    assert listing_after(60, 'Equity Shares') == 'linked'


# ---- buybacks ----

def test_a_tender_offer_ends_by_trading_days():
    # the record date, then up to 4 trading days to open and 5 open (SEBI). Vedanta Aluminium: record date 29 Dec 2026, closed 7 Jan
    assert coming.hand_in_end(date(2026, 12, 29)) == pd.Timestamp('2027-01-11')
    assert coming.hand_in_end(date(2026, 12, 29), ['2027-01-04']) == pd.Timestamp('2027-01-12')
    assert coming.hand_in_end(None) is None


def test_a_board_meeting_to_consider_a_buyback_is_not_an_offer():
    assert not coming.TOLD.search('Board Meeting Intimation | to consider and approve a proposal for buyback of equity shares')
    for said in ('Outcome of Board Meeting | Buyback', 'Buyback | the Board has approved the buyback', 'Record Date | Buyback'):
        assert coming.TOLD.search(said), said


# ---- the link to the filing ----

def test_the_filings_link_does_not_make_a_known_trade_new():
    row = {'symbol': 'AAA', 'acqName': 'X', 'appId': '1', 'buyQuantity': '5'}
    assert r2_writer.canonical_event_id('nse', 'insider_trading', row) == r2_writer.canonical_event_id('nse', 'insider_trading', {**row, 'xmlFileName': 'https://x/1.xml'})


def test_a_filing_that_did_not_download_is_named(monkeypatch):
    import nse_insider

    class No:
        status_code, text, content, headers = 503, '', b'', {}
    monkeypatch.setattr(nse_insider.session, 'get', lambda *a, **k: No())
    monkeypatch.setattr(nse_insider.time, 'sleep', lambda s: None)
    f = {'symbol': 'AAA', 'xmlFileName': 'https://x/1.xml'}
    assert nse_insider.fetch_and_parse(f) == [] and f['_why'] == 'HTTP 503'


# ---- our tables against each other ----

TODAY = pd.Timestamp('2027-01-01')
OFFER = {'isin': 'INE1', 'symbol': 'VAML', 'route': 'tender offer', 'offer_open': '2027-01-01', 'offer_close': '2027-01-07', 'record_date': '2026-12-29', 'offer_price': 425.0}
TOLD = {'isin': 'INE1', 'symbol': 'VAML', 'kind': 'buyback', 'route': 'tender', 'announced_on': '2026-12-22', 'record_date': '2026-12-29', 'price': 425.0, 'state': 'over'}


def compare(told, offer=OFFER):
    tabs = {'buybacks': pd.DataFrame([offer]), 'coming_offers': pd.DataFrame([told]), 'tenders': pd.DataFrame(columns=['isin', 'symbol', 'offer_type', 'offer_open', 'offer_close', 'offer_price']),
            'universe': pd.DataFrame([{'isin': 'INE1', 'in_universe': True}])}
    return cross_check.run(lambda n: tabs[n], TODAY, only=('offer_state_and_window',))


def test_an_offer_called_over_while_its_own_days_are_running_is_found():
    x, n = compare(TOLD)
    assert n == {'offer_state_and_window': 1} and x['first'].iloc[0] == 'state over' and 'open 01 Jan 2027' in x['second'].iloc[0]
    assert compare({**TOLD, 'state': 'hand_in'})[1] == {'offer_state_and_window': 0}
    assert 'price' in compare({**TOLD, 'state': 'hand_in', 'price': 452.0})[0]['first'].iloc[0]


def test_one_check_that_breaks_is_said_and_hides_no_other():
    _, n = cross_check.run(lambda name: pd.DataFrame({'isin': ['INE1'], 'in_universe': [True]}), TODAY)
    assert len(n) == len(cross_check.CHECKS) and any(isinstance(v, str) and v.startswith('stopped') for v in n.values())


def test_a_disagreement_keeps_the_day_it_was_first_seen():
    x, _ = compare(TOLD)
    old = cross_check_run.with_first_seen(x, None, '2026-12-31')
    assert cross_check_run.with_first_seen(x, old, '2027-01-01')['first_seen'].tolist() == [pd.Timestamp('2026-12-31')]
    assert cross_check_run.with_first_seen(x.iloc[0:0], old, '2027-01-01').empty


def test_two_trades_in_one_file_are_two_though_the_second_names_no_type():
    import nse_insider as n
    tag = lambda k, c, v: f'<in-bse-co:{k} contextRef="{c}">{v}</in-bse-co:{k}>'    # noqa: E731
    first = tag('TypeOfInstrument', 'A', 'Equity') + tag('NameOfThePerson', 'A', 'P') + tag(n.SHARES_TAG, 'A', '40000000') + tag('ModeOfAcquisitionOrDisposal', 'A', 'Pledge Release')
    second = tag('NameOfThePerson', 'B', 'P') + tag(n.SHARES_TAG, 'B', '24881500') + tag('ModeOfAcquisitionOrDisposal', 'B', 'Pledge Release')
    got = n.parse_disclosures(tag('NameOfTheCompany', 'D', 'Co') + first + second)
    assert [(r[n.SHARES_TAG], r['securityType'], r['company'], r['NameOfThePerson']) for r in got] == [('40000000', 'Equity', 'Co', 'P'), ('24881500', 'Equity', 'Co', 'P')]
    assert len(n.parse_disclosures(first + tag('NameOfThePerson', 'A2', 'P'))) == 1


def test_two_trades_of_one_filing_are_never_a_repeat():
    from insiders_clean.insider import _refiled_with_other_holdings as again
    key = ['isin', 'person_id', 'side', 'quantity', 'value', 'holding_before', 'holding_after']
    two = pd.DataFrame([{'isin': 'I', 'person_id': 'p', 'side': 'BUY', 'quantity': 3600., 'value': 173160., 'holding_before': b, 'holding_after': b + 3600, 'app_id': a} for a, b in (('5287', 7290163.), ('5287', 7270913.))])
    assert not len(again(two, key))
    assert list(again(two.assign(app_id=['5288', '5287']), key)) == [1]


def test_bses_copy_goes_with_the_filing_nse_replaced_even_in_other_words(master, calendar, report):
    from test_audit_data_layer import bse, nse, run
    code = master.record(master.resolve('nse', 'HCLTECH')[0])['bse_code']
    n = lambda app, qty, after, **k: nse('Ravi Kumar Shah', qty, qty * 1400, '2026-09-04', '2026-09-04', b=101050, a=after, app=app, **k)    # noqa: E731
    first, again = n('9001', 1127, 102177), n('9002', 605, 101655, prev='9001', bcast='10-Sep-2026 16:00:00')
    copy = bse(code, 'Ravi K Shah', 1127, 1127 * 1400, '2026-09-04', b=101050, a=102177)      # BSE spells the name another way
    out = run(master, calendar, report, [first, again], [copy])
    assert out.loc[out['is_primary'].astype(bool), 'quantity'].tolist() == [605]
    out = run(master, calendar, report, [n('9003', 1127, 102177)], [copy])      # a filing nobody replaced stays, with its copy
    assert out.loc[out['is_primary'].astype(bool), 'quantity'].tolist() == [1127]
