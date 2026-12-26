"""The list of insider filings under the 1992 rules (scripts/bse_old_insider.py): a day is whole or it is not taken."""
from datetime import date

import bse_old_insider as b
import pytest

PIT = 'A Ltd - 500001 - Disclosures under Reg.13(6) of SEBI (Prohibition of Insider Trading) Regulations, 1992'


class BSE:
    def __init__(self, cat, everything, short=0):
        self.t, self.short = {b.CATEGORY: cat, '-1': everything}, short

    def _payload(self, path, q, dataset, covers):
        rows = self.t[q['strCat']] if q['strPrevDate'] == '20120208' else []
        k = (q['pageno'] - 1) * b.PAGE
        return {'Table': rows[k:k + b.PAGE], 'Table1': [{'ROWCNT': len(rows) + (self.short if rows else 0)}]}


def rows(n, subject=PIT, start=0):
    return [{'NEWSID': str(i), 'SCRIP_CD': 500001, 'NEWSSUB': subject, 'ATTACHMENTNAME': 'a.pdf', 'PDFFLAG': 2} for i in range(start, start + n)]


def test_all_pages_are_read_and_a_short_day_is_refused():
    df, how = b.month_of(BSE(rows(69), []), date(2012, 2, 1), date(2012, 2, 29))
    assert len(df) == 69 and df['old_rules'].all() and how == {'category': 1, 'all': 0}
    with pytest.raises(b.Failed):
        b.month_of(BSE(rows(69), [], short=1), date(2012, 2, 8), date(2012, 2, 8))


def test_without_the_category_the_days_whole_list_is_searched():
    df, how = b.month_of(BSE([], rows(55, 'B Ltd - Board Meeting') + rows(3, start=60)), date(2012, 2, 8), date(2012, 2, 8))
    assert len(df) == 3 and how == {'category': 0, 'all': 1}
