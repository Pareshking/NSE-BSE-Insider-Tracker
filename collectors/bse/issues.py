"""Preferential issues of companies NSE has no filing for, from BSE's list of further issues (27 Dec 2026). Run with
collectors.bse.results (four clients, the bse-results job).

BSE's page lists each company's latest preferential issue with the XBRL of its two stages: the in-principle application
(who is to get the securities, how many, the minimum price) and the listing (price paid, shares, dates, lock-in). The form
is NSE's (SEBI's in-capmkt taxonomy), so insiders_clean/issues.py reads it. Each file becomes a row of FILING_COLUMNS in
archive/bse_events/issues/all.parquet; clean_writer stacks those NSE has not got (`not_on_nse`) with NSE's.

The list holds one issue a company, so an earlier one of the window is only there if it was collected in its time.
"""
from __future__ import annotations

import json
import re
from datetime import date

import pandas as pd

from collectors.bse.client import Blocked, Failed, Missing
from insiders_clean import issues

KEY = 'archive/bse_events/issues/all.parquet'
SINCE = pd.Timestamp('2025-07-01')     # an application comes a few months before the allotment it belongs to
NOT_KEPT = {'PermanentAccountNumber', 'CorporateIdentityNumber'}
# stage -> (list's link, list's day, XBRL fact -> NSE's own field name, which the clean step reads)
STAGES = {
    'in_principle': ('In_Principle_Stage', 'InPrinciple_date', {
        'DateOfBoardResolutionApprovingTheIssueOfSpecifiedSecurities': 'dateBrdResoln', 'CategoryOfAllottee': 'categoryOfAllottee',
        'AmountToBeRaised': 'totalAmtRaised', 'ConsiderationBy': 'considerationBy', 'DateOfSubmission': 'dateOfSubmission'}),
    'listing': ('Listing_Stage', 'Listing_stage_date', {
        'OfferPricePerSecurity': 'offerPricePerSecurity', 'TotalNumberOfSharesAllotted': 'totalNumOfSharesAllotted',
        'NumberOfEquitySharesListed': 'numberOfEquitySharesListed', 'DateOfAllotmentOfShares': 'dateOfAllotmentOfShares',
        'DateOfListing': 'dateOfListing', 'DateOfTradingApproval': 'dateOfTradingApproval', 'AmountRaised': 'amountRaised',
        'DateOfSubmission': 'dateOfSubmission'}),
}
UNLISTED = {'', 'NA', 'NIL', 'NONE', 'NOTLISTED', 'NOT LISTED'}


def _day(v):
    return pd.to_datetime(str(v or '').split('T')[0].split(' ')[0], errors='coerce')


def listed(rows: list[dict]) -> list[dict]:
    """[{event_id, stage, url, code, company, day}] of the files filed since SINCE."""
    out = []
    for r in rows or []:
        for stage, (link, when, _) in STAGES.items():
            url, day = str(r.get(link) or '').strip(), _day(r.get(when))
            if url.lower().endswith('.xml') and pd.notna(day) and day >= SINCE:
                app = 'bse' + url.rsplit('/', 1)[-1][:-4]
                out.append({'event_id': f'preferential:{stage}:{app}', 'app_id': app, 'stage': stage, 'url': url,
                            'code': str(r.get('scripcode') or ''), 'company': re.sub(r'\s*-\$\s*$', '', str(r.get('Company_Name') or '')).strip() or None, 'day': day.date().isoformat()})
    return out


def filing_row(x: dict, xml: bytes) -> dict:
    facts = issues.parse_xbrl(xml)
    main = facts['main'] = {k: v for k, v in facts['main'].items() if k not in NOT_KEPT}
    if not main.get('ISIN') and not x['code']:
        raise ValueError('no company in the filing')
    raw = {to: main.get(tag) for tag, to in STAGES[x['stage']][2].items()} | {'appId': x['app_id'], 'systemDate': x['day'], 'xmlFileName': x['url'],
                                                                                'exchange': 'BSE'}
    sym = str(main.get('NSESymbol') or '').strip().upper()
    return {'event_id': x['event_id'], 'kind': 'preferential', 'stage': x['stage'], 'app_id': x['app_id'],
            'symbol': x['code'] if sym in UNLISTED else sym, 'isin': (main.get('ISIN') or '').strip().upper() or None,
            'company': x['company'] or main.get('NameOfTheCompany'), 'posted_on': x['day'], 'xbrl_url': x['url'], 'xbrl_status': 'ok',
            'xbrl_json': json.dumps(facts, ensure_ascii=False), 'raw_json': json.dumps(raw, ensure_ascii=False, sort_keys=True)}


def update(store, clients: list, today: date, lanes, stats: dict) -> pd.DataFrame | None:
    """The archive with the files not read yet. A failed fetch is tried again next time; one that does not parse is named."""
    known = store.cw.read_parquet(store.r2, KEY)
    todo = listed(clients[0].preferential_issues())
    stats['listed'] = len(todo)
    have = set() if known is None else set(known['event_id'])
    todo = [x for x in todo if x['event_id'] not in have]
    stats['to_read'], rows = len(todo), []

    def one(client, x):
        try:
            rows.append(filing_row(x, client.filing_xml(x['url'], 'preferential_xbrl', {'bse_code': x['code']})))
        except (Missing, Failed):
            stats['fetch_failed'] = stats.get('fetch_failed', 0) + 1
        except (ValueError, SyntaxError):   # ParseError is a SyntaxError
            stats.setdefault('not_parsed', []).append(x['app_id'])
    try:
        lanes(todo, one, clients)
    except Blocked as exc:
        stats['stopped'] = str(exc)
    stats['read'] = len(rows)
    if rows:
        new = pd.DataFrame(rows, columns=issues.FILING_COLUMNS).assign(last_seen=today.isoformat())
        known = new if known is None else pd.concat([known, new], ignore_index=True)
        store.cw.put_parquet(store.r2, KEY, known)
    return known
