"""Preferential issues from BSE's list (collectors/bse/issues.py). Companies and people are made up; the form is SEBI's."""
import json
from datetime import date

import pandas as pd

from collectors.bse import issues as collect
from insiders_clean import issues


def xml(**facts):
    groups = facts.pop('groups', {})
    body = ''.join(f'<t:{k} contextRef="MainI">{v}</t:{k}>' for k, v in facts.items())
    body += ''.join(f'<t:{k} contextRef="D_{g}">{v}</t:{k}>' for g, x in groups.items() for k, v in x.items())
    return f'<?xml version="1.0"?><x xmlns:t="urn:t">{body}</x>'.encode()


FILES = {
    '/X/PI_1.xml': xml(ISIN='INE111A01033', ScripCode='500001', PermanentAccountNumber='XXXXX0000X', CategoryOfAllottee='Non Promoter', AmountToBeRaised='1500000000000',
                       DateOfBoardResolutionApprovingTheIssueOfSpecifiedSecurities='2026-08-01', DateOfSubmission='2026-08-05', NSESymbol='NOTLISTED',
                       groups={'IssuedSecurity1': {'SecurityType': 'Equity Shares', 'NumberOfSecurities': '100000', 'MinimumIssuePricePerUnit': '148'},
                               'Allottees1': {'NameOfAllottees': 'Beta Fund', 'AllottedSecurityType': 'Equity Shares', 'NumberOfSharesAllotted': '100000'}}),
    '/X/PILS_1.xml': xml(ISIN='INE111A01033', ScripCode='500001', OfferPricePerSecurity='150', TotalNumberOfSharesAllotted='100000', NumberOfEquitySharesListed='100000',
                         AmountRaised='1500000000000', DateOfAllotmentOfShares='2026-09-10', DateOfSubmission='2026-09-20'),
}
LIST = [{'scripcode': '500001', 'Company_Name': 'Alpha Works Ltd-$', 'In_Principle_Stage': '/X/PI_1.xml', 'InPrinciple_date': '8/5/2026 12:00:00 AM',
         'Listing_Stage': '/X/PILS_1.xml', 'Listing_stage_date': '9/20/2026 12:00:00 AM'},
        {'scripcode': '500002', 'Company_Name': 'Old Ltd', 'Listing_Stage': '/X/OLD.xml', 'Listing_stage_date': '5/20/2023 12:00:00 AM', 'In_Principle_Stage': None}]


class Client:
    def __init__(self):
        self.read = []

    def preferential_issues(self):
        return LIST

    def filing_xml(self, url, dataset, covers=None):
        self.read.append(url)
        return FILES[url]


class Store:
    r2 = None

    def __init__(self):
        self.files, self.cw = {}, self

    def read_parquet(self, _, k):
        return self.files.get(k)

    def put_parquet(self, _, k, df):
        self.files[k] = df


def lanes(items, work, clients):
    for x in items:
        work(clients[0], x)


def collected():
    store, c, stats = Store(), Client(), {}
    f = collect.update(store, [c], date(2026, 12, 28), lanes, stats)
    return store, c, stats, f


def test_the_two_stages_are_read_once_and_go_through_nses_clean_step():
    store, c, stats, f = collected()
    assert stats == {'listed': 2, 'to_read': 2, 'read': 2} and set(f['symbol']) == {'500001'} and 'XXXXX0000X' not in f.to_json()
    collect.update(store, [c], date(2026, 12, 29), lanes, {})
    assert len(c.read) == 2
    f, n = issues.rupees_typed_as_lakhs(f)
    df, _ = issues.clean_issues(None, 'preferential', f)
    x = df[df['stage'].eq('listing')].iloc[0]
    assert n == 2 and x['amount_raised'] == 15000000 and x['offer_price'] == 150 and x['link_status'] == 'linked' and x['company'] == 'Alpha Works Ltd'
    assert x['allottee_category'] == 'NON_PROMOTER' and x['icdr_min_price'] == 148
    assert list(issues.allottee_rows(df, issues.xbrl_facts(f))['securities']) == [100000]


def test_an_amount_that_fits_the_shares_is_left_as_filed():
    *_, f = collected()
    raw = [json.loads(r) for r in f['raw_json']]
    f['raw_json'] = [json.dumps({**r, **{k: '15000000' for k in ('totalAmtRaised', 'amountRaised') if k in r}}) for r in raw]
    assert issues.rupees_typed_as_lakhs(f)[1] == 0


def test_a_filing_nse_has_is_left_to_nse():
    *_, f = collected()
    nse = pd.DataFrame([{'isin': 'INE111A01025', 'kind': 'preferential', 'stage': 'listing', 'posted_on': '2026-09-22'}])   # the ISIN before a split
    left, n = issues.not_on_nse(f, nse)
    assert n == 1 and list(left['stage']) == ['in_principle']
    assert issues.not_on_nse(f, nse.assign(posted_on='2026-01-02'))[1] == 0
