"""BSE's old SAST table (scripts/bse_old_sast.py): a window wrongly answered empty loses no row."""
from datetime import date

import bse_old_sast as s


class BSE:
    """Answers [] for the window that starts the month, as BSE does for some."""
    def sast(self, a, b):
        if a.day == 1 and a != b:
            return []
        return [{'scrip_code': '500001', 'shareholdername': 'X', 'Acquisition_date': f'{d:02d}/02/2012', 'Acq_Sale': 'ACQ', 'Acq_sale_qty': str(d),
                 'flag': '29(2)', 'NEWDT': '20 Feb 2012'} for d in (2, 9, 27) if a.day <= d <= b.day and a.month == 2]


def test_every_row_of_the_month_is_found():
    df = s.month_of(BSE(), date(2012, 2, 1))
    assert sorted(df['Acq_sale_qty'].astype(int)) == [2, 9, 27]
