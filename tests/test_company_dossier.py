"""The Company page's helpers: ownership by quarter (insiders_clean/ownership.py) and for / against
(insiders_clean/ideas.company_view)."""
import pandas as pd

from insiders_clean import ideas, ownership


def quarter(q, check='match', **pct):
    row = {'quarter_end': q, 'categories_check': check}
    for t in ('promoter', 'mf', 'insurance', 'fpi', 'banks_fi', 'aif', 'other_dii', 'retail', 'hni', 'corporate',
              'other_foreign', 'govt', 'other_public', 'non_public_other'):
        row[f'{t}_pct'] = pct.get(t, 0.0)
    return row


def test_ownership_uses_only_quarters_that_add_up_and_never_fills_the_rest():
    """SBIN Sep 2026 as filed: promoter 55.4538, MF 13.6769, insurance 9.8701, FPI 11.0659, retail 5.6435, HNI 0.1826."""
    rows = pd.DataFrame([
        quarter('2026-03-31', promoter=57.0, mf=12.0, fpi=11.5),
        quarter('2026-06-30', check=None, promoter=56.0),                                   # not parsed
        quarter('2026-09-30', promoter=55.4538, mf=13.6769, insurance=9.8701, fpi=11.0659, retail=5.6435, hni=0.1826,
                banks_fi=0.0024, govt=0.0016)])
    table, missing = ownership.by_quarter(rows)
    sep, mar = pd.Timestamp('2026-09-30'), pd.Timestamp('2026-03-31')
    assert missing == [pd.Timestamp('2026-06-30')] and table[pd.Timestamp('2026-06-30')].isna().all()
    assert table.loc['Mutual funds', sep] == 13.6769 and table.loc['Other DII and AIF', sep] == 0.0024
    assert table.loc['Other', sep] == 0.0016
    # the change is between the last two parsed quarters (Mar to Sep), not across the unparsed one
    assert abs(table.loc['Promoter', 'change'] - (55.4538 - 57.0)) < 1e-9
    assert table.loc['Promoter', mar] == 57.0


def test_ownership_with_one_parsed_quarter_has_no_change():
    table, missing = ownership.by_quarter(pd.DataFrame([quarter('2026-09-30', promoter=60.0)]))
    assert missing == [] and table['change'].isna().all()


def test_ownership_reads_a_blank_check_in_a_text_column_as_not_parsed():
    """Real data, 22 Oct: a quarter whose check is pd.NA in a text column stopped the Company page."""
    rows = pd.DataFrame([quarter('2026-06-30', promoter=56.0), quarter('2026-09-30', check=None, promoter=55.0)])
    rows['categories_check'] = rows['categories_check'].astype('string')
    table, missing = ownership.by_quarter(rows)
    assert missing == [pd.Timestamp('2026-09-30')] and table.loc['Promoter', pd.Timestamp('2026-06-30')] == 56.0


def test_timeline_dates_with_and_without_a_zone_sort_together():
    """Real data, 21 Oct: results carry an IST time with its zone, other filings a plain date; the
    timeline's sort broke on the mix (company-hcltech screenshot)."""
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'streamlit_app'))
    from screens.company import _day
    days = pd.Series([_day('2026-10-14 18:05:00+05:30'), _day('2026-10-15'), _day(pd.Timestamp('2026-10-13'))])
    assert days.sort_values().tolist() == [pd.Timestamp('2026-10-13'), pd.Timestamp('2026-10-14 18:05'), pd.Timestamp('2026-10-15')]


def test_a_sale_is_a_negative_share_of_market_cap_in_the_timeline():
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'streamlit_app'))
    from screens.company import _signed
    assert _signed({'side': 'SELL', 'pct_of_mcap': 0.0004}) == -0.0004
    assert _signed({'side': 'BUY', 'pct_of_mcap': 0.02}) == 0.02 and _signed({'side': 'BUY', 'pct_of_mcap': None}) is None


def test_company_view_keeps_every_event_with_its_kinds_and_reads():
    ev = pd.DataFrame([
        {'isin': 'X', 'list': 'look', 'kind': 'Promoter buying', 'pct_of_company': 0.4, 'sentence': 'Promoter group bought 0.40%', 'last': pd.Timestamp('2026-10-01')},
        {'isin': 'X', 'list': 'look', 'kind': 'Spotlight', 'pct_of_company': 0.4, 'sentence': 'Promoter group bought 0.40%', 'last': pd.Timestamp('2026-10-01')},
        {'isin': 'X', 'list': 'look', 'kind': 'Big investor in', 'pct_of_company': 2.1, 'sentence': 'A Fund bought 2.10%', 'last': pd.Timestamp('2026-10-05')},
        {'isin': 'X', 'list': 'warn', 'kind': 'Pledge created', 'pct_of_company': 1.0, 'sentence': 'Promoters pledged a net 1.00%', 'last': pd.Timestamp('2026-10-07')}])
    behind = pd.DataFrame({'signal': ['promoter_buy'] * 2, 'horizon': ['3M', '6M'], 'cases': [80, 70],
                           'mean_peer': [-1.0, -2.0], 'low': -9.0, 'high': -0.5, 'median_peer': 0.0, 'beat_peer': [45.0, 44.0]})
    pros, cons = ideas.company_view([ev], behind)
    assert list(pros['sentence']) == ['A Fund bought 2.10%', 'Promoter group bought 0.40%']     # largest share first
    assert pros.iloc[1]['kinds'] == ['Promoter buying', 'Spotlight']
    assert pros.iloc[1]['reads']['Promoter buying'] == 'drag'                                  # a tag, the row stays
    assert pros.iloc[0]['reads'] == {'Big investor in': 'not_measured'}
    assert list(cons['kind']) == ['Pledge created']


def _gov(day, value, qty, who='President of India', kind='offer_for_sale', primary=True):
    return {'person_name': who, 'person_role': 'promoter', 'kind': kind, 'side': 'SELL', 'is_primary': primary, 'value': value, 'quantity': qty,
            'broadcast_date': day, 'trade_date_to': day}


def test_the_company_page_names_the_governments_sales():
    from screens.company import government_sales, government_text
    t = pd.DataFrame([_gov('2026-12-11', 45_10e7, 28_72_58_330), _gov('2026-12-11', 45_10e7, 28_72_58_330, primary=False),
                      _gov('2026-12-12', 1e9, 5, who='A Promoter'), _gov('2026-12-12', 1e9, 5, kind='market')])
    g = government_sales(t)
    assert len(g) == 1 and government_text(g) == 'the Government sold ₹4,510 Cr by offer for sale on 11 Dec 2026'
    two = government_sales(pd.DataFrame([_gov('2026-12-11', 45_10e7, 10), _gov('2026-02-12', 90e7, 10)]))
    assert government_text(two) == 'the Government sold ₹4,600 Cr in 2 offers for sale, the last on 11 Dec 2026'
    none = government_text(government_sales(pd.DataFrame([_gov('2025-12-03', None, 46_15_70_000)])))
    assert '46,15,70,000 shares' in none and 'no usable price' in none and '₹' not in none
    assert government_text(government_sales(t.iloc[2:])) == '' and government_sales(pd.DataFrame()).empty


def test_the_checks_and_the_chip_say_the_governments_sale_without_a_warning():
    from screens import company_glance as cg
    said = 'The Government sold ₹4,510 Cr by offer for sale on 11 Dec 2026'
    f = {x.name: x for x in cg.red_flags(0.0, [], [], government=said)}
    assert (f['Promoter selling'].level, f['Promoter selling'].text) == ('info', said)
    both = {x.name: x for x in cg.red_flags(0.0, [], [], promoter_sold=5e7, government=said)}['Promoter selling']
    assert both.level == 'warn' and said in both.text
    ref = pd.Timestamp('2026-12-23')
    c = {x.key: x for x in cg.chips(cg.insider_flow(pd.DataFrame(), ref), None, None, cg.deal_flow(pd.DataFrame(), ref), list(f.values()), government=True)}
    assert "Government's offer for sale is not counted" in c['insiders'].note and c['flags'].note == 'every check passed'
