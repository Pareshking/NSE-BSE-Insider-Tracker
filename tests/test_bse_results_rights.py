"""Results and rights terms from BSE's own XBRL (27 Dec 2026). Fixtures are real BSE answers, trimmed; the company's tax number taken out."""
import gzip
import json
from datetime import date

import pandas as pd
import pytest
from conftest import FIXTURES

from collectors.bse import results as br
from collectors.bse import rights
from collectors.bse.client import Blocked, Failed
from insiders_clean import adjust

BSE = FIXTURES / 'bse'
js = lambda n: json.loads((BSE / n).read_text())   # noqa: E731
SEP25 = gzip.decompress((BSE / 'results_500120_sep25.xml.gz').read_bytes())
SEC = pd.DataFrame([{'isin': 'INE591D01014', 'bse_code': '500120', 'nse_symbol': None, 'display_name': 'Diamines & Chemicals', 'market_cap': 3e9},
                    {'isin': 'INE918I01026', 'bse_code': '532978', 'nse_symbol': 'BAJAJFINSV', 'display_name': 'Bajaj Finserv', 'market_cap': 3e12}])


class CW:
    def __init__(self):
        self.t = {}

    def read_parquet(self, r2, k):
        return self.t.get(k)

    def put_parquet(self, r2, k, df):
        self.t[k] = df.copy()


class Store:
    def __init__(self):
        self.cw, self.r2, self.j = CW(), None, {}

    def json(self, k):
        return self.j.get(k)

    def put_json(self, k, o):
        self.j[k] = json.loads(json.dumps(o, default=str))

    def whole(self, name):
        f = [v for k, v in self.cw.t.items() if f'/{name}/' in k]
        return pd.concat(f, ignore_index=True) if f else None


class Client:
    def __init__(self, stop=False):
        self.asked, self.files, self.stop = [], [], stop

    def results_recent(self, flag):
        return []

    def results_list(self, code):
        self.asked.append(code)
        return js(f'results_list_{code}.json')['Table']

    def filing_xml(self, url, dataset, covers=None):
        if self.stop:
            raise Blocked('HTTP 403')
        self.files.append(url)
        if '500120' not in url:
            raise Failed('timeout')
        return SEP25

    def rights_issues(self):
        return js('rights_issues.json')['table']


def store(nse=None):
    s = Store()
    s.cw.t['clean/current/securities.parquet'] = SEC
    s.cw.t['clean/current/universe.parquet'] = SEC[['isin']].assign(in_universe=True)
    if nse is not None:
        s.cw.t['clean/current/results.parquet'] = nse
    return s


def test_one_row_a_file_and_the_finance_companies_folder():
    a = br.filing_rows(js('results_list_500120.json')['Table'], '500120')
    assert a['event_id'].is_unique and a['xbrl_url'].is_unique and set(a['consolidated']) == {'Standalone', 'Consolidated'}
    assert set(a['period_end']) == {'2025-03-31', '2025-06-30', '2025-09-30'} and set(a['kind']) == {'INDAS'}
    b = br.filing_rows(js('results_list_532978.json')['Table'], '532978')
    assert b['xbrl_url'].str.contains('/XBRLFILES/IFNBFCUploadDocument/').all() and set(b['kind']) == {'NBFC_INDAS'}
    assert br.filing_rows([{'Quarter': 'Standalone-Sep-24;x', 'Filing_Date_Time': '2024-11-01T10:00:00'}], '1').empty   # before the window


def test_nse_companies_are_left_to_nse():
    nse = pd.DataFrame([{'isin': 'INE918I01026', 'period_end': '2026-09-30', 'consolidated': 'Consolidated'}])
    assert list(br.candidates(SEC.assign(in_universe=True), SEC, nse, date(2026, 12, 28))['bse_code']) == ['500120']
    old = nse.assign(period_end='2026-06-30')   # NSE stopped a quarter ago: BSE is asked
    assert len(br.candidates(SEC.assign(in_universe=True), SEC, old, date(2026, 12, 28))) == 2
    assert br.last_due_quarter(date(2026, 12, 28)) == pd.Timestamp('2026-09-30')
    assert br.last_due_quarter(date(2026, 11, 20)) == pd.Timestamp('2026-06-30')   # September still inside its filing time


def test_run_reads_writes_and_does_not_ask_twice(monkeypatch):
    nse = pd.DataFrame([{'isin': 'INE918I01026', 'period_end': '2026-06-30', 'consolidated': 'Consolidated'}])
    s, c = store(nse), Client()
    r = br.run(s, [c], date(2026, 12, 28), 100, log=lambda *_: None)
    t = s.cw.t[br.TABLE]
    assert sorted(set(c.asked)) == ['500120', '532978'] and r['files_ok'] == 6 and r['fetch_failed'] == 4 and r['pending'] == 4
    d = t[t['bse_code'].eq('500120') & t['xbrl_status'].eq('ok')]
    assert d['isin'].eq('INE591D01014').all() and d['symbol'].eq('500120').all() and d['listed_on'].eq('bse').all()
    assert d['quarter_revenue'].eq(93023000.0).all() and d['quarter_profit'].eq(-37044000.0).all()
    # Bajaj Finserv's June consolidated result is in NSE's table: not shown twice
    b = t[t['bse_code'].eq('532978')]
    assert not (b['period_end'].eq('2026-06-30') & b['consolidated'].eq('Consolidated')).any() and len(b) and r['clean']['on_nse_left_out'] == 1
    monkeypatch.setattr(br, 'last_due_quarter', lambda today: pd.Timestamp('2025-09-30'))   # the last due quarter is held
    again = Client()
    r2 = br.run(s, [again], date(2026, 12, 29), 100, log=lambda *_: None)
    assert again.asked == [] and r2['fetch_failed'] == 4 and r2['pending'] == 4   # only what is unread is tried again


def test_a_refusal_stops_the_run_and_keeps_the_list():
    s, c = store(), Client(stop=True)
    r = br.run(s, [c], date(2026, 12, 28), 100, log=lambda *_: None)
    assert '403' in r['stopped'] and r['pending'] == 10 and not c.files


@pytest.mark.parametrize('text, want', [('19:295', '19:295'), ('08:33', '8:33'), ('1 (ONE) SHARE FOR EVERY 9', None), (None, None), ('0:5', None)])
def test_ratio(text, want):
    assert rights.ratio_of(text) == want


def test_rights_terms_reach_the_price_factor():
    got = rights.parse_terms((BSE / 'rights_544459.xml').read_bytes())
    assert (got['ratio'], got['issue_price'], got['record_date'], got['isin']) == ('19:295', 215.0, '2026-08-06', 'INE06ZD01017')
    acts = pd.DataFrame([{'isin': 'INE06ZD01017', 'bse_code': '544459', 'purpose': 'rights', 'ex_date': '2026-08-06', 'ratio': None, 'rights_issue_price': None},
                         {'isin': 'INE06ZD01017', 'bse_code': '544459', 'purpose': 'rights', 'ex_date': '2026-03-06', 'ratio': None, 'rights_issue_price': None}])
    st: dict = {}
    a = rights.fill(acts, pd.DataFrame([got]), st)
    assert a.loc[0, 'ratio'] == '19:295' and a.loc[0, 'rights_issue_price'] == 215 and pd.isna(a.loc[1, 'rights_issue_price']) and st['rights_terms_filled'] == 1
    # NSE's row for the same day has no terms: BSE's are kept
    both = pd.concat([a.iloc[[0]].assign(ratio=None, rights_issue_price=None), a.iloc[[0]]], ignore_index=True)
    e = adjust.expected_factors(both).iloc[0]
    assert e['rights_new'] == pytest.approx(19 / 295) and e['rights_price'] == 215
    # an issue whose filing gives none: the public list, marked, and never over the filing's own
    marut = {'isin': 'INE0JSJ01014', 'bse_code': '543464', 'purpose': 'rights', 'ex_date': '2026-03-12', 'ratio': None, 'rights_issue_price': None}
    f = rights.fill_all(pd.concat([acts, pd.DataFrame([marut])], ignore_index=True), pd.DataFrame([got]), st)
    assert f['rights_terms_basis'].fillna('').tolist() == ['filing', '', 'public_list'] and f.loc[2, 'ratio'] == '3:1' and st['rights_terms_public_list'] == 1
    own = pd.DataFrame([got | {'isin': 'INE0JSJ01014', 'bse_code': '543464', 'record_date': '2026-03-12', 'ratio': '2:1'}])
    assert rights.fill_all(pd.DataFrame([marut]), own).loc[0, 'ratio'] == '2:1'
    # two filings that disagree: neither is used
    assert pd.isna(rights.fill(acts, pd.DataFrame([got, got | {'ratio': '1:2'}])).loc[0, 'rights_issue_price'])


def test_rights_filings_are_read_once():
    class C(Client):
        def filing_xml(self, url, dataset, covers=None):
            self.files.append(url)
            return (BSE / 'rights_544459.xml').read_bytes()
    s, c, st = Store(), C(), {}
    t = rights.update(s, c, '2026-12-28', st)
    n = len(c.files)
    assert n == st['rights_read'] == len(t) and n >= 1
    rights.update(s, c, '2026-12-29', {})
    assert len(c.files) == n


# --- buyback terms and pledges filed with BSE (collectors/bse/offers.py) ---

def _terms(**k):
    base = {'event_id': 'x', 'route': 'tender offer', 'phase': 'before', 'company': 'Co', 'isin': 'INE1', 'bse_code': '500001', 'nse_symbol': 'CO',
            'record_date': '2026-11-25', 'offer_open': '2026-12-01', 'offer_close': '2026-12-07', 'announced': None, 'price': 91.0,
            'shares_sought': 65934065, 'shares_bought': None, 'filed_on': '2026-11-27', 'url': 'u', 'read_on': '2026-12-28'}
    return base | k


def test_buyback_blanks_are_filled_from_the_companys_filing():
    from insiders_clean import buybacks
    acts = pd.DataFrame([{'purpose': 'buyback', 'symbol': 'CO', 'company': 'Co', 'isin': 'INE1', 'record_date': '2026-11-25', 'ex_date': '2026-11-25'}])
    daily = pd.DataFrame([{'symbol': 'OM', 'company': 'Om', 'report_date': d} for d in ('2026-09-07', '2026-09-08')])
    terms = pd.DataFrame([_terms(), _terms(phase='after', price=None, shares_sought=None, shares_bought=65934065, offer_open=None, filed_on='2026-12-15'),
                          _terms(route='open market', isin='INE2', nse_symbol='OM', record_date=None, offer_open='2026-09-04', offer_close='2026-12-11', price=1530.0, shares_sought=5882352),
                          _terms(isin='INE3', nse_symbol=None, bse_code='500003', offer_open='2026-03-02', record_date='2026-02-20', filed_on='2026-02-25')])
    b, rep = buybacks.build(None, daily, acts, terms)
    b = b.set_index('symbol')
    assert (b.loc['CO', 'route'], b.loc['CO', 'offer_price'], b.loc['CO', 'shares_bought']) == ('tender offer', 91.0, 65934065)
    assert pd.isna(b.loc['OM', 'offer_price']) and b.loc['OM', 'max_price'] == 1530 and b.loc['OM', 'daily_reports'] == 2
    assert b.loc['500003', 'source'] == 'BSE buyback filing' and rep['bse_terms_filled'] == 2 and rep['bse_rows_added'] == 1
    odd, _ = buybacks.build(None, None, None, pd.DataFrame([_terms(price=2.82e9), _terms(isin='T', nse_symbol=None, bse_code='600001', shares_sought=99)]))
    assert len(odd) == 1 and pd.isna(odd.loc[0, 'offer_price']) and odd.loc[0, 'shares_sought'] == 65934065   # a price in crores is not a price
    # an old buyback of the same company is not this one
    old, rep = buybacks.build(None, None, acts.assign(record_date='2025-11-25', ex_date='2025-11-25'), terms.iloc[:1])
    assert len(old) == 2 and rep['bse_terms_filled'] == 0 and old['route'].isna().sum() == 1


def test_a_pledge_on_bse_alone_is_read_and_stops_being_unread():
    from collectors.bse import offers
    from insiders_clean.bse_events import unread_pledges
    row = {'Fld_ID': 60736, 'FLD_ScripCode': 544987, 'Fld_NameOfTC': 'Co', 'FLD_DateOfReporting': '2026-12-22T00:00:00', 'Fld_PromoterName': 'A Holder',
           'Fld_Pre_NoOfShares': '33542000', 'Fld_Pre_PercentageOfShares': '17.32', 'Fld_DetailsOfEvents': 'Creation', 'Date': '16/12/2026',
           'Fld_AuthoriseDate': '2026-12-23T12:31:33', 'Fld_PreEvent_No': ' 12505300', 'Fld_PreEvent_Percent': '6.46', 'Fld_Present_No': '250000',
           'Fld_Present_Percent': '0.75', 'ENTITY': None, 'Fld_TotalShares_No': '12755300', 'Fld_TotalShares_Percent': '6.59'}
    p = offers.parse_pledges([row, row | {'Fld_ID': 1, 'FLD_DateOfReporting': '2021-07-16T00:00:00', 'Fld_AuthoriseDate': '2021-07-16T00:00:00'}])
    assert len(p) == 1 and p.loc[0, 'shares'] == 250000 and p.loc[0, 'pct_of_company'] == pytest.approx(.1291, abs=1e-4)   # not the 0.75% of the holding filed
    listed = pd.DataFrame([{'isin': 'INE9', 'nse_symbol': None, 'broadcast_date': '2026-12-23', 'bse_code': '544987'}])
    assert unread_pledges(listed, None, None, '2026-12-28')
    assert not unread_pledges(listed, p.assign(symbol='544987', isin='INE9'), None, '2026-12-28')
    nse = p.assign(symbol='CO')
    assert offers.not_on_nse(p.assign(symbol='CO'), nse).empty and len(offers.not_on_nse(p.assign(symbol='CO', shares=9.0), nse)) == 1


def test_a_file_asked_for_at_the_old_address_is_asked_again():
    base = 'https://www.bseindia.com/XBRLFILES/'
    row = lambda i, folder, status: {'event_id': f'bse:result:{i}', 'xbrl_url': base + folder + f'/Integrated_Finance_{i}.xml', 'xbrl_status': status, 'period_end': '2026-09-30'}   # noqa: E731
    a = pd.DataFrame([row('NBFC_1', 'NBFCUploadDocument', br.NO_FILE), row('NBFC_2', 'IFNBFCUploadDocument', br.NO_FILE), row('Ind_As_3', 'IFIndAsDuplicateUploadDocument', br.NO_FILE),
                      row('NBFC_4', 'NBFCUploadDocument', 'ok'), {'event_id': 'bse:result:5', 'xbrl_url': None, 'xbrl_status': br.NO_FILE, 'period_end': '2026-09-30'}])
    r = br.readdress(a)
    assert list(r['event_id']) == ['bse:result:NBFC_1'] and r['xbrl_status'].eq('pending').all()
    assert r['xbrl_url'].iloc[0] == base + 'IFNBFCUploadDocument/Integrated_Finance_NBFC_1.xml'
    assert br.readdress(None).empty and br.readdress(r.assign(xbrl_status=br.NO_FILE)).empty      # refused at the right address: not a loop


def test_a_company_behind_on_its_quarter_is_asked_until_it_is_held(monkeypatch):
    """BSE's list is at times an old copy (28 Dec 2026: 11 large finance companies a year behind)."""
    s, c = store(), Client()
    s.put_json(br.STATE, {'listed': {'500120': '2026-12-28', '532978': '2026-12-28'}, 'ran': '2026-12-27'})
    br.run(s, [c], date(2026, 12, 28), 100, log=lambda *_: None)
    assert sorted(set(c.asked)) == ['500120', '532978']
    again = Client()
    br.run(s, [again], date(2026, 12, 28), 100, log=lambda *_: None)
    assert '500120' in again.asked      # still nothing for September 2026
    monkeypatch.setattr(br, 'last_due_quarter', lambda today: pd.Timestamp('2025-09-30'))
    last = Client()
    br.run(s, [last], date(2026, 12, 28), 100, log=lambda *_: None)
    assert '500120' not in last.asked


def test_an_empty_shareholding_list_is_asked_for_once_more():
    from collectors.bse.client import BSEClient
    waits, answers = [], [{}, {'Table': [{'a': 1}]}]
    c = BSEClient(sleep=waits.append)
    c._payload = lambda *_: answers.pop(0)
    assert c.shareholding_filings(6) == [{'a': 1}] and waits == [20]


def test_a_list_behind_on_its_quarter_is_asked_again_in_the_same_run():
    s, c = store(), Client()
    full, asked = c.results_list, []

    def by_turns(code):      # an old copy first, then the whole list
        asked.append(code)
        rows = full(code)
        return rows if asked.count(code) > 1 else []
    c.results_list = by_turns
    r = br.run(s, [c], date(2026, 9, 1), 100, log=lambda *_: None)
    assert asked.count('532978') == 2 and r['filings_new'] > 0
