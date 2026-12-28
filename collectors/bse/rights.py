"""Terms of rights issues from BSE's own list of issues (27 Dec 2026).

BSE's corporate-action list names a rights issue without its ratio or price, so the price series could not be adjusted
for one (insiders_clean/adjust.py, basis `rights_terms`). The listing-stage filing behind BSE's Public Issues page
carries both, with the record date, as XBRL: RightRatio ('19:295', new shares for shares held), OfferPricePerSecurity,
RecordDate. It is filed after the allotment, so an issue's terms arrive three to five weeks after its ex-date.

`update` reads the filings not read yet into archive/bse_events/rights_terms/all.parquet (raw copy first); `fill` puts
the terms on the rights rows of the clean BSE action table, matched by company and by a record date within NEAR_DAYS.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pandas as pd

from collectors.bse.client import Failed, Missing

KEY = 'archive/bse_events/rights_terms/all.parquet'
SINCE = pd.Timestamp('2025-09-01')   # listing filings of issues with an ex-date from 8 Oct 2025, and a month before
NEAR_DAYS = 4
FOUND = Path(__file__).resolve().parents[2] / 'reference_data' / 'rights_terms_found.csv'
MAX_PER_RUN = 120
FIELDS = {'isin': 'ISIN', 'bse_code': 'ScripCode', 'record_date': 'RecordDate', 'ratio_filed': 'RightRatio',
          'issue_price': 'OfferPricePerSecurity', 'allotted_on': 'DateOfAllotmentOfShares',
          'shares_allotted': 'TotalNumberOfSharesAllotted'}
COLUMNS = ['event_id', 'company', *FIELDS, 'ratio', 'url', 'read_on']


def ratio_of(text) -> str | None:
    """'08:33' -> '8:33'. A ratio written in words, or anything but two whole numbers, is left unread."""
    m = re.fullmatch(r'\s*(\d{1,4})\s*:\s*(\d{1,4})\s*', str(text or ''))
    if not m or not int(m.group(1)) or not int(m.group(2)):
        return None
    return f'{int(m.group(1))}:{int(m.group(2))}'


def parse_terms(xml: bytes) -> dict:
    root = ET.fromstring(xml)
    facts: dict = {}
    for el in root.iter():
        v = (el.text or '').strip()
        if v and el.get('contextRef'):
            facts.setdefault(el.tag.split('}')[-1], v)
    out = {k: facts.get(t) for k, t in FIELDS.items()}
    if not out['isin'] and not out['bse_code']:
        raise ValueError('no company in the rights filing')
    out['ratio'] = ratio_of(out['ratio_filed'])
    for c in ('issue_price', 'shares_allotted'):
        out[c] = pd.to_numeric(out[c], errors='coerce')
    return out


def update(store, bse, run_date: str, stats: dict, limit: int = MAX_PER_RUN) -> pd.DataFrame:
    """Every listing-stage rights filing BSE lists since SINCE, read once. A file that fails is asked again next run."""
    known = store.cw.read_parquet(store.r2, KEY)
    have = set() if known is None else set(known['event_id'])
    listed = []
    for r in bse.rights_issues():
        url = str(r.get('Listing_Stage') or '').strip()
        day = pd.to_datetime(str(r.get('Listing_stage_date') or '').split(' ')[0], format='%m/%d/%Y', errors='coerce')
        if url.lower().endswith('.xml') and pd.notna(day) and day >= SINCE:
            listed.append((f"bse:rights:{url.rsplit('/', 1)[-1]}", url, r))
    todo = [x for x in listed if x[0] not in have]
    stats.update(rights_listed=len(listed), rights_to_read=len(todo), rights_read=0, rights_failed=0)
    rows = []
    for eid, url, r in todo[:limit]:
        try:
            got = parse_terms(bse.filing_xml(url, 'rights_terms_xbrl', {'bse_code': r.get('scripcode')}))
        except (Missing, Failed, ValueError, ET.ParseError) as exc:
            stats['rights_failed'] += 1
            stats.setdefault('rights_errors', []).append(f"{r.get('scripcode')}: {type(exc).__name__}")
            continue
        rows.append({'event_id': eid, 'company': r.get('Company_Name'), **got, 'url': url, 'read_on': run_date})
        stats['rights_read'] += 1
    out = pd.concat([f for f in (known, pd.DataFrame(rows, columns=COLUMNS) if rows else None) if f is not None and len(f)],
                    ignore_index=True) if (known is not None or rows) else pd.DataFrame(columns=COLUMNS)
    if rows:
        store.cw.put_parquet(store.r2, KEY, out)
    return out


def found() -> pd.DataFrame:
    """Terms read from a public list of rights issues (28 Dec 2026), for issues whose own filing gives none. Fully paid issues only; each row
    has its page. The price is adjusted on them only where the exchange's own move that day agrees (insiders_clean/adjust.py)."""
    t = pd.read_csv(FOUND, dtype={'bse_code': str})
    return t.assign(isin=None, issue_price=pd.to_numeric(t['issue_price']))


def fill_all(actions: pd.DataFrame, terms: pd.DataFrame | None, stats: dict | None = None) -> pd.DataFrame:
    """The company's own filing first; the public list only for a row still without terms, marked `rights_terms_basis` 'public_list'."""
    a = fill(actions, terms, stats)
    if a is None or a.empty or 'purpose' not in a:
        return a
    b = fill(a, found())
    new = b['rights_issue_price'].notna() & (pd.to_numeric(a['rights_issue_price'], errors='coerce').isna() if 'rights_issue_price' in a else True)
    b['rights_terms_basis'] = pd.Series(None, index=b.index, dtype=object).mask(b['rights_issue_price'].notna(), 'filing').mask(new, 'public_list')
    if stats is not None:
        stats['rights_terms_public_list'] = int(new.sum())
    return b


def fill(actions: pd.DataFrame, terms: pd.DataFrame | None, stats: dict | None = None) -> pd.DataFrame:
    """The rights rows of `actions` with ratio and issue price from the company's own filing; a filed value stays."""
    if actions is None or actions.empty or terms is None or terms.empty or 'purpose' not in actions:
        return actions
    a = actions.copy()
    for c in ('ratio', 'rights_terms_url'):
        a[c] = a[c].astype(object) if c in a else None
    a['rights_issue_price'] = pd.to_numeric(a.get('rights_issue_price'), errors='coerce')
    t = terms[terms['ratio'].notna() & terms['issue_price'].gt(0)].copy()
    t['_d'] = pd.to_datetime(t['record_date'], errors='coerce')
    n = 0
    for i in a.index[a['purpose'].eq('rights')]:
        r = a.loc[i]
        day = pd.to_datetime(r.get('ex_date'), errors='coerce')
        mine = t[(t['isin'].eq(r.get('isin')) if isinstance(r.get('isin'), str) else False)
                 | t['bse_code'].astype(str).eq(str(r.get('bse_code')))]
        mine = mine[(mine['_d'] - day).abs().dt.days.le(NEAR_DAYS)] if pd.notna(day) else mine.iloc[0:0]
        if mine.empty or mine[['ratio', 'issue_price']].drop_duplicates().shape[0] > 1:   # two answers: neither is used
            continue
        if pd.isna(r.get('rights_issue_price')) and not isinstance(r.get('ratio'), str):
            x = mine.iloc[-1]
            a.at[i, 'ratio'], a.at[i, 'rights_issue_price'], a.at[i, 'rights_terms_url'] = x['ratio'], float(x['issue_price']), x.get('url')
            n += 1
    if stats is not None:
        stats['rights_rows'], stats['rights_terms_filled'] = int(a['purpose'].eq('rights').sum()), n
    return a
