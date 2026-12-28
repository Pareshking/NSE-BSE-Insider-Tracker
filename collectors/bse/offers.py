"""Buyback terms and promoter pledges from BSE's own lists (27 Dec 2026). Run nightly by collectors.bse.events.

Buybacks. NSE's daily buyback reports carry no price and its corporate actions no route, so 31 of 65 buybacks had neither.
Every company files its offer as XBRL with BSE, NSE-listed ones too: price (the highest price for an open-market buyback),
shares, record and offer dates, and after it closes the shares bought. BSE lists each company's latest offer by route.
`update_buybacks` reads the files into TERMS_KEY; insiders_clean/buybacks.py fills the blanks of NSE's rows from it.

Pledges. A Reg 31 filing made on BSE alone was only listed ("filed, not read"): its shares are in a PDF. BSE's own pledge
page gives the same event as data, company by company. `update_pledges` asks for the companies whose BSE filing no pledge
row we hold matches, and writes them in NSE's columns to clean/current/bse_encumbrances.parquet.

Only the fields below are kept: the filings also name officers and their telephone numbers.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET

import pandas as pd

from collectors.bse.client import Failed, Missing
from collectors.nse_events.parsers import ENCUMBRANCE_COLUMNS, entity_display, entity_key

TERMS_KEY = 'archive/bse_events/buyback_terms/all.parquet'
PLEDGES_KEY = 'archive/bse_events/pledges/all.parquet'
PLEDGES_TABLE = 'clean/current/bse_encumbrances.parquet'
SINCE = pd.Timestamp('2025-01-01')        # as insiders_clean/buybacks.SINCE
PLEDGES_SINCE = pd.Timestamp('2025-10-08')
MAX_FILES, MAX_COMPANIES = 200, 120

FACTS = {'isin': ('ISIN',), 'bse_code': ('ScripCode',), 'nse_symbol': ('NSESymbol',), 'record_date': ('DateOfRecordOfBuyback',),
         'offer_open': ('DateOfBuybackOpening',), 'offer_close': ('DateOfBuybackClosing', 'DateOfClosureOfBuyback'),
         'announced': ('DateOfPublicAnnouncement',),
         'price': ('BuybackPricePerShare', 'MaximumBuybackPricePerShare'),
         'shares_sought': ('NumberOfSharesOfBuybackOffer', 'NumberOfSharesMaximumToBeBoughtBack'),
         'shares_bought': ('TotalNumberOfEquitySharesBoughtBackPursuantToTheBuyback', 'TotalNumberOfSharesToBeBoughtBack')}
NUMBERS = ('price', 'shares_sought', 'shares_bought')
DATES = ('record_date', 'offer_open', 'offer_close', 'announced')
TERM_COLUMNS = ['event_id', 'route', 'phase', 'company', *FACTS, 'filed_on', 'url', 'read_on']


def parse_buyback(xml: bytes) -> dict:
    facts: dict = {}
    for el in ET.fromstring(xml).iter():
        v = (el.text or '').strip()
        if v and el.get('contextRef'):
            facts.setdefault(el.tag.split('}')[-1], v)
    out = {k: next((facts[t] for t in tags if t in facts), None) for k, tags in FACTS.items()}
    if not out['isin'] and not out['bse_code']:
        raise ValueError('no company in the buyback filing')
    if str(out['nse_symbol'] or '').strip().upper() in ('', 'NA', 'NOTLISTED', 'NOT LISTED'):
        out['nse_symbol'] = None
    for c in NUMBERS:
        out[c] = pd.to_numeric(out[c], errors='coerce')
    return out


def _stored(store, key):
    return store.cw.read_parquet(store.r2, key)


def update_buybacks(store, bse, run_date: str, stats: dict, limit: int = MAX_FILES) -> pd.DataFrame | None:
    known = _stored(store, TERMS_KEY)
    have = set() if known is None else set(known['event_id'])
    listed = []
    for route, rows in (('tender offer', bse.buybacks('tender')), ('open market', bse.buybacks('open'))):
        for r in rows:
            name = r.get('Fld_NameOfCompany') or r.get('Fld_NameOfTheCompany')
            for phase, doc, at in (('before', r.get('predoc'), r.get('preti')), ('after', r.get('postdoc'), r.get('postti'))):
                day = pd.to_datetime(str(at or '').split(' ')[0], format='%m/%d/%Y', errors='coerce')
                if str(doc or '').lower().endswith('.xml') and pd.notna(day) and day >= SINCE:
                    listed.append((f"bse:buyback:{doc.rsplit('/', 1)[-1]}", doc, route, phase, name, day.date().isoformat()))
    todo = [x for x in listed if x[0] not in have]
    stats.update(listed=len(listed), to_read=len(todo), read=0, failed=0)
    rows = []
    for eid, doc, route, phase, name, day in todo[:limit]:
        try:
            got = parse_buyback(bse.filing_xml(doc, 'buyback_xbrl', {'filed': day}))
        except (Missing, Failed, ValueError, ET.ParseError):
            stats['failed'] += 1
            continue
        rows.append({'event_id': eid, 'route': route, 'phase': phase, 'company': name, **got, 'filed_on': day, 'url': doc, 'read_on': run_date})
        stats['read'] += 1
    if not rows:
        return known
    new = pd.DataFrame(rows, columns=TERM_COLUMNS)
    out = new if known is None or known.empty else pd.concat([known, new], ignore_index=True)
    store.cw.put_parquet(store.r2, TERMS_KEY, out)
    return out


def parse_pledges(rows: list[dict]) -> pd.DataFrame:
    """BSE's pledge page in NSE's Reg 31 columns. The event's % of the company is worked out from the filing's own holding
    (shares held and their %): some file it as a % of the promoter's holding (Tembo, 16 Dec 2026: 2,50,000 shares as 0.75%)."""
    num = lambda v: pd.to_numeric(str(v or '').replace(',', '').strip() or None, errors='coerce')   # noqa: E731
    out = []
    for r in rows or []:
        held, held_pct, shares = num(r.get('Fld_Pre_NoOfShares')), num(r.get('Fld_Pre_PercentageOfShares')), num(r.get('Fld_Present_No'))
        event = str(r.get('Fld_DetailsOfEvents') or '').strip() or None
        kind = 'Non Disposal Undertaking' if event == 'NDU' else 'Pledge'
        pct = shares / held * held_pct if pd.notna(shares) and held > 0 and held_pct > 0 else num(r.get('Fld_Present_Percent'))
        filed = pd.to_datetime(r.get('Fld_AuthoriseDate'), errors='coerce')
        out.append({'event_id': f"bse:reg31:{r.get('Fld_ID')}", 'symbol': None, 'company': r.get('Fld_NameOfTC'),
                    'promoter_name': entity_display(r.get('Fld_PromoterName')), 'promoter_id': entity_key(r.get('Fld_PromoterName')),
                    'lender': (str(r.get('ENTITY') or '').strip() or None), 'event_type': 'Creation' if event in ('NDU', 'Pledge') else event,
                    'encumbrance_type': kind, 'event_from': pd.to_datetime(r.get('Date'), format='%d/%m/%Y', errors='coerce'), 'event_to': pd.NaT,
                    'shares': shares, 'pct_of_company': round(pct, 4) if pd.notna(pct) else None,
                    'encumbered_shares': num(r.get('Fld_PreEvent_No')), 'encumbered_pct': num(r.get('Fld_PreEvent_Percent')),
                    'pre_event_holding': held, 'pre_event_holding_pct': held_pct,
                    'post_event_holding': num(r.get('Fld_TotalShares_No')), 'post_event_holding_pct': num(r.get('Fld_TotalShares_Percent')),
                    'reporting_date': pd.to_datetime(r.get('FLD_DateOfReporting'), errors='coerce'),
                    'broadcast_ts': None if pd.isna(filed) else filed.isoformat(), 'broadcast_date': filed.normalize() if pd.notna(filed) else pd.NaT,
                    'attachment': None, 'raw_json': None, 'bse_code': str(r.get('FLD_ScripCode') or '') or None})
    df = pd.DataFrame(out, columns=[*ENCUMBRANCE_COLUMNS, 'bse_code'])
    when = df['reporting_date'].fillna(df['broadcast_date'])
    return df[when >= PLEDGES_SINCE].drop_duplicates('event_id').reset_index(drop=True)


def not_on_nse(pledges: pd.DataFrame, nse: pd.DataFrame | None) -> pd.DataFrame:
    """The BSE rows NSE's table lacks: the same company, shares and event day on NSE is the same event, once for once."""
    if nse is None or nse.empty or pledges.empty:
        return pledges
    key = lambda d: pd.MultiIndex.from_arrays([d['symbol'].astype(str).str.upper(), pd.to_numeric(d['shares'], errors='coerce'),   # noqa: E731
                                               pd.to_datetime(d['event_from'], errors='coerce').dt.normalize()])
    return pledges[~key(pledges).isin(key(nse))].reset_index(drop=True)


def update_pledges(store, bse, today, stats: dict, limit: int = MAX_COMPANIES) -> None:
    from insiders_clean.bse_events import unread_pledges
    cur = lambda t: _stored(store, f'clean/current/{t}.parquet')   # noqa: E731
    listed, nse, trades, sec = cur('bse_reg31'), cur('encumbrances'), cur('insider_trades'), cur('securities')
    if listed is None or listed.empty or sec is None:
        return
    known = _stored(store, PLEDGES_KEY)
    days = (pd.Timestamp(today) - PLEDGES_SINCE).days
    parts = [x for x in (nse, known) if x is not None and len(x)]
    unread = unread_pledges(listed, pd.concat(parts, ignore_index=True) if parts else None, trades, today, days=days)
    codes = dict(zip(listed['isin'], listed['bse_code'].astype(str).str.replace(r'\.0$', '', regex=True)))
    ask = sorted(unread, key=lambda i: unread[i], reverse=True)
    stats.update(companies_unread=len(ask), asked=0, failed=0)
    who = sec.dropna(subset=['isin']).drop_duplicates('isin').set_index('isin')
    frames = []
    for isin in ask[:limit]:
        try:
            got = parse_pledges(bse.pledges(codes[isin]))
        except Failed:
            stats['failed'] += 1
            continue
        stats['asked'] += 1
        sym = who['nse_symbol'].get(isin) if 'nse_symbol' in who else None
        got['symbol'], got['isin'] = sym if isinstance(sym, str) and sym else codes[isin], isin
        frames.append(got)
    new = pd.concat([f for f in frames if len(f)], ignore_index=True) if any(len(f) for f in frames) else None
    have = [x for x in (known, new) if x is not None and len(x)]
    if not have:
        return
    arch = pd.concat(have, ignore_index=True).drop_duplicates('event_id', keep='last')
    stats['events'] = len(arch)
    if new is not None:
        store.cw.put_parquet(store.r2, PLEDGES_KEY, arch)
    table = not_on_nse(arch, nse)
    stats['on_nse_too'] = len(arch) - len(table)
    from insiders_clean.sast import pledge_percents
    table, stats['percent_from_shares'] = pledge_percents(table, cur('shareholding'), cur('bse_shareholding'))
    store.cw.put_parquet(store.r2, PLEDGES_TABLE, table.assign(listed_on='bse'))
