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
