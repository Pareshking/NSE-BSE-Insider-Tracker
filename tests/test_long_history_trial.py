"""The no-write trial of older files (scripts/long_history_trial.py): links, sample days and what is counted."""
from datetime import date

import long_history_trial as t


def test_links_and_sample_days():
    d = date(2016, 2, 10)
    assert t.sample_days(2016) == [d, date(2016, 7, 13), date(2016, 11, 9)]
    assert t.FILES['NSE old'](d).endswith('/historical/EQUITIES/2016/FEB/cm10FEB2016bhav.csv.zip')
    assert t.FILES['BSE old'](d).endswith('EQ_ISINCODE_100216.zip')


def test_old_layout_counts_company_shares_and_the_ones_gone():
    body = (b'SYMBOL,SERIES,CLOSE,ISIN,\nAAA,EQ,10,INE001A01012,\nBBB,EQ,20,INE002A01018,\nETF,EQ,30,INF003A01016,\n')
    # AAA trades today under a new ISIN after a split: the same company
    text = t.describe('NSE old', body, {'INE001A01020'})
    assert text.startswith('3 lines, 2 company shares, 1 of those companies not trading now')
