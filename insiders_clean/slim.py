"""Slim, precomputed summaries for the app (batch job only; the Streamlit pages never touch the full price table).

`prices_summary_slim`: one row per ISIN with the adjusted latest close, 52-week high / low, calendar returns and a
market-cap bucket. Prices are adjusted for splits, bonuses, filed demergers and rights issues (adjust.KIND_ADJUSTED).

Market-cap bucket is ESTIMATED: rank of market cap (the security master's) among the companies in the summary (top 100 Large, 101-250 Mid, 251-500
Small, the rest Micro). It follows the AMFI/Nifty rank cut-offs but is computed from the exchanges' figures, not AMFI's list.
"""
from __future__ import annotations

import pandas as pd

from . import adjust

BUCKETS = ('Large', 'Mid', 'Small', 'Micro')
COLUMNS = ['isin', 'symbol', 'name', 'exchange', 'last_date', 'latest_close', 'high_52w', 'low_52w', 'pct_off_high',
           'ret_90d', 'ret_180d', 'last_split_date', 'last_split_factor', 'n_splits', 'price_steps', 'share_steps', 'market_cap', 'mcap_rank', 'mcap_bucket',
           'adv_20d', 'adv_sessions']
ADV_SESSIONS = 20   # the stock's usual day: average traded value over its last 20 sessions with a print, NSE + BSE


def line_steps(close: pd.DataFrame, raw: pd.DataFrame, factors: pd.DataFrame) -> pd.DataFrame:
    """Per ISIN, every step between a day's printed close and the adjusted line, read off the line itself (adjusted / printed),
    so a price paid is put on today's basis exactly as the chart is. `price_steps`: all of them (splits, bonuses, demergers,
    rights); `share_steps`: the splits and bonuses alone, the only ones that change how many shares a holder has. Text,
    'YYYY-MM-DD=factor' joined by ';': a price before that day x factor, a share count before it / factor. '' = none.
    (Data panel, 28 Dec 2026: HEG's promoter read -0.7% on what they paid against +51.9%, the demerger of 7 Sep left out.)"""
    kinds = factors[factors['kind'].isin(adjust.KIND_ADJUSTED)].dropna(subset=['factor'])
    by = {i: g for i, g in kinds.groupby('isin')}
    ratio = (close / raw.reindex(index=close.index, columns=close.columns)).where(raw.reindex(index=close.index, columns=close.columns) > 0)
    rows = []
    for isin in close.columns:
        price, share = [], []
        if isin in by:
            r = ratio[isin].dropna()
            f = (r.shift(1) / r).iloc[1:]
            k = by[isin]
            for day, step in f[(f - 1).abs() > 1e-6].items():
                price.append((day, step))
                near = k[(k['date'] - day).abs() <= pd.Timedelta(days=adjust.ACTION_GAP_DAYS)]
                fits = near[((near['factor'] / step - 1).abs() < .002) | ((near['factor'] * step - 1).abs() < .002)]
                kind = fits.assign(_d=(fits['date'] - day).abs()).sort_values('_d')['kind']
                if len(kind) and kind.iloc[0] == 'split_bonus':
                    share.append((day, step))
                elif not len(kind):     # two steps on one day (a split with a demerger): the split's own part
                    sb = near[near['kind'].eq('split_bonus') & near['date'].eq(day)].drop_duplicates('factor')['factor']
                    if len(sb):
                        share.append((day, sb.prod()))
        rows.append((isin, *(';'.join(f'{d:%Y-%m-%d}={x:.9g}' for d, x in part) for part in (price, share))))
    return pd.DataFrame(rows, columns=['isin', 'price_steps', 'share_steps'])


def _since(steps: str, days: pd.Series) -> pd.Series:
    out = pd.Series(1.0, index=days.index)
    for part in steps.split(';'):
        d, x = part.split('=')
        out = out.where(~(days < pd.Timestamp(d)), out * float(x))
    return out.where(days.notna())


def split_since(df: pd.DataFrame, prices: pd.DataFrame, date_col='trade_date_to', of: str = 'price') -> pd.Series:
    """Per row, the factor that puts a price of `date_col`'s day (a trade, an allotment, a buyback offer) on the basis of
    today's adjusted close (price x factor): 1 when nothing came after that day, blank when something may have and the date
    is unreadable. `of='shares'`: the factor for a share count (shares / factor), which splits and bonuses change and a
    demerger or rights issue does not. `date_col` may be a list: the first readable date per row is used. `prices` is the
    price summary (COLUMNS); one written before 29 Dec 2026 has no steps, and its last split alone is used, as before (blank
    when more than one may have come after).
    (Moved here from streamlit_app/screens/ctx.py on 17 Dec 2026 so the nightly cards step uses the same rule.)"""
    one = pd.Series(1.0, index=df.index)
    if df.empty or prices is None or prices.empty or 'isin' not in df:
        return one
    p = prices.drop_duplicates('isin').set_index('isin')
    when = pd.Series(pd.NaT, index=df.index)
    for c in [date_col] if isinstance(date_col, str) else date_col:
        if c in df:
            when = when.fillna(pd.to_datetime(df[c], errors='coerce'))
    col = 'share_steps' if of == 'shares' else 'price_steps'
    if col in p:
        steps = p[col].dropna()
        steps = steps[steps.ne('')]
        mine = df['isin'].map(steps)
        for isin, days in when[mine.notna()].groupby(df['isin']):
            one.loc[days.index] = _since(steps[isin], days)
        return one
    if 'last_split_date' not in p:
        return one
    split = pd.to_datetime(df['isin'].map(p['last_split_date']), errors='coerce')
    n = pd.to_numeric(df['isin'].map(p['n_splits']), errors='coerce').fillna(0)
    f = pd.to_numeric(df['isin'].map(p['last_split_factor']), errors='coerce')
    after = split.notna() & (when.isna() | (when < split))
    return one.where(~after, f).where(~(after & (when.isna() | (n > 1))))


def with_split_factors(elig: pd.DataFrame, sh: pd.DataFrame, prices: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """`split_factor` (for share counts) on each eligible trade (its trade day) and each shareholding row (its quarter end),
    and `price_factor` on each trade: they put that day's shares and price on today's basis, so ideas.decisions adds shares
    bought before and after a split or bonus on one basis (owner, 17 Dec 2026: Kapston's 1:5 split of 10 Dec gave a sale
    averaging Rs 277.7 against a close near Rs 151). On shallow copies: the caller's tables are not copied or changed."""
    if elig is not None and not elig.empty and 'isin' in elig:
        elig = elig.copy(deep=False)
        elig['split_factor'] = split_since(elig, prices, of='shares').to_numpy()
        elig['price_factor'] = split_since(elig, prices).to_numpy()
    if sh is not None and not sh.empty and 'isin' in sh and 'quarter_end' in sh:
        sh = sh.copy(deep=False)
        sh['split_factor'] = split_since(sh, prices, 'quarter_end', of='shares').to_numpy()
    return elig, sh


def average_daily_value(prices: pd.DataFrame, sessions: int = ADV_SESSIONS) -> pd.DataFrame:
    """isin -> adv_20d (Rs, the mean of each session's traded value summed over NSE and BSE, over the last `sessions`
    sessions with a print) and adv_sessions (how many sessions it rests on; fewer than `sessions` for a new or thinly
    traded stock). A trade's size against it says how much of the market's usual day the insider took
    (owner, 19 Nov 2026)."""
    p = prices.dropna(subset=['isin', 'value'])
    p = p[(p['isin'] != '') & (pd.to_numeric(p['value'], errors='coerce') > 0)]
    if p.empty:
        return pd.DataFrame(columns=['isin', 'adv_20d', 'adv_sessions'])
    day = p.groupby(['isin', 'date'], as_index=False)['value'].sum().sort_values(['isin', 'date'])
    tail = day.groupby('isin').tail(sessions)
    return tail.groupby('isin').agg(adv_20d=('value', 'mean'), adv_sessions=('value', 'size')).reset_index()


def price_panel(prices: pd.DataFrame, field: str) -> pd.DataFrame:
    """date x ISIN panel of `field`, NSE preferred, BSE filling the gaps. Side-window series (block window, T+0;
    adjust.SIDE_SERIES) are never the day's price."""
    p = adjust.regular_series(prices).dropna(subset=['isin', field])
    p = p[p['isin'] != '']
    p = p.assign(_rank=(p['exchange'] != 'NSE').astype(int)).sort_values(['isin', 'date', '_rank', 'value'],
                                                                         ascending=[True, True, True, False])
    p = p.drop_duplicates(['isin', 'date'])
    return p.pivot(index='date', columns='isin', values=field).sort_index()


def adjusted_panels(px: pd.DataFrame, actions: pd.DataFrame | None = None):
    """(close, open) date x ISIN panels adjusted as of the last stored session. `actions`: the filed corporate
    actions (clean `actions` and `bse_actions`), which classify a reset as a bonus or split (insiders_clean/adjust.py).
    A split's new ISIN carries its old ISIN's prints (adjust.bridge_isins), so its line and its split are whole."""
    close, open_, f, _ = adjusted_and_raw(px, actions)
    return close, open_, f


def adjust_prices(px: pd.DataFrame, actions: pd.DataFrame | None = None):
    """(price rows with `adj`, the close on today's basis; factors; {old ISIN: new ISIN}). A split's new ISIN carries the
    prints of every ISIN before it, and the actions filed under them."""
    px, links = adjust.bridge_isins(px)
    if links and actions is not None and len(actions) and 'isin' in actions:
        extra, moved = [], actions[actions['isin'].isin(set(links))]
        while len(moved) and len(extra) < 10:      # A's split applies to B's line and, after a second one, to C's
            moved = moved.assign(isin=moved['isin'].map(links))
            extra.append(moved)
            moved = moved[moved['isin'].isin(set(links))]
        actions = pd.concat([actions, *extra], ignore_index=True)
    px = adjust.regular_series(px)
    f = adjust.inherit_nse(adjust.implied_factors(px, actions=actions))
    adj = adjust.adjust_as_of(f, px[['exchange', 'isin', 'date', 'close']].dropna(), px['date'].max())
    px = px.merge(adj[['exchange', 'isin', 'date', 'adj_close']], on=['exchange', 'isin', 'date'], how='left')
    return px.rename(columns={'adj_close': 'adj'}), f, links


def panels(px: pd.DataFrame):
    """(adjusted close, adjusted open, unadjusted close) date x ISIN, from adjust_prices' rows."""
    ratio = (px['adj'] / px['close']).where(px['close'] > 0)
    p = px.assign(adj_open=px['open'] * ratio)
    return price_panel(p, 'adj'), price_panel(p, 'adj_open'), price_panel(p, 'close')


def adjusted_and_raw(px: pd.DataFrame, actions: pd.DataFrame | None = None):
    """adjusted_panels plus the unadjusted close panel of the same bridged prints (the price-jump audit compares
    the two: insiders_clean/price_jumps.py)."""
    p, f, _ = adjust_prices(px, actions)
    close, open_, raw = panels(p)
    return close, open_, f, raw


def bucket(rank: float) -> str | None:
    if pd.isna(rank):
        return None
    return 'Large' if rank <= 100 else 'Mid' if rank <= 250 else 'Small' if rank <= 500 else 'Micro'


def price_summary(close: pd.DataFrame, meta: pd.DataFrame, factors: pd.DataFrame, mcap: pd.DataFrame | None,
                  adv: pd.DataFrame | None = None, raw: pd.DataFrame | None = None, sizes: pd.DataFrame | None = None) -> pd.DataFrame:
    """`close`: adjusted date x ISIN panel, `raw`: the same as printed (line_steps). `meta`: isin, symbol, name, exchange.
    `factors`: implied factors with kind. `mcap`: symbol, market_cap for the latest day (or None). `sizes`: the security
    master (isin, market_cap), whose figure is the company's size wherever it has one (data panel, 28 Dec 2026: NSE's file
    by symbol gave Shalimar 967 Cr against 6,163, Kalyani Cast-Tech another company's 14 Cr, and nothing for BSE-only names);
    NSE's file by symbol is then only for an NSE line the master has no size for."""
    asof = close.index.max()
    last = close.apply(lambda s: s.last_valid_index())
    out = pd.DataFrame({'isin': close.columns, 'last_date': last.values})
    out['latest_close'] = [close.at[d, i] if pd.notna(d) else float('nan') for i, d in zip(out['isin'], out['last_date'])]
    year = close.loc[asof - pd.Timedelta(days=365):]
    out['high_52w'] = out['isin'].map(year.max())
    out['low_52w'] = out['isin'].map(year.min())
    out['pct_off_high'] = out['latest_close'] / out['high_52w'] - 1
    ff = close.ffill()
    for days in (90, 180):
        cut = ff.loc[:asof - pd.Timedelta(days=days)]
        out[f'ret_{days}d'] = out['isin'].map(out['latest_close'].set_axis(out['isin']) / cut.iloc[-1] - 1) if len(cut) else float('nan')
    out = out.merge(meta.drop_duplicates('isin'), on='isin', how='left')
    sf = factors[factors['kind'] == 'split_bonus'].dropna(subset=['factor']).sort_values('date')
    if len(sf):
        g = sf.groupby('isin').agg(last_split_date=('date', 'max'), last_split_factor=('factor', 'last'), n_splits=('date', 'nunique'))
        out = out.merge(g, left_on='isin', right_index=True, how='left')
    else:
        out['last_split_date'], out['last_split_factor'], out['n_splits'] = pd.NaT, float('nan'), 0
    out['n_splits'] = out['n_splits'].fillna(0).astype(int)
    if raw is not None:
        out = out.merge(line_steps(close, raw, factors), on='isin', how='left')
    out['market_cap'] = float('nan')
    if sizes is not None and len(sizes):
        out['market_cap'] = pd.to_numeric(out['isin'].map(sizes.drop_duplicates('isin').set_index('isin')['market_cap']), errors='coerce')
    if mcap is not None and len(mcap):
        m = mcap.dropna(subset=['market_cap']).sort_values('market_cap', ascending=False).drop_duplicates('symbol').set_index('symbol')
        # by ticker only on NSE, as another company may own it at BSE; units of a trust (Roadstar InvIT, last traded at BSE) are in no company list
        on_nse = out['exchange'].eq('NSE') | out['isin'].astype(str).str[7:9].isin(['23', '25']) if 'exchange' in out else True
        out['market_cap'] = out['market_cap'].fillna(out['symbol'].map(m['market_cap']).where(on_nse))
    out['market_cap'] = out['market_cap'].where(out['market_cap'] > 0)
    out['mcap_rank'] = out['market_cap'].rank(ascending=False, method='first')
    out['mcap_bucket'] = out['mcap_rank'].map(bucket)
    if adv is not None and len(adv):
        out = out.merge(adv, on='isin', how='left')
    return out.reindex(columns=[c for c in COLUMNS if raw is not None or c not in ('price_steps', 'share_steps')])


def price_history(close: pd.DataFrame, isins, days: int = 400) -> pd.DataFrame:
    """Long table (isin, date, close) of adjusted closes over the last `days`
    calendar days for the given ISINs: the price lines on the site's pages."""
    keep = [i for i in pd.unique(pd.Series(list(isins)).dropna()) if i in close.columns]
    if not keep:
        return pd.DataFrame(columns=['isin', 'date', 'close'])
    win = close.loc[close.index.max() - pd.Timedelta(days=days):, keep]
    out = win.reset_index().melt(id_vars=win.index.name or 'date', var_name='isin', value_name='close')
    out = out.rename(columns={win.index.name or 'date': 'date'}).dropna(subset=['close'])
    out['close'] = out['close'].astype('float32')
    return out[['isin', 'date', 'close']].sort_values(['isin', 'date']).reset_index(drop=True)


def market_strip(ix: pd.DataFrame, names=('Nifty 500', 'Nifty Smallcap 250', 'Nifty Microcap 250')) -> list[dict]:
    """Per broad index: last close and date, distance from the 200-session
    average, and the 1-month (21-session) change."""
    out = []
    for name in names:
        s = ix[ix['symbol'] == name].drop_duplicates('date').set_index('date')['close'].sort_index().dropna()
        if len(s) < 22:
            continue
        ma = s.tail(200).mean() if len(s) >= 200 else float('nan')
        out.append({'index': name, 'date': s.index[-1].strftime('%Y-%m-%d'), 'close': float(s.iloc[-1]),
                    'vs_200d': float(s.iloc[-1] / ma - 1) if ma == ma else None,
                    'chg_1m': float(s.iloc[-1] / s.iloc[-22] - 1)})
    return out
