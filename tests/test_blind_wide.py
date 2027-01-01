"""The blind check of large deals and fund files (scripts/blind_wide.py): what it must and must not call a fault."""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import blind_wide as b


def _r(who, side, q, p=10.0, isin='INE1'):
    return {'isin': isin, 'who': who, 'side': side, 'q': q, 'p': p}


def test_a_clients_day_is_netted_over_both_exchanges():
    got = b.day_lines({'nse': ([_r('A Fund', 'B', 100), _r('Trader', 'B', 500), _r('Trader', 'S', 499), _r('Net', 'B', 300)], [_r('A Fund', 'B', 60)]),
                       'bse': ([_r('NET.', 'S', 100)], [])})
    assert got[('INE1', 'AFUND', 'B', 'nse')][:3] == (100, 10.0, 'plain')          # the bulk list holds the block trade too: not 160
    assert {got[('INE1', 'TRADER', s, 'nse')][2] for s in 'BS'} == {'day trade'}
    assert got[('INE1', 'NET', 'B', 'nse')][0] == 200 and got[('INE1', 'NET', 'S', 'bse')][2] == 'smaller side'


def test_a_future_in_a_fund_file_is_not_a_share():
    rows = [['Name', 'ISIN', 'Industry', 'Quantity', 'Market Value (Rs. Lakhs)'], ['EQUITY & EQUITY RELATED'], ['A Ltd', 'INE002A01018', 'Oil', 100, 5.0], ['(a) Index / Stock Futures'],
            ['A Ltd', 'INE002A01018', 'Oil', 50, 2.0], ['Debt instruments'], ['A Ltd 28/08/2026', 'INE002A01018', 'Oil', 5, 2], ['B Ltd', 'INE003A01018', 'Oil', -5, 2], ['Airtel', 'IN9397D01014', 'Telecom', 7, 1]]
    got = b.sheet_lines(pd.DataFrame([r + [None] * (5 - len(r)) for r in rows]))
    assert [(i, q, f) for i, q, _, f in got] == [('INE002A01018', 100, False), ('INE002A01018', 50, True), ('INE002A01018', 5, True), ('INE003A01018', -5, True), ('IN9397D01014', 7, False)]


def test_no_name_or_number_of_a_person_is_printed():
    said = ' '.join(b.tells('The Buyback at a price of Rs. 425 per share, record date to be fixed, was signed by Asha Rani Verma, PAN ABCDE1234F, 98 mail a@b.in. The maximum tender offer price is Rs. 425.'))
    assert '425' in said and not any(x in said for x in ('Asha', 'Verma', 'ABCDE1234F', 'a@b.in'))
