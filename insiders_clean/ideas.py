"""Today, the dashboard (redesign of 21 Oct 2026, docs/REVAMP_PLAN.md and the
blueprint the owner approved): across every listed company, for a period of one
day, 7, 30 or 90 days, "Worth a look" (people with skin in the game put money in at
a size that matters) and "Watch out" (they took money out, pledged, or took cheap
shares), each in a few groups.

Rules (owner, 21 Oct):
* Who: one decision-maker per promoter group (every filer filed as Promoter or
  Promoter Group, plus members named in the shareholding pattern), otherwise per
  person (signals.decision_makers). Tranches over the period are combined, so a
  promoter buying Rs 1 lakh a day is seen as the steady buyer they are; buys and
  sales by the same decision-maker are netted (17 Dec 2026, see decisions).
* Size floor, per decision-maker over the period: at least MIN_VALUE and MIN_PCT
  of the company; or ALONE_PCT of the company whatever the rupees; or buying on
  STEADY_DAYS separate days (steady accumulation).
* Evidence does not pick: promoters buy for the quarters and years ahead, and a
  few months of the track record is short-term noise. Every kind is shown with
  its measured read as a tag (ahead, behind, no edge, few cases, not measured).
* Order: % of the company (shares over total shares from the shareholding XBRL
  where filed, else value over market cap at the trade), then the latest.
"""
from __future__ import annotations

import re

import numpy as np
import pandas as pd

from . import evidence, signals
from .sast import ENCUMBRANCE_MODE, SECURITY_HOLDER  # noqa: F401 (re-exported)

WINDOW = 90
MIN_VALUE = 25e5        # Rs 25 lakh
MIN_PCT = 0.05          # % of the company
ALONE_PCT = 0.25        # qualifies on its own, for a company too small for Rs 25 lakh to mean much
STEADY_DAYS = 10        # separate buying days in the window
BIG_VALUE = 25e7        # Rs 25 crore, one decision-maker, one side, in the period, whatever the share of the company (owner,
                        # 23 Oct: Rs 82 Cr of HCL Technologies bought by its promoter group is real money, 0.02% of the company)
MAX_LIFT = 5            # rows at or over BIG_VALUE go first in their group, at most this many of PER_GROUP, so the rows
                        # ranked by share of the company keep at least three places
RAISE_MIN_AMOUNT = 100e7   # a raise (QIP, preferential issue to others, rights issue) of Rs 100 crore ...
RAISE_MIN_DILUTION = 2.0   # ... or new shares of 2% of the shares outstanding
DILUTION_MAX_SHARE = 0.5   # more than half the shares outstanding is a filing or share-count error, not a dilution
MAX_IDEAS, MAX_WARNINGS = 10, 5
PER_GROUP = 8           # rows shown per group on Today; the rest counted, all in Filings
PLEDGE_RISE_PTS = 5.0   # pledge up this many points of promoter shares in the latest quarter
PERIODS = {'Today': 1, 'Last 7 days': 7, 'Last 30 days': 30, 'Last 90 days': 90}
# Signal kinds -> the track-record signal that measures them (the tag each row carries).
MEASURED_BY = {'Promoter buying': 'promoter_buy', 'Director or KMP buying': 'officer_buy', 'Cluster': 'cluster',
               'Spotlight': 'spotlight', 'Promoter selling': 'promoter_sell'}


def _shares_out(sh: pd.DataFrame | None, today: bool = False) -> dict:
    """ISIN -> total shares in the latest shareholding XBRL; with `today`, on today's basis where the table carries a
    `split_factor` for the quarter end (a split or bonus since: shares / factor; blank where it is not known which)."""
    if sh is None or sh.empty or 'total_shares' not in sh:
        return {}
    return _latest_shares(sh, 'total_shares', today)


def _latest_shares(sh: pd.DataFrame, col: str, today: bool) -> dict:
    # Only the columns read: copying all sixty took half a second over Today's 22 calls (22 Oct).
    s = sh[['isin', 'quarter_end']].dropna(subset=['isin']).assign(n=pd.to_numeric(sh[col], errors='coerce'))
    s = s.dropna(subset=['n'])
    if today and 'split_factor' in sh:
        s['n'] = s['n'] / pd.to_numeric(sh.loc[s.index, 'split_factor'], errors='coerce')
    s = s.sort_values('quarter_end').drop_duplicates('isin', keep='last')
    return dict(zip(s['isin'], s['n']))


PRIOR_DAYS = 365
BEFORE_DAYS = 90      # the same decision-maker's other side this long before the window is counted beside it
ROUTINE_MONTHS = 6   # traded in 6 or more of the 12 months before: routine


def _promoter_shares(sh: pd.DataFrame | None, today: bool = False) -> dict:
    """ISIN -> the promoter group's shares in the latest shareholding XBRL (`today` as in _shares_out)."""
    if sh is None or sh.empty or 'promoter_shares' not in sh:
        return {}
    return _latest_shares(sh, 'promoter_shares', today)


def decisions(t: pd.DataFrame, ref: pd.Timestamp, side: str, sh: pd.DataFrame | None = None,
              days: int = WINDOW) -> pd.DataFrame:
    """One row per company and decision-maker who bought (or sold) on the market in the window, net of what the
    same decision-maker did on the other side in it: who, value, shares, % of the company, buying days, first and
    last day made public, average price (of this side's trades), and the gross amounts on both sides.

    Net (owner, 17 Dec 2026, after Skipper's promoter group read as a buyer of Rs 6.99 Cr and a seller of Rs 32.44 Cr
    on the same day, 25 Nov): a decision-maker who bought and sold in the window is on the side the rupees net to,
    with the net amount, and on neither side when they net to nothing; value and shares are net, `gross_value` is
    this side's total and `other_value` / `other_shares` the other side's (0 when there was none)."""
    w = t[t['side'].isin(('BUY', 'SELL')) & t['person_role'].isin(signals.DECISION_ROLES) & (t['seen'] <= ref)
          & (t['seen'] > ref - pd.Timedelta(days=days))].dropna(subset=['isin', 'person_id'])
    if 'is_token' in w:   # a token buy is not a decision on either side
        w = w[~((w['side'] == 'BUY') & w['is_token'].astype('boolean').fillna(False))]
    if not (w['side'] == side).any():
        return pd.DataFrame()
    # The decision-maker of each row, as signals.decision_makers does it but for every company at once (a
    # loop per company took 6 of Today's 8 seconds): the promoter group is one, led by its first filer, made
    # of everyone whose first filing here says Promoter or Promoter Group or whom the shareholding pattern
    # names; anyone else stands alone.
    # Shares on today's basis where the trades carry a split factor (ctx.with_split_factors; owner, 17 Dec 2026: Kapston's
    # sales before and after its 1:5 split of 10 Dec averaged to Rs 277.7 against a close near Rs 151): shares / factor,
    # so the average price compares with today's close; a trade whose factor is not known (more than one split since)
    # leaves the decision's shares and average blank, never a mixed figure.
    today = 'split_factor' in w
    f = pd.to_numeric(w['split_factor'], errors='coerce') if today else pd.Series(1.0, index=w.index)
    # What was paid, on today's basis: rupees x price factor / share factor. The two are the same for a split or bonus; a
    # demerger or rights issue moves the price alone (HEG, 7 Sep 2026), so the shares stay and the price paid comes down.
    pfac = pd.to_numeric(w['price_factor'], errors='coerce') if 'price_factor' in w else f
    w = w.assign(_row_pg=signals.in_promoter_group(w), _own=signals.is_owner(w),
                 _q=pd.to_numeric(w['quantity'], errors='coerce') / f, _v=pd.to_numeric(w['value'], errors='coerce'),
                 _paid=pd.to_numeric(w['value'], errors='coerce') * pfac / f,
                 _p=pd.to_numeric(w['pct_of_mcap'], errors='coerce'), _f=f,
                 _adj=(f.notna() & f.ne(1)) | (pfac.notna() & pfac.ne(1)), _unclear=f.isna(),
                 _to=pd.to_datetime(w['trade_date_to'], errors='coerce'), _from=pd.to_datetime(w['trade_date_from'], errors='coerce'))
    first = w.drop_duplicates(['isin', 'person_id'])
    pg = first.set_index(['isin', 'person_id'])['_row_pg']
    w['_pg'] = pg.reindex(pd.MultiIndex.from_frame(w[['isin', 'person_id']])).to_numpy()
    lead = first[first['_row_pg']].groupby('isin')['person_id'].first()
    w['dm'] = w['person_id'].where(~w['_pg'], w['isin'].map(lead))
    w['_day'] = w['_to'].dt.normalize()
    # the decision-maker is worked out on both sides at once, so a group that bought through one entity and sold
    # through another is one decision-maker; the other side is kept only to net against
    both, w = w, w[w['side'] == side]
    other = both[both['side'] != side].groupby(['isin', 'dm']).agg(
        other_value=('_v', 'sum'), other_shares=('_q', 'sum'), _o_pct=('_p', 'sum'), _o_filings=('seen', 'size'),
        _o_valued=('_v', 'count'))
    g = w.groupby(['isin', 'dm'], sort=False)
    out = g.agg(company=('company', 'last'), nse_symbol=('nse_symbol', 'last'), promoter_group=('_row_pg', 'any'), owner=('_own', 'any'),
                value=('_v', 'sum'), paid=('_paid', 'sum'), shares=('_q', 'sum'), pct_mcap=('_p', 'sum'), days=('_day', 'nunique'),
                first=('seen', 'min'), last=('seen', 'max'), trade_from=('_from', 'min'), trade_to=('_to', 'max'),
                filings=('seen', 'size'), split_adjusted=('_adj', 'any'), _unclear=('_unclear', 'any')).reset_index()
    out['shares'] = out['shares'].where(~out['_unclear'])
    # per-group lists, set while `out` is still in the groupby's order (rows go once netted)
    out['roles'] = g['person_role'].agg(lambda s: sorted(set(s))).to_numpy()
    out['people'] = g['person_name'].agg(lambda s: list(dict.fromkeys(s))).to_numpy()
    out['_pid'] = g['person_id'].agg(lambda s: set(s)).to_numpy()
    # the other side of a matched deal, when the decision's trade was one (promoter_group.mark_insider_group_transfers)
    # parquet returns a list column as arrays, not lists (14 Nov 2026: V2 Retail's buyers were in the table, not on the page)
    out['placement_buyers'] = (g['placement_buyers'].agg(lambda s: list(dict.fromkeys(
        str(n) for v in s if v is not None and not isinstance(v, (str, float)) for n in list(v)))).to_numpy()
                               if 'placement_buyers' in w else [[] for _ in range(len(out))])
    out['cross_with'] = (g['cross_with'].agg(lambda s: list(dict.fromkeys(x for x in s if isinstance(x, str) and x))).to_numpy()
                         if 'cross_with' in w else [[] for _ in range(len(out))])
    # The insider's own stake: shares traded in the window over the shares held before the first filing in it (those
    # persons who filed a holding before), summed over the decision-maker's entities. The size of the bet against the
    # insider's own position, whatever the company's size (owner, 23 Oct).
    # Net of the other side: shares traded on this side less the other side's, per person (17 Dec 2026).
    hb = (pd.to_numeric(both['holding_before'], errors='coerce') / both['_f'] if 'holding_before' in both
          else pd.Series(float('nan'), index=both.index))
    earliest = both.assign(_hb=hb).sort_values(['_from', 'seen'], kind='stable').drop_duplicates(['isin', 'person_id'])
    signed = both['_q'].where(both['side'] == side, -both['_q'])
    person = (earliest[['isin', 'person_id', 'dm', '_hb']].rename(columns={'_hb': 'before'})
              .join(signed.groupby([both['isin'], both['person_id']]).sum().rename('bought'), on=['isin', 'person_id']))
    known = person[person['before'].gt(0)]
    own = known.groupby(['isin', 'dm']).agg(own_before=('before', 'sum'), own_shares=('bought', 'sum'))
    out = out.join(own, on=['isin', 'dm'])
    out['own_change'] = (out['own_shares'] / out['own_before'] * 100).where(out['own_before'].gt(0))
    out = _net(out, other)
    # For the promoter group the base is the group's stake, not the buying entity's (investor check 13 Nov 2026:
    # Panchsheel's entity +89% and Go Fashion's +160% read as huge bets; the group added a few percent of what it
    # holds): shares traded over the promoter shares of the latest shareholding pattern (a quarter end, before
    # most trades in the window; a trade before it is in both, so the change is then slightly understated). Blank
    # where the company has no shareholding pattern in the data.
    grp = out['isin'].map(_promoter_shares(sh, today))
    out['group_change'] = (out['shares'] / grp * 100).where(out['promoter_group'].astype(bool) & grp.gt(0))
    # Routine or first (investor check 13 Nov 2026: the Jindal family buys every month; a first buy in a year is news):
    # the months of the 12 before the window in which the company's promoters (or the same director) traded on the same side.
    hist = t[(t['side'] == side) & (t['seen'] <= ref - pd.Timedelta(days=days))
             & (t['seen'] > ref - pd.Timedelta(days=days + PRIOR_DAYS))].dropna(subset=['isin', 'person_id'])
    # A promoter group trades through different entities from one month to the next (13 Nov 2026: Jindal Steel read as a
    # first buy), so for a promoter decision any promoter or promoter-group filer of the company counts; for a director
    # or KMP, the same person.
    hp = signals.in_promoter_group(hist)
    months = hist.assign(_m=pd.to_datetime(hist['seen']).dt.to_period('M'), _pg=hp)[['isin', 'person_id', '_pg', '_m']].drop_duplicates()
    by = {k: v for k, v in months.groupby('isin')}
    out['prior_months'] = [int((by[i].loc[by[i]['_pg'], '_m'] if pg else by[i].loc[by[i]['person_id'].isin(p), '_m']).nunique())
                           if i in by else 0 for i, p, pg in zip(out['isin'], out['_pid'], out['promoter_group'].astype(bool))]
    # What the same decision-maker did in the BEFORE_DAYS before the window (Onix Solar, 27 Dec 2026: the promoter bought 9.15 lakh
    # shares on 21 Dec after selling 12.05 lakh since October, and read as a buyer): `before_other_*` the other side, `before_same_shares`
    # this side, so a page can say "also sold" and a card can see a net seller.
    pre = t[t['side'].isin(('BUY', 'SELL')) & t['person_role'].isin(signals.DECISION_ROLES) & t['isin'].isin(out['isin'])
            & (t['seen'] <= ref - pd.Timedelta(days=days)) & (t['seen'] > ref - pd.Timedelta(days=days + BEFORE_DAYS))]
    pf = pd.to_numeric(pre['split_factor'], errors='coerce') if today else pd.Series(1.0, index=pre.index)
    pre = pre.assign(_q=pd.to_numeric(pre['quantity'], errors='coerce') / pf, _v=pd.to_numeric(pre['value'], errors='coerce'),
                     _pg=signals.in_promoter_group(pre))
    pre_by = {k: v for k, v in pre.groupby('isin')}
    bv, bq, bs = [], [], []
    for i, p, pg in zip(out['isin'], out['_pid'], out['promoter_group'].astype(bool)):
        x = pre_by.get(i)
        x = x[x['_pg'] | x['person_id'].isin(p)] if x is not None and pg else x[x['person_id'].isin(p)] if x is not None else pre.iloc[:0]
        o = x[x['side'] != side]
        bv.append(float(o['_v'].sum())), bq.append(float(o['_q'].sum())), bs.append(float(x.loc[x['side'] == side, '_q'].sum()))
    out['before_other_value'], out['before_other_shares'], out['before_same_shares'] = bv, bq, bs
    total = out['isin'].map(_shares_out(sh, today))
    by_shares = total.gt(0) & out['shares'].notna()   # a net amount with no net shares (rupees and shares disagree) goes by value
    out['pct_of_company'] = (out['shares'] / total * 100).where(by_shares, out['pct_mcap'])
    out['pct_basis'] = by_shares.map({True: 'shares', False: 'value'})
    out['days'] = out['days'].astype(int)
    out['promoter_group'] = out['promoter_group'].astype(bool)
    out['side'] = side
    out['price_basis'] = 'today' if today else 'trade'   # avg_price on today's basis (split-adjusted) or as traded
    return out.drop(columns=['pct_mcap', '_pid', '_unclear']).reset_index(drop=True)


def _net(out: pd.DataFrame, other: pd.DataFrame) -> pd.DataFrame:
    """`out` (one side's decisions, gross) net of `other` (the same decision-makers' other side): rows that net to the
    other side or to nothing dropped; value, shares and % of market cap net; the average price stays this side's.
    Rupees and shares must agree: a decision-maker who put net money in while ending with fewer shares (bought dear,
    sold cheap) made no clear decision either way and is on neither side. Where a side has no value filed, shares decide."""
    out = out.join(other, on=['isin', 'dm'])
    for c in ('value', 'shares', 'pct_mcap', 'other_value', 'other_shares', '_o_pct'):
        out[c] = pd.to_numeric(out[c], errors='coerce').astype(float)
    for c in ('other_value', 'other_shares', '_o_pct', '_o_filings', '_o_valued'):
        out[c] = out[c].fillna(0)
    unvalued = out['_o_valued'] < out['_o_filings']   # an other-side filing with no value: the net rupees are not known
    out['gross_value'] = out['value']
    out['avg_price'] = (out['paid'] / out['shares']).where(out['shares'].ne(0))
    has = out['other_value'].gt(0) | out['other_shares'].gt(0)
    nv, ns = out['value'] - out['other_value'], out['shares'] - out['other_shares']
    rupees = out['value'].gt(0) & out['other_value'].gt(0) & ~unvalued
    shares = out['shares'].gt(0) & out['other_shares'].gt(0)
    wins = np.where(rupees & shares, (nv > 0) & (ns > 0), np.where(rupees, nv > 0, ns > 0))
    out = out[~has | wins].copy()
    nv, ns, net = nv.loc[out.index], ns.loc[out.index], has.loc[out.index]
    out['value'] = out['value'].where(~net, nv.where((nv > 0) & ~unvalued.loc[out.index]))
    out['shares'] = out['shares'].where(~net, ns.where(ns > 0))
    out['pct_mcap'] = out['pct_mcap'].where(~net, (out['pct_mcap'] - out['_o_pct']).where(lambda x: x > 0))
    out['filings'] = (out['filings'] + out['_o_filings']).astype(int)
    return out.drop(columns=['_o_pct', '_o_filings', '_o_valued', 'paid'])


def _average(g: list) -> float | None:
    """The price paid across several decision-makers: each one's average by the shares they took."""
    got = [(x['avg_price'], x['shares']) for x in g if x['avg_price'] == x['avg_price'] and x['shares'] == x['shares'] and x['shares'] > 0]
    return sum(p * n for p, n in got) / sum(n for _, n in got) if len(got) == len(g) and got else None


def _qualifies(d: pd.DataFrame) -> pd.Series:
    return (((d['value'] >= MIN_VALUE) & (d['pct_of_company'] >= MIN_PCT)) | (d['pct_of_company'] >= ALONE_PCT)
            | (d['days'] >= STEADY_DAYS) | (d['value'] >= BIG_VALUE))


def _who(r) -> str:
    if r['promoter_group']:
        n = len(r['people'])
        return 'Promoter group' + (f' ({n} entities)' if n > 1 else f' ({r["people"][0]})')
    role = signals.ROLE_WORDS.get(r['roles'][0], 'insider') if r['roles'] else 'insider'
    return f'{role[:1].upper() + role[1:]} {r["people"][0]}'


def _when(r) -> str:
    a, b = r['trade_from'], r['trade_to']
    if pd.isna(b):
        return ''
    if r['days'] >= STEADY_DAYS:
        return f'on {r["days"]} days since {a:%d %b}'
    return f'{a:%d %b}' if pd.isna(a) or a.normalize() == b.normalize() else (
        f'{a:%d}–{b:%d %b}' if a.month == b.month else f'{a:%d %b}–{b:%d %b}')


def _verdicts(summary: pd.DataFrame | None) -> dict:
    return {k: evidence.verdict(summary, v)['kind'] for k, v in MEASURED_BY.items()}


def marked(t: pd.DataFrame, ref: pd.Timestamp) -> tuple[set, set]:
    """(cluster, spotlight) ISINs to `ref`: their own windows (signals.CLUSTER_DAYS, 30 days), whatever the
    period, so a page showing four periods works them out once."""
    if t.empty:
        return set(), set()
    return set(signals.clusters(t, ref)['isin']), set(signals.spotlight(t, ref)['isin'])


def _own_change(g: list) -> float | None:
    """The decision-makers' traded shares over their shares held before, in %, only where each filed a holding."""
    before = sum(x['own_before'] for x in g if pd.notna(x.get('own_before')))
    shares = sum(x['own_shares'] for x in g if pd.notna(x.get('own_before')))
    return shares / before * 100 if before > 0 else None


def worth_a_look(t: pd.DataFrame, ref: pd.Timestamp, sh: pd.DataFrame | None = None,
                 summary: pd.DataFrame | None = None, limit: int = MAX_IDEAS, days: int = WINDOW,
                 marks: tuple[set, set] | None = None) -> pd.DataFrame:
    """At most `limit` companies, one row each: the sentence, the size, the reasons (`kinds`), the
    decision-makers behind it. `t` is the eligible insider table (signals.eligible); `marks` is
    marked(t, ref) when the caller has it already."""
    d = decisions(t, ref, 'BUY', sh, days)
    if d.empty:
        return d
    d = d[_qualifies(d)]
    if d.empty:
        return d
    clus, spot = marks if marks is not None else marked(t, ref)
    verdicts = _verdicts(summary)
    by: dict[str, list] = {}
    for r in d.sort_values('pct_of_company', ascending=False, kind='stable').to_dict('records'):
        by.setdefault(r['isin'], []).append(r)
    rows = []
    for isin, g in by.items():
        top = g[0]
        kinds = (['Promoter buying'] if any(x['promoter_group'] for x in g) else []) \
            + (['Director or KMP buying'] if any(not x['promoter_group'] and set(x['roles']) & {'director', 'kmp'} for x in g) else []) \
            + (['Cluster'] if isin in clus else []) + (['Spotlight'] if isin in spot else []) \
            + (['Steady accumulation'] if any(x['days'] >= STEADY_DAYS for x in g) else [])
        pct = sum(x['pct_of_company'] for x in g)
        value, shares = sum(x['value'] for x in g), sum(x['shares'] for x in g)
        lead = _who(top) if len(g) == 1 else f'{_who(top)} and {len(g) - 1} more'
        rows.append({'isin': isin, 'company': top['company'], 'nse_symbol': top['nse_symbol'],
                     'sentence': f'{lead} bought {pct:.2f}% of the company on the market{", " + _when(top) if _when(top) else ""}',
                     'pct_of_company': pct, 'pct_basis': top['pct_basis'], 'value': value,
                     'avg_price': _average(g),
                     'trade_to': max(x['trade_to'] for x in g), 'last': max(x['last'] for x in g), 'kinds': kinds,
                     'decision_makers': len(g), 'reads': {k: verdicts.get('Promoter buying' if k == 'Director or KMP buying' and all(x['owner'] for x in g) else k)
                               for k in kinds if k in MEASURED_BY},
                     'own_change': _own_change(g)})
    out = pd.DataFrame(rows)
    if out.empty:
        return out
    return out.sort_values(['pct_of_company', 'last'], ascending=[False, False]).head(limit).reset_index(drop=True)


def watch_out(t: pd.DataFrame, ref: pd.Timestamp, sh: pd.DataFrame | None = None,
              limit: int = MAX_WARNINGS, days: int = WINDOW) -> pd.DataFrame:
    """At most `limit` companies where the promoter group sold on the market past the same floors, largest
    % of the company first. Pledges are pledge_events."""
    rows = []
    d = decisions(t, ref, 'SELL', sh, days)
    if not d.empty:
        pg = d['promoter_group'].astype(bool)
        # The promoter group by the same floors as buying; a director or KMP selling only at Rs 25 Cr and up (their
        # routine sales after an option exercise are not the signal; a large one is money out).
        d = d[(pg & _qualifies(d)) | (~pg & (d['value'] >= BIG_VALUE))]
        by: dict[str, list] = {}
        for r in d.sort_values('pct_of_company', ascending=False, kind='stable').to_dict('records'):
            by.setdefault(r['isin'], []).append(r)
        for isin, g in by.items():
            top = g[0]
            pct = sum(x['pct_of_company'] for x in g)
            value, shares = sum(x['value'] for x in g), sum(x['shares'] for x in g)
            kind = 'Promoter selling' if any(x['promoter_group'] for x in g) else 'Director or KMP selling'
            rows.append({'isin': isin, 'company': top['company'], 'nse_symbol': top['nse_symbol'], 'kind': kind,
                         'sentence': f'{_who(top)} sold {pct:.2f}% of the company on the market{", " + _when(top) if _when(top) else ""}',
                         'size': pct, 'value': value, 'last': max(x['last'] for x in g),
                         'avg_price': _average(g),
                         'trade_to': max(x['trade_to'] for x in g), 'decision_makers': len(g), 'own_change': _own_change(g)})
    out = pd.DataFrame(rows)
    if out.empty:
        return out
    return out.sort_values(['size', 'last'], ascending=[False, False]).head(limit).reset_index(drop=True)


# --- Every other kind of filing, across the whole market (owner, 21 Oct: "one can not see 5000 company
# pages to find other details"). Each builder returns events with the same fields; `today()` merges them
# with the insider buys and sales into the two lists, one row per company, one size measure (% of the
# company), the company led by its largest event and every kind shown as a chip.
EVENT_COLS = ['isin', 'company', 'nse_symbol', 'list', 'kind', 'pct_of_company', 'sentence', 'value', 'last',
              'avg_price', 'trade_to', 'decision_makers', 'kv3_label', 'kv3']   # kv3: an optional third number the row shows
BIG_STAKE = 5.0          # SAST Reg 29(1): crossing 5%
BIG_CHANGE = 2.0         # SAST Reg 29(2): a change of 2% or more
FUND_NET_PCT = 0.25      # funds' net bulk/block buying or selling over the period, % of the company
ISSUE_PREMIUM = 0.0      # promoters paying at or above today's price
BUYBACK_PREMIUM = 10.0   # tender offer at least 10% above today's price
MEASURED_BY.update({'Fund buying': 'fund_deal_buy'})
HOLDER_MIN_PTS = 1.0        # a mutual-fund or foreign-investor holding that moved this many points of the company in the latest quarter ...
HOLDER_MIN_VALUE = 10e7     # ... worth Rs 10 crore or more at today's market cap (owner, 23 Oct: down from Rs 100 crore)
HOLDER_MAX_AGE = 120        # days from the quarter's end: an older quarter is not "the latest" any more
HOLDER_MIN_DAYS = 30        # shown for a 30 or 90 day period; the snapshot has the quarter, not the day it was filed


def insider_breadth(t: pd.DataFrame | None, ref: pd.Timestamp, days: int) -> dict | None:
    """Whole-market insider buying against selling (owner, 23 Oct): over the period and the period before it, the rupees of
    decision-makers' open-market buys (token buys out) and sales, and the companies behind each. `t` is the eligible insider
    table. buy_share is buying's share of the rupees traded; None for the earlier period when the data does not reach back."""
    if t is None or t.empty or 'seen' not in t:
        return None
    x = t[t['person_role'].isin(signals.DECISION_ROLES) & t['isin'].notna() & t['seen'].notna() & (t['seen'] <= ref + pd.Timedelta(days=1))]
    buy = x[x['side'].eq('BUY') & ~x['is_token'].astype('boolean').fillna(False)] if 'is_token' in x else x[x['side'].eq('BUY')]
    sell = x[x['side'].eq('SELL')]

    def one(lo, hi):
        b, s = buy[(buy['seen'] > lo) & (buy['seen'] <= hi)], sell[(sell['seen'] > lo) & (sell['seen'] <= hi)]
        bv, sv = float(pd.to_numeric(b['value'], errors='coerce').sum()), float(pd.to_numeric(s['value'], errors='coerce').sum())
        return {'buy_value': bv, 'sell_value': sv, 'buy_companies': int(b['isin'].nunique()), 'sell_companies': int(s['isin'].nunique()),
                'buy_share': bv / (bv + sv) * 100 if bv + sv > 0 else None}
    d = pd.Timedelta(days=days)
    now = one(ref - d, ref + pd.Timedelta(days=1))
    first = x['seen'].min() if len(x) else None
    before = one(ref - 2 * d, ref - d) if first is not None and first <= ref - 2 * d + pd.Timedelta(days=1) else None
    return {**now, 'before': before}


def _ev(rows) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=EVENT_COLS)


def _filings(n: int) -> str:
    return f'{n} filing' + ('' if n == 1 else 's')


def _sums_by(keys: pd.Series, *cols: pd.Series) -> list[pd.Series]:
    """Per key (sorted, as groupby), each column summed over the key's rows in their order, by the same
    sum a Series slice uses: groupby's own sum adds in another order and can differ in the last bit,
    and a sum on a threshold or a shown figure must not move. Keys must have no blanks."""
    codes, uniq = pd.factorize(keys, sort=True)
    order = np.argsort(codes, kind='stable')
    cut = np.flatnonzero(np.diff(codes[order])) + 1
    spans = list(zip(np.r_[0, cut], np.r_[cut, len(order)]))
    out = []
    for c in cols:
        a = c.array.take(order)
        out.append(pd.Series([a[s:e].sum() for s, e in spans] if len(order) else [], index=pd.Index(uniq, name=keys.name),
                             dtype=object).infer_objects())
    return out


def _in_window(when: pd.Series, ref: pd.Timestamp, days: int) -> pd.Series:
    return (when <= ref + pd.Timedelta(days=1)) & (when > ref - pd.Timedelta(days=days))


def _own_kv3(change, sign: str) -> dict:
    """The row's third number for an insider trade: the change in the insider's own stake (a dash is no number)."""
    if change is None or pd.isna(change) or change <= 0:
        return {}
    return {'kv3_label': 'Own stake', 'kv3': f'{sign}{change:,.1f}%' if change < 1000 else f'{sign}1,000%+'}


def insider_events(t, ref, sh=None, summary=None, days: int = WINDOW, marks: tuple[set, set] | None = None) -> pd.DataFrame:
    """Insider buys (Worth a look) and promoter sales (Watch out), from the two lists above."""
    rows = []
    look = worth_a_look(t, ref, sh, summary, limit=10_000, days=days, marks=marks)
    for r in look.to_dict('records') if not look.empty else []:
        for k in r['kinds']:
            rows.append({'isin': r['isin'], 'company': r['company'], 'nse_symbol': r['nse_symbol'], 'list': 'look',
                         'kind': k, 'pct_of_company': r['pct_of_company'], 'sentence': r['sentence'], 'value': r['value'],
                         'last': r['last'], 'avg_price': r['avg_price'], 'trade_to': r['trade_to'],
                         'decision_makers': r['decision_makers'], **_own_kv3(r.get('own_change'), '+')})
    warn = watch_out(t, ref, sh, limit=10_000, days=days)
    for r in warn.to_dict('records') if not warn.empty else []:
        if r['kind'] in ('Promoter selling', 'Director or KMP selling'):
            rows.append({'isin': r['isin'], 'company': r['company'], 'nse_symbol': r['nse_symbol'], 'list': 'warn',
                         'kind': r['kind'], 'pct_of_company': r['size'], 'sentence': r['sentence'], 'value': r['value'],
                         'last': r['last'], 'avg_price': r['avg_price'], 'trade_to': r['trade_to'],
                         'decision_makers': r['decision_makers'], **_own_kv3(r.get('own_change'), '−')})
    return _ev(rows)


# Reg 31's lender field as filed: blank, 'N.A.', '-' or 'Nil' names nobody.
LENDER_BLANK = re.compile(r'^\s*(?:n\.?\s*a\.?|nil|none|not applicable|-+)?\s*$', re.I)
_REG31_TYPE = {'Pledge created': 'Creation', 'Pledge released': 'Release', 'Pledge invoked': 'Invocation'}
_REG31_NOT_PLEDGE = {'Non disposal undertaking': 'a non-disposal undertaking', 'Others': 'an encumbrance other than a pledge'}


def _reg31(enc: pd.DataFrame | None, symbol, kind: str, ref: pd.Timestamp, days: int) -> str:
    """What the company's SAST Reg 31 disclosures of the same period and type add to a PIT pledge row: the
    lender as filed (the largest event's first; the field is free text, so it is shown as written, cut at 80
    characters) and the encumbrance when it is not a pledge. Empty when Reg 31 has no such event: the row's
    figures always come from the PIT filings, this only names who holds the shares."""
    if enc is None or enc.empty or not symbol or kind not in _REG31_TYPE or not {'symbol', 'event_type'} <= set(enc.columns):
        return ''
    e = enc[enc['symbol'].astype(str).str.upper().eq(str(symbol).upper()) & enc['event_type'].eq(_REG31_TYPE[kind])]
    e = e[_in_window(pd.to_datetime(e['broadcast_date'], errors='coerce'), ref, days)]
    if e.empty:
        return ''
    e = e.assign(_s=pd.to_numeric(e['shares'], errors='coerce')).sort_values('_s', ascending=False, na_position='last')
    named = [x for x in dict.fromkeys(' '.join(str(v).split()) for v in e['lender'].dropna()) if not LENDER_BLANK.match(x)]
    out = ''
    if named:
        first = named[0] if len(named[0]) <= 80 else named[0][:79].rstrip(' ,;') + '…'
        more = f' and {len(named) - 1} more' if len(named) > 1 else ''
        out += f'; lender as filed (Reg 31): {first}{more}'
    other = [_REG31_NOT_PLEDGE[t] for t in dict.fromkeys(e['encumbrance_type'].dropna().astype(str)) if t in _REG31_NOT_PLEDGE]
    if other:
        out += f'; Reg 31 calls it {" and ".join(other)}'
    return out


def _as_of(q: pd.Timestamp) -> str:
    """'at Sep 2026' for a quarter's shareholding pattern; 'in the filing of 31 Oct 2026' for one filed off the quarter
    (after a change in capital), whose date is the filing's own (real data, 12 Nov: Pakka read 'at Oct 2026')."""
    quarter_end = q.month in (3, 6, 9, 12) and q.is_month_end
    return f'at {q:%b %Y}' if quarter_end else f'in the filing of {q:%d %b %Y}'


def pledge_events(trades: pd.DataFrame, ref: pd.Timestamp, sh=None, days: int = WINDOW, enc=None) -> pd.DataFrame:
    """Promoters pledging (Watch out) or releasing a pledge (Worth a look). From the PIT filings of the
    period, net per company: shares released and pledged again (a renewal, a change of lender) are no new
    pledge (Aequs, Sep-Oct 2026: 10.05 crore shares pledged, released, pledged again). And from a
    shareholding XBRL made public in the period whose pledge moved 5+ points of promoter shares from the
    quarter before, both quarters parsed. Size: shares over total shares. `enc`, the SAST Reg 31 table,
    names the lender on the PIT rows (`_reg31`)."""
    rows = []
    total = _shares_out(sh)
    if trades is not None and not trades.empty and 'kind' in trades:
        t = trades[trades['is_primary'].astype('boolean').fillna(False) & ~trades['needs_review'].astype('boolean').fillna(False)
                   & trades['person_role'].isin(signals.PROMOTER_ROLES)
                   & trades['kind'].isin(['pledge_create', 'pledge_revoke'])].copy()
        t['seen'] = pd.to_datetime(t['broadcast_date'], errors='coerce')
        t = t[_in_window(t['seen'], ref, days)].dropna(subset=['isin'])
        t['q'] = pd.to_numeric(t['quantity'], errors='coerce') * t['kind'].map({'pledge_create': 1, 'pledge_revoke': -1})
        # Nobody pledges more than they hold: a release filed without its shares (NSE, before 22 Oct) would
        # otherwise leave the pledges around it summed (Aequs, 08 Oct).
        held = pd.concat([pd.to_numeric(t[c], errors='coerce') if c in t else pd.Series(float('nan'), index=t.index)
                          for c in ('holding_before', 'holding_after')], axis=1).max(axis=1)
        t = t.assign(_held=held, _who=t['person_id'] if 'person_id' in t else t.index.astype(str))
        per = t.groupby(['isin', '_who']).agg(q=('q', 'sum'), held=('_held', 'max')).reset_index()
        per['q'] = per['q'].clip(lower=-per['held'], upper=per['held']).where(per['held'].notna(), per['q'])
        capped = per.groupby('isin')['q'].sum()
        for isin, g in t.groupby('isin'):
            net = capped.get(isin, 0.0)
            pct = abs(net) / total[isin] * 100 if total.get(isin) else None
            if pct is None or pct < MIN_PCT:
                continue
            made, freed = int((g['kind'] == 'pledge_create').sum()), int((g['kind'] == 'pledge_revoke').sum())
            how = f' ({made} pledged, {freed} released)' if made and freed else f' ({_filings(len(g))})'
            kind = 'Pledge created' if net > 0 else 'Pledge released'
            rows.append({'isin': isin, 'company': g['company'].iloc[-1], 'nse_symbol': g['nse_symbol'].iloc[-1],
                         'list': 'warn' if net > 0 else 'look', 'kind': kind,
                         'pct_of_company': pct,
                         'sentence': f'Promoters {"pledged" if net > 0 else "released"} a net {pct:.2f}% of the company{how}'
                                     + _reg31(enc, g['nse_symbol'].iloc[-1], kind, ref, days),
                         'value': None, 'last': g['seen'].max()})
        # A lender invoking a pledge takes the shares (and usually sells them): a forced sale, the warning a
        # pledge stands for. Left out of Today before 22 Oct (Sigachi, RPS Industries, 1,15,03,000 shares, Jan 2026;
        # Vishnu Prakash R Punglia, three promoters, Jun 2026).
        inv = trades[trades['is_primary'].astype('boolean').fillna(False) & ~trades['needs_review'].astype('boolean').fillna(False)
                     & trades['person_role'].isin(signals.PROMOTER_ROLES) & trades['kind'].eq('pledge_invoke')].copy()
        inv['seen'] = pd.to_datetime(inv['broadcast_date'], errors='coerce')
        inv = inv[_in_window(inv['seen'], ref, days)].dropna(subset=['isin'])
        for isin, g in inv.groupby('isin'):
            q = pd.to_numeric(g['quantity'], errors='coerce').sum()
            pct = q / total[isin] * 100 if total.get(isin) else None
            if pct is None or pct < MIN_PCT:
                continue
            rows.append({'isin': isin, 'company': g['company'].iloc[-1], 'nse_symbol': g['nse_symbol'].iloc[-1],
                         'list': 'warn', 'kind': 'Pledge invoked', 'pct_of_company': pct,
                         'sentence': f'Lenders invoked pledged promoter shares: {pct:.2f}% of the company ({_filings(len(g))})'
                                     + _reg31(enc, g['nse_symbol'].iloc[-1], 'Pledge invoked', ref, days),
                         'value': None, 'last': g['seen'].max()})
    if sh is not None and not sh.empty and {'promoter_pledged_shares', 'total_shares', 'promoter_pledge_pct'} <= set(sh.columns):
        filed = sh['submission_date'] if 'submission_date' in sh else sh['quarter_end']
        read = [c for c in ('isin', 'symbol', 'company', 'quarter_end', 'xbrl_status', 'shareholding_stale') if c in sh]
        s = sh[read].assign(q=pd.to_datetime(sh['quarter_end'], errors='coerce'), filed=pd.to_datetime(filed, errors='coerce'),
                      pl=pd.to_numeric(sh['promoter_pledge_pct'], errors='coerce'),
                      ps=pd.to_numeric(sh['promoter_pledged_shares'], errors='coerce'),
                      ts=pd.to_numeric(sh['total_shares'], errors='coerce')).dropna(subset=['isin'])
        if 'xbrl_status' in s:
            s = s[s['xbrl_status'].fillna('ok') == 'ok']
        if 'shareholding_stale' in s:
            s = s[~s['shareholding_stale'].astype('boolean').fillna(False)]
        s = s.dropna(subset=['pl']).sort_values('q').drop_duplicates(['isin', 'q'], keep='last')
        two = s.groupby('isin').tail(2)
        prev = two.groupby('isin').head(1).set_index('isin')
        last = two.groupby('isin').tail(1).set_index('isin')
        last = last[last.index.isin(prev.index) & (last['q'] != prev['q'].reindex(last.index))]
        prev = prev.reindex(last.index)
        last = last.assign(when=last['filed'].fillna(last['q']), move=last['pl'] - prev['pl'])
        last = last[last['move'].abs().ge(PLEDGE_RISE_PTS) & last['ts'].gt(0) & _in_window(last['when'], ref, days)]
        for isin, b in last.iterrows():
            a = prev.loc[isin]
            move, when = b['move'], b['when']
            pct = abs(b['ps'] - a['ps']) / b['ts'] * 100 if pd.notna(b['ps']) and pd.notna(a['ps']) else 0.0
            rows.append({'isin': isin, 'company': b.get('company') or b.get('symbol'), 'nse_symbol': b.get('symbol'),
                         'list': 'warn' if move > 0 else 'look', 'kind': 'Pledge rising' if move > 0 else 'Pledge released',
                         'pct_of_company': pct,
                         # The earlier quarter by its date (12 Nov): the two latest filed quarters can be a year apart
                         # when quarters are missing, and "0.0% a quarter earlier" then read as a fresh pledge.
                         'sentence': f'Promoters pledged {b["pl"]:.1f}% of their shares {_as_of(b["q"])}, '
                                     f'{"up" if move > 0 else "down"} from {a["pl"]:.1f}% {_as_of(a["q"])}'
                                     + ('' if (b['q'] - a['q']).days <= 100 else ' (the quarters between not in the data)'),
                         'value': None, 'last': when})
    return _ev(rows)


# The lender/trustee name pattern and the encumbrance mode live with the SAST hold-back rule (insiders_clean/sast.py,
# 19 Nov 2026); kept importable from here for the pages and scripts that read them.
_MARKET_MODES = {'', 'open market', 'market'}
_OTHER = {'others', 'other'}
_ACRONYMS = {'ipo': 'IPO', 'fpo': 'FPO', 'ofs': 'OFS', 'qip': 'QIP', 'esop': 'ESOP', 'esops': 'ESOPs', 'sast': 'SAST'}


def stake_events(sast: pd.DataFrame | None, ref: pd.Timestamp, days: int = WINDOW) -> pd.DataFrame:
    """Big investors (not promoters) crossing 5% or adding 2%+ (Worth a look), or selling 2%+ or falling
    below 5% (Watch out), from SAST Reg 29 disclosures; lenders' trustees and agents holding shares as
    security left out (SECURITY_HOLDER), a filing seen on both exchanges counted once. Size: the % of the
    company they bought or sold."""
    if sast is None or sast.empty or 'isin' not in sast:
        return _ev([])
    mode = sast['mode'].fillna('').astype(str) if 'mode' in sast else pd.Series('', index=sast.index)
    s = sast[~sast['is_promoter'].astype('boolean').fillna(False)
             & ~sast['acquirer_name'].fillna('').astype(str).str.contains(SECURITY_HOLDER)
             & ~mode.str.contains(ENCUMBRANCE_MODE)
             & (sast['held_back_reason'].isna() if 'held_back_reason' in sast else True)].copy()
    when = pd.to_datetime(s['broadcast_date'], errors='coerce') if 'broadcast_date' in s else pd.Series(pd.NaT, index=s.index)
    if 'transaction_date' in s:
        when = when.fillna(pd.to_datetime(s['transaction_date'], errors='coerce'))
    s['when'] = when
    s = s[_in_window(s['when'], ref, days)].dropna(subset=['isin'])
    same = [c for c in ('isin', 'acquirer_name', 'pct_acquired', 'pct_sold', 'post_stake_pct') if c in s]
    s = s.sort_values('when').drop_duplicates(same, keep='last')
    rows = []
    for r in s.to_dict('records'):
        bought = pd.to_numeric(r.get('pct_acquired'), errors='coerce')
        sold = pd.to_numeric(r.get('pct_sold'), errors='coerce')
        after = pd.to_numeric(r.get('post_stake_pct'), errors='coerce')
        name = str(r.get('acquirer_name') or 'An investor')
        holds = f', now holds {after:.2f}%' if pd.notna(after) else ''
        # Filed as warrants, voting rights or 'Others': a stake, but not shares bought or sold (audit 22 Oct:
        # Craft Emerging's 5.79% of Jindal Supreme is voting rights).
        kind = r.get('instrument')
        via = ''
        if isinstance(kind, str) and kind.lower() != 'equity shares':
            k = kind.strip().lower()
            via = (' (filed as other than shares)' if k in _OTHER else f' (filed as {k})' if 'other than' in k
                   else f' (filed as {k}, not shares)')
        # Off the market (a preferential allotment, an off-market transfer, an open offer): said, and not 'bought'
        # as if on the market (audit 22 Oct: Cubical Financial's 21.42% to Amit Kumar Saraogi was an allotment).
        # A mode of 'Others' says nothing more ("(filed as others, not shares) (others)" on Today, 23 Oct).
        how = str(r.get('mode') or '').strip()
        if how.lower() not in _MARKET_MODES | _OTHER:
            via += f' ({" ".join(_ACRONYMS.get(w, w) for w in how.lower().split())})'
        base = {'isin': r['isin'], 'company': r.get('company') or r.get('symbol'), 'nse_symbol': r.get('symbol'),
                'value': None, 'last': r['when']}
        if pd.notna(bought) and bought > 0 and (bought >= BIG_CHANGE or (pd.notna(after) and after >= BIG_STAKE > after - bought)):
            rows.append({**base, 'list': 'look', 'kind': 'Big investor in', 'pct_of_company': float(bought),
                         'sentence': f'{name} {"took" if via else "bought"} {bought:.2f}% of the company{via}{holds}'})
        elif pd.notna(sold) and sold > 0 and (sold >= BIG_CHANGE or (pd.notna(after) and after < BIG_STAKE <= after + sold)):
            rows.append({**base, 'list': 'warn', 'kind': 'Big investor out', 'pct_of_company': float(sold),
                         'sentence': f'{name} {"gave up" if via else "sold"} {sold:.2f}% of the company{via}{holds}'})
    return _ev(rows)


def fund_events(deals: pd.DataFrame | None, trades: pd.DataFrame | None, ref: pd.Timestamp, days: int = WINDOW,
                sh: pd.DataFrame | None = None) -> pd.DataFrame:
    """Funds' net buying (Worth a look) or selling (Watch out) in bulk/block deals over `days`: institutional
    client types only (insiders_clean/participants.py), market makers out, a deal that is an insider's own
    filed trade left to the insider lists. Size: net % of the company."""
    if deals is None or deals.empty or 'client_type' not in deals:
        return _ev([])
    promoter = (deals['client_is_promoter'].astype('boolean').fillna(False) if 'client_is_promoter' in deals
                else pd.Series(False, index=deals.index))
    # A promoter's own deal is never a fund's, however foreign its name looks (Fosun Pharma Industrial Pte for
    # Gland Pharma, audit 22 Oct); it is read under the promoters (promoter_deal_events).
    d = deals[deals['is_primary'].astype('boolean').fillna(False) & ~deals['client_is_market_maker'].astype('boolean').fillna(False)
              & deals['client_type'].isin(signals.FUND_TYPES) & ~promoter].copy()
    d['date'] = pd.to_datetime(d['date'], errors='coerce')
    d = d[(d['date'] <= ref) & (d['date'] > ref - pd.Timedelta(days=days))].dropna(subset=['isin'])
    if trades is not None and not trades.empty and len(d):
        d = d[~signals.deals_also_filed(d, trades)]
    if d.empty:
        return _ev([])
    sign = d['side'].map({'BUY': 1, 'SELL': -1})
    # % of the company as every other kind: shares over total shares, value over market cap only where the
    # shareholding XBRL gives no total (audit 22 Oct).
    total = d['isin'].map(_shares_out(sh))
    by_shares = (pd.to_numeric(d['quantity'], errors='coerce') / total * 100 if 'quantity' in d
                 else pd.Series(float('nan'), index=d.index))
    d = d.assign(net_pct=by_shares.where(total.gt(0), pd.to_numeric(d['pct_of_mcap'], errors='coerce')) * sign,
                 net_val=pd.to_numeric(d['value'], errors='coerce') * sign)
    # Per company without a loop of pandas calls per company (12 of Today's 17 s, 22 Oct).
    nets, vals = _sums_by(d['isin'], d['net_pct'], d['net_val'])
    lasts = d.groupby('isin')['date'].max()
    nets = nets[nets.abs() >= FUND_NET_PCT]
    if nets.empty:
        return _ev([])
    tail = d.drop_duplicates('isin', keep='last').set_index('isin')   # each company's last row, blanks kept
    win = d['isin'].map(nets.gt(0).map({True: 'BUY', False: 'SELL'}))
    named = d[d['side'].eq(win)].drop_duplicates(['isin', 'client_name'])
    names = named.groupby('isin')['client_name'].agg(list)
    rows = []
    for isin, net in nets.items():
        who = names.get(isin, [])
        lead = (who[0] + (f' and {len(who) - 1} more' if len(who) > 1 else '')) if who else 'Funds'
        verb = 'bought' if net > 0 else 'sold'
        rows.append({'isin': isin, 'company': tail.at[isin, 'company'], 'nse_symbol': tail.at[isin, 'nse_symbol'],
                     'list': 'look' if net > 0 else 'warn', 'kind': 'Fund buying' if net > 0 else 'Funds selling',
                     'pct_of_company': abs(net),
                     'sentence': f'{lead} {verb} a net {abs(net):.2f}% of the company in bulk/block deals',
                     'value': abs(vals[isin]), 'last': lasts[isin]})
    return _ev(rows)


def holder_events(snap: pd.DataFrame | None, ref: pd.Timestamp, days: int = WINDOW) -> pd.DataFrame:
    """Funds' and foreign investors' quarterly change (owner, 23 Oct): the share of the company held by mutual funds, or by
    foreign portfolio investors, moved HOLDER_MIN_PTS points or more since the quarter before, in the latest quarter filed
    (within HOLDER_MAX_AGE days of `ref`), and that is HOLDER_MIN_VALUE or more at today's market cap. From the company
    snapshot (insiders_clean/snapshot.py): the latest figure, the change from the quarter before (blank when the two
    quarters are more than 120 days apart) and the quarter. A quarterly shareholding filing, not a trade: the quarter's own
    date is the event's date, and the period buttons under 30 days leave it out. Size: points of the company."""
    if snap is None or snap.empty or days < HOLDER_MIN_DAYS or 'market_cap' not in snap:
        return _ev([])
    rows = []
    for col, who in (('mf', 'Mutual funds'), ('fpi', 'Foreign investors')):
        need = {col, f'{col}_change_pts', f'{col}_quarter'}
        if not need <= set(snap.columns):
            continue
        x = snap.assign(_chg=pd.to_numeric(snap[f'{col}_change_pts'], errors='coerce'),
                        _now=pd.to_numeric(snap[col], errors='coerce'),
                        _q=pd.to_datetime(snap[f'{col}_quarter'], errors='coerce'),
                        _cap=pd.to_numeric(snap['market_cap'], errors='coerce'))
        x = x[x['_chg'].abs().ge(HOLDER_MIN_PTS) & x['_q'].notna() & (ref - x['_q']).dt.days.between(0, HOLDER_MAX_AGE)
              & (x['_chg'].abs() / 100 * x['_cap']).ge(HOLDER_MIN_VALUE) & x['isin'].notna()]
        for r in x.to_dict('records'):
            up = r['_chg'] > 0
            was = r['_now'] - r['_chg']
            rows.append({'isin': r['isin'], 'company': r.get('company'), 'nse_symbol': r.get('symbol'),
                         'list': 'look' if up else 'warn', 'kind': f'{who} {"adding" if up else "trimming"}',
                         'pct_of_company': abs(r['_chg']),
                         'sentence': f'{who} {"raised" if up else "cut"} their share of the company from {was:.2f}% to '
                                     f'{r["_now"]:.2f}% in the quarter to {r["_q"]:%d %b %Y}',
                         'value': None, 'last': r['_q']})
    return _ev(rows)


PROMOTER_DEAL_BUY, PROMOTER_DEAL_SELL = 'Promoter deal, no filing', 'Promoter deal sale, no filing'


def promoter_deal_events(deals: pd.DataFrame | None, trades: pd.DataFrame | None, ref: pd.Timestamp, days: int = WINDOW,
                         sh: pd.DataFrame | None = None) -> pd.DataFrame:
    """Promoters selling (or buying) in bulk/block deals in a company with no promoter market trade filed under
    PIT in the period: the deal is then the only record Today has of it. Gland Pharma, 04 Sep 2026: Fosun Pharma
    Industrial Pte sold 1,74,02,500 shares (10.56%) on BSE; no PIT filing of it is in the data (audit 22 Oct).
    Size: shares over total shares."""
    if deals is None or deals.empty or 'client_is_promoter' not in deals:
        return _ev([])
    d = deals[deals['is_primary'].astype('boolean').fillna(False) & deals['client_is_promoter'].astype('boolean').fillna(False)].copy()
    d['date'] = pd.to_datetime(d['date'], errors='coerce')
    d = d[(d['date'] <= ref) & (d['date'] > ref - pd.Timedelta(days=days))].dropna(subset=['isin'])
    if d.empty:
        return _ev([])
    if trades is not None and not trades.empty:
        t = trades[trades['person_role'].isin(signals.PROMOTER_ROLES) & trades['is_market'].astype('boolean').fillna(False)]
        seen = pd.to_datetime(t['broadcast_date'], errors='coerce')
        filed = set(t.loc[(seen <= ref + pd.Timedelta(days=1)) & (seen > ref - pd.Timedelta(days=days)), 'isin'].dropna())
        d = d[~d['isin'].isin(filed)]
    total = _shares_out(sh)
    rows = []
    for isin, g in d.groupby('isin'):
        if not total.get(isin):
            continue
        net = (pd.to_numeric(g['quantity'], errors='coerce') * g['side'].map({'BUY': 1, 'SELL': -1})).sum()
        pct = abs(net) / total[isin] * 100
        if pct < MIN_PCT:
            continue
        who = list(dict.fromkeys(g.loc[g['side'].eq('BUY' if net > 0 else 'SELL'), 'client_name'].astype(str)))
        lead = (who[0] + (f' and {len(who) - 1} more' if len(who) > 1 else '')) if who else 'Promoters'
        rows.append({'isin': isin, 'company': g['company'].iloc[-1], 'nse_symbol': g['nse_symbol'].iloc[-1],
                     # Its own kind (12 Nov): "Promoter buying" carries the read measured on insider (PIT) filings, and a
                     # deal with no filing behind it can be a transfer inside the promoter group (PRODUCT.md excludes those).
                     'list': 'look' if net > 0 else 'warn', 'kind': PROMOTER_DEAL_BUY if net > 0 else PROMOTER_DEAL_SELL,
                     'pct_of_company': pct,
                     'sentence': f'{lead} (promoter) {"bought" if net > 0 else "sold"} {pct:.2f}% of the company in '
                                 f'bulk/block deals; no insider filing of it in the data',
                     'value': abs(pd.to_numeric(g['signed_value'], errors='coerce').sum()), 'last': g['date'].max()})
    return _ev(rows)


def _promoter_part(allottees: pd.DataFrame | None, r: dict) -> tuple[float, int, int] | None:
    """(share of the issue's named securities going to promoter-group members, members, allottees named) for
    a mixed issue, from its approval's allottee list (`in_promoter_group`, promoter_group.mark_allottee_promoters);
    None when the list or the match is not there."""
    if allottees is None or allottees.empty or 'in_promoter_group' not in allottees:
        return None
    ids = {str(x) for x in (r.get('app_id'), r.get('linked_app_id')) if isinstance(x, str) or pd.notna(x)}
    a = allottees[allottees['app_id'].astype(str).isin(ids)]
    n = pd.to_numeric(a['securities'], errors='coerce')
    if a.empty or not n.gt(0).any():
        return None
    mine = a['in_promoter_group'].astype('boolean').fillna(False).to_numpy(dtype=bool)
    return float(n[mine].sum() / n.sum()), int(mine.sum()), int(len(a))


def issue_events(issues: pd.DataFrame | None, ref: pd.Timestamp, sh=None, days: int = WINDOW,
                 allottees: pd.DataFrame | None = None) -> pd.DataFrame:
    """Preferential shares or warrants to promoters at or above today's price (Worth a look: promoters pay
    up) or below it (Watch out: cheap shares to themselves). `issues` is screens.ctx.issue_rows output, whose
    `vs_market` puts the offer on today's split basis against today's close. Size: shares allotted (or
    proposed) over total shares; for an issue to promoters and others, the part going to the promoter group
    by the named allottees (`allottees`, the preferential_allottees table), and none when no named allottee is
    in it."""
    if issues is None or issues.empty or 'vs_market' not in issues or 'allottee_category' not in issues:
        return _ev([])
    total = _shares_out(sh)
    s = issues[issues['allottee_category'].isin(['PROMOTER', 'MIXED'])].copy()
    s['when'] = pd.to_datetime(s['posted_on'], errors='coerce')
    s = s[_in_window(s['when'], ref, days)]
    rows = []
    for r in s.to_dict('records'):
        vs = pd.to_numeric(r.get('vs_market'), errors='coerce')
        isin = r.get('isin')
        if pd.isna(vs) or not isinstance(isin, str):
            continue
        n = pd.to_numeric(r.get('shares_allotted'), errors='coerce')
        if pd.isna(n):
            n = pd.to_numeric(r.get('securities_proposed'), errors='coerce')
        pct = float(n / total[isin] * 100) if pd.notna(n) and total.get(isin) else 0.0
        what = 'warrants' if 'warrant' in str(r.get('instruments') or '').lower() else 'shares'
        who = 'promoters' if r.get('allottee_category') == 'PROMOTER' else 'promoters and others'
        part = _promoter_part(allottees, r) if r.get('allottee_category') == 'MIXED' else None
        if part is not None:
            share, members, named = part
            if members == 0:
                continue   # no named allottee is in the promoter group: not shares to promoters
            pct *= share
            who = f'promoters and others ({members} of {named} named allottees in the promoter group)'
        up = vs >= ISSUE_PREMIUM
        where = 'above' if up else 'below'
        size = f', {pct:.2f}% of the company' if pct else ''
        stage = str(r.get('status') or '').lower()
        rows.append({'isin': isin, 'company': r.get('company') or r.get('symbol'), 'nse_symbol': r.get('symbol'),
                     'list': 'look' if up else 'warn', 'kind': 'Promoters pay up' if up else 'Cheap shares to promoters',
                     'pct_of_company': pct,
                     'sentence': f'Preferential {what} to {who} at {abs(vs):.1f}% {where} the price now{size} ({stage})',
                     'value': pd.to_numeric(r.get('amount'), errors='coerce'), 'last': r['when']})
    return _ev(rows)


def buyback_events(bb: pd.DataFrame | None, ref: pd.Timestamp, sh=None, days: int = WINDOW) -> pd.DataFrame:
    """Tender buybacks priced 10%+ above today's price that opened in the window or are still to open
    (Worth a look). `bb` is screens.buybacks.rows output. Size: shares sought over total shares."""
    if bb is None or bb.empty or 'vs_market' not in bb:
        return _ev([])
    total = _shares_out(sh)
    b = bb[(bb['route'] == 'tender') & (pd.to_numeric(bb['vs_market'], errors='coerce') >= BUYBACK_PREMIUM)].copy()
    b['when'] = pd.to_datetime(b['offer_open'], errors='coerce').fillna(pd.to_datetime(b['record_date'], errors='coerce'))
    b = b[b['when'] > ref - pd.Timedelta(days=days)]
    rows = []
    for r in b.to_dict('records'):
        isin = r.get('isin')
        n = pd.to_numeric(r.get('shares_sought'), errors='coerce')
        pct = float(n / total[isin] * 100) if isinstance(isin, str) and pd.notna(n) and total.get(isin) else 0.0
        size = f', {pct:.2f}% of the shares' if pct else ''
        va = pd.to_numeric(r.get('vs_announce'), errors='coerce')
        then = f' ({va:+.0f}% against the close before the board meeting)' if pd.notna(va) else ''
        rows.append({'isin': isin, 'company': r.get('company') or r.get('symbol'), 'nse_symbol': r.get('symbol'), 'list': 'look',
                     'kind': 'Buyback at a premium', 'pct_of_company': pct,
                     'sentence': f'Tender buyback at {r["vs_market"]:.0f}% above the price now{then}{size}',
                     'value': pd.to_numeric(r.get('offer_value'), errors='coerce'), 'last': r['when']})
    return _ev(rows)


def _dilution(shares, total) -> float | None:
    """New shares as % of the shares outstanding (the shareholding table's total), only when the count passes the
    check: the QIP filing's own listed-shares field sometimes holds the company's total, so it is never the base."""
    if shares is None or total is None or not (shares > 0) or not (total > 0) or shares >= total * DILUTION_MAX_SHARE:
        return None
    return float(shares / total * 100)


def _rs_cr(v) -> str:
    return f'₹{v / 1e7:,.0f} Cr' if v >= 1e7 else f'₹{v / 1e5:,.1f} L'


def raise_events(pref: pd.DataFrame | None, qip: pd.DataFrame | None, rights: pd.DataFrame | None, ref: pd.Timestamp,
                 sh=None, days: int = WINDOW, named: dict | None = None) -> pd.DataFrame:
    """Capital raised in the period (owner, 23 Oct): QIPs, preferential issues to non-promoters or to promoters and
    others, and rights issues, allotted or listed (an approval is not a raise). A neutral group: shares issued are
    dilution, not a verdict. Shown at Rs 100 Cr and up, or 2% and up of the shares outstanding (the shareholding
    table's total, only when new shares are under half of it); a raise with neither a usable amount nor a usable
    dilution is left out. `named` maps app_id -> True where the filing names a mutual fund or foreign portfolio
    investor among the allottees. Promoter issues are issue_events."""
    total = _shares_out(sh)
    named = named or {}
    rows = []
    for kind, df in (('Preferential to others', pref), ('QIP', qip), ('Rights issue', rights)):
        if df is None or df.empty or 'status' not in df:
            continue
        x = df[df['status'].eq('Allotted or listed')]
        if kind == 'Preferential to others' and 'allottee_category' in x:
            x = x[x['allottee_category'].isin(['NON_PROMOTER', 'MIXED'])]
        for r in x.to_dict('records'):
            when = pd.to_datetime(r.get('allotment_date'), errors='coerce')
            if pd.isna(when):
                when = pd.to_datetime(r.get('posted_on'), errors='coerce')
            isin = r.get('isin')
            if pd.isna(when) or not isinstance(isin, str) or not _in_window(pd.Series([when]), ref, days).iloc[0]:
                continue
            amount = pd.to_numeric(r.get('amount'), errors='coerce')
            amount = float(amount) if pd.notna(amount) and amount > 0 else None
            n = pd.to_numeric(r.get('shares_allotted'), errors='coerce')
            dil = _dilution(float(n) if pd.notna(n) else None, total.get(isin))
            if not ((amount is not None and amount >= RAISE_MIN_AMOUNT) or (dil is not None and dil >= RAISE_MIN_DILUTION)):
                continue
            price = pd.to_numeric(r.get('issue_price' if kind == 'QIP' else 'offer_price'), errors='coerce')
            vs = pd.to_numeric(r.get('vs_market'), errors='coerce')
            what = {'QIP': 'QIP', 'Preferential to others': 'Preferential issue to others', 'Rights issue': 'Rights issue'}[kind]
            count = pd.to_numeric(r.get('allottees'), errors='coerce')
            shares_txt = f'{int(n):,} shares' if pd.notna(n) else 'shares'
            if kind == 'QIP' and pd.notna(count):
                sent = f'QIP: {int(count)} institutions took {shares_txt}'
            else:
                sent = what + (f' of {shares_txt}' if pd.notna(n) else '')
            if pd.notna(price) and price > 0:
                sent += f' at ₹{price:,.2f}'
            sent += f'; {_rs_cr(amount)} raised' if amount is not None else '; amount not usable'
            sent += f', {dil:.2f}% of the company' if dil is not None else ', dilution not stated'
            if pd.notna(vs):
                sent += f', {abs(vs):.0f}% {"above" if vs >= 0 else "below"} the price now'
            if named.get(r.get('app_id')):
                sent += '; funds named among the allottees'
            rows.append({'isin': isin, 'company': r.get('company') or r.get('symbol'), 'nse_symbol': r.get('symbol'), 'list': 'look',
                         'kind': kind, 'pct_of_company': dil if dil is not None else 0.0, 'sentence': sent,
                         'value': amount, 'last': when, 'kv3_label': 'Issue vs now' if kind != 'Rights issue' else 'Rights vs now',
                         'kv3': f'{vs:+.1f}%' if pd.notna(vs) else '—'})   # a raise keeps its own third number, a dash when no price
    return _ev(rows)


# The groups each list is shown in, in this order. A company sits in the first group any of its kinds
# belongs to, led by its largest event there; its other kinds are chips and their sentences are listed.
GROUPS = {
    'look': [('Insiders buying', ['Promoter buying', 'Director or KMP buying', 'Cluster', 'Spotlight', 'Steady accumulation',
                                  PROMOTER_DEAL_BUY]),
             ('Promoters pay up', ['Promoters pay up']),
             ('Pledges released', ['Pledge released']),
             ('Big investors and funds in', ['Big investor in', 'Fund buying', 'Mutual funds adding', 'Foreign investors adding']),
             ('Buybacks at a premium', ['Buyback at a premium']),
             ('Raises', ['QIP', 'Preferential to others', 'Rights issue'])],
    'warn': [('Insiders selling', ['Promoter selling', 'Director or KMP selling', PROMOTER_DEAL_SELL]),
             ('Pledges', ['Pledge invoked', 'Pledge created', 'Pledge rising']),
             ('Cheap shares to promoters', ['Cheap shares to promoters']),
             ('Big investors and funds out', ['Big investor out', 'Funds selling', 'Mutual funds trimming', 'Foreign investors trimming'])],
}


def _group(lst: str, kinds: list) -> tuple:
    for i, (name, members) in enumerate(GROUPS[lst]):
        if set(kinds) & set(members):
            return i, name, members
    return len(GROUPS[lst]), 'Other', kinds


def _desc(v) -> tuple:
    """Sort key: largest first, a blank last (pandas' descending order with na_position='last')."""
    if pd.isna(v):
        return (1, 0)
    return (0, -v.value if isinstance(v, pd.Timestamp) else -v)


def today(events: list, summary: pd.DataFrame | None = None) -> tuple:
    """(worth a look, watch out): one row per company and list, in its group (GROUPS), led by its largest
    event in that group, every kind as a chip with its measured read; ordered by group, then % of the
    company, then the latest. Nothing is left out on its read (owner, 21 Oct): the read is a tag."""
    parts = [e for e in events if e is not None and not e.empty]
    if not parts:
        return _ev([]), _ev([])
    ev = pd.concat(parts, ignore_index=True)
    reads = _verdicts(summary)
    out = []
    for lst in ('look', 'warn'):
        x = ev[ev['list'] == lst].dropna(subset=['isin'])
        # One pass over the rows in plain Python, not a pandas sort per company (11 of Today's 14 s on a
        # full-size table, 22 Oct). The same order as before: companies by ISIN; within one, its events of
        # the group first, then the largest share of the company, then the latest, blanks last, ties as filed.
        by: dict = {}
        for rec in x.to_dict('records'):
            by.setdefault(rec['isin'], []).append(rec)
        rows = []
        for isin in sorted(by):
            g = by[isin]
            kinds = list(dict.fromkeys(r['kind'] for r in g))
            order, name, members = _group(lst, kinds)
            inside = set(members)
            g = sorted(g, key=lambda r: (r['kind'] not in inside, _desc(r['pct_of_company']), _desc(r['last'])))
            lead = dict(g[0])
            lead.update(kinds=kinds, group=name, group_order=order, reads={k: reads.get(k) or 'not_measured' for k in kinds},
                        others=[t for t in dict.fromkeys(r['sentence'] for r in g) if t != lead['sentence']])
            rows.append(lead)
        r = pd.DataFrame(rows)
        if r.empty:
            out.append(r)
            continue
        # Rupee-big rows (BIG_VALUE and up) go first in their group by value, at most MAX_LIFT of them; the rest by share
        # of the company, then the latest (owner, 23 Oct: real money is rupees as well as shares).
        value = pd.to_numeric(r['value'], errors='coerce')
        r['big'] = value.ge(BIG_VALUE).fillna(False)
        rank = value.where(r['big']).groupby(r['group']).rank(ascending=False, method='first')
        r['_lift'] = r['big'] & rank.le(MAX_LIFT)
        r['_key'] = np.where(r['_lift'], value, pd.to_numeric(r['pct_of_company'], errors='coerce'))
        out.append(r.sort_values(['group_order', '_lift', '_key', 'last'], ascending=[True, False, False, False])
                   .drop(columns=['_lift', '_key']).reset_index(drop=True))
    return out[0], out[1]


def company_view(events: list, summary: pd.DataFrame | None = None) -> tuple:
    """(for, against) on one company's page: the same builders as Today, run on that company's rows,
    every event kept (not one per company), one row per sentence with its kinds as chips and their
    measured read; largest share of the company first, then the latest."""
    parts = [e for e in events if e is not None and not e.empty]
    if not parts:
        return _ev([]), _ev([])
    ev = pd.concat(parts, ignore_index=True)
    reads = _verdicts(summary)
    out = []
    for lst in ('look', 'warn'):
        rows = []
        for _, g in ev[ev['list'] == lst].groupby('sentence', sort=False):
            r = g.iloc[0].to_dict()
            kinds = list(dict.fromkeys(g['kind']))
            r.update(kinds=kinds, reads={k: reads.get(k) or 'not_measured' for k in kinds})
            rows.append(r)
        r = pd.DataFrame(rows)
        out.append(r.sort_values(['pct_of_company', 'last'], ascending=[False, False], na_position='last').reset_index(drop=True)
                   if not r.empty else r)
    return out[0], out[1]
