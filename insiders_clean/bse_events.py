"""BSE SAST, corporate actions, board meetings and shareholding -> clean
tables beside NSE's. No I/O.

A company listed on both exchanges files one SAST disclosure to each and has
one corporate action and one board meeting shown by both, so a BSE row that
NSE's table also holds is linked to it and marked `on_nse` (NSE is primary,
as for insider filings); the pages show NSE's row and the BSE rows NSE has not
got (BSE-only companies, and days before NSE's events collection began on 07
Oct 2026).

Links (each counted in the run report):
* SAST: same ISIN, same last trade date, same direction, and shares acquired
  (or sold) within 1% or 1 share. Names are not compared: filers type the
  acquirer differently on each exchange.
* Actions: same ISIN, purpose and ex-date.
* Meetings: same ISIN and meeting date. A date BSE lists as moved away from
  (`moved`) removes the meeting it replaces when that was intimated no later
  than the move; the moved rows themselves are not shown.
* Shareholding: collected for companies with no NSE symbol only (NSE has the
  rest); a row whose ISIN is in NSE's shareholding table is left out too, so
  no BSE row is on NSE and nothing is counted twice. The archive holds every
  listed filing; those left to NSE and not read are left out first
  (shareholding_input). A filing whose XBRL is
  not parsed yet holds no figure and is left out. Each is counted.
"""
from __future__ import annotations

import pandas as pd

from . import archive, ownership
from . import sast as sast_rules
from .securities import SecurityMaster


def _day(s: pd.Series) -> pd.Series:
    return pd.to_datetime(s, errors='coerce').dt.normalize()


def one_form(s: pd.Series) -> pd.Series:
    """Time stamps written in several ways ('04 Nov 2025', '2026-11-07T21:20:38.123') in one: a page that lets pandas guess the form
    from the first row reads the others as blank (4,100 of BSE's 12,590 big-shareholder rows, 28 Dec 2026)."""
    t = pd.to_datetime(s, errors='coerce', format='mixed')
    return t.dt.strftime('%Y-%m-%dT%H:%M:%S').where(t.notna(), s.where(s.notna(), None)).astype(object)


def add_identity(df: pd.DataFrame, master: SecurityMaster) -> pd.DataFrame:
    """ISIN from the BSE code; `symbol` becomes the NSE symbol when the
    company has one (pages and the Company page are keyed by it), else the
    BSE code."""
    df = df.copy()
    df['isin'] = [master.resolve('bse', c)[0] if isinstance(c, str) and c else None for c in df['bse_code']]
    for c in ('broadcast_ts', 'intimation_ts'):
        if c in df:
            df[c] = one_form(df[c])
    recs = {i: master.record(i) for i in df['isin'].dropna().unique()}
    df['nse_symbol'] = df['isin'].map(lambda i: (recs.get(i) or {}).get('nse_symbol'))
    df['symbol'] = df['nse_symbol'].where(df['nse_symbol'].notna(), df['bse_code'])
    df['company_display'] = [(recs.get(i) or {}).get('display_name') or c for i, c in zip(df['isin'], df['company'])]
    df['unmatched_security'] = df['isin'].isna()
    return df


SAST_DATE_GAP = 12


def _sast_keys(df: pd.DataFrame) -> pd.DataFrame:
    acq = df['action_type'].astype(str).str.lower().str.startswith('acq')
    shares = pd.to_numeric(df['shares_acquired'], errors='coerce').where(acq, pd.to_numeric(df['shares_sold'], errors='coerce'))
    return pd.DataFrame({'isin': df['isin'], 'day': _day(df['trade_date_to']), 'dir': acq.map({True: 'acq', False: 'sale'}),
                         'shares': shares, 'event_id': df['event_id']}, index=df.index)


def link_to_nse(bse: pd.DataFrame, nse: pd.DataFrame | None, stream: str) -> pd.DataFrame:
    """Adds `on_nse`, `nse_event_id` and `listed_on` ('bse' or 'bse,nse')."""
    bse = bse.copy()
    bse['on_nse'] = False
    bse['nse_event_id'] = None
    if nse is not None and not nse.empty and 'isin' in nse and not bse.empty:
        if stream == 'sast':
            b, n = _sast_keys(bse).reset_index(), _sast_keys(nse)
            m = b.merge(n.dropna(subset=['isin', 'day']), on=['isin', 'day', 'dir'], suffixes=('', '_nse'))
            close = (m['shares'] - m['shares_nse']).abs() <= (m['shares_nse'].abs() * 0.01).clip(lower=1)
            m = m[close]
            # The same filing with the trade dated a few days apart (data panel, 28 Dec 2026: 96 rows; Dev IT 31 Dec 2025, GNA Axles June to
            # August 2026): one holder, one side, exactly the same shares, within SAST_DATE_GAP days, neither row linked already.
            who = lambda d: d['acquirer_id'].astype(object) if 'acquirer_id' in d else pd.Series(None, index=d.index, dtype=object)  # noqa: E731
            b2 = b.assign(who=who(bse).to_numpy())[~b['index'].isin(m['index'])]
            n2 = n.assign(who=who(nse).to_numpy())[~n['event_id'].isin(m['event_id_nse'])]
            x = b2.dropna(subset=['isin', 'who', 'shares', 'day']).merge(n2.dropna(subset=['isin', 'who', 'shares', 'day']), on=['isin', 'who', 'dir', 'shares'], suffixes=('', '_nse'))
            x = x.assign(gap=(pd.to_datetime(x['day']) - pd.to_datetime(x['day_nse'])).abs())
            x = x[(x['shares'] > 0) & (x['gap'] <= pd.Timedelta(days=SAST_DATE_GAP))].sort_values('gap').drop_duplicates('index').drop_duplicates('event_id_nse')
            m = pd.concat([m, x[[c for c in x if c in m]]], ignore_index=True)
        elif stream == 'meetings':
            b = pd.DataFrame({'isin': bse['isin'], 'day': _day(bse['meeting_date']), 'event_id': bse['event_id']},
                             index=bse.index).reset_index()
            n = pd.DataFrame({'isin': nse['isin'], 'day': _day(nse['meeting_date']),
                              'event_id': nse['event_id']}).dropna(subset=['isin', 'day'])
            m = b.merge(n, on=['isin', 'day'], suffixes=('', '_nse'))
        else:
            b = pd.DataFrame({'isin': bse['isin'], 'purpose': bse['purpose'], 'day': _day(bse['ex_date']),
                              'event_id': bse['event_id']}, index=bse.index).reset_index()
            n = pd.DataFrame({'isin': nse['isin'], 'purpose': nse['purpose'], 'day': _day(nse['ex_date']),
                              'event_id': nse['event_id']}).dropna(subset=['isin', 'day'])
            m = b.merge(n, on=['isin', 'purpose', 'day'], suffixes=('', '_nse'))
        first = m.drop_duplicates('index').set_index('index')['event_id_nse']
        bse.loc[first.index, 'on_nse'] = True
        bse.loc[first.index, 'nse_event_id'] = first
    bse['listed_on'] = bse['on_nse'].map({True: 'bse,nse', False: 'bse'})
    return bse


def drop_moved(df: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Meetings: without the moved-from rows, and without a listed meeting on
    a date BSE later lists as moved away from (intimated no later than the
    move). Returns (meetings, listed meetings removed)."""
    moved = df['moved'].astype('boolean').fillna(False) if 'moved' in df else pd.Series(False, index=df.index)
    listed, away = df[~moved], df[moved]
    if away.empty:
        return listed, 0
    ts = lambda s: pd.to_datetime(s, errors='coerce', format='mixed')  # noqa: E731
    last_move = (away.assign(day=_day(away['meeting_date']), t=ts(away['intimation_ts']))
                     .groupby(['bse_code', 'day'])['t'].max())
    key = pd.MultiIndex.from_arrays([listed['bse_code'], _day(listed['meeting_date'])])
    moved_at = pd.Series(last_move.reindex(key).to_numpy(), index=listed.index)
    gone = moved_at.notna() & (ts(listed['intimation_ts']).isna() | (ts(listed['intimation_ts']) <= moved_at))
    return listed[~gone], int(gone.sum())


def shareholding_input(arch: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """(archive rows the shareholding clean step reads, rows left out). Every
    filing BSE lists is archived (21 Nov 2026); one whose company is NSE's
    (`left_to_nse` set by collectors/bse/events.py) and whose XBRL was not read
    here (`xbrl_status` on_nse) is left out before anything else, as it was
    before it was archived, so it cannot stand in for another submission of
    its company's quarter. Counted in the run report. The clean table's
    columns are as before (no `left_to_nse`)."""
    if 'left_to_nse' not in arch:
        return arch, 0
    out = arch['left_to_nse'].notna() & arch['xbrl_status'].astype('string').eq('on_nse').fillna(False)
    return arch[~out].drop(columns='left_to_nse'), int(out.sum())   # the column is the archive's, not the table's


def clean(arch: pd.DataFrame | None, master: SecurityMaster, nse: pd.DataFrame | None, stream: str):
    """(clean BSE table, counts for the run report)."""
    # The archive holds every row BSE sent (21 Nov 2026); the ones the table leaves out are flagged there and
    # counted here by reason.
    arch, not_kept = archive.clean_view(arch)
    if arch is None or arch.empty:
        return pd.DataFrame(), {'rows': 0, **({'archive_not_kept': not_kept} if not_kept else {})}
    df, extra = add_identity(arch, master), {}
    if not_kept:
        extra['archive_not_kept'] = not_kept
    if stream == 'meetings':
        df, extra['moved_away'] = drop_moved(df)
    if stream == 'shareholding':
        # NSE's filing wins for a company on both exchanges, quarter by quarter (`left_to_nse`). An NSE-listed company NSE's list does not carry (Abbott India, MCX: audit 22 Oct) stays; without
        # NSE's table, an NSE symbol alone leaves a company to NSE.
        nse_isins = set() if nse is None or 'isin' not in nse else set(nse['isin'].dropna().astype(str))
        on_nse_list = df['nse_symbol'].notna()
        out = left_to_nse(df, nse) if nse_isins else on_nse_list
        extra['dual_listed_left_out'] = int((out & on_nse_list).sum())
        extra['isin_in_nse_table_left_out'] = int((out & ~on_nse_list).sum())
        extra['dual_listed_kept'] = int((~out & on_nse_list).sum())
        df = df[~out]
        parsed = pd.to_numeric(df['promoter_holding_pct'], errors='coerce').notna()
        extra['not_parsed_yet'] = int((~parsed).sum())
        df = df[parsed]
        # a quarter filed twice, the second a revision stamped with the first one's time (BRIGHTOUTD, Sep 2026): the revision stays
        again = [c for c in ('quarter_end', 'submission_date', 'revised') if c in df]
        if len(again) == 3:
            last = df.sort_values(['submission_date', 'revised'], kind='stable').drop_duplicates(['bse_code', 'quarter_end'], keep='last')
            extra['same_quarter_again'], df = len(df) - len(last), last.sort_index()
        df, extra['passing_jumps_held'] = ownership.hold_passing_jumps(df.reset_index(drop=True), 'bse_code')
        nse = None   # BSE-only companies: nothing to link
    if stream == 'sast':   # one disclosure filed again is one row, as on NSE's list (27 Dec 2026)
        from collectors.nse_events.parsers import drop_sast_refilings
        df, extra['refiled_removed'] = drop_sast_refilings(df)
    df = link_to_nse(df, nse, stream)
    if stream == 'sast':   # holders that are not investors, kept with a reason (insiders_clean/sast.py, 19 Nov 2026)
        df, extra['held_back'] = sast_rules.hold_back(df)
    counts = {'rows': len(df), 'on_nse': int(df['on_nse'].sum()), 'bse_only': int((~df['on_nse']).sum()),
              'unmatched_securities': int(df['unmatched_security'].sum()),
              'nse_rows_compared': 0 if nse is None else len(nse), **extra}
    return df.reset_index(drop=True), counts


PLEDGE_NEAR = 7   # days: a pledge filing this close to BSE's, from the same company, is taken as the same news


def unread_pledges(listed: pd.DataFrame | None, reg31: pd.DataFrame | None, trades: pd.DataFrame | None, ref,
                   days: int = 90) -> dict:
    """{isin: the latest day a Reg 31 filing was made on BSE that we list and have not read}, over the `days` to `ref`, where
    no pledge row we did read (NSE's Reg 31 feed, or an insider filing of a pledge) was made public within PLEDGE_NEAR days of
    it. Its shares and lender are in a PDF, so a page may say it exists, never "no pledge" (27 Dec 2026: Varmora's filings of
    22 and 26 Dec were listed while its page said no red flags)."""
    if listed is None or listed.empty or not {'isin', 'broadcast_date'} <= set(listed.columns):
        return {}
    ref = pd.Timestamp(ref).normalize()
    b = listed.assign(_d=pd.to_datetime(listed['broadcast_date'], errors='coerce').dt.normalize()).dropna(subset=['isin', '_d'])
    b = b[(b['_d'] <= ref) & (b['_d'] > ref - pd.Timedelta(days=days))]
    read: dict = {}
    if reg31 is not None and not reg31.empty and {'symbol', 'broadcast_date'} <= set(reg31.columns):
        at = pd.to_datetime(reg31['broadcast_date'], errors='coerce')
        for s, d in zip(reg31['symbol'].astype(str).str.upper(), at):
            read.setdefault(s, []).append(d)
        if 'isin' in reg31:   # a company without an NSE symbol (BSE's own pledge list, collectors/bse/offers.py)
            for i, d in zip(reg31['isin'], at):
                if isinstance(i, str):
                    read.setdefault(i, []).append(d)
    if trades is not None and not trades.empty and {'isin', 'kind', 'broadcast_date'} <= set(trades.columns):
        t = trades[trades['kind'].astype(str).str.startswith('pledge')]
        for i, d in zip(t['isin'], pd.to_datetime(t['broadcast_date'], errors='coerce')):
            read.setdefault(i, []).append(d)
    out: dict = {}
    for i, s, d in zip(b['isin'], b['nse_symbol'].astype(str).str.upper() if 'nse_symbol' in b else b['isin'], b['_d']):
        near = [x for x in read.get(i, []) + read.get(s, []) if pd.notna(x) and abs((x.normalize() - d).days) <= PLEDGE_NEAR]
        if not near:
            out[i] = max(d, out.get(i, d))
    return out


def left_to_nse(df: pd.DataFrame, nse: pd.DataFrame) -> pd.Series:
    """Rows of a BSE shareholding (or holders) table that NSE's shareholding table answers for: the company is in it and NSE's filing
    of that quarter was read. A quarter end NSE has no line for, or whose file is missing there, stays with BSE (28 Dec 2026: the
    whole company was left out, so Canara Bank Dec 2025 and Tanfac Sep 2026 were read from BSE and then dropped). A date that is
    not a quarter end stays only when NSE lists it without a file: the exchanges date one capital change a day apart."""
    mine = df['isin'].isin(set(nse['isin'].dropna().astype(str)))
    if 'quarter_end' not in nse or 'quarter_end' not in df or 'xbrl_status' not in nse:
        return mine
    pairs = lambda d: pd.MultiIndex.from_arrays([d['isin'].astype(str), _day(d['quarter_end'])])  # noqa: E731
    bad = no_file(nse)
    here, read = pairs(df), pairs(nse[~bad])
    ends = pd.to_datetime(df['quarter_end'], errors='coerce').dt.is_quarter_end
    return mine & (here.isin(read) | ~(ends.fillna(False) | here.isin(pairs(nse[bad]))))


def no_file(sh: pd.DataFrame) -> pd.Series:
    """NSE shareholding rows with the list's own promoter % and nothing else: the filing's file is missing at NSE or could not be read."""
    if 'xbrl_status' not in sh:
        return pd.Series(False, index=sh.index)
    return sh['xbrl_status'].astype('string').str.contains('^(?:failed|no_xbrl)').fillna(False).astype(bool)


def coming(nse: pd.DataFrame, bse: pd.DataFrame) -> pd.DataFrame:
    """Actions announced and still ahead, NSE's and BSE's, each once: the two lists are fetched hours apart, so BSE's row is matched
    again here by company, kind and day."""
    if nse is None or nse.empty or bse is None or bse.empty:
        return bse if nse is None or nse.empty else nse
    k = lambda d: pd.MultiIndex.from_arrays([d['isin'].astype(str), d['purpose'].astype(str), pd.to_datetime(d['ex_date'], errors='coerce')])  # noqa: E731
    return pd.concat([nse, bse[~k(bse).isin(k(nse))]], ignore_index=True)


def all_ahead(actions: pd.DataFrame, nse: pd.DataFrame, bse: pd.DataFrame) -> pd.DataFrame:
    """The main list and the two lists of what is ahead, each action once in NSE's words where NSE has it. On its own day an
    action has moved to the main list while BSE's list ahead still names it (Ircon and RVNL twice, 31 Dec 2026)."""
    main = actions if actions is not None else pd.DataFrame()
    of_bse = main['listed_on'].eq('bse') if 'listed_on' in main else pd.Series(False, index=main.index)
    join = lambda *x: pd.concat([d for d in x if d is not None and len(d)] or [pd.DataFrame()], ignore_index=True)  # noqa: E731
    return coming(join(main[~of_bse], nse), join(main[of_bse], bse))


def with_bse(nse: pd.DataFrame, bse: pd.DataFrame) -> pd.DataFrame:
    """NSE's table plus the BSE rows NSE has not got, for the pages: a
    filing or action on both exchanges shows once (NSE's row)."""
    nse = nse.assign(listed_on='nse') if not nse.empty and 'listed_on' not in nse else nse
    if bse is None or bse.empty or 'on_nse' not in bse:
        return nse
    extra = bse[~bse['on_nse'].astype('boolean').fillna(False)]
    if nse.empty:
        return extra.reset_index(drop=True)
    if {'isin', 'quarter_end', 'promoter_holding_pct'} <= set(nse.columns) & set(extra.columns):   # one row a company's quarter: the one that was read
        k = lambda d: pd.MultiIndex.from_arrays([d['isin'].astype(str), pd.to_datetime(d['quarter_end'], errors='coerce')])  # noqa: E731
        read = nse['promoter_holding_pct'].notna() & ~no_file(nse)
        good = extra['promoter_holding_pct'].notna() & ~no_file(extra)
        nse, extra = nse[read | ~k(nse).isin(k(extra[good]))], extra[~k(extra).isin(k(nse[read])) & (good | ~k(extra).isin(k(nse)))]
    # Columns empty in one part are left out of the concat (pandas deprecates letting them set the
    # result's dtypes); the reindex brings them back, empty where that part had nothing.
    cols = list(dict.fromkeys([*nse.columns, *extra.columns]))
    parts = [p.dropna(axis=1, how='all') for p in (nse, extra)]
    return pd.concat(parts, ignore_index=True).reindex(columns=cols)
