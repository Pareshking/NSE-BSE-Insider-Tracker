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


def test_run_reads_writes_and_does_not_ask_twice():
    nse = pd.DataFrame([{'isin': 'INE918I01026', 'period_end': '2026-06-30', 'consolidated': 'Consolidated'}])
    s, c = store(nse), Client()
    r = br.run(s, [c], date(2026, 12, 28), 100, log=lambda *_: None)
    t = s.cw.t[br.TABLE]
    assert sorted(c.asked) == ['500120', '532978'] and r['files_ok'] == 6 and r['fetch_failed'] == 4 and r['pending'] == 4
    d = t[t['bse_code'].eq('500120') & t['xbrl_status'].eq('ok')]
    assert d['isin'].eq('INE591D01014').all() and d['symbol'].eq('500120').all() and d['listed_on'].eq('bse').all()
    assert d['quarter_revenue'].eq(93023000.0).all() and d['quarter_profit'].eq(-37044000.0).all()
    # Bajaj Finserv's June consolidated result is in NSE's table: not shown twice
    b = t[t['bse_code'].eq('532978')]
    assert not (b['period_end'].eq('2026-06-30') & b['consolidated'].eq('Consolidated')).any() and len(b) and r['clean']['on_nse_left_out'] == 1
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
