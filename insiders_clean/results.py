"""Quarterly and annual financial results as companies file them with NSE, read from their XBRL (no model).

Source (confirmed 15 Oct 2026, scripts/results_xbrl_probe.py): NSE's integrated filing of financials,
/api/integrated-filing-results?index=equities&from_date=&to_date=&type=Integrated Filing- Financials, pages of
`size` rows ({'data', 'size', 'page', 'totalCount'}). Each row is one filing: symbol, company, quarter end
(qe_Date), audited or not, standalone or consolidated, Original or Revision (with its date and remark), and links
to the XBRL instance (`xbrl`), its iXBRL page (`ixbrl`) and a PDF (`pdf_attach`, often '.../corporate/null': none).
The XBRL file name names its layout: INDAS (companies), NBFC_INDAS, BANKING, GI and LI (insurers).

The XBRL holds the filing's own identity (ISIN, BSE code, symbol), its periods and every line it reports: the
quarter (a duration context matching DateOfStart/EndOfReportingPeriod), the year to date (a longer duration ending
on the same day) and balance-sheet instants. Values are rupees as filed (the `decimals` attribute says how they
were rounded). The file has no prior-year quarter: year-on-year comparisons come from our own history.

Kept as filed: every fact in `xbrl_json`; a few lines that the INDAS layout names (SUMMARY) as columns, blank
where a layout (banks, insurers) names them otherwise. Revenue and profit are read under each layout's own names
(TOP_LINE, PROFIT; 20 Nov 2026) and the revenue line says which one it is (`revenue_basis`). Nothing is derived or
guessed here.
"""
from __future__ import annotations

import json
import math
import re
import xml.etree.ElementTree as ET
from datetime import timedelta, timezone

import pandas as pd

IST = timezone(timedelta(hours=5, minutes=30))
TYPE = 'Integrated Filing- Financials'
FILING_COLUMNS = ['event_id', 'seq_id', 'symbol', 'company', 'period_end', 'audited', 'consolidated', 'revision',
                  'revised_at', 'revision_remark', 'broadcast_at', 'broadcast_date', 'kind', 'xbrl_url', 'ixbrl_url',
                  'pdf_url', 'xbrl_size', 'xbrl_status', 'xbrl_json']
# 15 Nov 2026: NSE's listing gives each file's size; "0 Bytes" means NSE published no XBRL for that filing (Adani Green,
# UPL standalone, Apr-May 2026: their link answers HTTP 404). Such a filing is `no_xbrl_at_nse`, not fetched. A link
# that answers HTTP 404 is `no_xbrl_at_nse` too (older listings give no size: L&T's FY25 revisions, Jul 2025).
NO_FILE = 'no_xbrl_at_nse'


def nse_has_no_file(size) -> bool:
    return isinstance(size, str) and size.strip().lower() in ('0 bytes', '0 kb', '0')
# INDAS names of the lines kept as columns (quarter_ and ytd_ prefixed); other layouts keep them in xbrl_json.
SUMMARY = {'revenue': 'RevenueFromOperations', 'other_income': 'OtherIncome', 'total_income': 'Income',
           'total_expenses': 'Expenses', 'finance_costs': 'FinanceCosts',
           'depreciation': 'DepreciationDepletionAndAmortisationExpense',
           'profit_before_exceptional_and_tax': 'ProfitBeforeExceptionalItemsAndTax',
           'exceptional_items': 'ExceptionalItemsBeforeTax', 'profit_before_tax': 'ProfitBeforeTax',
           'tax': 'TaxExpense', 'profit': 'ProfitLossForPeriod',
           'profit_owners': 'ProfitOrLossAttributableToOwnersOfParent',
           'eps_basic': 'BasicEarningsLossPerShareFromContinuingAndDiscontinuedOperations',
           'eps_diluted': 'DilutedEarningsLossPerShareFromContinuingAndDiscontinuedOperations'}
# Revenue and profit under each layout's own names (20 Nov 2026, scripts/clean_peek.py RESULTS_TAGS on the 2026
# archive: HDFC Bank, SBI, ICICI Bank, Kotak (BANKING), Bajaj Finance (NBFC_INDAS), LIC, HDFC Life (LI), ICICI Lombard
# (GI)). The Results page showed "No revenue line" for banks and insurers: they file no RevenueFromOperations.
#   INDAS, NBFC_INDAS: RevenueFromOperations (Schedule III; NBFCs' Division III includes interest earned in it, Bajaj
#     Finance Sep 2026 standalone Rs 20,890.66 Cr), profit ProfitLossForPeriod.
#   NONINDAS (old Indian GAAP layout, 24 companies in 2026): RevenueFromOperations, profit ProfitLossForThePeriod.
#   BANKING: `Income`, the bank's total income = InterestEarned + OtherIncome (HDFC Bank Sep 2026 standalone:
#     83,426.60 + 13,831.02 = 97,257.62 Cr), chosen over InterestEarned alone because a bank's fees, commissions and
#     treasury income are its operations too and the banks' own segment note reports this figure as revenue from
#     operations (SegmentRevenueFromOperations = Income in every bank read). Profit ProfitLossForThePeriod (net
#     profit after tax, before minority interest, as ProfitLossForPeriod is for companies); owners' share
#     ProfitLossAfterTaxesMinorityInterestAndShareOfProfitLossOfAssociates.
#   LI (life insurers): NetPremiumIncome (premium net of reinsurance). Their `Income` adds investment income, which
#     swings with the market (LIC Sep 2026: Rs 1,14,983.77 Cr of investment income on Rs 1,47,018.18 Cr of net
#     premium), so it is not the top line. Profit ProfitLossAfterTaxAndExtraordinaryItems.
#   GI (general insurers): PremiumEarned (net premium earned), profit ProfitLossAfterTax.
#   INS_IND_AS (insurers filing under Ind AS 117, file IF_INS_COM_IND_AS_{id}_WebXMLFile_...xml): InsuranceRevenue
#     (21 Nov 2026, GODIGIT Sep 2026 quarter: InsuranceRevenue 27,204,900,000, all under the premium allocation
#     approach; investment income and finance results are reported separately). Profit ProfitLossForPeriod.
TOP_LINE = {'INDAS': ('ind_as_revenue', 'RevenueFromOperations'), 'NBFC_INDAS': ('ind_as_revenue', 'RevenueFromOperations'),
            'NONINDAS': ('igaap_revenue', 'RevenueFromOperations'), 'BANKING': ('bank_total_income', 'Income'),
            'LI': ('insurer_net_premium', 'NetPremiumIncome'), 'GI': ('insurer_premium_earned', 'PremiumEarned'),
            'INS_IND_AS': ('insurer_insurance_revenue', 'InsuranceRevenue')}
PROFIT = {'NONINDAS': 'ProfitLossForThePeriod', 'BANKING': 'ProfitLossForThePeriod',
          'LI': 'ProfitLossAfterTaxAndExtraordinaryItems', 'GI': 'ProfitLossAfterTax'}
PROFIT_OWNERS = {'BANKING': 'ProfitLossAfterTaxesMinorityInterestAndShareOfProfitLossOfAssociates'}
# What the site calls each basis (the revenue column is "Revenue" for companies).
BASIS_LABEL = {'ind_as_revenue': 'Revenue', 'igaap_revenue': 'Revenue', 'bank_total_income': 'Total income (bank)',
               'insurer_net_premium': 'Net premium (life insurer)',
               'insurer_premium_earned': 'Net premium earned (general insurer)',
               'insurer_insurance_revenue': 'Insurance revenue (Ind AS 117 insurer)'}


def basis_label(basis) -> str:
    return BASIS_LABEL.get(basis, 'Revenue') if isinstance(basis, str) else 'Revenue'


META = {'isin': 'ISIN', 'bse_code': 'ScripCode', 'xbrl_symbol': 'Symbol', 'rounding': 'LevelOfRounding',
        'reporting_quarter': 'ReportingQuarter', 'period_type': 'TypeOfReportingPeriod',
        'period_start': 'DateOfStartOfReportingPeriod', 'board_meeting': 'DateOfBoardMeetingWhenFinancialResultsWereApproved',
        'audit_opinion': 'DeclarationOfUnmodifiedOpinionOrStatementOnImpactOfAuditQualification',
        'segments': 'IsCompanyReportingMultisegmentOrSingleSegment'}


def _text(v):
    return v.strip() if isinstance(v, str) and v.strip() and v.strip().lower() not in ('null', '-') else None


def _link(v):
    """An NSE link, or None for its 'no file' forms ('.../corporate/null', '.../corporate/-', null)."""
    v = _text(v)
    if not v or not v.lower().startswith('http'):
        return None
    last = v.rstrip('/').rsplit('/', 1)[-1]
    return None if last.lower() in ('', '-', 'null') else v


def _ist(v) -> pd.Timestamp | None:
    t = pd.to_datetime(_text(v), errors='coerce', format='mixed', dayfirst=True)
    return None if pd.isna(t) else (t.tz_localize(IST) if t.tzinfo is None else t.tz_convert(IST))


def kind_of(url) -> str | None:
    """'INDAS', 'NBFC_INDAS', 'BANKING', 'GI', 'LI' ... from INTEGRATED_FILING_{kind}_{id}_{stamp}_WEB.xml."""
    m = re.search(r'INTEGRATED_FILING_([A-Z_]+?)_\d+_\d+', str(url or ''))
    if m:
        return m.group(1)
    return 'INS_IND_AS' if re.search(r'IF_INS_COM_IND_AS_\d+', str(url or '')) else None


def filing_rows(rows: list[dict]) -> pd.DataFrame:
    """One row per filing as NSE lists it; broadcast_at is NSE's broadcast time, else the filing's creation time."""
    out = []
    for r in rows or []:
        seq = _text(str(r.get('seq_Id') or ''))
        if not seq:
            continue
        at = _ist(r.get('broadcast_Date')) or _ist(r.get('creation_Date'))
        qe = pd.to_datetime(_text(r.get('qe_Date')), errors='coerce', format='mixed', dayfirst=True)
        revised = _ist(r.get('revised_Date'))
        xbrl = _link(r.get('xbrl'))
        out.append({'event_id': f'nse:result:{seq}', 'seq_id': seq, 'symbol': _text(r.get('symbol')),
                    'company': _text(r.get('smName')) or _text(r.get('cmName')),
                    'period_end': None if pd.isna(qe) else qe.date().isoformat(),
                    'audited': _text(r.get('audited')), 'consolidated': _text(r.get('consolidated')),
                    'revision': _text(r.get('type_Sub')), 'revised_at': revised.isoformat() if revised is not None else None,
                    'revision_remark': _text(r.get('revision_Remark')),
                    'broadcast_at': at.isoformat() if at is not None else None,
                    'broadcast_date': at.date().isoformat() if at is not None else None,
                    'kind': kind_of(xbrl), 'xbrl_url': xbrl, 'ixbrl_url': _link(r.get('ixbrl')),
                    'pdf_url': _link(r.get('pdf_attach')), 'xbrl_size': _text(r.get('xbrlFileSize')),
                    'xbrl_status': None, 'xbrl_json': None})
    return pd.DataFrame(out, columns=FILING_COLUMNS)


def parse_xbrl(xml) -> dict:
    """{'contexts': {id: {'start','end' or 'instant', 'dimension': bool}}, 'facts': {context: {name: value}},
    'units': {name: unit}}. Numbers become floats, the rest stays text. Raises ValueError when there are no facts."""
    if isinstance(xml, bytes):
        xml = xml.decode('utf-8', errors='replace')
    root = ET.fromstring(re.sub(r'^\s*<\?xml[^>]*\?>', '', xml.lstrip('﻿')))
    contexts, facts, units = {}, {}, {}
    for el in root:
        tag = el.tag.split('}')[-1]
        if tag == 'context':
            period = {c.tag.split('}')[-1]: (c.text or '').strip() for c in el.iter()
                      if c.tag.split('}')[-1] in ('startDate', 'endDate', 'instant')}
            contexts[el.get('id')] = {'start': period.get('startDate'), 'end': period.get('endDate') or period.get('instant'),
                                      'instant': 'instant' in period,
                                      'dimension': any(c.tag.split('}')[-1] == 'explicitMember' for c in el.iter())}
            continue
        ctx = el.get('contextRef')
        value = (el.text or '').strip()
        if ctx is None or value == '':
            continue
        if el.get('unitRef'):
            try:
                value = float(value)
            except ValueError:
                pass
            units[tag] = el.get('unitRef')
        facts.setdefault(ctx, {})[tag] = value
    if not facts:
        raise ValueError('no facts in results XBRL')
    return {'contexts': contexts, 'facts': facts, 'units': units}


def periods(parsed: dict) -> tuple[str | None, str | None]:
    """(quarter context, year-to-date context): plain durations (no dimension) that report a period end. The
    quarter is the one starting latest among those ending on the latest end; the year to date the one starting
    earliest, when it starts earlier than the quarter."""
    ctx, facts = parsed['contexts'], parsed['facts']
    plain = [(k, c) for k, c in ctx.items() if not c['instant'] and not c['dimension'] and c['start'] and c['end']
             and 'DateOfEndOfReportingPeriod' in facts.get(k, {})]
    if not plain:
        return None, None
    end = max(c['end'] for _, c in plain)
    same = sorted([(k, c) for k, c in plain if c['end'] == end], key=lambda kc: kc[1]['start'])
    quarter, first = same[-1][0], same[0]
    # A filing that reports only a half year or a full year has no quarter (13 Nov 2026: Emami's Sep 2026 consolidated
    # filing, IFIndAs V2.1, TypeOfReportingPeriod "Half Yearly", one context 1 Apr - 30 Sep; read as the quarter it
    # showed revenue +166% on the Sep 2025 quarter). The latest-starting context counts as the quarter only when it
    # spans about three months; otherwise it is the year to date and the quarter is blank.
    if _days(same[-1][1]) > QUARTER_MAX_DAYS:
        return None, quarter
    return quarter, (first[0] if first[1]['start'] < same[-1][1]['start'] else None)


QUARTER_MAX_DAYS = 100


def same_period(parsed: dict, ctx: str | None) -> dict:
    """The facts of `ctx` and of every other plain context (no dimension, not an instant) with the same start and
    end. Audit 21 Nov 2026: 43 Ind AS and 8 NBFC Sep 2026 filings (AAREYDRUGS, AFIL, AMANTA, HDBFS, KALAMANDIR ...)
    put DateOfEndOfReportingPeriod in a metadata context (StatementStatic1D) and their statement lines in another
    context for the same quarter, so revenue and profit read blank. A value filed in `ctx` itself wins."""
    if not ctx:
        return {}
    ctxs, facts = parsed['contexts'], parsed['facts']
    c = ctxs.get(ctx) or {}
    out = {}
    for k, o in ctxs.items():
        if k != ctx and not o.get('instant') and not o.get('dimension') and o.get('start') == c.get('start') \
                and o.get('end') == c.get('end'):
            for tag, v in facts.get(k, {}).items():
                out.setdefault(tag, v)
    return {**out, **facts.get(ctx, {})}


def old_names(row: dict, out: dict, prefix: str) -> None:
    """Filings before the Ind AS form was renamed (to mid 2025; L&T, March 2025) give no ProfitLossForPeriod: `ProfitLossForThePeriod` is
    what is left after the minority's share, and `ProfitLossForPeriodBeforeMinorityInterest` plus the associates' share is the whole
    profit. 55 filings on the old accounting form (Exide, Atul, Venky's) use the Ind AS name instead (28 Dec 2026)."""
    if out[f'{prefix}_profit'] is not None:
        return
    n = lambda t: v if isinstance(v := row.get(t), float) else None  # noqa: E731
    last, before = n('ProfitLossForThePeriod'), n('ProfitLossForPeriodBeforeMinorityInterest')
    out[f'{prefix}_profit'] = before + (n('ShareOfProfitLossOfAssociates') or 0.0) if before else last if last is not None else n('ProfitLossForPeriod')
    if before and out[f'{prefix}_profit_owners'] is None:
        out[f'{prefix}_profit_owners'] = last


def _days(c: dict) -> int:
    try:
        return (pd.Timestamp(c['end']) - pd.Timestamp(c['start'])).days
    except (TypeError, ValueError):
        return 0


def summary(parsed: dict, kind: str | None = None) -> dict:
    """The filing's identity and the SUMMARY lines for the quarter and the year to date (blank when not filed
    under those names); revenue and profit under the layout's own names (TOP_LINE, PROFIT), `revenue_basis` naming
    the revenue line (blank when the filing has none)."""
    quarter, ytd = periods(parsed)
    facts = parsed['facts']
    # the identity is on the quarter, or on the year to date when the filing has no quarter (a half year): its ISIN
    # and codes are needed either way (13 Nov 2026)
    home = quarter or (ytd if 'ISIN' in facts.get(ytd, {}) else next((k for k, f in facts.items() if 'ISIN' in f), ytd))
    meta = facts.get(home, {}) if home else {}
    out = {k: (v if isinstance(v := meta.get(t), str) else None) for k, t in META.items()}
    out['period_end_xbrl'] = meta.get('DateOfEndOfReportingPeriod')
    basis, top_tag = TOP_LINE.get(kind, TOP_LINE['INDAS'])
    for prefix, ctx in (('quarter', quarter), ('ytd', ytd)):
        row = same_period(parsed, ctx)
        tags = {**SUMMARY, 'revenue': top_tag, 'profit': PROFIT.get(kind, SUMMARY['profit']),
                'profit_owners': PROFIT_OWNERS.get(kind, SUMMARY['profit_owners'])}
        for name, tag in tags.items():
            v = row.get(tag)
            out[f'{prefix}_{name}'] = v if isinstance(v, float) else None
        if kind in ('INDAS', 'NBFC_INDAS', 'NONINDAS'):
            old_names(row, out, prefix)
    out['revenue_basis'] = basis if out['quarter_revenue'] is not None or out['ytd_revenue'] is not None else None
    out['ytd_start'] = parsed['contexts'][ytd]['start'] if ytd else None
    return out


def clean(filings: pd.DataFrame) -> pd.DataFrame:
    """The site's table: one row per filing with its summary, newest first; xbrl_json stays in the archive."""
    if filings is None or filings.empty:
        return pd.DataFrame()
    rows = []
    for r in filings.to_dict('records'):
        s = {}
        if r.get('xbrl_status') == 'ok' and r.get('xbrl_json'):
            try:
                s = summary(json.loads(r['xbrl_json']), r.get('kind') or kind_of(r.get('xbrl_url')))
            except (ValueError, KeyError, TypeError):
                s = {}
        rows.append({**{k: v for k, v in r.items() if k != 'xbrl_json'}, **s})
    out = pd.DataFrame(rows).sort_values('broadcast_at', ascending=False, na_position='last').reset_index(drop=True)
    if 'broadcast_at' in out:     # one form, to the second, in India's time: what every page parses
        for c in ('broadcast_at', 'revised_at'):
            if c in out and out[c].notna().any():
                at = _moments(out[c])
                out[c] = at.dt.tz_convert(IST).dt.floor('s').map(lambda t: t.isoformat() if pd.notna(t) else None).where(at.notna(), out[c])
    out = wrong_unit(out)
    out['ytd_disagrees'] = ytd_disagrees(out)
    return hold_doubtful(derive_quarters(same_result_twice(mark_superseded(out))))


# Lines that add up over periods (EPS does not: the share count changes), so a quarter is the year to date less the
# year to date before it.
ADDITIVE = [k for k in SUMMARY if not k.startswith('eps_')]


def _year_links(df: pd.DataFrame) -> tuple[list, pd.Series, pd.Series]:
    """What the year's own sums say each filing is out by: [set of factors, one a neighbour], with its basis and end. The year to date
    of one filing plus the next filing's quarter is the next one's year to date; the factor that makes it so (to 0.5%) is 1 when both
    are in one unit. A first quarter is its own year to date."""
    said = [set() for _ in range(len(df))]
    basis = df['consolidated'].astype(str).str.strip().str.lower() if 'consolidated' in df else pd.Series('', index=df.index)
    end = pd.to_datetime(df['period_end'], errors='coerce') if 'period_end' in df else pd.Series(pd.NaT, index=df.index)
    if df.empty or not {'symbol', 'consolidated', 'period_end', 'ytd_start', 'quarter_revenue', 'ytd_revenue'} <= set(df.columns):
        return said, basis, end
    q, y = (pd.to_numeric(df[c], errors='coerce') for c in ('quarter_revenue', 'ytd_revenue'))
    first = y.isna() & pd.to_datetime(df['ytd_start'], errors='coerce').isna()
    start = pd.to_datetime(df['ytd_start'], errors='coerce')
    if 'period_start' in df:
        start = start.where(~first, pd.to_datetime(df['period_start'], errors='coerce'))
    x = pd.DataFrame({'q': q, 'y': y.where(~first, q), 'end': end, 'start': start, 'n': range(len(df))})
    x = x[(x['q'] > 0) & (x['y'] > 0) & x['start'].notna() & x['end'].notna()]
    for _, g in x.groupby([df['symbol'].astype(str).str.upper().reindex(x.index), basis.reindex(x.index), x['start']]):
        rows = list(g.itertuples())
        for late in rows:
            rest = late.y - late.q
            if rest <= 0:
                continue
            for early in rows:
                if not 80 <= (late.end - early.end).days <= 100:
                    continue
                f = early.y / rest                      # the later filing, multiplied by f, follows from the earlier one
                power = round(math.log10(f))
                if abs(f / 10.0 ** power - 1) <= .005:
                    said[late.n].add(power)
                    said[early.n].add(-power)
    return said, basis, end


def _unit_by_year_sum(df: pd.DataFrame, said: list, basis: pd.Series) -> pd.Series:
    """The power of ten a whole filing is out by, from the year's own sum alone (Navneet Education: 1,291 Cr to December +
    100 x 4.30 = 100 x 17.21). Its revenue against the company's other filings must say the same, so a right filing beside a
    wrong one is left alone. NaN where nothing is out, or it cannot be told."""
    out = pd.Series(float('nan'), index=df.index)
    if 'quarter_revenue' not in df or not any(p - {0} for p in said):
        return out
    q = pd.to_numeric(df['quarter_revenue'], errors='coerce')
    key = df['symbol'].astype(str).str.upper() + '|' + basis
    for n, powers in enumerate(said):
        if len(powers) != 1 or powers == {0}:
            continue
        i, power = df.index[n], next(iter(powers))
        rest = q[(key == key[i]) & (q > 0)].drop(i, errors='ignore')
        if len(rest) >= 3 and .4 <= rest.median() / q[i] / 10.0 ** power <= 2.5:
            out[i] = 10.0 ** power
    return out


def _tenfold_proved(df: pd.DataFrame, i, power: int, said: list, basis: pd.Series, end: pd.Series) -> bool:
    """A filing ten times out looks just like a 1:10 split in a year of growth (Tata Investment, March 2025; E2E Networks, Sep 2026,
    both right as filed), so it needs a proof that no share count enters: the year's own sum; or, when that is silent, another
    filing of the same quarter (a revision, or the other basis) that agrees with the corrected figure and not with the typed one."""
    p = said[df.index.get_loc(i)]
    if 0 in p or (p and p != {power}):
        return False
    if p == {power}:
        return True
    q = pd.to_numeric(df['quarter_revenue'], errors='coerce')
    same = (df['symbol'].astype(str).str.upper() == str(df.at[i, 'symbol']).upper()) & (end == end[i]) & (q > 0)
    same[i] = False
    ratio = q[same] / q[i]
    if ((ratio > 1 / 4) & (ratio < 4)).any():
        return False
    return bool(((ratio / 10.0 ** power > 1 / 2.5) & (ratio / 10.0 ** power < 2.5)).any())


def wrong_unit(df: pd.DataFrame) -> pd.DataFrame:
    """A filing typed in another unit (crores entered as lakhs: Navneet Education's March 2026 sales, 4.3 Cr for 430 Cr, with the
    right earnings per share; Metro Brands, Sep 2025) is put right when two things that do not depend on each other give the
    same power of ten: its revenue against the median of the company's other filings on that basis (within 2.5 times), and the
    shares its profit and earnings per share imply against the median of theirs (within 15%). A split moves the second alone, a
    bad quarter the first alone. The factor is in `quarter_unit_factor` / `ytd_unit_factor`, the revenue and profit as typed in
    `..._revenue_typed` and `..._profit_typed`. Three other filings are needed; nothing else is touched.
    Where the earnings per share is itself off, the year's own sum is the second witness (`_unit_by_year_sum`).
    Ten times out needs a proof of its own (`_tenfold_proved`): a 1:10 split looks the same."""
    df = df.copy()
    said, basis, end = _year_links(df)
    by_year = _unit_by_year_sum(df, said, basis)
    for a in ('quarter', 'ytd'):
        df[f'{a}_unit_factor'] = float('nan')
        need = {'symbol', 'consolidated', f'{a}_revenue', f'{a}_profit', f'{a}_eps_basic'}
        if df.empty or not need <= set(df.columns):
            continue
        n = {k: pd.to_numeric(df[f'{a}_{k}'], errors='coerce') for k in ('revenue', 'profit', 'eps_basic')}
        own = pd.to_numeric(df[f'{a}_profit_owners'], errors='coerce') if f'{a}_profit_owners' in df else n['profit']
        shares = own.where(own.notna() & own.ne(0), n['profit']) / n['eps_basic'].where(n['eps_basic'].abs() >= .2)
        seen = pd.DataFrame({'rev': n['revenue'].where(n['revenue'] > 0), 'shares': shares.where(shares > 0)})
        for _, g in seen.groupby([df['symbol'].astype(str).str.upper(), df['consolidated'].astype(str).str.strip().str.lower()]):
            if g['rev'].notna().sum() < 4:
                continue
            for i, r in g.dropna().iterrows():
                rest = g.drop(i)
                if rest['shares'].notna().sum() < 3:
                    continue
                by_shares, by_revenue = rest['shares'].median() / r['shares'], rest['rev'].median() / r['rev']
                power = round(math.log10(by_shares))
                if power == 0 or abs(by_shares / 10.0 ** power - 1) > .15 \
                        or not (.4 <= by_revenue / 10.0 ** power <= 2.5 or a == 'ytd' and df.at[i, 'quarter_unit_factor'] == 10.0 ** power):
                    continue
                if abs(power) == 1 and not _tenfold_proved(df, i, power, said, basis, end):
                    continue
                df.loc[i, f'{a}_unit_factor'] = 10.0 ** power
        df[f'{a}_unit_factor'] = df[f'{a}_unit_factor'].fillna(by_year)
        f = df[f'{a}_unit_factor']
        if f.notna().any():
            for k in ('revenue', 'profit'):
                df[f'{a}_{k}_typed'] = n[k].where(f.notna())
            for k in ADDITIVE:
                if f'{a}_{k}' in df:
                    v = pd.to_numeric(df[f'{a}_{k}'], errors='coerce')
                    df[f'{a}_{k}'] = v.where(f.isna(), v * f)
    return df


def derive_quarters(df: pd.DataFrame) -> pd.DataFrame:
    """A filing that reports only its year to date (a half year, R13) gets its quarter as that year to date less the
    company's previous filing on the same basis that covers the same year to the quarter before: its own year to date,
    or its quarter when that quarter starts the year (Emami: 1 Apr - 30 Sep less 1 Apr - 30 Jun is the Sep quarter).
    Marked `quarter_derived` (the site says so); left blank where the earlier filing is missing, superseded only,
    or its end is not about three months before. EPS is not derived."""
    df = df.copy()
    df['quarter_derived'] = False
    need = {'symbol', 'consolidated', 'period_end', 'ytd_start', 'quarter_revenue', 'period_start'}
    if df.empty or not need <= set(df.columns):
        return df
    end = pd.to_datetime(df['period_end'], errors='coerce')
    ystart = pd.to_datetime(df['ytd_start'], errors='coerce')
    qstart = pd.to_datetime(df['period_start'], errors='coerce')
    blank = df[[f'quarter_{k}' for k in ADDITIVE]].isna().all(axis=1)
    todo = blank & ystart.notna() & end.notna() & ~df['ytd_disagrees'].astype('boolean').fillna(False)
    if not todo.any():
        return df
    live = ~df['superseded'].astype('boolean').fillna(False) if 'superseded' in df else pd.Series(True, index=df.index)
    basis = df['consolidated'].astype(str).str.strip().str.lower()
    # and the same revenue line (results.TOP_LINE): a bank's total income is never set against a company revenue
    top = df['revenue_basis'].fillna('').astype(str) if 'revenue_basis' in df else pd.Series('', index=df.index)
    sym = df['symbol'].astype(str).str.upper()
    for i in df.index[todo]:
        lo, hi = end[i] - pd.Timedelta(days=95), end[i] - pd.Timedelta(days=85)
        cand = df.index[live & (sym == sym[i]) & (basis == basis[i]) & (top == top[i]) & end.between(lo, hi)]
        prior = None
        for j in cand:
            if ystart[j] == ystart[i]:
                prior = {k: df.at[j, f'ytd_{k}'] for k in ADDITIVE}
            elif pd.isna(ystart[j]) and qstart[j] == ystart[i]:
                prior = {k: df.at[j, f'quarter_{k}'] for k in ADDITIVE}
            if prior is not None:
                break
        if prior is None or pd.isna(prior.get('revenue')) or pd.isna(df.at[i, 'ytd_revenue']):
            continue
        for k in ADDITIVE:
            a, b = df.at[i, f'ytd_{k}'], prior.get(k)
            df.at[i, f'quarter_{k}'] = a - b if pd.notna(a) and pd.notna(b) else None
        df.at[i, 'quarter_derived'] = True
    return df


def ytd_disagrees(df: pd.DataFrame) -> pd.Series:
    """True where a filing's own figures cannot both be right: a quarter's revenue above the revenue of the
    longer year to date that contains it, both positive (audit 23 Oct: Repro India's Sep 2025 revision, Rs 107.8
    Cr for the quarter and Rs 22.5 Cr for six months; Sejal Glass, Dec 2025). A loss larger in the quarter than
    in the year (negative revenue, NBFCs' fair value losses) is no contradiction. Shown with a note, never fixed."""
    if df.empty or not {'quarter_revenue', 'ytd_revenue', 'ytd_start', 'period_end'} <= set(df.columns):
        return pd.Series(False, index=df.index)
    q = pd.to_numeric(df['quarter_revenue'], errors='coerce')
    y = pd.to_numeric(df['ytd_revenue'], errors='coerce')
    start = pd.to_datetime(df['ytd_start'], errors='coerce')
    end = pd.to_datetime(df['period_end'], errors='coerce')
    longer = (end - start).dt.days > 100   # more than a quarter: the year to date is not the quarter itself
    return (longer & q.gt(0) & y.gt(0) & (q > y * 1.001)).fillna(False).astype(bool)


def _moments(s: pd.Series) -> pd.Series:
    """Time stamps in UTC, each read by its own form: with one guessed form, "...10:48:49+05:30" beside "...22:30:58.073000+05:30"
    turned the second blank, and an older copy of a result stayed live beside the newer one (28 Dec 2026)."""
    return pd.to_datetime(s, errors='coerce', utc=True, format='mixed')


def mark_superseded(df: pd.DataFrame) -> pd.DataFrame:
    """`superseded`: a later filing of the same company, period end and basis (standalone or consolidated) was
    broadcast, a revision mostly (audit 22 Oct: 1,639 rows share a company, period and basis, 891 of them
    revisions; HCL Tech's 31 Mar 2026 standalone result was listed twice on the Company page). Kept, not dropped:
    a card dated before the revision still reads the filing it could have seen (insiders_clean/context.py)."""
    df = df.copy()
    if df.empty or not {'symbol', 'period_end', 'consolidated', 'broadcast_at'} <= set(df.columns):
        df['superseded'] = False
        return df
    at = _moments(df['broadcast_at'])
    key = [df['symbol'].astype(str).str.upper(), df['period_end'].astype(str),
           df['consolidated'].astype(str).str.strip().str.lower()]
    # A filing nothing could be read from does not replace one that was read (L&T, March 2025: filed again in July 2025 with no data
    # file at NSE, and the May filing's figures vanished with it); `revision_unread` says a later filing exists (28 Dec 2026).
    read = df[[c for c in df.columns if c.startswith(('quarter_', 'ytd_')) and c not in ('ytd_start', 'ytd_disagrees', 'quarter_derived')]].notna().any(axis=1)
    latest = at.where(read).groupby(key).transform('max').fillna(at.groupby(key).transform('max'))
    df['superseded'] = ((at < latest) | (at.gt(latest) & ~read)).fillna(False).astype(bool)
    df['revision_unread'] = (at.eq(latest) & read & at.groupby(key).transform('max').gt(latest)).fillna(False).astype(bool)
    # sent twice at the same moment (28 Dec 2026, 16 rows of BSE's): the one with more figures read stays, then the last by id
    last = df[~df['superseded'] & at.notna()]
    if 'event_id' in df and len(last):
        figures = last[[c for c in last.columns if c.startswith(('quarter_', 'ytd_'))]].notna().sum(axis=1)
        k = pd.DataFrame({'a': key[0], 'b': key[1], 'c': key[2]}).loc[last.index].assign(n=figures, e=last['event_id'].astype(str)).sort_values(['n', 'e'])
        df.loc[k.index[k.duplicated(['a', 'b', 'c'], keep='last')], 'superseded'] = True
    return df


def same_result_twice(df: pd.DataFrame) -> pd.DataFrame:
    """One result listed under two symbols of one ISIN (NAHARENTP and NAHARINDUS, 27 Dec 2026), figures alike: the
    last listed stays, the rest are superseded. An ISIN alone is not enough: companies mistype it."""
    need = ['isin', 'period_end', 'consolidated', 'quarter_revenue', 'quarter_profit']
    if df.empty or not {*need, 'superseded', 'event_id'} <= set(df.columns):
        return df
    df = df.copy()
    live = df[~df['superseded'].astype(bool)].dropna(subset=need).sort_values('event_id')
    df.loc[live.index[live.duplicated(need, keep='last')], 'superseded'] = True
    return df


def owners_profit(profit: pd.Series, owners: pd.Series | None) -> pd.Series:
    """The profit that belongs to the company's own shareholders, for a price set against it: Vedanta's profit holds the 37% of Hindustan Zinc that
    others own, its market value does not (28 Dec 2026). The owners' share where filed with the profit's sign and between a fifth and one and a
    half times of it, else the profit."""
    p = pd.to_numeric(profit, errors='coerce')
    if owners is None:
        return p
    o = pd.to_numeric(owners, errors='coerce')
    return o.where((o / p.where(p.ne(0))).between(.2, 1.5), p)


NIL_QUARTER_YTD = 100e7   # Rs 100 Cr of revenue in the year to date: a nil quarter beside it is an empty column


def _usual_shares(df: pd.DataFrame, shares: pd.Series) -> pd.Series:
    """True where profit / earnings per share gives a share count that two other periods of the company give too, to 5%."""
    if not {'symbol', 'period_end'} <= set(df.columns):
        return pd.Series(False, index=df.index)
    sym, end, out = df['symbol'].astype(str).str.upper(), df['period_end'].astype(str), pd.Series(False, index=df.index)
    for _, i in shares.dropna().groupby(sym).groups.items():
        s, e = shares[i], end[i]
        for j in i:
            out[j] = e[(s / s[j]).between(.95, 1.05) & e.ne(e[j])].nunique() >= 2
    return out


def hold_doubtful(df: pd.DataFrame) -> pd.DataFrame:
    """A profit the filing itself contradicts is blanked, so nothing ranks or grows on it: the figure stays in
    `quarter_profit_filed` / `ytd_profit_filed` and the reason in `figures_doubt` (whole-site audit, 27 Dec 2026).
    - the sign of the profit (the owners' share where filed) is not the sign of the earnings per share: about 170 rows;
    - the profit is above the whole income and as far from the profit before tax: a tax or total typed in another unit (Salasar
      Techno, Sep 2026: tax of -774 Cr on 17 Cr before tax, so a 791 Cr profit on 430 Cr of income).
    Kept where the filing itself proves the profit (28 Dec 2026):
    - the slip is in the owners' share: the profit has the sign of the earnings per share (Dalmia Bharat, Sep 2025); the owners' share
      is blanked instead;
    - the slip is in the earnings per share: the profit is what is left of income after expenses, one-offs and tax, and the owners'
      share has its sign (Swiggy, June 2025: a loss of 1,197 Cr beside +5.04 a share);
    - a profit above the income that agrees with its earnings per share at the company's usual number of shares (a gain on a business
      sold, shown outside the income line)."""
    if df.empty:
        return df
    df = df.copy()
    num = lambda c: pd.to_numeric(df[c], errors='coerce') if c in df else pd.Series(float('nan'), index=df.index)   # noqa: E731
    reason = pd.Series('', index=df.index)
    for a in ('quarter', 'ytd'):
        if f'{a}_profit' not in df:
            continue
        p, own, eps = num(f'{a}_profit'), num(f'{a}_profit_owners'), num(f'{a}_eps_basic')
        income, before = num(f'{a}_total_income').abs(), num(f'{a}_profit_before_tax')
        base = own.where(own.notna() & own.ne(0), p)
        sign = (base * eps < 0) & base.abs().gt(1e7) & eps.abs().gt(.1)
        unit = p.abs().gt(1e7) & (p.abs() > income) & ((p - before).abs() > income) & ~sign
        owners_slip = sign & own.notna() & own.ne(0) & (p * eps > 0)
        worked = num(f'{a}_total_income') - num(f'{a}_total_expenses')
        near = lambda x, y: (x - y).abs() <= pd.concat([y.abs() * .02, income * .002], axis=1).max(axis=1)   # noqa: E731
        one_off = num(f'{a}_exceptional_items').fillna(0)
        adds = (near(worked, before) | near(worked + one_off, before) | near(worked - one_off, before)) & near(before - num(f'{a}_tax'), p)
        eps_slip = sign & ~owners_slip & adds & (own.isna() | own.eq(0) | (own * p > 0))
        usual = unit & _usual_shares(df, (base / eps).where(eps.abs().gt(.1) & (base * eps > 0)))
        for m, why in ((owners_slip, 'the owners’ share has the wrong sign'), (eps_slip, 'the earnings per share has the wrong sign')):
            reason = reason.mask(m, reason.where(reason.eq(''), reason + '; ') + {'quarter': 'quarter', 'ytd': 'year to date'}[a] + ': ' + why + ', the profit stands')
        if owners_slip.any():
            df[f'{a}_profit_owners'] = own.mask(owners_slip)
        sign, unit = sign & ~owners_slip & ~eps_slip, unit & ~usual
        df[f'{a}_profit_filed'] = p
        df[f'{a}_profit'] = p.mask(sign | unit)
        name = {'quarter': 'quarter', 'ytd': 'year to date'}[a]
        for m, why in ((sign, 'profit and earnings per share have opposite signs'), (unit, 'profit above the whole income, not explained by the profit before tax')):
            reason = reason.mask(m, reason.where(reason.eq(''), reason + '; ') + f'{name}: {why}')
    # no revenue in the quarter though the year to date has over Rs 100 Cr: the quarter's column was left at nil (Punj Lloyd)
    if {'quarter_revenue', 'ytd_revenue'} <= set(df.columns):
        # ...with nothing else in the column: a quarter with its own income and expenses had no sales (Nagarjuna Fertilizers, March 2025)
        empty = num('quarter_total_income').fillna(0).eq(0) & num('quarter_total_expenses').fillna(0).eq(0)
        nil = num('quarter_revenue').eq(0) & num('ytd_revenue').gt(NIL_QUARTER_YTD) & empty
        df['quarter_revenue_filed'] = num('quarter_revenue')
        df['quarter_revenue'] = num('quarter_revenue').mask(nil)
        reason = reason.mask(nil, reason.where(reason.eq(''), reason + '; ') + 'quarter: revenue filed as nil, the year to date is not')
    df['figures_doubt'] = reason.where(reason.ne(''), None)
    return df


REFILED_DAYS = 30   # a filing this long after the first one of the same quarter is an old result filed again, not news


def first_filings(df: pd.DataFrame | None) -> dict:
    """{(period_end, basis in lower case): when that quarter's result was first broadcast}, from one company's rows."""
    if df is None or df.empty or not {'period_end', 'consolidated', 'broadcast_at'} <= set(df.columns):
        return {}
    at = _moments(df['broadcast_at'])
    return at.groupby([df['period_end'].astype(str), df['consolidated'].astype(str).str.strip().str.lower()]).min().to_dict()


def refiled(first, at) -> bool:
    a, b = pd.to_datetime(first, errors='coerce', utc=True), pd.to_datetime(at, errors='coerce', utc=True)
    return bool(pd.notna(a) and pd.notna(b) and (b - a).days >= REFILED_DAYS)


PROFIT_OVER_REVENUE = 3.0   # a quarter's profit (or the year-ago one) over 3x its revenue is read as a unit or tagging error


def doubt_reason(rev, profit, profit_year, rev_yoy) -> str:
    """Why a results row's figures look wrong and are held back from rankings ('' when they look fine). Audit of
    19 Nov 2026 on the Results page: revenue -Rs 27.71 Cr (VLS), a year-ago profit of Rs 6,306 Cr on Rs 29 Cr of revenue
    (Supreme Infrastructure), profit Rs 1,092 Cr on Rs 50.59 Cr (Veranda) led the page. The row is shown under "held
    back" with this reason, never altered."""
    import math
    f = lambda v: v if isinstance(v, (int, float)) and not (isinstance(v, float) and math.isnan(v)) else None  # noqa: E731
    rev, profit, profit_year, rev_yoy = f(rev), f(profit), f(profit_year), f(rev_yoy)
    if rev is not None and rev < 0:
        return 'negative revenue'
    if rev is not None and rev > 0:
        for p_, what in ((profit, 'profit'), (profit_year, 'year-ago profit')):
            if p_ is not None and abs(p_) > PROFIT_OVER_REVENUE * rev:
                return f'{what} over {PROFIT_OVER_REVENUE:g}x revenue'
    if rev_yoy is not None and rev_yoy <= -99.5:
        return 'revenue fell to almost nothing'
    return ''
