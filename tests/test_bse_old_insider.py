"""The list of insider filings under the 1992 rules (scripts/bse_old_insider.py): a day is whole or it is not taken."""
import io
from datetime import date

import bse_old_insider as b
import pandas as pd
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


def test_a_filing_listed_twice_is_one_filing_but_the_same_row_twice_is_a_short_day():
    twice = rows(10) + [{**rows(1)[0], 'FILESTATUS': 'N'}]
    assert len(b.whole_day(BSE(twice, []), date(2012, 2, 8), b.CATEGORY)) == 10
    with pytest.raises(b.Failed):
        b.whole_day(BSE(rows(60) + rows(1), []), date(2012, 2, 8), b.CATEGORY)


def test_while_bse_was_moving_to_the_category_the_whole_day_is_read(monkeypatch):
    monkeypatch.setattr(b, 'WHOLE_UNTIL', date(2012, 2, 8))
    in_it = [{**rows(1, 'C Ltd - Reg 29')[0], 'CATEGORYNAME': b.CATEGORY}]
    got, via = b.day_rows(BSE(in_it, in_it + rows(4, start=1) + rows(2, 'B Ltd - Board Meeting', start=9)), date(2012, 2, 8))
    assert len(got) == 5 and via == 'all'


def test_a_filing_lost_between_two_pages_is_found_in_its_category():
    lost = {**rows(1, start=99)[0], 'CATEGORYNAME': b.CATEGORY}
    listed = rows(60) + rows(1)                                     # 61 counted, the first given twice, one never
    assert len(b.whole_day(BSE([lost], listed), date(2012, 2, 8), '-1')) == 61
    with pytest.raises(b.Failed):
        b.whole_day(BSE([], listed), date(2012, 2, 8), '-1')


def test_an_early_month_taken_by_category_is_not_finished():
    class R2:
        def __init__(self, found_by):
            buf = io.BytesIO()
            pd.DataFrame({'found_by': found_by}).to_parquet(buf)
            self.body = buf.getvalue()

        def list_objects_v2(self, **k):
            return {'KeyCount': 1}

        def get_object(self, **k):
            return {'Body': io.BytesIO(self.body)}
    assert not b.finished(R2(['all', 'category']), 'x', 'k', date(2010, 3, 1))
    assert b.finished(R2(['all']), 'x', 'k', date(2010, 3, 1)) and b.finished(R2(['category']), 'x', 'k', date(2011, 8, 1))
