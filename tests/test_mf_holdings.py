"""Mutual fund month-end portfolios (insiders_clean/mf_holdings.py, collectors/mf_portfolios/find.py)."""
from __future__ import annotations

import io
import zipfile

import openpyxl
import pandas as pd

from collectors.mf_portfolios import find
from insiders_clean import mf_holdings as m


def _book(sheets: dict) -> bytes:
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for r in rows:
            ws.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


SCHEME = [['SBI Mutual Fund', '007'], ['SCHEME NAME :', 'SBI Large Cap Fund'], ['PORTFOLIO STATEMENT AS ON :', '31-10-2026'], [],
          ['Name of the Instrument / Issuer', 'ISIN', 'Rating / Industry^', 'Quantity', 'Market value\n(Rs. in Lakhs)', '% to AUM'],
          ['EQUITY & EQUITY RELATED'],
          ['ICICI Bank Ltd.', 'INE090A01021', 'Banks', 3114000, 43533.72, 8.69],
          ['HDFC Bank Ltd.', 'INE040A01034', 'Banks', 5389800, 37340.53, 7.45],
          ['7.32% GOI 2030', 'IN0020230135', 'SOV', 100000, 101.2, 0.1],
          ['Total', None, None, None, 80975.45, 16.24]]
INDEX = [['SCHEME NAME :', 'SBI Nifty Index Fund'], [],
         ['Name of the Instrument', 'ISIN', 'Industry', 'Quantity', 'Market value', '% to AUM'],
         ['ICICI Bank Ltd.', 'INE090A01021', 'Banks', 1000, 14.0, 9.0]]


def test_reads_sebi_format_and_counts_skipped_sheets():
    df, rep = m.parse_workbook(_book({'Index': [['Back to index']], 'SLCF': SCHEME, 'SNIF': INDEX}), 'x.xlsx')
    assert rep['sheets'] == 3 and rep['sheets_read'] == 2 and rep['skipped'] == {'no ISIN and Quantity header': 1}
    assert rep['lines'] == 4 and rep['equity_lines'] == 3                # the GOI bond is a line, not equity
    assert set(df['scheme']) == {'SBI Large Cap Fund', 'SBI Nifty Index Fund'}
    assert df.loc[df['isin'] == 'INE040A01034', 'quantity'].iloc[0] == 5389800


def test_zipped_workbook_is_read():
    z = io.BytesIO()
    with zipfile.ZipFile(z, 'w') as f:
        f.writestr('31102026_monthly.xlsx', _book({'S1': SCHEME}))
    df, rep = m.parse_workbook(z.getvalue(), 'portfolio.zip')
    assert rep['workbooks'] == 1 and len(df) == 3


def test_holdings_keep_index_funds_apart():
    df, _ = m.parse_workbook(_book({'SLCF': SCHEME, 'SNIF': INDEX}), 'x.xlsx')
    h = m.holdings(df, 'sbi', '2026-10').set_index('isin')
    assert h.loc['INE090A01021', 'shares'] == 3115000 and h.loc['INE090A01021', 'active_shares'] == 3114000
    assert h.loc['INE090A01021', 'schemes'] == 2 and h.loc['INE090A01021', 'active_schemes'] == 1
    assert 'IN0020230135' not in h.index


def _h(amc, month, rows):
    return pd.DataFrame([{'amc': amc, 'month': month, 'isin': i, 'name': i, 'shares': s, 'active_shares': a, 'value_lakh': 1.0}
                         for i, s, a in rows])


def test_changes_kinds_and_a_bonus_is_not_buying():
    prev = _h('sbi', '2026-09', [('INEAAAA01011', 100, 100), ('INEBBBB01011', 50, 50), ('INECCCC01011', 10, 0),
                                 ('INEDDDD01011', 40, 40)])
    cur = _h('sbi', '2026-10', [('INEAAAA01011', 150, 150), ('INEBBBB01011', 0, 0), ('INECCCC01011', 20, 0),
                                ('INEEEEE01011', 5, 5), ('INEDDDD01011', 80, 80)])
    ch = m.changes(cur, prev, factors=pd.DataFrame({'isin': ['INEDDDD01011'], 'factor': [2.0]})).set_index('isin')
    assert ch.loc['INEAAAA01011', 'kind'] == 'added' and ch.loc['INEAAAA01011', 'active_change'] == 50
    assert ch.loc['INEBBBB01011', 'kind'] == 'exit'
    assert ch.loc['INECCCC01011', 'kind'] == 'passive'          # only index funds hold it
    assert ch.loc['INEEEEE01011', 'kind'] == 'new'
    assert ch.loc['INEDDDD01011', 'kind'] == 'held' and ch.loc['INEDDDD01011', 'active_change'] == 0   # 1:1 bonus


def test_a_house_seen_in_one_month_only_is_not_compared():
    prev = _h('sbi', '2026-09', [('INEAAAA01011', 100, 100)])
    cur = pd.concat([_h('sbi', '2026-10', [('INEAAAA01011', 100, 100)]), _h('hdfc', '2026-10', [('INEAAAA01011', 999, 999)])])
    ch = m.changes(cur, prev)
    assert set(ch['amc']) == {'sbi'}
    s = m.by_stock(ch)
    assert s['houses_adding'].iloc[0] == 0 and s['active_net'].iloc[0] == 0


def test_share_factors_from_filed_actions():
    acts = pd.DataFrame({'isin': ['INEDDDD01011', 'INEDDDD01011', 'INEFFFF01011'], 'purpose': ['bonus', 'dividend', 'split'],
                         'ex_date': ['2026-10-15', '2026-10-15', '2026-09-20'], 'ratio': ['1:1', None, None],
                         'face_value_from': [None, None, 10], 'face_value_to': [None, None, 2]})
    f = m.share_factors(acts, '2026-09', '2026-10').set_index('isin')['factor']
    assert round(f['INEDDDD01011'], 6) == 2.0
    assert 'INEFFFF01011' not in f.index                  # its split was before the earlier month-end


def test_coverage_is_measured_not_claimed():
    h = _h('sbi', '2026-09', [('INEAAAA01011', 40, 40), ('INEBBBB01011', 10, 10)])
    filed = pd.DataFrame({'isin': ['INEAAAA01011', 'INEBBBB01011', 'INECCCC01011'], 'mf_shares': [100, 20, 5]})
    c = m.coverage(h, filed)
    assert c['companies'] == 2 and round(c['weighted_ratio'], 3) == round(50 / 120, 3)


def test_month_tokens_and_candidates():
    links = [('Download', 'https://x.in/docs/all-schemes-monthly-portfolio---as-on-31st-october-2026.xlsx?v=2'),
             ('Download', 'https://x.in/docs/all-schemes-monthly-portfolio---as-on-30th-september-2026.xlsx'),
             ('Fortnightly', 'https://x.in/FactsheetsDocuments/NIMF-FORTNIGHTLY-PORTFOLIO-31-Oct-26.xls'),
             ('Download', 'https://x.in/FactsheetsDocuments/NIMF-MONTHLY-PORTFOLIO-31-Oct-26.xls'),
             ('Risk', 'https://x.in/FactsheetsDocuments/RiskParameter-Oct-2026.xls'),
             ('', 'https://x.in/2026/31102026_abslmf_monthlydisclosure.zip'),
             ('Oct 2025', 'https://x.in/monthly-portfolio-october-2025.xlsx')]
    h = find.House('t', 'T', 'https://x.in', mode='all')
    got = find.candidates(links, '2026-10', h)
    assert 'https://x.in/FactsheetsDocuments/NIMF-MONTHLY-PORTFOLIO-31-Oct-26.xls' in got   # folder "Factsheets" is fine
    assert 'https://x.in/2026/31102026_abslmf_monthlydisclosure.zip' in got
    assert not any('FORTNIGHTLY' in u or 'Risk' in u or 'september' in u or '2025' in u for u in got)
    one = find.candidates(links, '2026-10', find.House('t', 'T', 'x', must=r'all[ -]schemes'))
    assert one == ['https://x.in/docs/all-schemes-monthly-portfolio---as-on-31st-october-2026.xlsx?v=2']


def test_latest_months_follow_the_tenth():
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
    from datetime import date
    import mf_portfolios
    assert mf_portfolios.latest_months(2, date(2026, 11, 19)) == ['2026-10', '2026-09']
    assert mf_portfolios.latest_months(1, date(2026, 11, 5)) == ['2026-09']
    assert mf_portfolios.latest_months(1, date(2026, 1, 12)) == ['2025-12']


def test_an_isin_change_is_one_holding_not_an_exit_and_a_start():
    prev = pd.DataFrame([{'amc': 'sbi', 'month': '2026-09', 'isin': 'INEOLD001011', 'name': 'Akzo JSW Dulux Ltd.', 'shares': 100,
                          'active_shares': 100, 'value_lakh': 1.0}])
    prev.loc[0, 'name'] = 'JSW Dulux Ltd.'
    cur = pd.DataFrame([{'amc': 'sbi', 'month': '2026-10', 'isin': 'INENEW001011', 'name': 'JSW Dulux Limited', 'shares': 120,
                         'active_shares': 120, 'value_lakh': 1.0}])
    ch = m.changes(cur, prev)
    assert len(ch) == 1 and ch['kind'].iloc[0] == 'added' and ch['active_change'].iloc[0] == 20
    assert ch['isin_before'].iloc[0] == 'INEOLD001011'


# The PFRDA form NPS pension fund managers file: a sheet per scheme, 'Name of the scheme' then its name in the next
# cell (ICICI, Axis) or after a colon (SBI, LIC), 'Particulars' for the name, 'Isin No.' / 'ISIN No.', 'Quantity' or
# 'No of Units', 'Mkt_Value' / 'Market Value' in rupees ("Amount in Rs."), '% of Portfolio' as a fraction.
NPS_E1 = [['Name of the Pension Fund', 'Example Pension Fund Management Limited'], ['Name of the scheme', 'Scheme E - Tier I'],
          ['Portfolio Statement as on', '30-10-2026'], [], ["(Amount in 'Rs.')"],
          ['Particulars', 'ISIN No.', 'Industry', 'Quantity', 'Market Value', '% of Portfolio', 'Ratings'],
          ['Equity Instruments'], ['Shares'],
          ['HDFC Bank Limited.', 'INE040A01034', 'Banks', 28553145, 19781618856, 0.061],
          ['ICICI Bank Limited.', 'INE090A01021', 'Banks', 14095124, 19704983352, 0.0607],
          ['Subtotal', None, None, None, 39486602208, 0.1217]]
NPS_E2 = [['Name of the Pension Fund', 'Example Pension Fund Management Limited'], ['Name of the scheme', 'Scheme E - Tier II'],
          [], ['Particulars', 'ISIN No.', 'Industry', 'No of Units', 'Market Value', '% of Portfolio', 'Rating (if rated)'],
          ['ICICI Bank Limited.', 'INE090A01021', 'Banks', 383838, 536605524, 0.064]]
NPS_CG = [[], ['Pension Fund Manager Name : EXAMPLE PENSION FUNDS PVT.LTD.'],
          ['Name Of Scheme : NPS TRUST- A/C EXAMPLE PENSION FUND SCHEME - CENTRAL GOVT'],
          ['Portfolio Statements as on: 30-10-2026'], ['Equities and Related Investments'],
          ['Name of Instruments', 'Isin No.', 'Industry', 'Quantity', 'Mkt_Value', '% of Portfolio'],
          ['HDFC BANK LTD.', 'INE040A01034', 'Banks - Private Sector', 26016408, 18024167462.4, 1.4581],
          ['7.30% GS 2053 (19.06.2053)', 'IN0020230051', 'GOVERNMENT SECURITIES', 336875000, 31531634750, 2.64]]


def test_reads_the_nps_pension_form_with_values_in_rupees():
    df, rep = m.parse_workbook(_book({'Scheme E - Tier I': NPS_E1, 'Scheme E - Tier II': NPS_E2, 'Scheme CG': NPS_CG}),
                               'monthly-website-forms-oct-26.xlsx', value_unit='rupee')
    assert rep['sheets_read'] == 3 and rep['equity_lines'] == 4 and rep['value_unit'] == 'rupee'
    assert set(df['scheme']) == {'Scheme E - Tier I', 'Scheme E - Tier II',
                                 'NPS TRUST- A/C EXAMPLE PENSION FUND SCHEME - CENTRAL GOVT'}
    hdfc = df[(df['isin'] == 'INE040A01034') & (df['scheme'] == 'Scheme E - Tier I')].iloc[0]
    assert hdfc['name'] == 'HDFC Bank Limited.' and hdfc['quantity'] == 28553145
    assert abs(hdfc['value_lakh'] - 197816.18856) < 1e-6                  # Rs 19,781,618,856 = Rs 1,97,816 lakh
    h = m.holdings(df, 'nps_x', '2026-10').set_index('isin')
    assert h.loc['INE090A01021', 'shares'] == 14095124 + 383838 and h.loc['INE090A01021', 'schemes'] == 2
    assert h.loc['INE040A01034', 'active_shares'] == 28553145 + 26016408   # no index funds among NPS schemes by name
    assert 'IN0020230051' not in h.index


def test_the_same_workbook_in_lakh_is_unchanged_by_default():
    df, rep = m.parse_workbook(_book({'SLCF': SCHEME}), 'x.xlsx')
    assert rep['value_unit'] == 'lakh' and df.loc[df['isin'] == 'INE090A01021', 'value_lakh'].iloc[0] == 43533.72


def test_mutual_funds_and_pension_funds_are_counted_apart():
    prev = pd.concat([_h('sbi', '2026-09', [('INE090A01021', 100, 100)]), _h('nps_sbi', '2026-09', [('INE090A01021', 50, 50)])])
    cur = pd.concat([_h('sbi', '2026-10', [('INE090A01021', 150, 150)]), _h('nps_sbi', '2026-10', [('INE090A01021', 20, 20)])])
    h = pd.concat([prev, cur]).assign(kind=lambda d: d['amc'].map({'sbi': 'mf', 'nps_sbi': 'pension'}))
    ch = m.tag_house_kind(m.changes(cur, prev), h)
    st = m.stock_months(ch).set_index('house_kind')
    assert st.loc['mf', 'active_net'] == 50 and st.loc['mf', 'houses_adding'] == 1
    assert st.loc['pension', 'active_net'] == -30 and st.loc['pension', 'houses_cutting'] == 1
    assert m.tag_house_kind(ch.drop(columns='house_kind'), h.drop(columns='kind'))['house_kind'].eq('mf').all()


def test_pension_houses_are_kept_apart_by_kind():
    from collectors.mf_portfolios.houses import BY_KEY, HOUSES
    pension = [h for h in HOUSES if h.kind == 'pension']
    assert pension and all(h.key.startswith('nps_') and h.value_unit == 'rupee' for h in pension)
    assert all(h.kind == 'mf' and h.value_unit == 'lakh' for h in HOUSES if not h.key.startswith('nps_'))
    assert BY_KEY['sbi'].kind == 'mf' and BY_KEY['nps_sbi'].kind == 'pension'


def test_mahindra_reads_only_the_monthly_portfolio_category():
    from collectors.mf_portfolios.apis2 import mahindra_links
    from collectors.mf_portfolios.houses import BY_KEY
    listing = {'status': 1, 'message': 'Downloads fetched successfully', 'data': [
        {'categoryName': 'MANDATORY DISCLOSURES', 'files': [], 'subcategories': [
            {'categoryName': 'Portfolio Disclosure', 'files': [], 'subcategories': [
                {'categoryName': 'Fortnightly Debt Portfolio Disclosures', 'subcategories': [], 'files': [
                    {'title': 'Debt portfolio disclosure for the fortnight ended October 31, 2026',
                     'fileUrl': 'https://cms.example/f.xlsx'}]},
                {'categoryName': 'Monthly Portfolio Disclosure', 'files': [], 'subcategories': [
                    {'categoryName': '2026', 'subcategories': [], 'files': [
                        {'title': 'Monthly Portfolio Disclosure - October, 2026', 'fileUrl': 'https://cms.example/oct.xlsx'},
                        {'title': 'Monthly Portfolio Disclosure - September, 2026', 'fileUrl': 'https://cms.example/sep.xlsx'},
                        {'title': 'No file yet', 'fileUrl': None}]}]}]}]}]}
    links = mahindra_links(listing)
    assert links == [('Monthly Portfolio Disclosure - October, 2026', 'https://cms.example/oct.xlsx'),
                     ('Monthly Portfolio Disclosure - September, 2026', 'https://cms.example/sep.xlsx')]
    assert find.candidates(links, '2026-10', BY_KEY['mahindra']) == ['https://cms.example/oct.xlsx']


def test_helios_takes_every_scheme_and_its_misspelt_names_but_no_fortnightly_file():
    from collectors.mf_portfolios.houses import BY_KEY
    base = 'https://www.heliosmf.in/wp-content/uploads/2026/11/'
    links = [('October 2026', base + 'helios-flexi-cap-fund-monthly-portfolio-as-on-31st-october-2026.xlsx'),
             ('October 2026', base + 'helios-arbitrage-fund-monthly-portfolio-as-on-31-october-2026.xlsx'),
             ('October 2026', base + 'Helios-Overnight-Fund-Monthtly-Portfolio-as-on-31st-October-2026.xls'),
             ('', base + 'helios-overnight-fund-fortnightly-portfolio-as-on-31st-october-2026.xls'),
             ('', base + 'helios-flexi-cap-fund-monthly-portfolio-as-on-30th-september-2026.xlsx')]
    got = find.candidates(links, '2026-10', BY_KEY['helios'])
    assert len(got) == 3 and not any('fortnightly' in u or 'september' in u for u in got)


def test_not_collected_names_houses_that_are_not_collected():
    from collectors.mf_portfolios.houses import HOUSES, NOT_COLLECTED
    names = {h.name for h in HOUSES}
    assert NOT_COLLECTED and all(n not in names and why for n, why in NOT_COLLECTED)
    assert 'Mahindra Manulife Mutual Fund' in names


def test_houses_read_from_a_saved_list_of_their_own_files():
    """WhiteOak and Bajaj refuse GitHub's runners on their pages; the addresses come from saved_lists.json (28 Dec 2026)."""
    from collectors.mf_portfolios.houses import BY_KEY, NOT_COLLECTED
    names = [n for n, _ in NOT_COLLECTED]
    for key, site, n in (('whiteoak', 'whiteoakamc.com', 22), ('bajaj', 'bajajamc.com', 1)):
        h = BY_KEY[key]
        got = find.candidates(h.api('2026-11'), '2026-11', h)
        assert len(got) == n and all(find.site_of(u) == site for u in got) and h.name not in names
        assert find.candidates(h.api('2020-01'), '2020-01', h) == []


def test_kotak_is_read_from_its_own_file_server(monkeypatch):
    """Its pages ask a CAPTCHA; the link index names each month's file on its open server (28 Dec 2026)."""
    from collectors.mf_portfolios.houses import BY_KEY
    base = 'https://vatseelabs-s3.kotakmf.com/FormsDownloads/Portfolios/'
    links = [('Monthly Portfolio Disclosure - November 2026', base + 'Consolidated-SEBI-Portfolio-as-on-November-30,-2026/ConsolidatedSEBIPortfolioNovember2026.xlsx'),
             ('Monthly Portfolio Disclosure - November 2025', base + 'Consolidated-Portfolio-as-on-November-30,-2025/ConsolidatedSEBIPortfolioNovember2025.xls'),
             ('Monthly Portfolio Disclosure - November 2026', 'https://vatseelabs.s3.ap-south-1.amazonaws.com/x/ConsolidatedSEBIPortfolioNovember2026.xlsx')]
    monkeypatch.setattr(find, 'links_plain', lambda url, session=None: links)
    h = BY_KEY['kotak']
    assert find.candidates(h.api('2026-11'), '2026-11', h) == [links[0][1]] and find.candidates(h.api('2026-12'), '2026-12', h) == []


def test_icici_files_list_gives_the_month_zip():
    """ICICI's files list as a GitHub runner got it (mf-probe, 19 Nov 2026), cut to three entries."""
    from collectors.mf_portfolios import apis2
    from collectors.mf_portfolios.houses import BY_KEY, NOT_COLLECTED
    files = [{'title': {'text': f'Monthly Portfolio Disclosure {mn} 2026'},
              'url': f'/downloads/Files/Monthly Portfolio Disclosures/2026/{ab}/Monthly-Portfolio-Disclosure-{mn}-2026.zip'}
             for mn, ab in (('October', 'Oct'), ('September', 'Sep'), ('August', 'Aug'))]
    links = apis2.icici_links(files)
    oct_, sep = (find.candidates(links, mth, BY_KEY['icici']) for mth in ('2026-10', '2026-09'))
    assert oct_ == ['https://www.icicipruamc.com/blob/downloads/Files/Monthly Portfolio Disclosures/2026/Oct/'
                    'Monthly-Portfolio-Disclosure-October-2026.zip']
    assert len(sep) == 1 and sep[0].endswith('September-2026.zip')
    assert apis2._ist_day(1793422800000).isoformat() == '2026-10-31'   # applicableMonth: the month-end in IST
    assert 'ICICI Prudential Mutual Fund' not in [n for n, _ in NOT_COLLECTED]


def test_alphagrep_portfolios_list_gives_each_schemes_workbook():
    """AlphaGrep's /api/portfolios entries as a GitHub runner got them (mf-probe, 19 Nov 2026), cut down."""
    from collectors.mf_portfolios import apis2
    from collectors.mf_portfolios.houses import BY_KEY

    def e(scheme, title, name, url):
        return {'title': title, 'accordian_name': {'Name': 'Monthly'}, 'scheme': {'Name': scheme},
                'file': {'name': name, 'url': url}}
    entries = [e('AlphaGrep Flexi Cap Fund', 'October Report', 'October_2026',
                 '/uploads/Alpha_Grep_Flexi_Cap_Fund_Monthly_Portfolio_Report_Oct_2026_dedb94d139.xls'),
               e('AlphaGrep Multi Asset Allocation Fund', 'October Report', 'October_2026.xls',
                 '/uploads/October_2026_f0f15b88df.xls'),
               e('AlphaGrep Flexi Cap Fund', 'September Report', 'September_2026.xls',
                 '/uploads/September_2026_6166646f5d.xls'),
               {'title': 'October Report', 'scheme': {'Name': 'X'}, 'file': {}}]   # no file: left out
    links = apis2.alphagrep_links(entries)
    assert len(links) == 3 and links[1][0] == ('AlphaGrep Multi Asset Allocation Fund Monthly portfolio '
                                               'October Report October_2026.xls')
    got = find.candidates(links, '2026-10', BY_KEY['alphagrep'])
    assert sorted(got) == ['https://cmsweb.alphagrepmf.ai/uploads/Alpha_Grep_Flexi_Cap_Fund_Monthly_Portfolio_Report_'
                           'Oct_2026_dedb94d139.xls', 'https://cmsweb.alphagrepmf.ai/uploads/October_2026_f0f15b88df.xls']


# ---- Scheme by scheme (19 Nov 2026) -------------------------------------------------------------------------------

def test_scheme_key_matches_one_scheme_across_spellings_and_sources():
    k = m.scheme_key
    same = ['SBI Large Cap Fund - Direct Plan - Growth', 'SBI LARGE CAP FUND (An open-ended equity scheme predominantly '
            'investing in large cap stocks)', 'SBI Large Cap Fund - Direct Plan - Income Distribution cum Capital Withdrawal '
            'Option (IDCW)', 'SBI Largecap Fund (formerly known as SBI Bluechip Fund)']
    assert {k(n, 'SBI Mutual Fund') for n in same} == {'largecap'}
    assert k('SBI Dividend Yield Fund - Direct Plan - Growth', 'SBI Mutual Fund') == 'dividend yield'   # not a plan word here
    assert k('Tata Value Fund - Regular Plan - Payout of IDCW-Option A(5%)', 'Tata Mutual Fund') == 'value'
    assert k('quant Small Cap Fund - Growth Option - Direct Plan', 'quant Mutual Fund') == 'smallcap'
    assert k('Nippon India ETF Nifty 50 BeES', 'Nippon India Mutual Fund') == 'etf nifty 50 bees'      # stays passive
    assert m.PASSIVE.search(k('Nippon India ETF Nifty 50 BeES', 'Nippon India Mutual Fund'))


def _scheme_book():
    flexi = [['SCHEME NAME :', 'SBI Flexicap Fund'], [],
             ['Name of the Instrument', 'ISIN', 'Industry', 'Quantity', 'Market value', '% to AUM'],
             ['ICICI Bank Ltd.', 'INE090A01021', 'Banks', 2000, 28.0, 3.0],
             ['7.32% GOI 2030', 'IN0020230135', 'SOV', 100000, 101.2, 0.1]]
    liquid = [['SCHEME NAME :', 'SBI Liquid Fund'], [],
              ['Name of the Instrument', 'ISIN', 'Industry', 'Quantity', 'Market value', '% to AUM'],
              ['7.32% GOI 2030', 'IN0020230135', 'SOV', 100000, 101.2, 0.1]]
    return _book({'SLCF': SCHEME, 'SNIF': INDEX, 'SFCF': flexi, 'SLIQ': liquid})


def test_scheme_rows_add_up_to_the_house_rows():
    df, _ = m.parse_workbook(_scheme_book(), 'x.xlsx')
    sc = m.scheme_holdings(df, 'sbi', '2026-10', 'SBI Mutual Fund')
    h = m.holdings(df, 'sbi', '2026-10').set_index('isin')
    assert set(sc['scheme_key']) == {'largecap', 'nifty index', 'flexicap'}       # the liquid fund holds no equity
    tot = sc.groupby('isin')['shares'].sum()
    assert (tot == h['shares'].reindex(tot.index)).all()
    hs = m.house_from_schemes(sc).set_index('isin')
    assert hs.loc['INE090A01021', 'active_shares'] == h.loc['INE090A01021', 'active_shares'] == 3114000 + 2000
    lst = m.scheme_list(df, 'sbi', '2026-10', 'SBI Mutual Fund').set_index('scheme_key')
    assert len(lst) == 4 and lst.loc['liquid', 'equity_lines'] == 0 and bool(lst.loc['nifty index', 'passive'])


def _sc(month, rows):
    return pd.DataFrame([{'amc': a, 'month': month, 'scheme_key': k, 'scheme': k.title() + ' Fund', 'isin': i, 'name': n,
                          'shares': s, 'value_lakh': s * 100 / 1e5, 'passive': 'index' in k} for a, k, i, n, s in rows])


def test_scheme_changes_show_what_the_house_nets_out():
    """Within one house a scheme buys and another sells: the house reads a small net, the schemes say who did what; the
    rows add up to `changes` exactly, a bonus applied the same way."""
    a, b = 'INEAAAA01011', 'INEBBBB01011'
    prev = _sc('2026-09', [('sbi', 'largecap', a, 'A Ltd', 1000), ('sbi', 'smallcap', a, 'A Ltd', 500),
                           ('sbi', 'largecap', b, 'B Ltd', 100), ('sbi', 'gone', b, 'B Ltd', 50)])
    cur = _sc('2026-10', [('sbi', 'largecap', a, 'A Ltd', 1600), ('sbi', 'smallcap', a, 'A Ltd', 0),
                          ('sbi', 'largecap', b, 'B Ltd', 200), ('sbi', 'nifty index', b, 'B Ltd', 30)])
    cur = cur[cur['shares'] > 0]
    f = pd.DataFrame({'isin': [b], 'factor': [2.0]})        # a 1:1 bonus on B between the month-ends
    x = m.scheme_changes(cur, prev, f).set_index(['scheme_key', 'isin'])
    assert x.loc[('largecap', a), 'status'] == 'added' and x.loc[('largecap', a), 'change'] == 600
    assert x.loc[('smallcap', a), 'status'] == 'exit' and x.loc[('smallcap', a), 'change'] == -500
    assert x.loc[('largecap', b), 'status'] == 'held' and x.loc[('largecap', b), 'change'] == 0     # 100 x 2 = 200
    assert x.loc[('gone', b), 'scheme_seen'] == 'start_only' and x.loc[('nifty index', b), 'scheme_seen'] == 'end_only'
    assert bool(x.loc[('nifty index', b), 'passive']) and not bool(x.loc[('largecap', a), 'passive'])
    house = m.changes(m.house_from_schemes(cur).assign(value_lakh=1.0), m.house_from_schemes(prev), f).set_index('isin')
    got = x.reset_index().groupby('isin')['change'].sum()
    assert got[a] == house.loc[a, 'change'] == 100 and got[b] == house.loc[b, 'change']


def test_scheme_changes_bridge_an_isin_change_like_the_house_table():
    prev = _sc('2026-09', [('sbi', 'largecap', 'INEOLD001011', 'JSW Dulux Ltd.', 100)])
    cur = _sc('2026-10', [('sbi', 'largecap', 'INENEW001011', 'JSW Dulux Limited', 1200)])
    x = m.scheme_changes(cur, prev, pd.DataFrame({'isin': ['INENEW001011'], 'factor': [10.0]}))
    assert len(x) == 1 and x['status'].iloc[0] == 'added' and x['change'].iloc[0] == 200
    assert x['isin_before'].iloc[0] == 'INEOLD001011'


def test_scheme_month_and_the_site_cut():
    a = 'INEAAAA01011'
    prev = _sc('2026-09', [('sbi', 'largecap', a, 'A', 1000), ('sbi', 'smallcap', a, 'A', 500), ('sbi', 'nifty index', a, 'A', 10)])
    cur = _sc('2026-10', [('sbi', 'largecap', a, 'A', 1600), ('sbi', 'smallcap', a, 'A', 500), ('sbi', 'nifty index', a, 'A', 20)])
    x = m.scheme_changes(cur, prev).assign(house_kind='mf')
    stock = pd.DataFrame({'month': ['2026-10'], 'house_kind': ['mf'], 'isin': [a], 'price': [100.0]})
    v = m.value_scheme_changes(x, stock)
    sm = m.scheme_month(v).set_index('scheme_key')
    assert sm.loc['largecap', 'net_cr'] == 600 * 100 / 1e7 and sm.loc['largecap', 'adding'] == 1
    mv = m.scheme_moves(v)
    assert list(mv['scheme_key'].astype(str)) == ['largecap']     # the index fund and the unmoved scheme left out


def test_company_shares_apply_a_split_since_the_last_filing():
    """JSW Dulux, Nov 2026: the Sep 2026 filing's 45,540,314 shares of Rs 10; split into Re 1 shares (new ISIN) on
    22 Oct 2026. The houses' October counts are post-split, so the October basis is ten times the filing."""
    isin = 'INE133A01029'
    sh = pd.DataFrame({'isin': [isin, isin], 'quarter_end': ['2026-06-30', '2026-09-30'], 'total_shares': [45540314, 45540314]})
    acts = pd.DataFrame({'isin': [isin], 'purpose': ['split'], 'ex_date': ['2026-10-22'], 'face_value_from': [10],
                         'face_value_to': [1]})
    t = m.company_shares(sh, acts, ['2026-09', '2026-10']).set_index('month')
    assert t.loc['2026-09', 'total_shares'] == 45540314 and t.loc['2026-10', 'total_shares'] == 455403140
    assert t.loc['2026-10', 'total_shares_quarter'] == '2026-09-30' and t.loc['2026-10', 'total_shares_factor'] == 10
    # The page's "% of the company": 1,438,463 shares bought by active schemes in October
    net = 1438463
    assert round(net / t.loc['2026-10', 'total_shares'] * 100, 3) == 0.316
    assert m.company_shares(sh, acts, ['2026-05']).empty      # no filing at or before the month-end: no share stated


AMFI = """Scheme Code;NAV Name;Plan;Option;ISIN Div Payout/ISIN Growth;ISIN Div Reinvestment;Net Asset Value;Date

Open Ended Schemes ( Equity Scheme - Large Cap Fund )

SBI Mutual Fund
1;SBI Large Cap Fund - Direct Plan - Growth;Direct Plan;Growth;INF1;;10;30-Oct-2026
2;SBI Large Cap Fund - Regular Plan - Growth;Regular Plan;Growth;INF2;;10;30-Oct-2026

Open Ended Schemes ( Equity Scheme - Small Cap Fund )

SBI Mutual Fund
3;SBI Small Cap Fund - Direct Plan - Growth;Direct Plan;Growth;INF3;;10;30-Oct-2026
4;SBI Mid Cap Fund - Direct Plan - Growth;Direct Plan;Growth;INF4;;10;30-Oct-2026
5;SBI Contra Fund - Direct Plan - Growth;Direct Plan;Growth;INF5;;10;30-Oct-2026

Open Ended Schemes ( Other Scheme - Index Funds )

SBI Mutual Fund
6;SBI Nifty Index Fund - Direct Plan - Growth;Direct Plan;Growth;INF6;;10;30-Oct-2026

Close Ended Schemes ( ELSS )

SBI Mutual Fund
7;SBI Long Term Advantage Fund Series V - Regular Plan - Growth;Regular Plan;Growth;INF7;;10;30-Oct-2026
"""


def test_scheme_count_check_against_amfi():
    nav = m.parse_amfi_nav(AMFI)
    assert len(nav) == 7 and nav['category'].value_counts()['equity'] == 6
    a = m.amfi_schemes(nav, {'sbi': 'SBI Mutual Fund'}).assign(month='2026-10')
    eq = a[a['open_ended'] & a['category'].eq('equity')]
    assert set(eq['scheme_key']) == {'largecap', 'smallcap', 'midcap', 'contra'} and set(eq['amc']) == {'sbi'}
    df, _ = m.parse_workbook(_scheme_book(), 'x.xlsx')
    lists = m.scheme_list(df, 'sbi', '2026-10', 'SBI Mutual Fund')
    cov = m.scheme_coverage(lists, a).iloc[0]
    assert cov['schemes_read'] == 4 and cov['equity_schemes_read'] == 3 and cov['active_equity_read'] == 2
    assert cov['amfi_equity'] == 4 and cov['amfi_matched'] == 1                  # large cap matched; flexicap is not on it
    assert cov['flag'] == 'fewer schemes read'                                  # 2 active read < 80% of AMFI's 4
    assert 'SBI Contra' in cov['amfi_not_matched']
    none = m.scheme_coverage(lists, None).iloc[0]
    assert pd.isna(none['amfi_equity']) and none['flag'] == ''                  # no AMFI list: only what we read


def test_rebuild_scheme_tables_add_up_and_name_houses_not_read_by_scheme():
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))
    import mf_portfolios as mp
    a = 'INEAAAA01011'
    prev = _sc('2026-09', [('sbi', 'largecap', a, 'A', 1000), ('sbi', 'smallcap', a, 'A', 500)])
    cur = _sc('2026-10', [('sbi', 'largecap', a, 'A', 1600), ('sbi', 'smallcap', a, 'A', 100)])
    sc = pd.concat([prev, cur], ignore_index=True)
    hold = pd.concat([m.house_from_schemes(prev), m.house_from_schemes(cur), _h('hdfc', '2026-10', [(a, 5, 5)]),
                      _h('hdfc', '2026-09', [(a, 5, 5)])], ignore_index=True).assign(value_lakh=1.0, kind='mf')
    chg = m.tag_house_kind(m.changes(hold[hold['month'] == '2026-10'], hold[hold['month'] == '2026-09']), hold)
    stock = m.stock_months(chg)
    lists = pd.concat([m.scheme_list(pd.DataFrame({'scheme': ['Largecap', 'Smallcap'], 'isin': [a, a], 'quantity': [1, 1]}),
                                     'sbi', mth) for mth in ('2026-09', '2026-10')], ignore_index=True)
    t = mp.scheme_tables(hold, chg, stock, sc, lists, pd.DataFrame(), {})
    assert t['checks'] == {'2026-10': 0}                 # the schemes add up to the house table
    assert t['scheme_month'].set_index('scheme_key').loc['smallcap', 'cutting'] == 1
    cov = t['scheme_coverage'].set_index(['month', 'amc'])
    assert cov.loc[('2026-10', 'hdfc'), 'flag'] == 'not read scheme by scheme'
    assert cov.loc[('2026-10', 'sbi'), 'schemes_read'] == 2
    assert mp.add_up(cur, m.house_from_schemes(cur)) == 0
    assert mp.add_up(cur, m.house_from_schemes(cur).assign(shares=1.0)) == 1


def test_scheme_name_from_a_long_title_cell_not_the_sheet_code():
    # HDFC Multi Asset Allocation Fund, 30 Nov 2026: one 202-character title cell (Oct had it in six merged cells, the
    # later five shorter); under the old 200 limit the scheme came out as the sheet's code 'MY2005'
    title = ('HDFC Multi Asset Allocation Fund (An open ended scheme investing in Equity and Equity related instruments, '
             'Debt & Money Market Instruments and Gold). (Formerly known as HDFC Multi-Asset Allocation Fund)')
    rows = [(title,), ('Portfolio as on 30-Nov-2026',), (), (),
            ('ISIN', 'Coupon (%)', 'Name Of the Instrument', 'Industry+ /Rating', 'Quantity', 'Market/ Fair Value (Rs. in Lacs.)'),
            ('EQUITY & EQUITY RELATED',),
            ('INE040A01034', None, 'HDFC Bank Ltd.', 'Banks', 1000, 9.5)]
    got, why = m.parse_rows('MY2005', rows)
    assert why is None and got[0]['scheme'] == title
    assert m.scheme_key(title, 'HDFC Mutual Fund') == m.scheme_key(
        'HDFC Multi Asset Allocation Fund (An open ended scheme investing in Equity and Equity related instruments, '
        'Debt & Money Market Instruments and Gold)', 'HDFC Mutual Fund')


def test_an_xlsx_with_a_workbook_embedded_is_read_for_its_own_sheets():
    # HSBC November 2026: the links carry no extension, and each workbook holds another one as an object
    # (xl/embeddings/Microsoft_Excel_Worksheet.xlsx); that object was read instead of the portfolio
    inner = _book({'HDLBPDF': [['Name of the Instrument', 'ISIN', 'Quantity', 'Market Value'],
                               ['7.1% GOI 2034', 'IN0020240019', 100, 10.0]]})
    outer = _book({'HEHYBF': SCHEME})
    b = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(outer)) as zin, zipfile.ZipFile(b, 'w') as zout:
        for n in zin.namelist():
            zout.writestr(n, zin.read(n))
        zout.writestr('xl/embeddings/Microsoft_Excel_Worksheet.xlsx', inner)
    df, rep = m.parse_workbook(b.getvalue(), 'hsbc-aggressive-hybrid-fund-30-nov-2026')
    assert set(df['sheet']) == {'HEHYBF'} and rep['equity_lines'] > 0
    # a real zip of workbooks is still opened
    z = io.BytesIO()
    with zipfile.ZipFile(z, 'w') as zz:
        zz.writestr('SBI Large Cap Fund.xlsx', outer)
    df2, _ = m.parse_workbook(z.getvalue(), 'all.zip')
    assert set(df2['sheet']) == {'HEHYBF'}


def _iti_sheet(scheme: str) -> list:
    """ITI's sheet layout from August 2026: the house title above the scheme's own name."""
    return [[], ['ITI MUTUAL FUND (LIVE SCHEMES)'], [scheme], [], ['Monthly Portfolio Statement as on November 30,2026'],
            ['Name of the Instrument', 'ISIN', 'Industry', 'Quantity', 'Market/Fair Value\n (Rs. in Lakhs)', '% to Net\n Assets'],
            ['HDFC Bank Limited', 'INE040A01034', 'Banks', 52000, 454.64, 0.0707]]


def test_a_house_title_above_the_scheme_name_is_not_the_scheme():
    df, _ = m.parse_workbook(_book({'ITIFCF': _iti_sheet('ITI Flexi Cap Fund'), 'ITIVF': _iti_sheet('ITI Value Fund')}), 'x.xlsx')
    assert sorted(df['scheme'].unique()) == ['ITI Flexi Cap Fund', 'ITI Value Fund']
    assert m._scheme([['ITI Mutual Fund'], ['ITI Small Cap Fund']]) == 'ITI Small Cap Fund'
    assert m._scheme([['SBI Large Cap Fund (An open-ended equity scheme)']]) == 'SBI Large Cap Fund (An open-ended equity scheme)'


def test_month_tokens_read_axis_day_month_yy_names():
    from collectors.mf_portfolios.find import month_tokens
    assert month_tokens('2026-03').search('monthly portfolio-31 03 26')
    assert month_tokens('2025-12').search('monthly portfolio-31 12 25')
    assert month_tokens('2026-09').search('monthly portfolio 30-09-2026')
    assert not month_tokens('2026-03').search('portfolio 131 03 26')
    assert not month_tokens('2026-03').search('portfolio 31 03 260')


def test_month_tokens_two_digit_year_before_an_underscore():
    from collectors.mf_portfolios.find import month_tokens
    assert month_tokens('2026-03').search('flexi_cap_monthly_portfolio_march_26_1d35b5e950.xlsx')
    assert month_tokens('2026-07').search('old_bridge_focused_fund_portfolio_july_26_1729091a89.xlsx')
    assert not month_tokens('2026-03').search('monthly_portfolio_march_2025.xlsx')
    assert not month_tokens('2026-03').search('portfolio_march_260.xlsx')


def _hold(rows):
    d = pd.DataFrame(rows, columns=['amc', 'month', 'isin', 'name', 'shares_gross', 'hedged', 'value_lakh'])
    return d.assign(shares=d['shares_gross'] - d['hedged'], active_shares=d['shares_gross'] - d['hedged'], active_gross=d['shares_gross'], kind='mf')


def test_a_bonus_of_preference_shares_multiplies_no_holding():
    # TVS Holdings, 8 Sep 2026: read as 47 shares for one, Rs 73,202 Cr of false selling; its price stayed near 13,000
    from insiders_clean import mf_holdings as m
    h = _hold([('a', '2026-08', 'T', 'TVS Holdings', 100, 0, 13.2), ('a', '2026-09', 'T', 'TVS Holdings', 100, 0, 12.6), ('a', '2026-08', 'R', 'Real Bonus', 100, 0, 2.0), ('a', '2026-09', 'R', 'Real Bonus', 200, 0, 2.1)])
    acts = pd.DataFrame({'isin': ['T', 'R'], 'purpose': 'bonus', 'ratio': ['46:1', '1:1'], 'ex_date': '2026-09-08'})
    kept, bad = m.unmoved_actions(acts, h)
    assert bad == [('T', '2026-09', 47.0)] and kept['isin'].tolist() == ['R']
    ch = m.changes(h[h['month'] == '2026-09'], h[h['month'] == '2026-08'], m.share_factors(kept, '2026-08', '2026-09'))
    assert ch['change'].eq(0).all()


def test_a_month_whose_hedges_were_not_read_is_compared_as_filed():
    # HDFC, Jan 2026: 1,009 Cr hedged between 25,732 and 18,931, read as Rs 23,000 Cr bought and then sold
    from insiders_clean import mf_holdings as m
    h = _hold([('a', mo, 'X', 'X', 1e8, q, 1e6) for mo, q in (('2025-12', 5e7), ('2026-01', 1e6), ('2026-02', 5e7), ('2026-03', 4e7))])
    gaps = m.hedge_gaps(h)
    assert gaps == {('a', '2026-01')}
    f = lambda mo: m.as_filed(h[h['month'] == mo], {'a'})  # noqa: E731
    assert m.changes(f('2026-01'), f('2025-12'))['change'].tolist() == [0]
    assert m.as_filed(h, set()) is h


def test_a_new_isin_in_one_house_does_not_empty_the_others():
    # MCX, Dec 2025: one house filed the new ISIN a month before the rest
    from insiders_clean import mf_holdings as m
    h = _hold([('a', '1', 'OLD', 'Mcx Ltd', 100, 0, 1.), ('b', '1', 'OLD', 'Mcx Ltd', 50, 0, 1.), ('a', '2', 'NEW', 'Mcx Ltd', 100, 0, 1.), ('b', '2', 'OLD', 'Mcx Ltd', 60, 0, 1.)])
    ch = m.changes(h[h['month'] == '2'], h[h['month'] == '1']).set_index(['amc', 'isin'])['change']
    assert ch.to_dict() == {('a', 'NEW'): 0, ('b', 'OLD'): 10}


def test_a_future_named_beside_its_direction_is_matched_to_the_company():
    """WhiteOak: 'Short | | Swiggy Limited | Retailing | -7700' (Nov 2026): all 365 futures were read as a company called "Short"."""
    import json as j
    base = {'scheme': 'A Fund', 'row_type': 'value', 'isin': None, 'section': 'Details of Stock Future / Index Future'}
    ln = pd.DataFrame([{**base, 'name': 'Short', 'quantity': -7700.0, 'cells': j.dumps(['Short', None, 'Swiggy Limited', 'Retailing', '-7700', '-13.98'])},
                       {**base, 'name': 'Short', 'quantity': -75.0, 'cells': j.dumps(['Short', None, 'Nifty Index', 'Index', '-75', '-19.1'])}])
    f = m._sheet_futures(ln)
    assert f[['future', 'futures_qty']].values.tolist() == [['Swiggy Limited', -7700.0]]
    eq = pd.DataFrame({'scheme': ['A Fund'], 'isin': ['INE00H001014'], 'name': ['Swiggy Limited'], 'quantity': [7700.0]})
    assert m._match(f, eq)['isin'].tolist() == ['INE00H001014']


def _absl_sheet(pct_second=0.0004):
    """Aditya Birla's sheet from April 2026: no quantity on a future, only its price and its share of net assets (1,00,000 lakh here)."""
    head = ['Name of the Instrument', 'ISIN', 'Industry', 'Quantity', 'Market Value (Rs. in Lakhs)', '% to Net Assets']
    return [['ADITYA BIRLA SUN LIFE EQUITY SAVINGS FUND'], head,
            ['Angel One Limited', 'INE732I01013', 'Capital Markets', 1000000, 2000.0, 0.02],
            ['Alkem Laboratories Limited', 'INE540L01014', 'Pharma', 2000, 100.0, 0.001],
            ['(a) Hedging Position through Futures as on May 31, 2026:'],
            ['Underlying', 'Long/Short', 'Futures price when purchased Rs.', 'Current price of the contract Rs.', 'Margin maintained in Rs. Lakhs', '% to Net Assets'],
            ['ANGEL ONE LIMITED', 'Short', 345.2, 200.0, 39.5, 0.01], ['ANGEL ONE LIMITED', 'Short', 346.0, 200.0, 39.5, 0.015],
            ['Alkem Laboratories Limited', 'Short', 5577.9, 5000.0, 13.8, pct_second],
            ['Total'],
            ['(b) Other than Hedging Position through Futures as on May 31, 2026:'],
            ['Underlying', 'Long/Short', 'Futures price when purchased Rs.', 'Current price of the contract Rs.', 'Margin maintained in Rs. Lakhs', '% to Net Assets'],
            ['Persistent Systems Limited', 'Short', 5134.0, 5190.7, 185.2, 0.0015]]


def _workbook(sheets):
    import io
    import openpyxl
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for r in rows:
            ws.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def test_futures_filed_as_a_share_of_net_assets_give_their_quantity():
    other = [['ADITYA BIRLA SUN LIFE FOCUSED FUND']] + _absl_sheet()[1:4] + [['(a) Hedging Position through Futures as on May 31, 2026 is Nil']] + _absl_sheet()[10:]
    hg, rep = m.hedges(_workbook({'ESF': _absl_sheet(), 'FOC': other}), 'a.xlsx')
    assert hg[['future', 'futures_qty']].values.tolist() == [['ANGEL ONE LIMITED', -500000.0], ['ANGEL ONE LIMITED', -750000.0], ['Alkem Laboratories Limited', -800.0]]
    assert set(hg['scheme']) == {'ADITYA BIRLA SUN LIFE EQUITY SAVINGS FUND'} and rep['from_disclosure'] == 3   # part (b) is no hedge
    assert hg['hedged_shares'].tolist() == [500000.0, 500000.0, 800.0]   # two contracts on 10,00,000 shares hedge 10,00,000


def test_a_quantity_that_is_not_a_whole_number_is_not_made_up():
    hg, _ = m.hedges(_workbook({'ESF': _absl_sheet(0.00040013)}), 'a.xlsx')
    assert 'Alkem Laboratories Limited' not in set(hg['future'])


def test_futures_named_by_ticker_or_cut_short_are_matched():
    eq = pd.DataFrame([('F', 'INE101A01026', 'Mahindra & Mahindra Limited', 700.0), ('F', 'INE299U01018', 'Crompton Greaves Consumer Electricals Limited', 50.0),
                       ('F', 'INE018A01030', 'Larsen & Toubro Limited', 10.0),
                       ('F', 'INE0J1Y01017', 'Life Insurance Corporation of India', 9.0)], columns=['scheme', 'isin', 'name', 'quantity'])
    names = ['M&M_(27/01/2026)', 'LT_(27/01/2026)', 'CROMPT GREA CON ELEC LTD FUT 25-JAN-27', 'LIFE INSURANCE CORPORA FUT 29-DEC-26', 'LTNSEFEB2026FUT']
    f = pd.DataFrame({'scheme': 'F', 'future': names, 'futures_qty': -5.0})
    got = m._match(f, eq, {'M&M': 'INE101A01026', 'LT': 'INE018A01030'})['isin']
    assert got.tolist() == ['INE101A01026', 'INE018A01030', 'INE299U01018', 'INE0J1Y01017', 'INE018A01030']
    assert not m._shortened(m._words('Tata Motors Limited 27/01/2026'), m._words('Tata Motors Passenger Vehicles Limited'))


def test_futures_under_a_companys_other_name_or_its_older_isin_are_matched():
    """Sundaram holds 'Zomato Ltd' and sells 'Eternal Ltd ( Previously named as Zomato Ltd )'; Kotak Bank's ISIN changed at its split of January 2026."""
    eq = pd.DataFrame([('F', 'INE758T01015', 'Zomato Ltd', 700.0), ('F', 'INE079A01024', 'Ambuja Cements Ltd', 50.0), ('F', 'INE095N01031', 'NBCC (India) Limited', 9.0),
                       ('F', 'INE020B01018', 'REC Limited', 8.0), ('F', 'INE237A01028', 'Kotak Mahindra Bank Limited', 7.0)], columns=['scheme', 'isin', 'name', 'quantity'])
    names = ['Eternal Ltd ( Previously named as Zomato Ltd ) FEB-2026', 'Gujarat Ambuja Cement Co.Ltd FEB-2026', 'National Building Construction Corp Ltd. 27/01/2',
             'Rural Electrification Corpor Mar26', 'KOTAKBANK_(30/12/2025)']
    f = pd.DataFrame({'scheme': 'F', 'future': names, 'futures_qty': -5.0})
    assert m._match(f, eq, {'KOTAKBANK': ['INE237A01028', 'INE237A01036']})['isin'].tolist() == eq['isin'].tolist()


def test_only_the_empty_rows_at_the_end_are_dropped():
    assert m._to_last_filled([('a', None), (None, None), ('b', 1), (None, None), (None, None)]) == [('a', None), (None, None), ('b', 1)]
    assert m._to_last_filled([(None,)]) == []


def test_a_misspelt_month_is_still_the_month():
    from collectors.mf_portfolios.find import month_tokens
    name = 'in_mf_monthly_portfolio_apirl_2026_samcomulticapfund_1778319351.xlsx'      # Samco, 9 May 2026: eight of its files
    assert month_tokens('2026-04').search(name)
    assert not any(month_tokens(f'2026-{m:02d}').search(name) for m in range(1, 13) if m != 4)
    assert month_tokens('2026-02').search('portfolio febuary 2026') and month_tokens('2026-10').search('ocotber-2026')
    assert not month_tokens('2026-03').search('may 2026') and not month_tokens('2026-06').search('july 2026')


def test_wealth_company_reads_every_page_of_its_list(monkeypatch):
    import types
    import requests
    from collectors.mf_portfolios import find, houses
    row = '{"name":"%s","download_category":null,"attachment":{"id":2,"url":"/uploads/%s.xlsx"}}'
    pages = {1: row % ('Monthly - The Wealth Company Liquid Fund - Nov 30, 2026', 'a'), 2: row % ('Monthly The Wealth Company Flexicap Fund - December 31, 2026', 'b')}
    monkeypatch.setattr(requests, 'get', lambda url, params=None, **k: types.SimpleNamespace(
        text=pages[(params or {}).get('page', 1)] + '"pageCount":2,', raise_for_status=lambda: None))
    links = houses._wealthco('2026-12')      # a month with no saved list
    assert find.candidates(links, '2026-12', houses.BY_KEY['wealthco']) == ['https://www.wealthcompanyamc.in/uploads/b.xlsx']


def test_edelweiss_files_come_from_the_link_index(monkeypatch):
    from collectors.mf_portfolios.houses import BY_KEY, HOUSES
    base = 'https://www.edelweissmf.com/Files/MF/Statutory/Portfolio_of_schemes/Monthly_Portfolio_and_RiskoMeter/'
    links = [('', base + 'EDEL_Portfolio_Monthly_Notes_30Nov2026_09122026171009.xlsx'), ('', 'https://elsewhere.com/EDEL_Portfolio_Monthly_Notes_30Nov2026.xlsx'),
             ('', base + 'Edelweiss_MF_Altiva_Equity_Hybrid_Long_Short_Fund_Portfolio_Monthly_Notes_31May2026_10062026143057.xlsx'),
             ('', base + 'EDEL_Portfolio%20Monthly%20Notes%2028-Feb-2026_10032026_102057_AM.xlsx')]
    monkeypatch.setattr(find, 'links_plain', lambda url, session=None, **k: links if 'Edelweiss-Mutual-Fund' in url else [])
    h = BY_KEY['edelweiss']
    assert h in HOUSES
    pick = lambda m: find.candidates(h.api(m), m, h)  # noqa: E731
    assert pick('2026-11') == [links[0][1]] and pick('2026-02') == [links[3][1]] and pick('2026-05') == []


def test_a_notice_is_not_the_workbook():
    h = find.House('t', 'T', 'x', must='monthly_portfolio', api=lambda m: [])
    links = [('Notice - Monthly Portfolio - April 2026', 'https://x/Notice_Monthly_Portfolio_9e40.pdf'), ('April', 'https://x/IN_MF_MONTHLY_PORTFOLIO_Apr_2026_final.xlsx')]
    assert find.candidates(links, '2026-04', h) == ['https://x/IN_MF_MONTHLY_PORTFOLIO_Apr_2026_final.xlsx']
    assert find.candidates(links[:1], '2026-04', h) == ['https://x/Notice_Monthly_Portfolio_9e40.pdf']      # a house that files PDFs keeps them


def test_the_name_inside_the_statement_s_title_is_the_scheme():
    s = lambda *rows: m._scheme([[r] for r in rows])   # noqa: E731
    bal = '(An open ended dynamic asset allocation fund investing in debt and equity instruments only)'
    assert s('PORTFOLIO STATEMENT OF EDELWEISS BALANCED ADVANTAGE FUND AS ON NOVEMBER 30, 2026', bal) == 'EDELWEISS BALANCED ADVANTAGE FUND'
    z = s('ZERODHA CASE MUTUAL FUND (FORMERLY KNOWN AS ZERODHA MUTUAL FUND)', 'MONTHLY PORTFOLIO STATEMENT OF ZERODHA CASE NIFTY 50 INDEX FUND FOR OCTOBER 2026')
    assert z == 'ZERODHA CASE NIFTY 50 INDEX FUND' and m.PASSIVE.search(z)
    etf = s('PORTFOLIO STATEMENT OF EDELWEISS BSE TOP 10 BANK ETF AS ON NOVEMBER 30, 2026', '(An open-ended exchange traded scheme replicating the index)')
    assert m.PASSIVE.search(etf)
    assert s('ITI MUTUAL FUND', 'Portfolio Statement of ITI Mutual Fund as on November 30, 2026', 'ITI Small Cap Fund') == 'ITI Small Cap Fund'
    assert s('MONTHLY PORTFOLIO STATEMENT OF ZERODHA CASE NIFTY 50 ETF OCTOBER 2026') == 'ZERODHA CASE NIFTY 50 ETF'
    assert s('IB31-Groww Nifty India Railways PSU Index', 'Portfolio as on 30-NOV-2026') == 'IB31-Groww Nifty India Railways PSU Index'
    assert s('HSBC Mutual Fund\nHSBC Nifty 50 Index Fund\nHSBC Nifty 50 Index Fund(An open-ended scheme; portfolio of the investment manager)') == 'HSBC Nifty 50 Index Fund'
    assert s('LIC MUTUAL FUND', 'LIC MF Unit Linked Insurance Scheme', 'Portfolio Statement as on November 30, 2026') == 'LIC MF Unit Linked Insurance Scheme'
    assert s('HDFC ELSS TaxSaver (An open ended equity linked savings scheme)') == 'HDFC ELSS TaxSaver (An open ended equity linked savings scheme)'
    navi = s('NAVI MUTUAL FUND', 'Navi Nifty SmallCap250 Momentum Qlty 100', 'Monthly Portfolio Statement for the month ended 30 Nov 2026')   # no 'fund' in it
    assert navi == 'Navi Nifty SmallCap250 Momentum Qlty 100' and m.PASSIVE.search(navi)
    assert s('Benchmark: Nifty 50 Index', 'Groww Value Fund') == 'Groww Value Fund'
    assert s('Monthly portfolio statement of the scheme as on 30 Nov 2026') is None


def test_a_word_in_the_description_does_not_make_a_fund_passive():
    s = pd.Series(['HDFC Equity Savings Fund (An open ended scheme investing in equity, arbitrage and debt)',
                   'JM Multi Asset Allocation Fund (An open-ended scheme investing in Equity, Debt, Gold ETFs and exchange traded commodity derivatives)',
                   'Invesco India Equity Savings Fund \n(An open ended scheme investing in equity, arbitrage and debt)',
                   'Capitalmind Arbitrage Fund\n(An open-ended scheme investing in arbitrage opportunities)',
                   'BSLBBYW (An open ended exchange traded fund tracking Nifty Bank)', 'Helios Index Fund', '(An open ended index scheme replicating Nifty)'])
    assert m.is_passive(s).tolist() == [False, False, False, True, True, True, True]
    assert m.is_arbitrage(s).tolist() == [False, False, False, True, False, False, False]


def test_a_file_saved_here_is_read_in_place_of_a_refused_download(tmp_path, monkeypatch):
    import scripts.mf_portfolios as mp
    (tmp_path / 'EDEL Notes 30Nov.xlsx').write_bytes(b'PK-kept')
    monkeypatch.setattr(mp, 'SAVED_FILES', tmp_path)
    body, _, status = mp._download('https://www.edelweissmf.com/Files/EDEL%20Notes%2030Nov.xlsx')
    assert (body, status) == (b'PK-kept', 200)


def test_a_saved_list_keeps_the_page_s_own_words(monkeypatch):
    import json
    from collectors.mf_portfolios import apis2
    monkeypatch.setattr(json, 'loads', lambda _: {'bandhan': {'2026-08': [['Bandhan Flexi Cap Fund 31 August 2026', 'https://x/a.xlsx']]},
                                                 'bajaj': {'2026-08': ['https://y/b.xlsx']}})
    assert apis2.saved_list('bandhan', '2026-08') == [('Bandhan Flexi Cap Fund 31 August 2026', 'https://x/a.xlsx')]
    assert apis2.bandhan('2026-08') == [('Bandhan Flexi Cap Fund 31 August 2026', 'https://x/a.xlsx')]      # no browser opened
    assert apis2.saved_list('bajaj', '2026-08') == [('Monthly portfolio August 2026', 'https://y/b.xlsx')]
    assert apis2.saved_list('bandhan', '2026-07') == []


def test_a_sheet_whose_lines_sit_beside_its_header_is_read():
    """Groww's Smallcap 250 index fund, November 2026: header in columns C to H, every line one to the left; none of 251 was read."""
    head = [('NS', 'IB20-Groww Nifty Smallcap 250 Index Fund', None, None, None, None), (None, None, 'ISIN', 'Name of Instrument', 'Quantity', 'Market Value (In Rs. lakh)')]
    lines = [(None, 'INE073K01018', 'Sona BLW', 27438, 252.1, None), (None, 'INE048G01026', 'Navin Fluorine', 2246, 233.4, None)]
    got, why = m.parse_rows('IB20', head + lines)
    assert why is None and [(r['isin'], r['name'], r['quantity'], r['value_lakh']) for r in got] == [
        ('INE073K01018', 'Sona BLW', 27438, 252.1), ('INE048G01026', 'Navin Fluorine', 2246, 233.4)]
    right = [(None, None, 'INE073K01018', 'Sona BLW', 5, 1.0), (None, 'INE048G01026', 'x', 2, 3, None)]   # a line under the header: nothing is moved
    assert [r['quantity'] for r in m.parse_rows('IB20', head + right)[0]] == [5]


def test_a_house_code_names_the_scheme_through_a_rewording():
    key = m.scheme_key
    assert key('IB71-Groww Nifty Smallcap 250Mom Qlty100 Indx') == key('IB71- Groww nifty smallcap 250 momentum quality 100 index fund') == 'ib71'
    assert key('WCFL-THE WEALTH COMPANY FLEXI CAP FUND') == key('THE WEALTH COMPANY FLEXI CAP FUND')
    assert m._scheme([('IB71-Groww Nifty Smallcap 250Mom Qlty100 Indx',), ('Portfolio as on 31-OCT-2026',)]).startswith('IB71')
    assert m._scheme([('Sapphire Equity Long-Short SIF',), (None,)]) == 'Sapphire Equity Long-Short SIF'
    assert bool(m.is_passive(pd.Series(['IB71-Groww Nifty Smallcap 250Mom Qlty100 Indx'])).iloc[0])


def test_a_long_short_fund_moved_to_its_own_file_is_not_sold():
    """Edelweiss' Altiva left the house's file in April 2026 and read as Rs 1,187 Cr sold."""
    s = lambda mo, k, n, i, q: {'amc': 'e', 'month': mo, 'scheme_key': k, 'scheme': n, 'isin': i, 'name': i, 'shares': q, 'value_lakh': q / 10, 'passive': False}  # noqa: E731
    sc = pd.DataFrame([s('2026-03', 'altiva', 'ALTIVA HYBRID LONG-SHORT FUND', 'INE1', 100.0), s('2026-03', 'flexi', 'E Flexi Cap Fund', 'INE1', 50.0),
                       s('2026-03', 'altiva', 'ALTIVA HYBRID LONG-SHORT FUND', 'INE2', 30.0), s('2026-03', 'mid', 'E Mid Cap Fund', 'INE3', 9.0), s('2026-04', 'flexi', 'E Flexi Cap Fund', 'INE1', 60.0)])
    gone = m.gone_sifs(sc)
    assert gone == {('e', '2026-03', 'altiva')}      # the Mid Cap fund is no long-short fund: its going stands
    h = pd.DataFrame({'amc': 'e', 'month': '2026-03', 'isin': ['INE1', 'INE2', 'INE3'], 'shares': [150.0, 30.0, 9.0], 'active_shares': [150.0, 30.0, 9.0], 'value_lakh': [15.0, 3.0, .9]})
    left, _ = m.less_schemes(h, sc, gone)
    assert dict(zip(left['isin'], left['shares'])) == {'INE1': 50.0, 'INE3': 9.0} and h['shares'].sum() == 189


def test_company_shares_of_a_month_before_the_isin_changed():
    """Kotak Bank, 28 Dec 2026: funds hold INE237A01028 in November 2025, the filings are keyed to INE237A01036."""
    sh = pd.DataFrame({'isin': ['NEW'] * 2, 'quarter_end': ['2025-09-30', '2026-03-31'], 'total_shares': [1988, 9946]})
    ch = pd.DataFrame({'isin_before': ['OLD', None], 'isin': ['NEW', 'OTHER']})
    t = m.company_shares(sh, None, ['2025-11', '2026-04'], ch)
    assert t[(t['isin'] == 'OLD') & (t['month'] == '2025-11')]['total_shares'].tolist() == [1988]
    assert t[(t['isin'] == 'NEW')]['total_shares'].tolist() == [1988, 9946]


def test_a_scheme_short_a_future_takes_nothing_off_the_other_schemes():
    """Tata, Dec 2025: Tata Arbitrage is short Airtel against the partly paid shares; the other schemes hold what they hold."""
    h = pd.DataFrame({'amc': ['tata'], 'month': ['2025-12'], 'isin': ['A'], 'shares': [70.0], 'active_shares': [50.0], 'value_lakh': [700.0], 'kind': ['mf']})
    sc = pd.DataFrame({'amc': 'tata', 'month': '2025-12', 'isin': 'A', 'name': 'Bharti Airtel', 'scheme': ['Tata Large Cap Fund', 'Tata Nifty 50 Index Fund', 'Tata Arbitrage Fund'],
                       'scheme_key': ['largecap', 'nifty50index', 'arbitrage'], 'passive': [False, True, False], 'shares': [80.0, 20.0, -30.0],
                       'value_lakh': [800.0, 200.0, -300.0]})
    out, s = m.net_hedges(h, sc, None)
    assert out[['shares', 'active_shares', 'value_lakh']].iloc[0].tolist() == [100.0, 80.0, 1000.0]
    assert s['shares'].tolist() == [80.0, 20.0, 0.0]


def test_hdfc_pension_schemes_go_by_the_sheet_not_a_left_over_title():
    """HDFC Pension, October 2026: the Sanchay sheet still says 'SCHEME NPS VATSALYA'; every sheet's first line names the manager."""
    def sheet(title, q):
        return [[], ['PENSION FUND MANAGER NAME :   HDFC PENSION FUND MANAGEMENT LIMITED '], ['STATEMENT AS ON : 31 OCTOBER 2026'],
                ['DETAILS OF PORTFOLIO  FOR  - ' + title],
                ['PARTICULARS', 'ISIN NO.', 'INDUSTRY', 'QUANTITY', 'TOTAL MARKET VALUE', '% OF PORTFOLIO', 'RATINGS'],
                ['ICICI Bank Ltd', 'INE090A01021', 'Banks', q, q * 1398, 0.05]]
    df, _ = m.parse_workbook(_book({'Scheme Vatsalya': sheet('SCHEME NPS VATSALYA', 46584), 'Scheme Sanchay': sheet('SCHEME NPS VATSALYA', 477)}),
                             'monthly-website-forms-oct-26.xlsx', value_unit='rupee')
    assert df.set_index('scheme')['quantity'].to_dict() == {'Scheme Vatsalya': 46584, 'Scheme Sanchay': 477}


def test_hdfc_pension_is_asked_under_our_own_name(monkeypatch):
    from collectors.mf_portfolios import find
    from collectors.mf_portfolios.houses import HOUSES
    import scripts.mf_portfolios as mp
    asked = {}
    monkeypatch.setattr(find, 'links_plain', lambda url, **k: asked.update(k) or [])
    mp.collect_house(next(h for h in HOUSES if h.key == 'nps_hdfc'), ['2026-10'])
    assert asked == {'ua': None}


def test_company_shares_of_an_isin_changed_after_the_last_month_end():
    """Bosch, December 2026: the filings are keyed to the new ISIN, every fund file still has the old one, so no house's change links the two."""
    sh = pd.DataFrame({'isin': ['INE323A01034', 'INE999Z01011'], 'quarter_end': ['2026-09-30'] * 2, 'total_shares': [29496100, 5]})
    t = m.company_shares(sh, None, ['2026-11'], held=['INE323A01026', 'INE999Z01011', 'INE555Y01019']).set_index('isin')['total_shares']
    assert t['INE323A01026'] == 29496100 and t['INE999Z01011'] == 5 and 'INE555Y01019' not in t.index
