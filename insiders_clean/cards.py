"""Ideas: one card per company a reader should act on this week, as buy, research or avoid, each with what happened,
why it matters, how far the evidence goes and what to check first (owner, 17 Dec 2026: "Which companies should I track?
Why? Never got such answer"; "Research and buy both as it is for personal usage"; Rs 1 lakh a stock in a 20-30 stock
basket; every company of Rs 100 Cr and up, size never a reason to rank lower and liquidity never a reason to leave one
out).

The rules are fixed in advance and versioned (CARDS_VERSION), so the nightly step can stamp each verdict into a
write-once ledger and the record can say later whether "buy" beat the index. They encode the reading done by hand for
the sample front page of 17 Dec 2026:

Buy (shown as 'Worth reading' since 26 Dec 2026: the record does not yet support the word buy): a promoter group or a director/KMP put net money in on the market in the last WINDOW days, past the decision bar
  (ideas._qualifies, netted against their own sales), and the signal kind is measured ahead of its peers (evidence.verdict
  'leaning_positive') by BUY_MIN_EDGE_TEN_YEARS points at 6 months where the ten-year test covers it, BUY_MIN_EDGE_6M
  where only our own record does, the stock is not already
  MOVED_MIN% above the insider's price, and nothing below sends it to research or avoid.
  Since 26 Dec 2026 only two kinds can be here (BUY_KINDS): a promoter's buy near the 52-week high on the day it was made public,
  and two or more decision-makers buying. Another kind that is ahead goes to research, or to also bought when it is routine.
  A company worth under BUY_MIN_MCAP, or whose size is not known, goes to research.
  A director or KMP the promoter group names, or who already holds signals.OWNER_STAKE_PCT% of the company, is read on the
  owners' record, not the salaried directors' (26 Dec 2026: Hatsun's founder, filed as Director).
Research: the same buying where one question is open (revenue falling, profit down PROFIT_FALL% or more, ASM
  surveillance, already MOVED_MIN% above the insider's price, a pledge of PLEDGE_RESEARCH% or more of promoter shares
  that is PLEDGED_COMPANY_MIN% of the company or more, a kind not measured ahead), or an investor's net deal buying of
  DEAL_MIN_PCT% of the company or more in DEAL_WINDOW days. The open question is said.
  Since 27 Dec 2026 also: a buyer who with the 90 days before is a net seller of the company, and a stock that fell FALL_PCT%
  or more within FALL_DAYS sessions in the last FALL_WITHIN.
Also bought: the same buying whose only questions are routine buying (ideas.ROUTINE_MONTHS of the 12 months before)
  or a kind ahead of its peers by less than that: listed for reference, not a reason to act.
Avoid: a director or KMP net seller of OFFICER_SELL_MIN or more (the one warning that holds in our record); a promoter
  group net seller of PROMOTER_EXIT_PCT% of the company or more by choice; GSM, ESM or IBC; insider buying under a
  pledge of PLEDGE_AVOID% or more of promoter shares that is PLEDGED_COMPANY_MIN% of the company or more; a "buy" whose
  other side is a lender's trustee or the buyer's own family (no owner changed), or who trades back and forth with one
  client (sold to it one day, bought from it another; ROUND_DAYS).
Not a signal: a promoter sale placed with several buyers, a sale by a promoter over the 75% cap (the public-shareholding
  rule forces it) and a government's stake sale. Listed apart, never a warning.

Evidence is a tag with its numbers, never the only reason; results, pledge and the 75% cap are facts from our tables.
Outside context (tariffs, a sector cycle) is not in the data: where it matters the card says what to check.
"""
from __future__ import annotations

import math
import re

import pandas as pd

from . import bse_events, context, evidence, ideas, signals, slim, track
from .sast import is_lender

# .2: evidence on the average against peers, and the ten-year test where it covers the kind. .3: BUY_KINDS; near the high on the day of the filing
# .4: 'buy' only from BUY_MIN_MCAP. 27.1: net seller with the 90 days before, back and forth with one client, a sharp fall
CARDS_VERSION = '2026-12-27.1'
WINDOW = 30                 # days of insider filings a card reads
DEAL_WINDOW = 14            # days of bulk and block deals for an investor's buying
DEAL_MIN_PCT = 1.0          # an investor's net deal buying, % of the company
SUPPLY_WINDOW = 90          # days of deals for "buying while others sell"
SUPPLY_MIN_PCT = 1.0
OFFICER_SELL_MIN = 1e7      # Rs 1 Cr: a director's or KMP's net sale worth a warning
PROMOTER_EXIT_PCT = 0.5     # % of the company sold on the market by the promoter group, by choice
PLEDGE_AVOID = 50.0         # % of promoter shares pledged ...
PLEDGED_COMPANY_MIN = 10.0  # ... and % of the company that is (under it a pledge is a check, not a verdict)
PLEDGE_RESEARCH = 20.0
NEAR_HIGH, FAR_BELOW = -0.05, -0.30     # off the 52-week high: the track record's two price cells
AT_HIGH = -0.02
BUY_MIN_EDGE_6M = 10.0      # a kind read on our own year only: 10 points or more ahead of its peers at 6 months, on average
BUY_MIN_EDGE_TEN_YEARS = 3.0  # a kind that held in both halves of ten years: 3 points at 6 months (set 26 Dec 2026, before the result)
# The only kinds that can be 'buy' (owner, 26 Dec 2026, after the ten-year result was seen; docs/LONG_TEST.md): owner and one-person buys
# held too, but made under 2% since 2022, and owner buys away from the high +0.7%.
BUY_KINDS = ('promoter_buy_near_high', 'cluster')
BUY_MIN_MCAP = 500e7        # Rs 500 Cr: a smaller company is research, not 'buy' (owner, 26 Dec 2026; docs/FRAMEWORKS.md)
MOVED_MIN = 15.0            # % the stock is already above the insider's price
PROFIT_FALL = -25.0         # % on a year ago
CAP = 75.0                  # minimum public shareholding: a promoter holds at most 75%
CAP_NEAR = 2.0              # points from the cap
LAKH = 1e5
ROUND_DAYS = 120            # days in which an owner's trades both ways against one client are read as back and forth
ROUND_SHARE = 0.5           # ... that client took this share of the owner's shares on a day each way
FALL_PCT, FALL_DAYS, FALL_WITHIN = -15.0, 5, 10   # a fall this large within 5 sessions, seen in the last 10
MAX = {'buy': 10, 'research': 15, 'avoid': 10, 'not_a_signal': 10, 'also_bought': 0}   # also bought: a collapsed table
AVOID_FLAGS = ('GSM', 'ESM', 'IBC')
RESEARCH_FLAGS = ('ASM',)
GOVERNMENT = signals.GOVERNMENT
_CORPORATE = re.compile(r'\b(limited|ltd|llp|private|pvt|trust|holdings?|investments?|ventures?|capital|enterprises?|'
                        r'industries|finance|fund|bank)\b', re.IGNORECASE)

SIGNAL_WORDS = {'promoter_buy': 'Promoter buys', 'promoter_buy_near_high': 'Promoter buys within 5% of the 52-week high',
                'promoter_buy_far_below_high': 'Promoter buys 30%+ under the 52-week high', 'officer_buy': 'Director/KMP buys',
                'cluster': 'Two or more decision-makers buying', 'spotlight': 'One person buying 0.15%+ of the company',
                'officer_sell': 'Director/KMP sales', 'promoter_sell': 'Promoter sales',
                'fund_deal_buy': 'Fund bulk/block buys in small caps', 'dom_fund_buy': 'Domestic funds\' bulk/block buys',
                'fpi_buy': 'Foreign funds\' bulk/block buys', 'person_buy': 'Individuals\' bulk/block buys',
                'company_buy': 'Companies\' bulk/block buys'}
# whose deal it is -> the kind the ten-year test measured (longtest.by_type)
DEAL_KIND = {**{k: 'dom_fund_buy' for k in signals.FUND_TYPES if k != 'fpi'}, 'fpi': 'fpi_buy', 'individual': 'person_buy', 'corporate': 'company_buy'}
_RANK = {'leaning_positive': 0, 'no_edge': 1, 'few': 2, 'not_measured': 3, 'drag': 4}
COLUMNS = ['isin', 'nse_symbol', 'company', 'verdict', 'label', 'chips', 'what', 'why', 'evidence', 'evidence_kind',
           'evidence_tag', 'signal', 'check', 'open', 'side', 'value', 'pct_of_company', 'avg_price', 'price_basis',
           'split_adjusted', 'close', 'move_since', 'lakh_shares', 'market_cap', 'bucket', 'pct_off_high', 'last_seen', 'sort',
           'cards_version']


# ---- small formatters (the site's units: ui/kit.py, which this package cannot import) ----------------------------------

def _strength(ev: dict, *then) -> tuple:
    """The order of the cards of one section: the strength of the signal first (owner, 26 Dec 2026: "signal strength is most important"):
    a kind that held before one that did not, then its average lead at 6 months, unmeasured last; `then` breaks ties."""
    return (0 if ev['kind'] == 'leaning_positive' else 1, -ev['m6'] if ev.get('m6') is not None else 99.0, *then)


def _rs(v) -> str:
    v = _f(v)
    if v is None:
        return '–'
    a = abs(v)
    return (f'₹{a / 1e7:,.0f} Cr' if a >= 1e10 else f'₹{a / 1e7:,.2f} Cr' if a >= 1e7 else f'₹{a / 1e5:.2f} L' if a >= 1e5
            else f'₹{a:,.0f}')


def _px(v) -> str:
    v = _f(v)
    return '–' if v is None else f'₹{v:,.2f}' if v < 1000 else f'₹{v:,.1f}'


def _f(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(x) or math.isinf(x) else x


def _day(v) -> str:
    t = pd.to_datetime(v, errors='coerce')
    return '' if pd.isna(t) else f'{t:%d %b}'


# ---- evidence ----------------------------------------------------------------------------------------------------------

def evidence_of(summary: pd.DataFrame | None, signal: str) -> dict:
    """{'signal', 'kind', 'tag', 'line', 'm6' (average against peers at 6 months, else 3, for ranking), 'x6' (the same, None
    without a 6-month row), 'bar' (what it must reach for a buy)}: the measured read of one signal kind in plain numbers.
    The ten-year test speaks for the kinds it covers, our own record for the rest (evidence.py)."""
    v = evidence.verdict(summary, signal)
    words = SIGNAL_WORDS.get(signal, signal)
    out = {'signal': signal, 'kind': v['kind'], 'tag': v['tag'], 'bar': BUY_MIN_EDGE_6M, 'm6': None, 'x6': None}
    ten = evidence.ten_years(summary, signal)
    if ten is not None:
        out.update(bar=BUY_MIN_EDGE_TEN_YEARS, m6=float(ten['mean']), x6=float(ten['mean']))
    elif v['kind'] != 'not_measured':
        r3, r6 = evidence._row(summary, signal, '3M'), evidence._row(summary, signal, '6M')
        out.update(m6=(r6 or r3)['mean'], x6=r6['mean'] if r6 else None)
    said = v['said'][:1].lower() + v['said'][1:]
    return {**out, 'line': f'{words}: not measured yet.' if v['kind'] == 'not_measured' else f'{words}, {v["span"]}: {said}.'}


# ---- facts by company ---------------------------------------------------------------------------------------------------

def _prices(prices: pd.DataFrame | None) -> dict:
    if prices is None or prices.empty or 'isin' not in prices:
        return {}
    return prices.drop_duplicates('isin').set_index('isin').to_dict('index')


def off_high_when_public(t: pd.DataFrame, ref: pd.Timestamp, days: int, history: pd.DataFrame) -> dict:
    """{isin: [distance from the 52-week high on each day an owner's buy of track.MIN_VALUE or more was made public]}: the day the
    ten-year test read it (track.events), not today, when the stock may have run up since. `history`: slim.price_history."""
    b = t[(t['side'] == 'BUY') & ~t['is_token'] & (t['value'] >= track.MIN_VALUE) & (t['seen'] <= ref)
          & (t['seen'] > ref - pd.Timedelta(days=days))]
    b = b[signals.is_owner(b)] if len(b) else b
    h = history[history['isin'].isin(set(b['isin']))]
    out: dict = {}
    for isin, g in h.groupby('isin', sort=False):
        c = g.assign(date=pd.to_datetime(g['date'])).set_index('date')['close'].astype(float).sort_index()
        off = c / c.rolling(250, min_periods=120).max() - 1
        seen = [_f(off.asof(d)) for d in b.loc[b['isin'].eq(isin), 'seen'].dt.normalize().unique()]
        out[isin] = [x for x in seen if x is not None]
    return out


def _holding(sh: pd.DataFrame | None) -> dict:
    s = signals.latest_shareholding(sh)
    if s.empty or 'isin' not in s:
        return {}
    s = s.dropna(subset=['isin']).drop_duplicates('isin', keep='last')
    return {i: (_f(h), _f(p)) for i, h, p in zip(s['isin'], s['promoter_holding_pct'], s['promoter_pledge_pct'])}


def _flags(trad: pd.DataFrame | None) -> dict:
    if trad is None or trad.empty or 'trade_flags' not in trad:
        return {}
    t = trad.drop_duplicates('isin')
    return {i: [str(x) for x in (list(v) if v is not None and not isinstance(v, (float, str)) else [])]
            for i, v in zip(t['isin'], t['trade_flags'])}


def _deal_net(deals: pd.DataFrame | None, t: pd.DataFrame | None, ref: pd.Timestamp, days: int, prices: pd.DataFrame | None = None) -> pd.DataFrame:
    """Net bulk/block buying per company and client over `days`, % of the company (value over market cap): primary rows,
    market makers and promoters out, a deal that is an insider's own filed trade left to the insider rows."""
    cols = ['isin', 'client_name', 'client_type', 'net_pct', 'net_value', 'price', 'last', 'company', 'nse_symbol', 'market_cap', 'sellers']
    if deals is None or deals.empty:
        return pd.DataFrame(columns=cols)
    b = lambda c: deals[c].astype('boolean').fillna(False) if c in deals else pd.Series(False, index=deals.index)  # noqa: E731
    d = deals[b('is_primary') & ~b('client_is_market_maker') & ~b('client_is_promoter')].copy()
    d['date'] = pd.to_datetime(d['date'], errors='coerce')
    d = d[(d['date'] <= ref) & (d['date'] > ref - pd.Timedelta(days=days))].dropna(subset=['isin'])
    if t is not None and not t.empty and len(d):
        d = d[~signals.deals_also_filed(d, t)]
    if d.empty:
        return pd.DataFrame(columns=cols)
    sign = d['side'].map({'BUY': 1.0, 'SELL': -1.0})
    on_today = slim.split_since(d, prices, 'date')        # the price paid, on the basis of the close it is set against
    d = d.assign(_p=pd.to_numeric(d['pct_of_mcap'], errors='coerce') * sign, _v=pd.to_numeric(d['value'], errors='coerce') * sign,
                 _q=pd.to_numeric(d['quantity'], errors='coerce') * sign, _pv=pd.to_numeric(d['value'], errors='coerce') * on_today,
                 _pq=pd.to_numeric(d['quantity'], errors='coerce'))
    if 'client_type' not in d:
        d['client_type'] = None
    g = d.groupby(['isin', 'client_name'], dropna=True)
    out = g.agg(client_type=('client_type', 'last'), net_pct=('_p', 'sum'), net_value=('_v', 'sum'), gross_value=('_pv', 'sum'),
                gross_q=('_pq', 'sum'), last=('date', 'max'), company=('company', 'last'), nse_symbol=('nse_symbol', 'last'),
                market_cap=('market_cap', 'last')).reset_index()
    out['sellers'] = (g['counterparties'].agg(lambda s: list(dict.fromkeys(x.strip() for v in s for x in _names(v) if x.strip()))).to_numpy()
                      if 'counterparties' in d else [[] for _ in range(len(out))])
    out['price'] = out['gross_value'] / out['gross_q'].where(out['gross_q'] > 0)
    return out[cols]


def back_and_forth(t: pd.DataFrame, deals: pd.DataFrame | None, ref: pd.Timestamp, isins) -> dict:
    """{isin: client} where an owner or officer sold on a day one client bought ROUND_SHARE or more as many shares, and bought on
    another day that client sold as many (Onix Solar: 13 Oct and 21 Dec 2026). A person and their HUF are one client; market
    makers are left out. It is a pattern in two exchange lists, not proof of an arrangement."""
    if deals is None or deals.empty or t is None or t.empty or not len(isins):
        return {}
    since = ref - pd.Timedelta(days=ROUND_DAYS)
    own = t[t['isin'].isin(set(isins)) & t['person_role'].isin(signals.DECISION_ROLES) & t['side'].isin(('BUY', 'SELL')) & (t['seen'] <= ref)]
    own = own.assign(_d=pd.to_datetime(own['trade_date_to'], errors='coerce').dt.normalize(), _q=pd.to_numeric(own['quantity'], errors='coerce'))
    own = own[own['_d'] > since]
    own = own.assign(_q=own['_q'].where(own['side'] == 'BUY', -own['_q'])).groupby(['isin', '_d'])['_q'].sum()
    flag = lambda c: deals[c].astype('boolean').fillna(False) if c in deals else pd.Series(False, index=deals.index)  # noqa: E731
    d = deals[deals['isin'].isin(set(isins)) & flag('is_primary') & ~flag('client_is_market_maker') & ~flag('client_is_promoter')]
    d = d.assign(_d=pd.to_datetime(d['date'], errors='coerce').dt.normalize(), _q=pd.to_numeric(d['quantity'], errors='coerce'),
                 _c=d['client_name'].astype(str).str.replace(r'\s*\bhuf\b\.?\s*', ' ', regex=True, case=False).str.strip().str.casefold())
    d = d[(d['_d'] > since) & (d['_d'] <= ref)]
    if own.empty or d.empty:
        return {}
    net = d.assign(_q=d['_q'].where(d['side'] == 'BUY', -d['_q'])).groupby(['isin', '_c', '_d'])['_q'].sum()
    shown = d.drop_duplicates(['isin', '_c']).set_index(['isin', '_c'])['client_name']
    ways: dict = {}
    for (isin, c, day), q in net.items():
        o = own.get((isin, day))
        if o and q * o < 0 and abs(q) >= ROUND_SHARE * abs(o):
            ways.setdefault((isin, c), set()).add(o > 0)
    return {isin: str(shown[(isin, c)]) for (isin, c), w in ways.items() if len(w) == 2}


def sharp_fall(history: pd.DataFrame | None) -> dict:
    """{isin: (fall %, day of the low)}: the largest fall within FALL_DAYS sessions ending in the last FALL_WITHIN, where it is
    FALL_PCT% or more and the price has not come back above the midpoint. `history`: slim.price_history (split adjusted)."""
    out: dict = {}
    if history is None or not len(history):
        return out
    for isin, g in history.groupby('isin', sort=False, observed=True):
        c = g.assign(date=pd.to_datetime(g['date'])).set_index('date')['close'].astype(float).sort_index().tail(FALL_WITHIN + FALL_DAYS)
        if len(c) < 2:
            continue
        top = c.rolling(FALL_DAYS + 1, min_periods=2).max()
        off = ((c / top - 1) * 100).tail(FALL_WITHIN)
        if off.min() <= FALL_PCT and c.iloc[-1] < (c[off.idxmin()] + top[off.idxmin()]) / 2:
            out[isin] = (float(off.min()), off.idxmin())
    return out


def listed_months(history: pd.DataFrame | None, ref: pd.Timestamp) -> dict:
    """{isin: months of prices on file} for a stock with under a year of them (a new listing): "first in 12 months" cannot be said."""
    if history is None or not len(history):
        return {}
    first = pd.to_datetime(history['date']).groupby(history['isin'], observed=True).min()
    first = first[first > ref - pd.Timedelta(days=365)]
    return {i: max(1, round((ref - d).days / 30.4)) for i, d in first.items()}


def _family(r: dict) -> bool:
    """The other side of the buy is the buyer's own family: a HUF of the same surname (Onix Solar, 15-16 Dec 2026)."""
    names = [str(x) for x in (r.get('cross_with') or [])]
    if not names:
        return False
    surnames = {str(p).split()[-1].lower() for p in (r.get('people') or []) if p and not _CORPORATE.search(str(p))}
    return any('huf' in n.lower() and any(s in n.lower() for s in surnames) for n in names)


def _lender(r: dict) -> bool:
    """The other side of the buy holds shares for a loan: no bet placed in the market. A mutual fund buys through its trustee and is not one."""
    return any(is_lender(x) for x in (r.get('cross_with') or []))


def _names(v) -> list:
    """The names on the other side of a deal row: the clean table holds them as one text joined by '; ', or a list."""
    if isinstance(v, str):
        return v.split('; ')
    return [str(x) for x in v] if v is not None and not isinstance(v, float) else []


def _sellers(r: dict) -> str:
    s = r.get('sellers') or []
    return ', '.join(s[:2]) + (f' and {len(s) - 2} more' if len(s) > 2 else '')


def _who(r: dict) -> str:
    if r['promoter_group']:
        n = len(r['people'])
        return 'The promoter group' + (f' ({n} entities)' if n > 1 else f' ({r["people"][0]})')
    role = signals.ROLE_WORDS.get(r['roles'][0], 'insider') if r['roles'] else 'insider'
    return f'{role[:1].upper() + role[1:]} {r["people"][0]}'


def _when(r: dict) -> str:
    a, b = pd.to_datetime(r.get('trade_from'), errors='coerce'), pd.to_datetime(r.get('trade_to'), errors='coerce')
    if pd.isna(b):
        return ''
    if r.get('days', 1) >= ideas.STEADY_DAYS:
        return f'over {r["days"]} days to {b:%d %b}'
    return f'on {b:%d %b}' if pd.isna(a) or a.normalize() == b.normalize() else f'from {a:%d %b} to {b:%d %b}'


def _growth(q: dict | None, bse_last=None) -> tuple[str, list, list]:
    """(sentence, open questions, checks) from the latest quarter (context.last_quarter). `bse_last`: the day of the
    company's latest results filing with BSE when it files there only (clean/current/bse_results_filed, not read)."""
    if not q:
        if bse_last is not None and not pd.isna(bse_last):
            return '', [], [f'Results are filed with BSE only (latest on {_day(bse_last)}), which we do not read yet: read '
                            'the latest quarter yourself before buying.']
        return '', [], ['No results in our data for this company: read the latest quarter yourself before buying.']
    rev, prof = q.get('revenue_yoy'), q.get('profit_yoy')
    margin = (q['profit'] / q['revenue'] * 100) if _f(q.get('profit')) is not None and _f(q.get('revenue')) else None
    parts = [f'{q["quarter"]} ({q["basis"]})'] + ([f'revenue {rev:+.1f}%'] if rev is not None else []) \
        + ([f'profit {prof:+.1f}%'] if prof is not None else []) + ([f'{margin:.1f}% net margin'] if margin is not None else [])
    text = parts[0] + ': ' + ', '.join(parts[1:]) if len(parts) > 1 else ''
    opens, checks = [], []
    if rev is not None and rev < 0:
        opens.append(f'revenue {rev:+.1f}% on a year ago: why the business is shrinking')
    if prof is not None and prof <= PROFIT_FALL:
        opens.append(f'profit {prof:+.1f}% on a year ago: why the margin fell')
    if rev is None:
        checks.append(f'No year-ago quarter in our data for {q["quarter"]}: the trend is yours to read.')
    return text, opens, checks


# ---- the cards --------------------------------------------------------------------------------------------------------

def build(t: pd.DataFrame, ref: pd.Timestamp, sh: pd.DataFrame | None = None, prices: pd.DataFrame | None = None,
          deals: pd.DataFrame | None = None, trad: pd.DataFrame | None = None, results: pd.DataFrame | None = None,
          summary: pd.DataFrame | None = None, names: dict | None = None, days: int = WINDOW,
          bse_filed: pd.DataFrame | None = None, history: pd.DataFrame | None = None, pledges_unread: dict | None = None) -> pd.DataFrame:
    """Cards to `ref` from the eligible insider table (signals.eligible; with `split_factor` the prices are on today's
    basis), the shareholding table, the price summary (slim.COLUMNS), deals, today's tradability flags, results, the
    track summary, BSE's results filings (bse_results_filed) and the daily closes (`history`, slim.price_history; without them
    the distance from the high is today's), and the Reg 31 filings on BSE listed but not read (bse_events.unread_pledges). One row per company and verdict, ranked within each
    verdict (`sort`)."""
    names = names or {}
    bse_last = {}
    if bse_filed is not None and not bse_filed.empty and {'isin', 'broadcast_date'} <= set(bse_filed):
        b = bse_filed.assign(_d=pd.to_datetime(bse_filed['broadcast_date'], errors='coerce')).dropna(subset=['isin', '_d'])
        bse_last = b.groupby('isin')['_d'].max().to_dict()
    px, hold, flags = _prices(prices), _holding(sh), _flags(trad)
    buys = ideas.decisions(t, ref, 'BUY', sh, days) if t is not None and not t.empty else pd.DataFrame()
    sells = ideas.decisions(t, ref, 'SELL', sh, days) if t is not None and not t.empty else pd.DataFrame()
    clus, spot = ideas.marked(t, ref) if t is not None and not t.empty else (set(), set())
    then = off_high_when_public(t, ref, days, history) if history is not None and len(history) and t is not None and not t.empty else None
    dn = _deal_net(deals, t, ref, DEAL_WINDOW, prices)
    rounds = back_and_forth(t, deals, ref, buys['isin'].dropna().unique()) if not buys.empty else {}
    fell, new_listing, unread = sharp_fall(history), listed_months(history, ref), pledges_unread or {}
    # results cut once to the companies that can get a card, one frame each (a scan of the whole table per company took
    # 2 s of the page's 4 on real data, Site preview 17 Dec 2026)
    need = set(buys['isin'].dropna()) if not buys.empty else set()
    need |= set(dn.loc[dn['net_pct'] >= DEAL_MIN_PCT, 'isin'].dropna())
    res_by = ({i: g for i, g in results[results['isin'].isin(need)].groupby('isin', sort=False)}
              if results is not None and not results.empty and 'isin' in results and need else {})
    seen_ev: dict = {}

    def quarter(isin):
        return context.last_quarter(res_by.get(isin), isin, ref)

    def ev_of(signal):
        if signal not in seen_ev:
            seen_ev[signal] = evidence_of(summary, signal)
        return seen_ev[signal]

    def best(signals_):
        return min((ev_of(x) for x in signals_), key=lambda e: (_RANK.get(e['kind'], 9), e['signal'] not in BUY_KINDS, -(e['m6'] if e['m6'] is not None else -99)))
    supply = _deal_net(deals, t, ref, SUPPLY_WINDOW, prices)
    sold_by_others = supply[supply['net_pct'] < 0].groupby('isin').agg(pct=('net_pct', 'sum'), value=('net_value', 'sum'))
    sold_by_others = sold_by_others[sold_by_others['pct'] <= -SUPPLY_MIN_PCT]   # others' net selling of 1%+ of the company
    cards: dict[str, list] = {}

    def base(isin, sym, company) -> dict:
        p = px.get(isin) or {}
        close = _f(p.get('latest_close'))
        return {'isin': isin, 'nse_symbol': sym or p.get('symbol'), 'company': names.get(isin) or company or p.get('name') or sym,
                'close': close, 'lakh_shares': int(LAKH // close) if close and close > 0 else None,
                'market_cap': _f(p.get('market_cap')), 'bucket': p.get('mcap_bucket'), 'pct_off_high': _f(p.get('pct_off_high')),
                'chips': [], 'why': [], 'check': [], 'open': '', 'cards_version': CARDS_VERSION}

    def add(c: dict):
        cards.setdefault(c['isin'], []).append(c)

    # -- insider buying ---------------------------------------------------------------------------------------------------
    if not buys.empty:
        b = buys[ideas._qualifies(buys)]
        for isin, g in b.groupby('isin', sort=False):
            g = g.sort_values('pct_of_company', ascending=False)
            r = g.iloc[0].to_dict()
            c = base(isin, r['nse_symbol'], r['company'])
            p = px.get(isin) or {}
            off = _f(p.get('pct_off_high'))
            pg = bool(g['promoter_group'].any())
            own = bool(g['owner'].any())   # the promoters, or a director who already holds 5%+: measured with the owners
            at = then.get(isin, []) if then is not None else [off] if off is not None else []
            cands = (['promoter_buy'] + (['promoter_buy_near_high'] if any(x >= NEAR_HIGH for x in at) else [])
                     + (['promoter_buy_far_below_high'] if any(x <= FAR_BELOW for x in at) else [])) if own else []
            cands += ['officer_buy'] if (~g['owner']).any() else []
            cands += (['cluster'] if isin in clus else []) + (['spotlight'] if isin in spot else [])
            ev = best(cands)
            value, pct = float(g['value'].sum(skipna=True)), float(g['pct_of_company'].sum(skipna=True))
            avg = _f(r.get('avg_price'))
            close = c['close']
            move = (close / avg - 1) * 100 if close and avg and r.get('price_basis') == 'today' else None
            first = int(r.get('prior_months') or 0) == 0
            routine = int(r.get('prior_months') or 0) >= ideas.ROUTINE_MONTHS
            kind = 'Promoter buy' if pg and r['promoter_group'] else 'Director buy' if 'director' in r['roles'] else 'KMP buy' \
                if 'kmp' in r['roles'] else 'Insider buy'
            if r['owner'] and not r['promoter_group']:
                kind = 'Owner-director buy'
            if isin in clus and g['dm'].nunique() < 2:
                kind += ' · with others'
            c.update(side='BUY', value=value, pct_of_company=pct, avg_price=avg, price_basis=r.get('price_basis'),
                     split_adjusted=bool(r.get('split_adjusted')), move_since=move,
                     last_seen=g['last'].max(), signal=ev['signal'], evidence=ev['line'], evidence_kind=ev['kind'],
                     evidence_tag=ev['tag'],
                     label=kind + ((f' · first in the {new_listing[isin]} month{"s" * (new_listing[isin] > 1)} of prices on file' if isin in new_listing else
                                      ' · first in 12 months') if first else f' · routine, {r["prior_months"]} of 12 months' if routine else ''))
            own = _f(r.get('group_change')) if r['promoter_group'] else _f(r.get('own_change'))
            others = f' and {g["dm"].nunique() - 1} more decision-maker{"s" if g["dm"].nunique() > 2 else ""}' if g['dm'].nunique() > 1 else ''
            c['what'] = (f'{_who(r)}{others} bought {_rs(value)} on the market {_when(r)}'
                         + (f' at {_px(avg)}' if avg else '') + f': {pct:.2f}% of the company'
                         + (f', {own:+.1f}% to {"the group" if r["promoter_group"] else "their own"} holding' if own is not None else '') + '.')
            if r.get('other_value'):
                c['why'].append(f'Net of {_rs(r["other_value"])} sold by the same {"group" if r["promoter_group"] else "person"} in the period.')
            # why it matters
            adv = _f(p.get('adv_20d'))
            if adv and adv > 0 and value / adv >= 2:
                c['why'].append(f'{value / adv:.1f} times a normal day\'s trading in the stock.')
            if first:
                c['why'].append('Not a routine buyer: no buying on this side in the 12 months before.' if isin not in new_listing else
                                f'No earlier buying on file, but the stock has only {new_listing[isin]} month{"s" * (new_listing[isin] > 1)} of prices.')
            qtr = quarter(isin)
            gtext, opens, checks = _growth(qtr, bse_last.get(isin))
            if gtext:
                c['why'].append(gtext + '.')
            if isin in sold_by_others.index:
                s = sold_by_others.loc[isin]
                c['why'].append(f'Buying while others sold {_rs(-s["value"])} ({-s["pct"]:.1f}% of the company) in bulk and block deals in 90 days.')
            ph, pledge = hold.get(isin, (None, None))
            if ph is not None and CAP - CAP_NEAR <= ph < CAP and r['promoter_group']:
                c['check'].append(f'The promoters hold {ph:.1f}%, {CAP - ph:.1f} points from the 75% cap: the buying has to stop soon.')
            if ph is not None and ph >= CAP:
                c['check'].append(f'The promoters hold {ph:.1f}%, over the 75% cap: they must sell down.')
            fl = flags.get(isin) or []
            if off is not None and off >= AT_HIGH:
                c['check'].append('Already at its 52-week high.')
            if isin in unread:
                c['check'].append(f'A pledge filing was made on BSE on {_day(unread[isin])}; we list it but have not read it. Open it before buying.')
            if any(f.startswith('SME') for f in fl):
                c['check'].append('SME board: shares trade in fixed lots; check the lot against ₹1 lakh.')
            c['check'] += checks
            # what sends it to research or avoid
            # `soft`: the questions that alone do not make a research card (owner, 18 Dec 2026: "move thin-edge and routine
            # buys into an also bought list"): routine buying, a kind whose record is thin
            reasons_avoid, reasons_research, soft = [], list(opens), []
            # a pledge is weighed by the share of the company it covers (Gokaldas, Dec 2026: 96% of a 9.2% promoter stake is
            # 8.9% of the company, a question for the reader, not a reason to pass)
            pledged_company = pledge * ph / 100 if pledge is not None and ph is not None else None
            big = (pledged_company or 0) >= PLEDGED_COMPANY_MIN
            if pledge is not None and pledge >= PLEDGE_AVOID and big:
                reasons_avoid.append(f'{pledge:.1f}% of promoter shares pledged ({pledged_company:.1f}% of the company): buying '
                                     'under a large pledge can be defending it rather than a view on value')
                c['chips'].append((f'{pledge:.0f}% pledged', 'dn'))
            elif pledge is not None and pledge >= PLEDGE_RESEARCH and big:
                reasons_research.append(f'{pledge:.1f}% of promoter shares pledged ({pledged_company:.1f}% of the company): who '
                                        'lent, and against what')
                c['chips'].append((f'{pledge:.0f}% pledged', 'wn'))
            elif pledge:
                c['check'].append(f'{pledge:.1f}% of promoter shares pledged' + (f' ({pledged_company:.1f}% of the company): who lent, '
                                  'and is this buy funded by it?' if pledged_company is not None else '.'))
            if _lender(r):
                reasons_avoid.append(f'the other side was {r["cross_with"][0]}, a lender\'s trustee: shares back from a lender, '
                                     'not a bet placed in the market')
            if _family(r):
                reasons_avoid.append(f'the other side was {r["cross_with"][0]}, the buyer\'s own family: no owner changed')
            if isin in rounds:
                reasons_avoid.append(f'the same owner has sold to and bought from one client, {rounds[isin]}, on different days since '
                                     f'{(ref - pd.Timedelta(days=ROUND_DAYS)):%d %b}: shares going back and forth, not a view')
            had = _f(r.get('before_other_shares')) or 0.0
            if had and (_f(r.get('shares')) or 0.0) + (_f(r.get('before_same_shares')) or 0.0) < had:
                reasons_research.append(f'a net seller over a longer look: the same {"group" if r["promoter_group"] else "person"} sold '
                                        f'{_rs(r["before_other_value"])} in the {ideas.BEFORE_DAYS} days before this buying')
            elif had:
                c['why'].append(f'The same {"group" if r["promoter_group"] else "person"} also sold {_rs(r["before_other_value"])} in the '
                                f'{ideas.BEFORE_DAYS} days before.')
            if isin in fell:
                reasons_research.append(f'the stock fell {-fell[isin][0]:.0f}% within {FALL_DAYS} sessions to {_day(fell[isin][1])}: find out why first')
                c['chips'].append((f'fell {-fell[isin][0]:.0f}%', 'dn'))
            if any(f.split()[0].endswith(AVOID_FLAGS) for f in fl if f):
                reasons_avoid.append('on NSE\'s ' + ', '.join(f for f in fl if f.split()[0].endswith(AVOID_FLAGS)) + ' list')
            if any(k in f for f in fl for k in RESEARCH_FLAGS):
                reasons_research.append('on NSE\'s ' + ', '.join(f for f in fl if any(k in f for k in RESEARCH_FLAGS))
                                        + ' surveillance list')
            if routine:
                soft.append(f'routine buying ({r["prior_months"]} of the 12 months before): less news than a first buy')
            if ev['kind'] != 'leaning_positive':
                reasons_research.append(f'this kind is not measured ahead in our record ({ev["tag"].lower()})')
            elif ev['x6'] is None or ev['x6'] < ev['bar']:
                # real data, 17 Dec 2026: plain promoter buys (+6.5% at 6 months, 55% beat it at 3) made 41 of 51 "buys"
                soft.append(f'a thin edge for this kind in our record ({ev["x6"]:+.1f}% against similar shares at 6 months, '
                                        f'{ev["bar"]:.0f} needed): what makes this one worth it' if ev['x6'] is not None else
                                        'no 6-month read for this kind in our record yet: what makes this one worth it')
            elif ev['signal'] not in BUY_KINDS:
                (soft if routine else reasons_research).append(
                    'a weaker kind of buy: only promoters buying near the 52-week high, or two or more decision-makers buying, are strong enough '
                    'in the ten-year test to be worth reading on their own')
            if (c['market_cap'] or 0) < BUY_MIN_MCAP:
                size = f'worth {_rs(c["market_cap"])}' if c['market_cap'] else 'market cap not known'
                (soft if routine else reasons_research).append(f'{size}: only companies of ₹500 Cr or more are listed as worth reading')
            if move is not None and move >= MOVED_MIN:
                reasons_research.append(f'already {move:+.1f}% above their price: our record measures from the day the filing was '
                                        'made public, not from here')
            for f in fl:
                c['chips'].append((f, 'wn'))
            if reasons_avoid:   # what to check before buying does not apply to a company to avoid
                c.update(verdict='avoid', open='; '.join(reasons_avoid), check=[], sort=(1, -value))
            elif reasons_research:
                c.update(verdict='research', open='; '.join(reasons_research + soft),
                         sort=_strength(ev, len(reasons_research), -pct))
            elif soft:
                c.update(verdict='also_bought', open='; '.join(soft), sort=_strength(ev, 0, -pct))
            else:
                c.update(verdict='buy', sort=_strength(ev, 0, -pct))
            add(c)

    # -- insider selling ---------------------------------------------------------------------------------------------------
    if not sells.empty:
        for r in sells.sort_values('value', ascending=False).to_dict('records'):
            isin = r['isin']
            pg = bool(r['promoter_group'])
            ph, _ = hold.get(isin, (None, None))
            value, pct = _f(r['value']) or 0.0, _f(r['pct_of_company']) or 0.0
            people = ' '.join(str(x) for x in (r.get('people') or []))
            buyers = r.get('placement_buyers') or []
            c = base(isin, r['nse_symbol'], r['company'])
            c.update(side='SELL', value=value, pct_of_company=pct, avg_price=_f(r.get('avg_price')), price_basis=r.get('price_basis'),
                     split_adjusted=bool(r.get('split_adjusted')), last_seen=r['last'], move_since=None)
            what = f'{_who(r)} sold {_rs(value)} on the market {_when(r)}: {pct:.2f}% of the company.'
            if pg and (len(buyers) >= 2 or (ph is not None and ph > CAP) or GOVERNMENT.search(people)):
                why = (f'placed with {len(buyers)} buyers' if len(buyers) >= 2 else
                       f'the promoters hold {ph:.1f}%, over the 75% cap: the public-shareholding rule makes them sell'
                       if ph is not None and ph > CAP else 'a government stake sale')
                c.update(verdict='not_a_signal', label='Supply, not a view', what=what, open=why, signal='', evidence='',
                         evidence_kind='', evidence_tag='', sort=(0, -value))
                add(c)
                continue
            if not r['owner'] and value >= OFFICER_SELL_MIN and ideas._qualifies(pd.DataFrame([r])).iloc[0]:
                ev = ev_of('officer_sell')
                own = _f(r.get('own_change'))
                c.update(verdict='avoid', label='Director sale' if 'director' in r['roles'] else 'KMP sale',
                         what=what[:-1] + (f', {own:.1f}% of their own holding.' if own is not None else '.'),
                         signal='officer_sell', evidence=ev['line'], evidence_kind=ev['kind'], evidence_tag=ev['tag'],
                         open='a director or KMP selling is the one warning that has held in our record' if ev['kind'] == 'drag'
                         else 'a director or KMP selling their own shares', sort=(0, -value))
                add(c)
            elif r['owner'] and pct >= PROMOTER_EXIT_PCT and ideas._qualifies(pd.DataFrame([r])).iloc[0]:
                ev = ev_of('promoter_sell')
                c.update(verdict='avoid', label='Promoter selling' if pg else 'Owner-director selling', what=what, signal='promoter_sell', evidence=ev['line'],
                         evidence_kind=ev['kind'], evidence_tag=ev['tag'],
                         open=f'{"the promoter group" if pg else "a director holding 5% or more"} sold {pct:.2f}% of the company by choice', sort=(2, -value))
                add(c)

    # -- investors' deal buying ------------------------------------------------------------------------------------------
    for r in dn[dn['net_pct'] >= DEAL_MIN_PCT].sort_values('net_pct', ascending=False).to_dict('records'):
        isin = r['isin']
        if any(x['verdict'] in ('buy', 'avoid') for x in cards.get(isin, [])):
            continue
        c = base(isin, r['nse_symbol'], r['company'])
        price, close = _f(r['price']), c['close']
        small = (_f(r['market_cap']) or 0) < signals.SMALL_CAP_MAX_MCAP
        fund = r.get('client_type') in signals.FUND_TYPES
        ev = ev_of('fund_deal_buy') if fund and small else {'signal': '', 'kind': 'not_measured', 'tag': 'Not measured',
                                                                          'line': 'An investor\'s deal buying is not measured in our record.', 'm6': None}
        kind = DEAL_KIND.get(r.get('client_type'))
        if kind and evidence.ten_years(summary, kind) is not None:
            ev = ev_of(kind)
        move = (close / price - 1) * 100 if close and price else None
        opens = []
        if ev['signal'] == kind and ev['m6'] is not None and ev['m6'] < 0:
            opens.append(f'deals of this kind made {-ev["m6"]:.1f}% less than similar shares over 6 months in the ten-year test: buy on the '
                         'business, not the deal')
        if ev['kind'] == 'drag':
            opens.append('fund bulk buys in small caps have lagged similar shares in our record: buy on the business, not the deal')
        if move is not None and move >= 15:
            opens.append(f'already {move:.1f}% above their price: such deals tend to give some back')
        qtr = quarter(isin)
        gtext, gopens, checks = _growth(qtr, bse_last.get(isin))
        opens += gopens
        c.update(verdict='research', label='Investor buying in a deal', side='BUY', value=_f(r['net_value']),
                 pct_of_company=_f(r['net_pct']), avg_price=price, price_basis='trade', split_adjusted=False, move_since=move, last_seen=r['last'], signal=ev['signal'],
                 evidence=ev['line'], evidence_kind=ev['kind'], evidence_tag=ev['tag'],
                 what=f'{r["client_name"]} bought {r["net_pct"]:.2f}% of the company ({_rs(r["net_value"])}) in bulk or block deals'
                      + (f' at about {_px(price)}' if price else '') + f', to {_day(r["last"])}.',
                 open='; '.join(opens) or 'who the investor is and why now: a deal is one buyer\'s view',
                 sort=_strength(ev, len(opens), -float(r['net_pct'])))
        c['why'] = [gtext + '.'] if gtext else []
        if _sellers(r):
            c['why'].insert(0, f'Sold by {_sellers(r)}.')
        c['check'] = checks
        add(c)

    rows = []
    for isin, cs in cards.items():
        # one card per company: avoid outranks buy outranks research; a not-a-signal sale stands beside the others
        order = {'avoid': 0, 'buy': 1, 'research': 2, 'also_bought': 3}
        main = sorted([c for c in cs if c['verdict'] in order], key=lambda c: order[c['verdict']])
        if main:
            top = main[0]
            for other in main[1:]:   # what the other card said, kept as a reason
                top['why'].append(f'Also: {other["what"]}')
            rows.append(top)
        rows += [c for c in cs if c['verdict'] == 'not_a_signal']
    out = pd.DataFrame(rows)
    if out.empty:
        return pd.DataFrame(columns=COLUMNS)
    for c in COLUMNS:
        if c not in out:
            out[c] = None
    out = out.sort_values('sort', key=lambda s: s.map(lambda x: tuple(x) if isinstance(x, (tuple, list)) else (9,)), kind='stable')
    out['rank'] = out.groupby('verdict').cumcount() + 1
    return out[COLUMNS + ['rank']].reset_index(drop=True)


def with_government_sales(elig: pd.DataFrame, trades: pd.DataFrame, sh: pd.DataFrame, prices: pd.DataFrame) -> pd.DataFrame:
    """The eligible rows and the Government's stake sales, for the 'Supply, not a view' cards only."""
    g = signals.government_sales(trades)
    if g.empty:
        return elig
    g, _ = slim.with_split_factors(g, sh, prices)
    return pd.concat([elig, g], ignore_index=True) if elig is not None and not elig.empty else g


def from_tables(clean: dict, prices: pd.DataFrame | None, summary: pd.DataFrame | None,
                universe: set | None = None, history: pd.DataFrame | None = None) -> pd.DataFrame:
    """The cards from the clean tables as R2 holds them (`clean`: name -> DataFrame, a missing table left out), prepared
    the way the site prepares them (streamlit_app/screens/ctx.py: eligible rows, BSE shareholding added, split factors),
    cut to `universe` (ISINs of Rs 100 Cr and up) when given. For the nightly ledger step, so it stamps what the page shows."""
    empty = pd.DataFrame()
    trades = clean.get('insider_trades')
    if trades is None or trades.empty:
        return pd.DataFrame(columns=COLUMNS + ['rank'])
    if universe is not None:
        trades = trades[trades['isin'].isin(universe)]
    elig = signals.eligible(trades) if not trades.empty else trades
    sh = clean.get('shareholding', empty)
    if 'bse_shareholding' in clean:
        sh = bse_events.with_bse(sh, clean['bse_shareholding'])
    elig, sh = slim.with_split_factors(elig, sh, prices if prices is not None else empty)
    elig = with_government_sales(elig, trades, sh, prices if prices is not None else empty)
    sec = clean.get('securities')
    names = (dict(zip(sec['isin'], sec['display_name'])) if sec is not None and {'isin', 'display_name'} <= set(sec.columns)
             else {})
    out = build(elig, signals.as_of(trades), sh, prices, clean.get('deals'), clean.get('tradability'), clean.get('results'),
                summary, names, bse_filed=clean.get('bse_results_filed'), history=history,
                pledges_unread=bse_events.unread_pledges(clean.get('bse_reg31'), clean.get('encumbrances'), trades, signals.as_of(trades)))
    return out[out['isin'].isin(universe)].reset_index(drop=True) if universe is not None and len(out) else out


def counts(cards: pd.DataFrame) -> dict:
    return cards['verdict'].value_counts().to_dict() if cards is not None and not cards.empty else {}


# ---- forward record of the verdicts ------------------------------------------------------------------------------------
# Each night's buy and avoid cards are stamped into ledger/ideas/<run time>.parquet (write-once, never edited), with the
# close known then, so the record can later say whether "buy" beat Nifty 500 and "avoid" lagged it. A company is
# stamped again only when its verdict changes or STAMP_GAP_DAYS have passed.
LEDGER_PREFIX = 'ledger/ideas/'
STAMP_GAP_DAYS = 30
LEDGER_COLS = ['isin', 'nse_symbol', 'verdict', 'signal', 'evidence_kind', 'label', 'value', 'pct_of_company', 'close',
               'recorded_at', 'cards_version']


def ledger_rows(cards: pd.DataFrame, ledger: pd.DataFrame | None, run_at: pd.Timestamp) -> pd.DataFrame:
    """Tonight's buy and avoid cards not stamped for the same company and verdict in the last STAMP_GAP_DAYS."""
    if cards is None or cards.empty:
        return pd.DataFrame(columns=LEDGER_COLS)
    c = cards[cards['verdict'].isin(['buy', 'avoid'])].copy()
    run = pd.Timestamp(run_at)
    run = run.tz_localize('UTC') if run.tzinfo is None else run.tz_convert('UTC')
    if ledger is not None and not ledger.empty and len(c):
        recent = ledger[pd.to_datetime(ledger['recorded_at'], utc=True) > run - pd.Timedelta(days=STAMP_GAP_DAYS)]
        seen = set(zip(recent['isin'], recent['verdict']))
        c = c[[k not in seen for k in zip(c['isin'], c['verdict'])]]
    c['recorded_at'] = run
    return c[LEDGER_COLS].reset_index(drop=True)
