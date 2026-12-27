"""BSE's old insider table read for the signals (insiders_clean/old_insider.py, docs/EARLY_TEST.md)."""
import numpy as np
import pandas as pd
from insiders_clean import old_insider as oi

C92 = ['scrip_code', 'Insider_name', 'transaction_date', 'Buy_Sell', 'Quantity', 'Quantity_after', 'Perc_After', 'Flag', 'FLD_MODE', 'BroadcastDTtm']
C15 = ['Security Code', 'Name of Person', 'Category of person', 'Number of Securities Acquired/Disposed/Pledge etc.', 'Number of Securities held Prior to acquisition/Disposed',
       'Number of Securities held Post  acquisition/Disposed/Pledge etc', 'Post-Transaction % of Shareholding', 'Transaction Type ( Buy/Sale/Pledge/Revoke/Invoke)',
       'Date of acquisition of shares/sale of shares/Date of Allotment( To date  )', 'Mode of Acquisition', 'Reported to Exchange', 'Type of Securities Acquired/Disposed/Pledge etc.']
SAST = pd.DataFrame({'scrip_code': ['500001'], 'shareholdername': ['C Owner'], 'Fld_NameOfPG': ['Yes']})


def read(rows, r15=()):
    return oi.table(pd.DataFrame(rows, columns=C92), pd.DataFrame(list(r15), columns=C15), SAST, {500001.0: 'INE000A01'})


def row(name='Mr. A. Shah', day='02/02/2012', side='B', q='1,000', after='5000', flag='13(6)', mode='Market', told='2012-02-03T00:00:00', pct='6', code=500001.0):
    return [code, name, day, side, q, after, pct, flag, mode, told]


def test_a_trade_told_under_two_clauses_is_one_with_the_role_of_either():
    t, n = read([row(), row(name='SHAH A', flag='13(4A)', told='2012-02-06T00:00:00'), row(name='A Shaah', flag='13(6)')])
    assert len(t) == 1 and t['role'][0] == 'promoter' and t['told'][0] == pd.Timestamp('2012-02-03') and n['the same trade again'] == 2


def test_the_companys_own_notice_takes_the_role_from_elsewhere_or_stays_unknown():
    t, _ = read([row(), row(name='C OWNER', q='7'), row(name='B Rao', q='8', flag='13(4)'), row(name='Rao B', q='9')])
    assert dict(zip(t['quantity'], t['role'])) == {1000: 'other', 7: 'promoter', 8: 'director', 9: 'director'}


def test_rows_that_cannot_be_right_are_left_out_and_counted():
    t, n = read([row(side=' '), row(day='02/02/2010'), row(day='09/02/2012'), row(day=None), row(code=1.0), row(q='5')])
    assert len(t) == 1 and n['rows'] == 6 and n['company not found among NSE prices'] == 1
    assert n['no side or quantity'] == n['told over 180 days late'] == n['traded after it was told'] == n['no trade day or day told'] == 1


def test_only_a_mode_that_says_market_is_one():
    m = pd.Series(['Market', 'Open Market', 'Off-Market', 'Off Market / Inter se transfer', 'Inter-se/Market', 'ESOP', '', None])
    assert oi.is_market(m).tolist() == [True, True] + [False] * 6


def test_the_new_form_is_read_and_the_public_day_waits_a_week():
    t, _ = read([row()], [[500001, 'X', 'Promoter Group', '200', '1000', '', '3', 'Disposal', '03 Aug 2015', 'Market', '05 Aug 2015', 'Equity Shares']])
    s = oi.for_signals(t, pd.Series([10.0, 20.0]), pd.Series([1e6, np.nan]))
    x = s[s['side'].eq('SELL')].iloc[0]
    assert x['holding_before'] == 1000 and x['value'] == 4000 and x['broadcast_date'] == pd.Timestamp('2015-08-12') and x['person_role'] == 'promoter' and not x['needs_review']


def test_a_symbol_without_isin_takes_its_later_one_then_bses_and_never_anothers():
    px = pd.DataFrame({'date': pd.to_datetime(['2010-01-04'] * 4 + ['2011-08-01'] * 2), 'symbol': ['A', 'GONE', 'ODD', 'OLDNAME', 'A', 'NEWNAME'],
                       'isin': ['', None, '', '', 'INE000A01010', 'INE000N01010']})
    listed = pd.DataFrame({'symbol': ['GONE', 'OLDNAME'], 'isin': ['INE000G01010', 'INE000N01010']})
    out, how = oi.fill_isins(px, listed)
    assert out['isin'][0] == 'INE000A01010' and out['isin'][1] == 'INE000G01010' and out['isin'][2].startswith('?') and len(out['isin'][2]) == 12
    assert out['isin'][3].startswith('?') and how == {'its own later ISIN': 1, "BSE's list": 1, 'none': 2}


def test_splits_and_bonuses_in_the_wording_of_2010():
    from insiders_clean import adjust
    said = {'Fv Split Rs.10 To Rs.2': 0.2, 'Fv Spl-Rs10tore1/Div-1.50': 0.1, 'Bon 1:1/Fv Spl Rs.5tors.2': 0.2, 'Face Value Split Rs.10/- To Re.1/- Per Share': 0.1,
            'Fv Spl-Rs10tors5/Bon-2:1': 1 / 6, 'Bonus 1:2 And Face Value Split Rs.10/- To Rs.5/-': 1 / 3, 'Bonus 1:1 / Face Value Split From 10/- To Face Value 2/-': 0.1,
            'Bonus 1 : 1 / Face Value Split From Rs 10/- Each To Rs 2/- Each': 0.1, 'Bonus 1:4': 0.8, 'Fv Split Rs.2/- To Re.1/-': 0.5, 'Annual General Meeting': None, 'Dividend Rs 10 To Holders': None, 'Rights Issue 5:6': None}
    a = pd.DataFrame({'isin': [f'INE{i:03d}A01' for i in range(len(said))], 'ex_date': '2010-03-01', 'purpose': 'other', 'ratio': None, 'face_value_from': None, 'face_value_to': None,
                      'subject': list(said)})
    f = oi.filed_actions(a)
    import inspect
    fn = next(v for k, v in vars(adjust).items() if callable(v) and 'Filed corporate actions (clean' in (inspect.getdoc(v) or ''))
    got = fn(f).set_index('isin')['expected']
    for i, want in enumerate(said.values()):
        x = got.get(f'INE{i:03d}A01')
        assert (want is None and (x is None or np.isnan(x))) or abs(x - want) < 1e-6, list(said)[i]
