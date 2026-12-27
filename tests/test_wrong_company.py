"""A deal or a filing goes to the company it names, never to one whose symbol only opens the same way (whole-site audit, 27 Dec 2026)."""
import pandas as pd
import pytest

from insiders_clean.securities import SecurityMaster, is_rights_entitlement, names_agree


def master(rows, caps=()):
    nse = pd.DataFrame([{'isin': i, 'nse_symbol': s, 'name': n} for i, s, n in rows])
    m = SecurityMaster(nse_list=nse, market_cap_rows=list(caps))
    return m


ROWS = [('INE410P01011', 'NH', 'Narayana Hrudayalaya Limited'), ('INE821I01022', 'IRB', 'IRB Infrastructure Developers Limited'),
        ('INE423A01024', 'ADANIENT', 'Adani Enterprises Limited'), ('INE0LEZ01016', 'ATHER', 'Ather Energy Limited'),
        ('INE491A01021', 'CUB', 'City Union Bank Limited')]


@pytest.mark.parametrize('symbol,name', [('NHIT', 'National Highways Infra Trust'), ('IRBINVIT', 'IRB InvIT Fund'),
                                         ('CUBEINVIT', 'Cube Highways Trust')])
def test_a_trust_is_not_a_company_whose_symbol_it_opens_with(symbol, name):
    assert master(ROWS).resolve('nse', symbol, name=name) == (None, 'unmatched')


def test_a_longer_symbol_of_the_same_company_still_matches():
    m = master(ROWS)
    assert m.resolve('nse', 'ATHERENERG', name='Ather Energy Ltd') == ('INE0LEZ01016', 'prefix')
    assert m.resolve('nse', 'ATHERENERG') == ('INE0LEZ01016', 'prefix')     # no name printed: the only match, as before


@pytest.mark.parametrize('symbol', ['ADANIENT-RE', 'ADANIENT-RE1', 'adanient-re'])
def test_a_rights_entitlement_is_not_the_share(symbol):
    assert master(ROWS).resolve('nse', symbol, name='Adani Enterprises Limited') == (None, 'rights_entitlement')


def test_symbols_that_only_look_like_one():
    assert not any(map(is_rights_entitlement, ['BAJAJ-AUTO', 'ADANIENT', 'RE', None, '543210', 'CORE']))


def test_names_agree():
    assert names_agree('Ather Energy Ltd', 'Ather Energy Limited')
    assert not names_agree('IRB InvIT Fund', 'IRB Infrastructure Developers Limited')
    assert not names_agree('Party Cruisers Limited', 'Par Drugs And Chemicals Limited')


def capped(nse, bse, shares=100.0, close=76.0, days_old=0):
    m = master([('INE262A01018', 'HMT', 'HMT Limited')])
    m.records['INE262A01018'].update(nse_market_cap=nse, bse_market_cap=bse)
    day = pd.Timestamp('2026-12-24')
    m.use_shares(pd.DataFrame({'isin': ['INE262A01018'], 'quarter_end': [pd.Timestamp('2026-09-30')], 'total_shares': [shares]}),
                 pd.DataFrame({'isin': ['INE262A01018', 'X'], 'date': [day - pd.Timedelta(days=days_old), day], 'close': [close, 1.0]}))
    return m.record('INE262A01018')['market_cap'], m.cap_from_bse


def test_a_stale_nse_market_cap_gives_way_to_bse_when_shares_x_close_agrees():
    assert capped(2360.0, 7602.0) == (7602.0, {'INE262A01018'})


@pytest.mark.parametrize('nse,bse,kw', [(7600.0, 7602.0, {}), (7600.0, 2360.0, {}), (3800.0, 9999.0, {}),
                                        (2360.0, 7602.0, {'days_old': 40})])
def test_nse_is_kept_where_nothing_shows_it_wrong(nse, bse, kw):
    assert capped(nse, bse, **kw) == (nse, set())


def test_shares_x_close_is_used_where_neither_exchange_agrees_with_it():
    assert capped(2360.0, 9999.0) == (7600.0, set())      # HMT: NSE counts the listed shares, BSE an old price


def test_rights_rows_stay_in_the_deals_without_a_company():
    from insiders_clean.pipeline import run
    row = {'canonical_event_id': 'a', 'BD_SYMBOL': 'ADANIENT-RE', 'canonical_symbol': 'ADANIENT-RE', 'canonical_company': 'Adani Enterprises Limited',
           'canonical_client': 'Some Fund', 'canonical_side': 'BUY', 'canonical_quantity': '1000', 'canonical_price': '300',
           'canonical_event_date': '2025-11-26', 'canonical_isin': 'INE423A01024'}
    from insiders_clean.calendar import seed_state
    tables, report = run({('nse', 'bulk_deals'): pd.DataFrame([row])}, '2025-11-28', seed_state(),
                         nse_lists=(None, None))
    d = tables['deals'].iloc[0]
    assert pd.isna(d['isin']) and d['security_match'] == 'rights_entitlement' and d['flags'] == 'rights_entitlement'
    assert report['tables']['deals']['rights_entitlement_rows'] == 1


def test_the_writers_isin_is_refused_under_the_same_test():
    m = master(ROWS)
    assert m.writer_isin('INE410P01011', 'NHIT', 'National Highways Infra Trust') is None
    assert m.writer_isin('INE423A01024', 'ADANIENT-RE', 'Adani Enterprises Limited') is None
    assert m.writer_isin('INE0LEZ01016', 'ATHERENERG', 'Ather Energy Ltd') == 'INE0LEZ01016'
    assert m.writer_isin('INE999X01011', 'GONE', 'A Company No Longer Listed') == 'INE999X01011'


def test_a_split_moves_an_old_isin_to_the_one_the_company_has_today():
    m = master([('INE133A01011', 'AKZOINDIA', 'Akzo Nobel India Limited'), ('INE133A01029', 'JSWDULUX', 'JSW Dulux Limited'),
                ('INE410P01011', 'NH', 'Narayana Hrudayalaya Limited')])
    m.records['INE133A01029']['nse_market_cap'] = 1e11
    assert m.resolve('nse', 'AKZOINDIA')[0] == 'INE133A01029' and m.resolve('nse', isin='INE133A01011')[0] == 'INE133A01029'
    assert m.resolve('nse', 'NH')[0] == 'INE410P01011'


def test_time_stamps_are_kept_in_one_form():
    from insiders_clean.bse_events import one_form
    got = one_form(pd.Series(['04 Nov 2025', '2026-11-07T21:20:38.123', None]))
    assert got[0] == '2025-11-04T00:00:00' and got[1] == '2026-11-07T21:20:38' and got[2] is None
