"""The "This week" rules (insiders_clean/week.py) on facts shaped like the companies read by hand for the design of 27 Dec 2026."""
from insiders_clean import week

SUPREME = dict(isin='S', name='Supreme', pct=0.15, owner=True, funds={'net_cr': 57, 'adding': 12, 'cutting': 10, 'holding': 30}, fpi_pts=-0.5, move=-1.9,
               sales_yoy=40.4, profit_yoy=59.3, profit_falls=2, adv=92e7, mcap=36735e7, margin=8, money='₹55 Cr')
VARMORA = dict(isin='V', name='Varmora', pct=1.4, owner=True, funds={'net_cr': 10.7, 'adding': 3, 'cutting': 1, 'holding': 4}, fpi_pts=1.4, move=-.9,
               adv=15e7, mcap=3177e7, margin=11, unread='22 Dec', money='₹46 Cr')
PRANAV = dict(isin='P', name='Pranav', pct=1.0, owner=True, funds=None, fpi_pts=None, move=.9, adv=5e7, mcap=934e7, margin=9.5, money='₹9 Cr')
SSRETAIL = dict(isin='R', name='SS Retail', pct=.23, owner=True, funds={'net_cr': 0, 'adding': 0, 'cutting': 0, 'holding': 10}, fpi_pts=0.0, move=-3.2, adv=6e7,
                mcap=4609e7, margin=3.0, money='₹11 Cr')
ONIX = dict(isin='O', name='Onix', pct=2.5, owner=True, funds=None, move=3.3, adv=5e7, mcap=1201e7, pledge=94.5, pledged_company=50.0, round_trip='K', net_seller=True, money='₹29 Cr')
ARIHANT = dict(isin='A', name='Arihant', pct=.25, owner=True, funds=None, move=-11.1, adv=9e7, mcap=631e7, sales_yoy=33.1, profit_yoy=59.8, fell=(-27.0, None), money='₹1.6 Cr')


def test_the_six_words():
    c = week.checks(SUPREME)
    assert c == {'size': 1, 'who': 2, 'others': 1, 'price': 2, 'biz': 1, 'sell': 2}
    assert week.checks(VARMORA) == {'size': 2, 'who': 2, 'others': 2, 'price': 2, 'biz': None, 'sell': 2}
    assert week.checks(PRANAV)['others'] == 0 and week.checks(SSRETAIL)['others'] == 1
    assert week.checks(ARIHANT)['price'] is None            # cheaper after a sharp fall is not a plus
    assert week.checks({'funds_known': False})['others'] is None


def test_the_page_opens_with_the_strongest_case_we_know_enough_about():
    p = week.pick([PRANAV, ONIX, SSRETAIL, VARMORA, SUPREME, ARIHANT])
    assert p['first']['name'] == 'Supreme'                  # Varmora has more points but an unread pledge filing and no year-ago quarter
    assert [x['name'] for x in p['look']] == ['Varmora', 'Pranav', 'SS Retail']
    assert {x['name'] for x in p['stopped']} == {'Onix', 'Arihant'} and p['weak'] == []


def test_a_quiet_week_opens_with_nothing():
    p = week.pick([ONIX, dict(SUPREME, mcap=300e7), dict(SUPREME, isin='T', margin=1.7), dict(SUPREME, isin='U', move=36)])
    assert p['first'] is None and p['look'] == [] and len(p['weak']) == 3
    said = ' '.join(w for x in p['weak'] for w in x['weak'])
    assert 'under ₹500 Cr' in said and 'under ₹2 of every ₹100' in said and '36% more' in said
    assert week.pick([]) == {'first': None, 'look': [], 'weak': [], 'weak_all': 0, 'stopped': [], 'counted': 0}


def test_careful_is_one_row_a_company_worst_first():
    stopped = week.pick([ONIX, ARIHANT])['stopped']
    rows = week.careful(stopped, [dict(isin='G', name='Gayatri', pct=39.7, when='6 Jan'), dict(isin='E', name='E', pct=2.0, when='2 Jan')],
                        [dict(isin='K', name='Kronox', pct=50.0, when='7 Dec', lender='Poonawalla Fincorp')],
                        [dict(isin='A', name='Arihant', drop=-30.0, when='21 Dec', paid='₹82', now='₹58')])
    assert [r['name'] for r in rows] == ['Onix', 'Kronox', 'Arihant', 'Gayatri']
    assert rows[2]['text'].count('Also:') == 1 and rows[2]['kinds'] == ['fell', 'below']
    assert '94% of' in rows[0]['big'] + ' ' + rows[0]['text'] and 'sold more than this' in rows[0]['text']


def test_a_run_of_up_to_20_percent_since_they_bought_stays_strong():
    """Owner, 28 Dec 2026: a strong signal may already have had a good run."""
    got = [week.checks(dict(SUPREME, move=m))['price'] for m in (-5, 3.5, 19.9, 20, 20.1, 35, 35.1)]
    assert got == [2, 2, 2, 2, 1, 1, 0]
    assert week.judge(dict(SUPREME, move=18))['points'] == week.judge(SUPREME)['points']
