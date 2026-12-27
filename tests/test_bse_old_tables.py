"""BSE's old tables (scripts/bse_old_tables.py): an answer that lost rows is found out, or not taken."""
from datetime import date

import bse_old_tables as s
import pytest


class BSE:
    """Answers [] for the SAST window that starts the month, as BSE does for some."""
    def __init__(self, cap=None):
        self.cap = cap

    def sast(self, a, b):
        if a.day == 1 and a != b:
            return []
        return [{'scrip_code': '500001', 'shareholdername': 'X', 'Acquisition_date': f'{d:02d}/02/2012', 'Acq_Sale': 'ACQ', 'Acq_sale_qty': str(d),
                 'flag': '29(2)', 'NEWDT': '20 Feb 2012'} for d in (2, 9, 27) if a.day <= d <= b.day and a.month == 2]

    def _json(self, path, q, dataset, covers):
        return [{'scrip_code': 500001.0, 'Quantity': str(d), 'Modified_date': q['Todt']} for d in (2, 9, 27) if int(q['fromDt'][-2:]) <= d <= int(q['Todt'][-2:])][:self.cap]


def test_every_sast_row_of_the_month_is_found():
    assert sorted(s.month_of(BSE(), 'sast', date(2012, 2, 1))['Acq_sale_qty'].astype(int)) == [2, 9, 27]


def test_a_month_of_insider_trades_must_equal_its_halves():
    assert list(s.month_of(BSE(), 'insider92', date(2012, 2, 1))['Quantity']) == ['2', '9', '27']
    with pytest.raises(s.Failed):
        s.month_of(BSE(cap=2), 'insider92', date(2012, 2, 1))
