"""SAST Reg 29 rows whose holder is not an investor: held back from the signal pages with a reason. No I/O.

A Reg 29 row names a holder, a mode and a move. Three kinds of row read as a buy or a sale on the pages but are not
one (Today, 19 Nov 2026):

* A lender's trustee or security agent (SECURITY_HOLDER; a mutual fund's trustee filing for a scheme is an investor,
  FUND_TRUSTEE), or a mode that says pledge, encumbrance or release: shares held as security,
  an encumbrance event, not a purchase ("Catalyst Trusteeship Limited acting as Debenture Trustee on behalf of
  Debenture holders" in Medplus Health Services, "Bought +2.83%, 17.27% -> 20.10%"). `holder_kind` 'lender' (by
  name) and `held_back_reason` 'lender_or_trustee' or 'encumbrance_mode'.
* A law firm filing on someone's behalf ("Azb & Partners" in Tribhovandas Bhimji Zaveri, promoter, sold 74.12% to
  0.00%, mode Others): the firm holds nothing; the row is a filing artefact until read. `holder_kind`
  'filing_agent', reason 'filed_by_law_firm'.
* A promoter whose whole stake of 70% or more goes to 0% with mode "Others": a scheme, a merger of a holding company
  or a data-entry error far more often than a sale; held back for a look, reason
  'promoter_whole_stake_out_mode_others'.

* A state lender by name (STATE_LENDER) taking 5% or more with mode "Others" is holding security for a loan (Power Finance
  Corporation, 56.38% of Vedanta Power, the promoter's whole stake, Nov 2026): reason 'lender_or_trustee'. A holder is not
  held back for filing the same number of shares as a trustee: Anupam Rasayan bought 47.95% of Bliss GVS and pledged those
  very shares (Oct 2026), so that rule hid a real change of owner (tried and taken out on 27 Dec 2026).

A mutual fund is never a company's promoter: ICICI Prudential Mutual Fund ticked "promoter" in its Maruti Suzuki filing of
2 Dec 2026 (3.01% held). `is_promoter` is set to False on such a row and `promoter_as_filed` keeps what was filed.

* The filing's own figures disagree: the shares moved, the shares held after and the stake after give a percentage more than twice, or
  less than half, the percentage filed (28 Dec 2026: 87 of BSE's 5,315 sized rows, 7 of NSE's 541). Which one is mistyped is not
  knowable from the row: reason 'figures_disagree'.

* No shares and no percentage moved (28 Dec 2026: 248 BSE rows, 47 of NSE's): one member of a group named with its holding while
  another member traded, or a preferential issue that diluted a holder. Reason 'no_shares_moved'; the stake after stays readable.

A trade dated after its own filing (12 BSE rows: 22 Oct 2026 filed on 23 Jan 2026) takes the day it was filed, the latest it can have
been; `trade_date_filed` keeps the date as typed.

Nothing is deleted: the rows stay in the clean table with the two columns; the pages show a lender row as an
encumbrance and keep held-back rows off Today, counted. Names are matched by the patterns below, never by
similarity; a filing agent is a named law firm or a word only a law firm uses (advocates, solicitors).
"""
from __future__ import annotations

import re

import pandas as pd

# A SAST filing by a lender's trustee or security agent, or by a bank branch, is a pledge or its release
# (the shares are held as security), not an investor buying or selling: Vedanta's tap bonds (GLAS Agency,
# Citicorp, Kroll, Axis Trustee), Orient Green (Catalyst Trusteeship), Horizon Industrial Parks and Manipal
# (Deutsche Bank AG, Singapore Branch; Vistra ITCL), Oct 2026.
SECURITY_HOLDER = re.compile(r'truste|security agent|\bagent\b|on behalf of|debenture|for the holders|facility agreement'
                             r'|\blenders?\b|\bglas\b|vistra|\bitcl\b|madison pacific|citicorp international'
                             r'|international trust|\bbank\b.*\bbranch\b', re.I)

# A mode that says the shares were pledged, encumbered or released is security, never a stake bought or sold,
# whoever files it: BSE's Reg 29 list holds 224 such non-promoter rows to 21 Oct 2026, 37 by names the trustee
# pattern misses (Deutsche Bank AG for Horizon Industrial Parks, Piramal Pharma, Manipal; Comfort Fincap).
ENCUMBRANCE_MODE = re.compile(r'pledge|encumb|releas|invoc|revoc|non.?disposal|\blien\b', re.I)

# Law firms that file SEBI disclosures for clients (Indian practices that act on takeovers and open offers), and
# words only a law practice uses. "Partners" alone is not one: many funds are "... Partners".
FILING_AGENT = re.compile(
    r'\bazb\b|cyril amarchand|shardul amarchand|amarchand (?:and|&) mangaldas|khaitan (?:and|&) co|\btrilegal\b'
    r'|j\.? ?sagar associates|desai (?:and|&) diwanji|economic laws practice|luthra (?:and|&) luthra|\binduslaw\b'
    r'|talwar thakore|\bs ?(?:and|&) ?r associates\b|\bargus partners\b|saraf (?:and|&) partners|crawford bayley'
    r'|wadia ghandy|\bdsk legal\b|samvad partners|\bphoenix legal\b|\bkochhar (?:and|&) co\b'
    r'|\badvocates?\b|\bsolicitors?\b|attorneys? at law|law offices?\b|law chambers?\b', re.I)

# A mutual fund's trustee company files for its schemes ("HDFC Trustee Company Ltd A/c HDFC Small Cap Fund"): an
# investor, though SECURITY_HOLDER matches "truste". Not a lender unless the name also says it acts for lenders.
FUND_TRUSTEE = re.compile(r'\ba/?c\b|\bfund\b|\bscheme\b|mutual|\bmf\b|portfolio', re.I)
LENDER_WORDS = re.compile(r'debenture|\blenders?\b|security (?:agent|trustee)|facility agreement|for the holders', re.I)

# An owner's own trust files through its trustees ("X as trustee of the Y Family Trust"): an owner, not a lender (audit, 1 Jan 2027: 33 filings were
# held back as a lender's, among them JSW Infrastructure's owner trust selling 9.69% and two of Ashima's selling 29.99%). A trust company that
# acts for lenders is one by its name.
OWN_TRUST = re.compile(r'\bfamily\b|\btrusts?\b|\bhuf\b|settlement', re.I)
LENDER_HOUSE = re.compile(r'trusteeship|trustee (?:services|company|co\b)|catalyst|vistra|\bitcl\b|beacon|idbi trust|axis trust|sbicap|\bglas\b|kroll|madison pacific|citicorp international'
                          r'|international trust|security agent|\bbank\b.*\bbranch\b', re.I)

# Government lenders that take shares as security for a loan; none of them buys control of a listed company
STATE_LENDER = re.compile(r'^(?:power finance corp|rec (?:ltd|limited)|rural electrification corp|indian renewable energy dev'
                          r'|housing (?:and|&) urban dev|india infrastructure finance)', re.I)
MUTUAL_FUND = re.compile(r'\bmutual funds?\b', re.I)
WHOLE_STAKE_MIN_PCT = 70.0     # a promoter move this large ...
ZERO_AFTER_PCT = 0.005         # ... to a stake after of 0% (to 2 decimals) ...
OTHER_MODES = {'others', 'other'}   # ... filed with mode "Others"

REASONS = ('lender_or_trustee', 'encumbrance_mode', 'filed_by_law_firm', 'promoter_whole_stake_out_mode_others', 'figures_disagree', 'no_shares_moved')


def lender_name(name: pd.Series) -> pd.Series:
    """Names that hold shares as security for a loan: a lender's trustee or agent. Not a mutual fund's trustee, not a family's own trust."""
    n = name.fillna('').astype(str)
    plain = n.str.contains(LENDER_WORDS) | n.str.contains(LENDER_HOUSE)
    return n.str.contains(SECURITY_HOLDER) & ~(n.str.contains(FUND_TRUSTEE) & ~n.str.contains(LENDER_WORDS)) & (plain | ~n.str.contains(OWN_TRUST))


def is_lender(name) -> bool:
    """`lender_name` for one name: the pages ask this, so a page and the clean table cannot disagree."""
    return bool(lender_name(pd.Series([name], dtype=object)).iloc[0])


def _text(df: pd.DataFrame, col: str) -> pd.Series:
    return df[col].fillna('').astype(str) if col in df else pd.Series('', index=df.index)


def _num(df: pd.DataFrame, col: str) -> pd.Series:
    return pd.to_numeric(df[col], errors='coerce') if col in df else pd.Series(float('nan'), index=df.index)


PROMOTER_LISTS = ('insider_trades', 'promoter_group', 'bse_promoter_group')   # tables that name a company's promoters


def promoters_known(insider: pd.DataFrame | None, *lists) -> set:
    """(issuer, holder id) of everyone who filed as a company's promoter under PIT or stands in its promoter list (Table II)."""
    out = set()
    if insider is not None and {'isin', 'person_id', 'person_role'} <= set(insider.columns):
        p = insider[insider['person_role'].isin(['promoter', 'promoter_group'])]
        out |= set(zip(p['isin'].astype(str).str[:7], p['person_id'].astype(str)))
    for t in lists:
        if t is not None and {'isin', 'member_id'} <= set(t.columns):
            out |= set(zip(t['isin'].astype(str).str[:7], t['member_id'].astype(str)))
    return {(i, w) for i, w in out if i.startswith('IN') and w not in ('', 'None', 'nan', '<NA>')}


def mark_promoters(df: pd.DataFrame, known: set, who: str = 'acquirer_id', name: str = 'acquirer_name') -> int:
    """In place: a holder its own company's filings name as promoter is one, whatever this row says; `promoter_as_filed` keeps
    what it said. The depositories call the promoters of 543520 and 540703 ordinary holders (28 Dec 2026), and their sales
    then read as an outside investor's. Never a mutual fund, never a lender's trustee."""
    if df.empty or not known or not {'isin', who, 'is_promoter'} <= set(df.columns):
        return 0
    said = df['is_promoter'].astype('boolean').fillna(False).astype(bool)
    named = pd.Series([k in known for k in zip(df['isin'].astype(str).str[:7], df[who].astype(str))], index=df.index)
    hit = named & ~said & ~_text(df, name).str.contains(MUTUAL_FUND) & ~lender_name(_text(df, name))
    if 'promoter_as_filed' not in df:
        df['promoter_as_filed'] = said
    df['is_promoter'] = said | hit
    return int(hit.sum())


PASS_DAYS = 3


def passed_to_owner(df: pd.DataFrame, others: pd.DataFrame | None = None) -> int:
    """In place: `passed_to_owner` on a holder's sale off the exchange whose exact number of shares one of the company's promoters took within
    PASS_DAYS days, in this table or in `others` (Niraj Cement, 18-20 Nov 2026: 21.44% and 19.60% went to the owner, and the pages
    read two large holders selling out). Run after mark_promoters."""
    df['passed_to_owner'] = False
    need = {'isin', 'shares_sold', 'shares_acquired', 'trade_date_to', 'is_promoter'}
    if df.empty or not need <= set(df.columns):
        return 0
    day = lambda d: pd.to_datetime(d['trade_date_to'], errors='coerce', format='mixed')  # noqa: E731
    owner = lambda d: d['is_promoter'].astype('boolean').fillna(False).astype(bool)  # noqa: E731
    took: dict = {}
    for d in (df, others):
        if d is None or d.empty or not need <= set(d.columns):
            continue
        n = _num(d, 'shares_acquired')
        for i, q, t in zip(d['isin'][owner(d) & n.gt(0)], n[owner(d) & n.gt(0)], day(d)[owner(d) & n.gt(0)]):
            took.setdefault((i, q), []).append(t)
    sold = _num(df, 'shares_sold')
    market = df['is_market'].astype('boolean').fillna(False).astype(bool) if 'is_market' in df else pd.Series(False, index=df.index)
    df['passed_to_owner'] = [bool(q > 0 and not o and not m and any(abs((t - x).days) <= PASS_DAYS for x in took.get((i, q), []) if pd.notna(x) and pd.notna(t)))
                             for i, q, o, m, t in zip(df['isin'], sold, owner(df), market, day(df))]
    return int(df['passed_to_owner'].sum())


def figures_disagree(df: pd.DataFrame) -> pd.Series:
    """True where shares moved / shares after x stake after is over twice, or under half, the percentage filed (moves of 0.1% and more)."""
    shares = _num(df, 'shares_acquired').where(lambda v: v > 0).fillna(_num(df, 'shares_sold'))
    filed = _num(df, 'pct_acquired').where(lambda v: v > 0).fillna(_num(df, 'pct_sold'))
    after, stake = _num(df, 'shares_after'), _num(df, 'post_stake_pct')
    worked = shares / after.where(after > 0) * stake.where(stake >= .1)
    return (pd.concat([filed, worked], axis=1).max(axis=1).ge(.1) & filed.gt(0) & worked.gt(0) & ~(filed / worked).between(.5, 2)).astype(bool)


def date_after_filing(df: pd.DataFrame) -> int:
    """In place: a trade dated after the day it was filed takes that day; the typed date goes to `trade_date_filed`."""
    if not {'trade_date_to', 'broadcast_ts'} <= set(df.columns):
        return 0
    typed = pd.to_datetime(df['trade_date_to'], errors='coerce', format='mixed')
    sent = pd.to_datetime(df['broadcast_ts'], errors='coerce', format='mixed').dt.normalize()
    late = (typed.dt.normalize() > sent).fillna(False)
    df['trade_date_filed'] = df['trade_date_to'].where(late)
    if late.any():
        for c in ('trade_date_from', 'trade_date_to', 'transaction_date'):
            if c in df:
                dated = pd.api.types.is_datetime64_any_dtype(df[c])
                over = late & (pd.to_datetime(df[c], errors='coerce', format='mixed').dt.normalize() > sent)
                df[c] = df[c].mask(over, sent if dated else sent.dt.strftime('%Y-%m-%d'))
    return int(late.sum())


def hold_back(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """(SAST table with `holder_kind` and `held_back_reason`, counts per reason). The first rule that applies gives
    the reason, in the order of REASONS. `holder_kind`: 'lender', 'filing_agent' or 'holder'."""
    df = df.copy()
    if df.empty:
        df['holder_kind'] = pd.Series(dtype=object)
        df['held_back_reason'] = pd.Series(dtype=object)
        return df, {}
    name, mode = _text(df, 'acquirer_name'), _text(df, 'mode').str.strip()
    lender = lender_name(name)
    agent = name.str.contains(FILING_AGENT) & ~lender
    enc_mode = mode.str.contains(ENCUMBRANCE_MODE)
    by_other = mode.str.lower().isin(OTHER_MODES)
    lender |= ~agent & name.str.contains(STATE_LENDER) & by_other & _num(df, 'pct_acquired').ge(5)
    if 'is_promoter' in df:
        filed = df['is_promoter'].astype('boolean').fillna(False).astype(bool)
        df['promoter_as_filed'] = filed
        df['is_promoter'] = filed & ~name.str.contains(MUTUAL_FUND)
    promoter = df['is_promoter'].astype('boolean').fillna(False).astype(bool) if 'is_promoter' in df \
        else pd.Series(False, index=df.index)
    moved = _num(df, 'percent_equity_traded')
    sold = _num(df, 'pct_sold').fillna(-moved.where(moved < 0))
    whole_out = (promoter & mode.str.lower().isin(OTHER_MODES) & sold.ge(WHOLE_STAKE_MIN_PCT)
                 & _num(df, 'post_stake_pct').abs().le(ZERO_AFTER_PCT))
    df['holder_kind'] = pd.Series('holder', index=df.index, dtype=object).mask(lender, 'lender').mask(agent, 'filing_agent')
    reason = pd.Series(None, index=df.index, dtype=object)
    still = ~pd.concat([_num(df, c).abs() for c in ('shares_acquired', 'shares_sold', 'pct_acquired', 'pct_sold')], axis=1).gt(0).any(axis=1)
    for mask, why in ((still, REASONS[5]), (figures_disagree(df), REASONS[4]), (whole_out, REASONS[3]), (agent, REASONS[2]), (enc_mode, REASONS[1]), (lender, REASONS[0])):
        reason = reason.mask(mask, why)   # applied last-to-first, so the first rule in REASONS wins
    df['held_back_reason'] = reason
    date_after_filing(df)
    return df, {k: int(v) for k, v in reason.value_counts().items()}


PLEDGE_PAIRS = (('shares', 'pct_of_company'), ('encumbered_shares', 'encumbered_pct'), ('pre_event_holding', 'pre_event_holding_pct'),
                ('post_event_holding', 'post_event_holding_pct'))


def pledge_percents(enc: pd.DataFrame, *holdings: pd.DataFrame | None) -> tuple[pd.DataFrame, int]:
    """Pledge filings whose % of the company contradicts the shares beside it (28 Dec 2026: Thyrocare, 2 Dec 2025, 9.7 crore shares pledged
    after the event and "0.00%"; Jyoti CNC, 19 lakh shares "5.00%" of 22.7 crore). The company's shares in issue come from its shareholding
    filings (`holdings`: isin, quarter_end, total_shares). A % that is over 2x off, and over half a point off, at every share count we hold
    for the company (so a split or bonus in between changes nothing) is worked out from the shares and the count nearest the event;
    `pct_from_shares` names the columns so changed. No share count held, or the result over 100%: left as filed."""
    enc = enc.copy()
    enc['pct_from_shares'] = None
    held = [h[['isin', 'quarter_end', 'total_shares']] for h in holdings if h is not None and {'isin', 'quarter_end', 'total_shares'} <= set(h.columns)]
    if enc.empty or 'isin' not in enc or not held:
        return enc, 0
    t = pd.concat(held, ignore_index=True)
    t = t.assign(n=pd.to_numeric(t['total_shares'], errors='coerce'), d=pd.to_datetime(t['quarter_end'], errors='coerce')).dropna(subset=['isin', 'n', 'd'])
    by = {i: g for i, g in t[t['n'].gt(0)].groupby('isin')}
    when = pd.to_datetime(enc['event_from'], errors='coerce').fillna(pd.to_datetime(enc['broadcast_date'], errors='coerce'))
    n_rows = 0
    for i, isin in enc['isin'].items():
        g = by.get(isin)
        if g is None or pd.isna(when[i]):
            continue
        near = g['n'].iloc[int((g['d'] - when[i]).abs().to_numpy().argmin())]
        done = []
        for a, b in PLEDGE_PAIRS:
            if a not in enc or b not in enc:
                continue
            q, p = pd.to_numeric(enc.at[i, a], errors='coerce'), pd.to_numeric(enc.at[i, b], errors='coerce')
            if pd.isna(q) or pd.isna(p) or q <= 0 or q > near:
                continue
            w = q / g['n'] * 100
            if ((w - p).abs().gt(0.5) & (w.gt(2 * p) | w.lt(p / 2))).all():
                enc.at[i, b] = round(q / near * 100, 4)
                done.append(b)
        if done:
            enc.at[i, 'pct_from_shares'] = ';'.join(done)
            n_rows += 1
    return enc, n_rows
