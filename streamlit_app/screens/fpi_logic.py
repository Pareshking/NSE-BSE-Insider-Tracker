"""Foreign investors: the arithmetic behind screens/foreign_investors.py (pure functions, no Streamlit).

What foreign portfolio investors (FPIs) did, from four sources that each have their own date and grain:
  * market flows: NSDL's daily custodian figures and NSE's provisional day (market-wide, not by stock);
  * NSDL's fortnightly net by sector (not by stock);
  * the quarterly shareholding pattern: each company's FPI % at quarter end and its change from the quarter before
    (the company snapshot), and the FPIs named as holding over 1% (public_holders);
  * bulk and block deals whose client's name reads as a foreign investor (insiders_clean/participants.py).

FPIs publish no holdings stock by stock between quarter ends, so nothing here pretends to a monthly per-stock view.
"FPI" is SEBI's Category I and II foreign portfolio investors (`fpi` in the shareholding table). Foreign direct
investment, foreign venture capital, foreign sovereign funds and overseas depositories (ADRs, GDRs) are `other_foreign`
and are not counted here.
"""
from __future__ import annotations

import pandas as pd

from insiders_clean import public_holders

MIN_PTS = 0.10            # a change under this many points of the company is counted, not listed
MIN_FILED_SHARE = 0.5     # the quarter compared is the latest one at least this share of companies have filed
CHANGE_MAX_DAYS = 120     # as insiders_clean/snapshot.py: two quarters further apart than this are not "last quarter"
CR = 1e7


def reference_quarter(snap: pd.DataFrame | None, share: float = MIN_FILED_SHARE) -> dict | None:
    """The quarter the page compares: the latest quarter end that at least `share` of the companies with an FPI figure
    have filed (a company that has not filed it yet still shows an older quarter in the snapshot). `{'quarter',
    'filed', 'total'}` (`filed`: companies whose latest FPI figure is from that quarter or a later one), None when no
    company has an FPI figure."""
    if snap is None or snap.empty or 'fpi_quarter' not in snap or 'fpi' not in snap:
        return None
    q = pd.to_datetime(snap.loc[pd.to_numeric(snap['fpi'], errors='coerce').notna(), 'fpi_quarter'], errors='coerce').dropna()
    if q.empty:
        return None
    total = len(q)
    for quarter in sorted(q.unique(), reverse=True):
        filed = int((q >= quarter).sum())
        if filed >= share * total:
            return {'quarter': pd.Timestamp(quarter), 'filed': filed, 'total': total}
    return {'quarter': pd.Timestamp(q.max()), 'filed': int((q >= q.max()).sum()), 'total': total}


def movers(snap: pd.DataFrame | None, quarter) -> pd.DataFrame:
    """One row per company whose latest FPI figure is from `quarter` and has a change from the quarter before:
    `fpi`, `fpi_change_pts`, and `approx_cr` = the change in points of the company times today's market cap, in Rs
    crore (an estimate: points are as filed, the market cap is today's, so a price move since the quarter end is in it;
    blank without a market cap)."""
    cols = ['isin', 'symbol', 'company', 'fpi', 'fpi_change_pts', 'fpi_quarter', 'market_cap', 'mcap_bucket', 'approx_cr']
    if snap is None or snap.empty or quarter is None or not {'fpi', 'fpi_change_pts', 'fpi_quarter'} <= set(snap.columns):
        return pd.DataFrame(columns=cols)
    s = snap.assign(fpi_quarter=pd.to_datetime(snap['fpi_quarter'], errors='coerce'),
                    fpi=pd.to_numeric(snap['fpi'], errors='coerce'),
                    fpi_change_pts=pd.to_numeric(snap['fpi_change_pts'], errors='coerce'),
                    market_cap=pd.to_numeric(snap.get('market_cap'), errors='coerce') if 'market_cap' in snap else float('nan'))
    s = s[s['fpi_quarter'].eq(pd.Timestamp(quarter)) & s['fpi_change_pts'].notna()].copy()
    s['approx_cr'] = s['fpi_change_pts'] / 100 * s['market_cap'] / CR
    for c in cols:
        if c not in s:
            s[c] = None
    return s[cols].reset_index(drop=True)


def lists(mv: pd.DataFrame, min_pts: float = MIN_PTS) -> dict:
    """The stocks FPIs added to (largest gain in points first) and trimmed (largest cut first), and the counts:
    `added`, `trimmed`, `flat` (under `min_pts` either way), `small` (moved, but under the bar)."""
    if mv is None or mv.empty:
        e = pd.DataFrame()
        return {'added': e, 'trimmed': e, 'n_added': 0, 'n_trimmed': 0, 'n_flat': 0, 'n_all': 0}
    up = mv[mv['fpi_change_pts'] >= min_pts].sort_values('fpi_change_pts', ascending=False)
    dn = mv[mv['fpi_change_pts'] <= -min_pts].sort_values('fpi_change_pts')
    return {'added': up, 'trimmed': dn, 'n_added': len(up), 'n_trimmed': len(dn),
            'n_flat': int(len(mv) - len(up) - len(dn)), 'n_all': len(mv)}


def by_size(mv: pd.DataFrame, buckets=('Large', 'Mid', 'Small', 'Micro'), min_pts: float = MIN_PTS) -> pd.DataFrame:
    """Per size bucket: companies compared, added, trimmed, and the estimated net rupees (crore, see `movers`) of those
    that moved by `min_pts` or more. Buckets with no company are left out."""
    cols = ['bucket', 'companies', 'added', 'trimmed', 'net_cr']
    if mv is None or mv.empty:
        return pd.DataFrame(columns=cols)
    rows = []
    for b in buckets:
        x = mv[mv['mcap_bucket'].eq(b)]
        if x.empty:
            continue
        moved = x[x['fpi_change_pts'].abs() >= min_pts]
        rows.append({'bucket': b, 'companies': len(x), 'added': int((x['fpi_change_pts'] >= min_pts).sum()),
                     'trimmed': int((x['fpi_change_pts'] <= -min_pts).sum()), 'net_cr': float(moved['approx_cr'].sum())})
    return pd.DataFrame(rows, columns=cols)


def sector_input(mv: pd.DataFrame, min_pts: float = MIN_PTS) -> pd.DataFrame:
    """`mv` as the frame funds_logic.rollup takes (isin, net_cr): estimated rupees of the stocks that moved by `min_pts`
    or more, so the sector roll-up of the Funds page serves here too."""
    if mv is None or mv.empty:
        return pd.DataFrame(columns=['isin', 'net_cr'])
    x = mv[mv['fpi_change_pts'].abs() >= min_pts]
    return x[['isin', 'approx_cr']].rename(columns={'approx_cr': 'net_cr'}).reset_index(drop=True)


# ---- Named foreign portfolio investors over 1% ------------------------------------------------------------------

def named_changes(holders: pd.DataFrame | None, quarter, min_pts: float = MIN_PTS) -> pd.DataFrame:
    """FPIs named as holding over 1% of a company (`public_holders`, type `fpi`), each company's `quarter` against its
    quarter before it (public_holders.changes), only where the two quarters are CHANGE_MAX_DAYS apart or less and the
    move is `min_pts` points or more. `change`: new (named now, not before: crossed 1%), added, cut (by the change in
    points of the company, not the share count), exited (named before, not now: under 1% or sold out, the filing does
    not say which). Largest move first."""
    cols = public_holders.CHANGE_COLUMNS
    if holders is None or holders.empty or quarter is None or 'type' not in holders:
        return pd.DataFrame(columns=cols)
    # Changes are worked out over every holder first and cut to FPIs after: a company's latest and previous quarter are
    # the quarters it has any named holder in, so a company with no FPI over 1% in one of them still compares (its FPIs
    # read as `new` or `exited`) instead of its older quarter being taken for its latest.
    ch = public_holders.changes(holders)
    if ch.empty:
        return ch
    # public_holders.changes labels a holder that stayed on the list by its share count; a split or bonus between the two
    # quarters changes the count and not the holding, so `added` and `cut` are read from the change in points instead
    stayed = ch['change'].isin(['added', 'cut', 'same'])
    ch = ch.assign(change=ch['change'].where(~stayed, ch['pct_change'].map(lambda p: 'added' if p > 0 else 'cut' if p < 0 else 'same')))
    gap = (pd.to_datetime(ch['quarter_end']) - pd.to_datetime(ch['prev_quarter_end'])).dt.days
    keep = (ch['type'].eq('fpi') & pd.to_datetime(ch['quarter_end']).eq(pd.Timestamp(quarter))
            & ch['change'].isin(['new', 'added', 'cut', 'exited']) & gap.le(CHANGE_MAX_DAYS)
            & ch['pct_change'].abs().ge(min_pts))
    return ch[keep].reindex(ch.loc[keep, 'pct_change'].abs().sort_values(ascending=False).index).reset_index(drop=True)


def by_holder(ch: pd.DataFrame) -> pd.DataFrame:
    """Per named FPI: companies it added to or newly crossed 1% in (`up`), cut or dropped from the list of (`down`), the
    largest move in points either way and the company it was in. Most companies moved first. Points are not summed
    across companies: they are shares of different companies."""
    cols = ['holder_key', 'holder', 'up', 'down', 'largest_pts', 'largest_symbol']
    if ch is None or ch.empty:
        return pd.DataFrame(columns=cols)
    x = ch.assign(_up=ch['change'].isin(['new', 'added']), _a=ch['pct_change'].abs())
    top = x.sort_values('_a', ascending=False).drop_duplicates('holder_key').set_index('holder_key')
    g = x.groupby('holder_key')
    out = pd.DataFrame({'holder': g['holder_name'].first(), 'up': g['_up'].sum().astype(int),
                        'down': (g['_up'].count() - g['_up'].sum()).astype(int),
                        'largest_pts': top['pct_change'], 'largest_symbol': top['symbol']}).reset_index()
    out['_n'] = out['up'] + out['down']
    return out.sort_values(['_n', 'holder'], ascending=[False, True]).drop(columns='_n').reset_index(drop=True)[cols]


# ---- Market flows: monthly rows --------------------------------------------------------------------------------

def fpi_months(months: pd.DataFrame | None, n: int = 6) -> pd.DataFrame:
    """The last `n` rows of a `flow_months` frame, oldest first (month, net_cr, days, last)."""
    if months is None or months.empty:
        return pd.DataFrame(columns=['month', 'net_cr', 'days', 'last'])
    return months.sort_values('month').tail(n).reset_index(drop=True)


# ---- Bulk and block deals, day by day ---------------------------------------------------------------------------

DEAL_TYPES = ('fpi',)                  # the client's name reads as a foreign investor (insiders_clean/participants.py)
DEAL_TYPES_WIDE = ('fpi', 'fund_other')   # ...and funds the name does not place as foreign or domestic (low confidence)


def daily_net(d: pd.DataFrame | None, days: int = 30) -> pd.DataFrame:
    """Per day with a deal: net, bought and sold in Rs crore and the number of deal legs, oldest first, the last `days`
    days that have one. `d` is funds_logic.deal_rows (`_v`: signed rupees). Days with no deal are not rows: a quiet day
    and a day the feed missed look the same, so neither is drawn as zero."""
    cols = ['date', 'net_cr', 'bought_cr', 'sold_cr', 'deals']
    if d is None or d.empty or '_v' not in d:
        return pd.DataFrame(columns=cols)
    x = d.assign(date=pd.to_datetime(d['date'], errors='coerce').dt.normalize(),
                 _b=d['_v'].clip(lower=0), _s=(-d['_v']).clip(lower=0)).dropna(subset=['date'])
    g = x.groupby('date').agg(net=('_v', 'sum'), b=('_b', 'sum'), s=('_s', 'sum'), deals=('_v', 'size'))
    out = pd.DataFrame({'date': g.index, 'net_cr': g['net'].to_numpy() / CR, 'bought_cr': g['b'].to_numpy() / CR,
                        'sold_cr': g['s'].to_numpy() / CR, 'deals': g['deals'].to_numpy()})
    return out.sort_values('date').tail(days).reset_index(drop=True)


def day_rows(d: pd.DataFrame | None, day) -> pd.DataFrame:
    """The deal legs of one day, largest value first."""
    if d is None or d.empty or '_v' not in d:
        return pd.DataFrame()
    x = d[pd.to_datetime(d['date'], errors='coerce').dt.normalize().eq(pd.Timestamp(day).normalize())]
    return x.reindex(x['_v'].abs().sort_values(ascending=False).index)


def read_as(row: dict) -> str:
    """Why a client is called foreign: 'foreign vehicle form (medium)', from the rule and confidence the cleaner
    stored, or 'fund the name does not place (low)' for the wide list; '' with neither."""
    rule, conf = row.get('client_type_rule'), row.get('client_type_confidence')
    rule = rule if isinstance(rule, str) and rule else ''
    conf = conf if isinstance(conf, str) and conf else ''
    if row.get('client_type') == 'fund_other':
        return f'fund the name does not place as foreign or domestic ({conf or "low"})'
    return f'{rule} ({conf})' if rule and conf else rule or conf


# ---- How much of foreign buying the named large deals show ------------------------------------------------------

LAG = pd.Timedelta(days=1)   # NSDL reports a trading day on the next reporting date (the custodians' reports)


def _leg_totals(d: pd.DataFrame | None, start, end) -> dict:
    """Bought, sold and net of the deal legs of `d` (funds_logic.deal_rows) from `start` to `end` days, Rs crore."""
    if d is None or d.empty or '_v' not in d:
        return {'bought_cr': 0.0, 'sold_cr': 0.0, 'net_cr': 0.0, 'legs': 0}
    day = pd.to_datetime(d['date'], errors='coerce').dt.normalize()
    x = d[day.ge(pd.Timestamp(start).normalize()) & day.le(pd.Timestamp(end).normalize())]
    b, s = float(x.loc[x['_v'] > 0, '_v'].sum()) / CR, float(-x.loc[x['_v'] < 0, '_v'].sum()) / CR
    return {'bought_cr': b, 'sold_cr': s, 'net_cr': b - s, 'legs': len(x)}


def coverage(flows: pd.DataFrame | None, strict: pd.DataFrame | None, wide: pd.DataFrame | None, start, end,
             segments=('equity_exchange', 'equity')) -> dict | None:
    """What share of FPIs' gross purchases on the exchanges the named deals are, over the same days.

    Denominator: NSDL's FPI gross purchases, sales and net (`segments`: the stock exchange route where NSDL's routes are
    held, so IPOs and other primary allotments are not in it, else the equity total), on its reporting dates after `start`
    up to the day after the deals' last day. NSDL reports a trading day the next reporting date, so the window ends at the
    latest of NSDL's dates less a day, and the two sides match to within a session at each end. Numerator: the deal legs
    by clients read as foreign (`strict`, funds_logic.deal_rows with types `fpi`) and with funds the name does not place
    (`wide`). None when NSDL has no row in the window. `pct_*` is None when gross purchases are zero."""
    if flows is None or flows.empty or not {'date', 'source', 'segment', 'category', 'buy_cr'} <= set(flows.columns):
        return None
    f = flows[(flows['source'] == 'nsdl') & (flows['category'] == 'fpi')]
    f = f.assign(date=pd.to_datetime(f['date'], errors='coerce').dt.normalize())
    for seg in segments:
        part = f[f['segment'] == seg].dropna(subset=['date'])
        if not part.empty:
            break
    else:
        return None
    start, end = pd.Timestamp(start).normalize(), pd.Timestamp(end).normalize()
    end = min(end, part['date'].max() - LAG)
    if end < start:
        return None
    n = part[(part['date'] > start) & (part['date'] <= end + LAG)]
    if n.empty:
        return None
    gross_buy = float(pd.to_numeric(n['buy_cr'], errors='coerce').sum())
    out = {'segment': seg, 'start': start, 'end': end, 'days': int(n['date'].nunique()), 'gross_buy_cr': gross_buy,
           'gross_sell_cr': float(pd.to_numeric(n['sell_cr'], errors='coerce').sum()),
           'net_cr': float(pd.to_numeric(n['net_cr'], errors='coerce').sum())}
    for name, d in (('strict', strict), ('wide', wide)):
        t = _leg_totals(d, start, end)
        out[name] = {**t, 'pct_buy': t['bought_cr'] / gross_buy * 100 if gross_buy > 0 else None}
    return out
