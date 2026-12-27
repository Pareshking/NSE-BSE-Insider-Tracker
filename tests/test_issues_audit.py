"""Faults the whole-site audit found in preferential issues and QIPs (27 Dec 2026)."""
import pandas as pd

from insiders_clean.issues import price_from_amount, same_allotment_twice


def test_one_allotment_filed_twice_keeps_the_newer_filing():
    r = {'isin': 'A', 'allotment_date': '2025-04-29', 'shares_allotted': 2800000.0, 'offer_price': 25.0, 'stage': 'listing'}
    d = pd.DataFrame([r | {'posted_on': '2025-06-10'}, r | {'posted_on': '2025-08-19'}, r | {'posted_on': '2025-08-20', 'offer_price': 26.0},
                      r | {'posted_on': '2025-05-01', 'stage': 'in_principle'}])
    assert same_allotment_twice(d).tolist() == [True, False, False, False]


def test_a_price_of_zero_is_worked_from_the_amount_or_left_blank():
    d = pd.DataFrame({'offer_price': [0.0, 0.0, 32.0], 'shares_allotted': [437185666.0, 48134.0, 10.0], 'amount_raised': [26231139000.0, None, 5.0]})
    assert price_from_amount(d) == 2
    assert d['offer_price'].fillna(-1).tolist() == [60.0, -1, 32.0]
    assert d['offer_price_basis'].fillna('').tolist() == ['amount_over_shares', '', '']
