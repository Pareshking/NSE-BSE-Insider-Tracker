"""A scanned insider form is taken only when its own numbers agree (insiders_clean/old_insider_form.py), and gives away no personal text."""
from concurrent.futures import ThreadPoolExecutor

import bse_old_read as r
import pandas as pd
from insiders_clean import old_insider_form as f


def words(before='1,00,000', after='1,25,000', qty='25,000', mode='Market Purchase', value='5,00,000/-'):
    t = [('Asha', 20, 500), ('ABCDE1234F', 20, 520), ('Director', 20, 540), (before, 200, 500), ('04.04.2013', 300, 500), (after, 550, 500),
         (qty, 800, 500), (value, 900, 500)] + [(w, 420, 500 + 20 * i) for i, w in enumerate(mode.split())]
    return [(w, x, y, 60, 12) for w, x, y in t]


def test_a_trade_that_adds_up_is_read_with_its_side_and_mode():
    got = f.trades(words(), 1000, 1400)
    assert list(got) == [(100000, 125000, 25000)]
    assert got[(100000, 125000, 25000)] == {'mode': 'market buy', 'dates': ['04.04.2013'], 'roles': ['director'], 'values': [500000.0], 'lakh': False}
    assert f.trades(words(before='1,25,000', after='1,00,000', mode='Market Sale'), 1000, 1400)[(125000, 100000, 25000)]['mode'] == 'market sale'


def test_a_misread_digit_or_a_zero_holding_is_not_taken():
    assert not f.trades(words(qty='125,000'), 1000, 1400)
    assert not f.trades(words(before='25,000', after='00'), 1000, 1400)


def test_only_a_plain_market_purchase_is_a_market_buy():
    assert [f.label(x) for x in ('Open Market Purchase', 'Off Market Purchase', 'Allotment of ESOPs', 'Inter se transfer', 'Market', '--')] == [
        'market buy', 'other', 'other', 'other', 'market', '']


def test_every_listed_filing_has_a_row(monkeypatch):
    class BSE:
        def fetch_url(self, url, *a, **k):
            if 'gone' in url:
                raise r.Missing('404')
            return b'x'
    trade = {'before': 1, 'after': 2, 'quantity': 1, 'side': 'buy', 'mode': 'market buy'}
    monkeypatch.setattr(r.form, 'read', lambda b: {'status': 'read', 'reason': '', 'pages': 1, 'trades': [trade, trade]})
    df = pd.DataFrame({'news_id': ['1', '2', '3'], 'bse_code': '500001', 'published_at': '2012-02-08T10:00:00', 'subject': 's', 'attachment': ['a b.pdf', 'gone.pdf', None]})
    with ThreadPoolExecutor(1) as pool:
        got = r.read_part(BSE(), pool, df)
    assert got['news_id'].tolist().count('1') == 2 and set(got['reason']) == {'', 'PDF not found', 'no PDF'}


def test_a_broken_file_is_not_read_with_the_reason():
    assert f.read(b'not a pdf') == {'status': 'not read', 'reason': 'the file does not open', 'pages': 0, 'trades': []}


def table(pitch=40, lean=0, skip=()):
    """Four purchases of 500 from 10,000 on, one under another; `lean`: how much lower the right side stands."""
    ws, b = [], 10000
    for i in range(4):
        y = 500 + pitch * i
        ws += [w for k, w in enumerate([(str(b), 200, y, 60, 12), ('Market', 400, y, 50, 12), ('Purchase', 455, y, 60, 12), (str(b + 500), 600, y + lean, 60, 12),
                                        ('500', 850, y + lean, 40, 12)]) if (i, k) not in skip]
        b += 500
    return ws


def test_two_rows_of_a_running_balance_never_make_a_trade_together():
    true = {(b, b + 500, 500) for b in range(10000, 12000, 500)}
    assert set(f.trades(table(), 1000, 1400)) == true and set(f.trades(table(lean=12), 1000, 1400)) == true
    assert set(f.trades(table(skip={(0, 0), (2, 3)}), 1000, 1400)) == {(10500, 11000, 500), (11500, 12000, 500)}


def test_a_second_reading_of_the_page_adds_nothing_but_what_it_reads_better():
    both = f.candidates([w for w in table() if w[0] != 'Purchase'], 1000, 1400) + f.candidates([(t, x + 2, y + 1, w, h) for t, x, y, w, h in table()], 1000, 1400)
    got = f.choose(both, 1000, 1400)
    assert len(got) == 4 and {v['mode'] for v in got.values()} == {'market buy'}
