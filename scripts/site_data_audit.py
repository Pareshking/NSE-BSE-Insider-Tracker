"""Read-only audit of every table the site reads (SITE_AUDIT in Clean peek, 28 Dec 2026).

One line per check: table, what would be wrong, rows that fail, rows tested, and up to eight examples (company, date,
figures: never a person's name, the log is public). A check whose columns are missing says so and is not counted as passed.
Nothing is written.
"""
from __future__ import annotations

import io
import re
import sys
import traceback
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
for p in (str(ROOT), str(ROOT / 'scripts')):
    if p not in sys.path:
        sys.path.insert(0, p)

START = pd.Timestamp('2025-10-08')
SHOW = 8


def num(s):
    return pd.to_numeric(s, errors='coerce').astype('float64')


def day(s):
    """A date column as days, whatever the source wrote ('2025-10-08', '05-Oct-2026 21:47:48', a timestamp)."""
    d = pd.to_datetime(s, errors='coerce', format='mixed', dayfirst=False, utc=True)
    return d.dt.tz_localize(None).dt.normalize()


def far(a, b, tol, least=0.0):
    """Where two figures differ by more than `tol` of the larger, and by more than `least`."""
    a, b = num(a), num(b)
    return ((a - b).abs() > np.maximum(tol * np.maximum(a.abs(), b.abs()), least)) & a.notna() & b.notna()


def rights_against_shares(actions: pd.DataFrame, shares: pd.DataFrame) -> pd.DataFrame:
    """Rights issues with a filed ratio: new shares per share held as filed (`offered`) and as the company's own share counts say (`added`: the
    last count before the ex-date against the first one 25 or more days after). `off`: over a quarter apart; other issues of the quarter,
    a partly taken-up issue and an unfiled later quarter are ordinary reasons, so each is read by hand."""
    r = actions[actions['purpose'].eq('rights') & actions['ratio'].notna()].copy()
    r['ex_date'] = pd.to_datetime(r['ex_date'], errors='coerce')
    r = r.dropna(subset=['isin', 'ex_date']).drop_duplicates(['isin', 'ex_date', 'ratio'])
    q = shares[num(shares['total_shares']).gt(0)].assign(q=pd.to_datetime(shares['quarter_end'], errors='coerce'), n=num(shares['total_shares']),
                                                         co=shares['isin'].astype(str).str[:9]).sort_values('q')
    by = dict(tuple(q.groupby('co')))
    out = []
    for x in r.itertuples():
        new, held = (float(v) for v in str(x.ratio).split(':'))
        g = by.get(str(x.isin)[:9])
        b = g[g['q'] < x.ex_date].tail(1) if g is not None else q.iloc[0:0]
        a = g[g['q'] >= x.ex_date + pd.Timedelta(days=25)].head(1) if g is not None else q.iloc[0:0]
        ok = len(a) and len(b)
        out.append({'offered': round(new / held, 4), 'added': round(a['n'].iloc[0] / b['n'].iloc[0] - 1, 4) if ok else np.nan,
                    'before_on': b['q'].iloc[0].date() if ok else None, 'after_on': a['q'].iloc[0].date() if ok else None})
    r = pd.concat([r.reset_index(drop=True), pd.DataFrame(out, columns=['offered', 'added', 'before_on', 'after_on'])], axis=1)
    return r.assign(off=(r['added'] / r['offered'] - 1).abs().gt(.25))


class Audit:
    def __init__(self, read, out=print):
        self.read, self.out, self.found = read, out, []
        self.missing = []

    def check(self, table, what, df, bad, cols=(), tested=None, show=SHOW):
        bad = pd.Series(bad, index=df.index).fillna(False).astype(bool)
        n, of = int(bad.sum()), int(len(df) if tested is None else pd.Series(tested, index=df.index).fillna(False).sum())
        self.found.append((table, what, n, of))
        self.out(f'{"FAIL" if n else "ok  "} {table}: {what}: {n} of {of}')
        if n and len(cols):
            x = df.loc[bad, [c for c in dict.fromkeys(cols) if c in df]].head(show)
            self.out('       ' + x.to_string(index=False, max_colwidth=34).replace('\n', '\n       '))

    def run(self, only=()):
        unknown = sorted(set(only) - {n[2:] for n in dir(self) if n.startswith('t_')})
        if unknown:   # '0 checks' would read as a clean result (28 Dec 2026)
            raise SystemExit(f'no such check: {", ".join(unknown)}; nothing was checked')
        for name in [n for n in dir(self) if n.startswith('t_')]:
            if only and name[2:] not in only:
                continue
            try:
                getattr(self, name)()
            except Exception as exc:
                if type(exc).__name__ == 'NoSuchKey':
                    self.out(f'note {name[2:]}: a table of this check is not built yet; what was read before it is checked above')
                    self.missing.append(name[2:])
                    continue
                self.found.append((name[2:], 'the check itself failed', 1, 1))
                self.out(f'NOT CHECKED {name[2:]}: ' + traceback.format_exc().strip().splitlines()[-1])
                self.out('       ' + ' | '.join(traceback.format_exc().strip().splitlines()[-3:-1]))
        bad = sorted((f for f in self.found if f[2]), key=lambda f: -f[2])
        self.out(f'\n{len(self.found)} checks, {len(bad)} with something to look at')
        for t, w, n, of in bad:
            self.out(f'{n:>8} of {of:<8} {t}: {w}')
        return self.found

    # ---- one method a table ----
    def t_insider_trades(self):
        t, T = 'insider_trades', self.read('clean/current/insider_trades.parquet')
        c = ['symbol', 'trade_date_from', 'trade_date_to', 'broadcast_date', 'kind', 'side', 'quantity', 'price', 'value',
             'day_low', 'day_high', 'price_check']
        q, v, p = num(T['quantity']), num(T['value']), num(T['price'])
        eq = ~T['security_type_raw'].astype(str).str.contains('other', case=False)
        self.check(t, 'repeated trade_id', T, T['trade_id'].duplicated(keep=False), c)
        P = T[T['is_primary'].astype(bool)]
        key = ['isin', 'person_id', 'side', 'kind', 'quantity', 'trade_date_from', 'trade_date_to', 'holding_after', 'value']   # lots of one day share an opening holding (Monolith)
        self.check(t, 'counted rows alike in person, side, shares, value, dates and holding', P,
                   P.duplicated(key, keep=False) & num(P['quantity']).gt(0) & ~P['kind'].astype(str).str.startswith('pledge'), c + ['exchange', 'holding_after'])
        key2 = ['isin', 'person_id', 'side', 'quantity', 'trade_date_to']
        d = P.duplicated(key2, keep=False) & num(P['quantity']).gt(0) & P['exchange'].groupby([P[k] for k in key2]).transform('nunique').gt(1)
        self.check(t, 'both exchanges\' copy counted', P, d, c + ['exchange'])
        self.check(t, 'no shares', T, ~q.gt(0), c)
        self.check(t, 'side blank on a trade kind that has one', T, T['side'].isna() & ~T['kind'].astype(str).str.startswith('pledge'), c + ['mode_raw', 'transaction_type_raw'])
        self.check(t, 'value is not shares x price', T, far(v, q * p, .02, 2), c)
        m = T['is_market'].astype(bool) & eq
        lo, hi = num(T['day_low']), num(T['day_high'])
        self.check(t, 'market trade with a price outside its days\' range by over 5%', T, m & ((p < lo * .95) | (p > hi * 1.05)), c + ['marks'], m & p.notna() & lo.notna())
        self.check(t, 'market trade with no value', T, m & ~v.gt(0), c, m)
        self.check(t, 'over 25% of the company in one market trade', T, m & num(T['pct_of_mcap']).gt(25), c + ['pct_of_mcap'])
        a, b = day(T['trade_date_from']), day(T['trade_date_to'])
        pub = day(T['broadcast_date'])
        self.check(t, 'dates out of order', T, (a > b) | (b > pub), c)
        self.check(t, 'trade before the site\'s window', T, b < START, c)
        self.check(t, 'one row covers over 60 days', T, (b - a).dt.days.gt(60), c)
        hb, ha = num(T['holding_before']), num(T['holding_after'])
        sgn = T['side'].map({'BUY': 1, 'SELL': -1})
        self.check(t, 'holding moves by other than the shares traded', T, far(ha, hb + sgn * q, .02, 10) & sgn.notna(), c + ['holding_before', 'holding_after', 'holding_check'], sgn.notna())
        cap = num(T['market_cap'])
        self.check(t, 'market cap under Rs 1 Cr', T, cap.lt(1e7), c + ['market_cap'])
        self.check(t, 'market cap at trade 5x off the latest', T, (cap / num(T['market_cap_at_trade'])).pipe(lambda r: r.gt(5) | r.lt(.2)), ['symbol', 'trade_date_to', 'market_cap', 'market_cap_at_trade', 'market_cap_basis'])
        self.check(t, 'person role missing', T, T['person_role'].eq('missing'), c + ['person_category_raw'])
        g = P[P['is_market'].astype(bool)].groupby(['isin', 'person_id', 'trade_date_to'])['side'].transform('nunique')
        self.check(t, 'same person bought and sold the same day in the market', P[P['is_market'].astype(bool)], g.gt(1), c)

    def t_deals(self):
        t, D = 'deals', self.read('clean/current/deals.parquet')
        c = ['symbol', 'date', 'exchange', 'feeds', 'side', 'quantity', 'price', 'value', 'market_cap_at_trade']
        q, p, v = num(D['quantity']), num(D['price']), num(D['value'])
        self.check(t, 'repeated deal_id', D, D['deal_id'].duplicated(keep=False), c)
        self.check(t, 'value is not shares x price', D, far(v, q * p, .01, 2), c)
        self.check(t, 'over 25% of the company', D, num(D['pct_of_mcap']).gt(25), c + ['pct_of_mcap'])
        self.check(t, 'no company matched', D, D['security_match'].eq('unmatched'), c + ['company'])
        self.check(t, 'no market cap', D, D['market_cap_at_trade'].isna(), c)
        key = ['isin', 'client_id', 'side', 'quantity', 'date']
        x = D.groupby(key)['exchange'].transform('nunique').gt(1)
        self.check(t, 'same client, side, shares and day on both exchanges', D, x, c)
        x = D['client_name'].isna() | D['client_name'].astype(str).str.strip().isin(['', '-', 'nan'])
        self.check(t, 'no client name', D, x, c)
        # a block trade has both its sides in one file, so a day's bought and sold shares are equal unless a line was lost (28 Dec 2026)
        b = D[D['feeds'].astype(str).str.contains('block')].assign(q=q)
        g = b.pivot_table(index=['exchange', 'symbol', 'date'], columns='side', values='q', aggfunc='sum').reindex(columns=['BUY', 'SELL']).fillna(0).reset_index()
        self.check(t, 'block deals of a company and day: shares bought are not shares sold', g, far(g['BUY'], g['SELL'], 0, 1), ['exchange', 'symbol', 'date', 'BUY', 'SELL'])
        px = self.prices()
        if px is not None:
            # by issuer, not ISIN: a split gives a new ISIN, and a deal before it carries the new one (BANSALWIRE, 27 Dec 2026)
            px = px.assign(issuer=px['isin'].astype(str).str[:7], v=num(px['volume'])).sort_values('v', ascending=False).drop_duplicates(['issuer', 'date', 'exchange'])
            m = D.assign(d=day(D['date']), ex=D['exchange'].str.upper(), issuer=D['isin'].astype(str).str[:7]).merge(
                px.drop(columns=['isin', 'v']), left_on=['issuer', 'd', 'ex'], right_on=['issuer', 'date', 'exchange'], how='left', suffixes=('', '_px'))
            mp, mq = num(m['price']), num(m['quantity'])
            cc = c + ['low', 'high', 'volume']
            self.check(t, 'price outside the day\'s range by over 10%', m, (mp < m['low'] * .9) | (mp > m['high'] * 1.1), cc, m['low'].notna())
            blk = m['feeds'].eq('bulk')
            self.check(t, 'bulk deal of more shares than traded that day', m, blk & (mq > m['volume'] * 1.01), cc, blk & m['volume'].notna())
            self.check(t, 'no price held for the company that day', m, m['low'].isna(), c)

    def prices(self):
        if not hasattr(self, '_px'):
            self._px = self.read('PRICES')
        return self._px

    def t_prices(self):
        t, x = 'prices', self.prices()
        if x is None:
            return
        c = ['symbol', 'exchange', 'series', 'date', 'open', 'high', 'low', 'close', 'volume']
        o, h, l, k = (num(x[i]) for i in ('open', 'high', 'low', 'close'))
        self.check(t, 'close outside the day\'s low and high', x, (k > h * 1.001) | (k < l * .999), c, h.gt(0))
        self.check(t, 'zero or negative close', x, ~k.gt(0), c)
        self.check(t, 'more than one row for a company, exchange and day', x, x.duplicated(['isin', 'exchange', 'date'], keep=False), c)
        n = x[x['date'] >= START].groupby(['exchange', 'date'])['isin'].nunique().unstack(0)
        med = n.rolling(21, center=True, min_periods=5).median()
        low = n[(n < med * .9).any(axis=1)]
        self.check(t, 'day with under 90% of the usual companies', n.reset_index(), (n < med * .9).any(axis=1).to_numpy(), ['date', 'NSE', 'BSE'])
        both = x[x['date'] >= START].pivot_table(index=['isin', 'date'], columns='exchange', values='close').dropna().reset_index()
        w = x[x['date'] >= START].assign(v=num(x['value'])).pivot_table(index=['isin', 'date'], columns='exchange', values='v')
        w = both[['isin', 'date']].merge(w.min(axis=1).rename('least').reset_index(), how='left')['least'].fillna(0)
        self.check(t, 'NSE and BSE close more than 15% apart, over Rs 1 lakh traded on both', both, far(both['NSE'], both['BSE'], .15) & w.gt(1e5).to_numpy(), ['isin', 'date', 'NSE', 'BSE'])
        self.check(t, 'NSE and BSE close more than 15% apart', both, far(both['NSE'], both['BSE'], .15), ['isin', 'date', 'NSE', 'BSE'])

    def t_results(self):
        for t in ('results', 'bse_results'):
            R = self.read(f'clean/current/{t}.parquet')
            if R is None or R.empty:
                print(f'note {t}: no table')
                continue
            self._results(t, R)

    def _results(self, t, R):
        c = ['symbol', 'period_end', 'consolidated', 'rounding', 'broadcast_date', 'quarter_revenue', 'quarter_profit', 'quarter_eps_basic']
        L = R[~R['superseded'].astype(bool)].copy() if 'superseded' in R else R.copy()
        self.check(t, 'two live rows for a company, quarter and basis', L, L['isin'].notna() & L.duplicated(['isin', 'period_end', 'consolidated'], keep=False), c + ['event_id'])
        for a in ('quarter', 'ytd'):
            g = {k: num(L[f'{a}_{k}']) for k in ('revenue', 'other_income', 'total_income', 'total_expenses', 'profit_before_tax', 'tax', 'profit', 'eps_basic', 'profit_before_exceptional_and_tax', 'exceptional_items')}
            cc = ['symbol', 'period_end', 'consolidated', 'rounding', 'kind'] + [f'{a}_{k}' for k in g]
            nb = ~L['kind'].isin(['BANKING', 'LI', 'GI', 'INS_IND_AS'])
            self.check(t, f'{a}: income is not revenue + other income', L, nb & far(g['total_income'], g['revenue'] + g['other_income'].fillna(0), .02, 1e6), cc[:8], nb)
            self.check(t, f'{a}: profit before tax is not income - expenses + exceptional (5%)', L, nb & far(g['profit_before_tax'], g['total_income'] - g['total_expenses'] + g['exceptional_items'].fillna(0), .05, 5e6) & far(g['profit_before_tax'], g['total_income'] - g['total_expenses'] - g['exceptional_items'].fillna(0), .05, 5e6), cc, nb)
            self.check(t, f'{a}: profit and EPS of opposite signs', L, (g['profit'] * g['eps_basic'] < 0) & g['profit'].abs().gt(1e7) & g['eps_basic'].abs().gt(.1), cc[:4] + [f'{a}_profit', f'{a}_profit_owners', f'{a}_eps_basic'])
            self.check(t, f'{a}: profit above income', L, (g['profit'] > g['total_income'].clip(lower=0) * 1.5) & g['profit'].gt(1e8) & ~g['exceptional_items'].abs().gt(0), cc)
        L['pe'] = day(L['period_end'])
        if 'replacement_doubt' in L:      # results._choose, 28 Dec 2026
            self.check(t, 'a later filing stands though the one before it fits the year better', L, L['replacement_doubt'].notna(), c + ['replacement_doubt'])
            self.check(t, 'a later filing held back', R, R['replacement_held'].notna(), c + ['replacement_held'])
            self.check(t, 'the year to date was worked out', L, L['ytd_worked_out'].notna(), c[:3] + ['ytd_worked_out', 'ytd_revenue', 'ytd_revenue_filed', 'ytd_profit', 'ytd_profit_filed'])
        half = far(num(L['quarter_revenue']), num(L['ytd_revenue']), 1e-6, 1e4)
        self.check(t, 'quarter equal to its year to date, not June', L, ~half & num(L['ytd_revenue']).gt(5e7) & num(L['quarter_revenue']).notna() & L['pe'].dt.month.ne(6), c + ['ytd_revenue'])
        self.check(t, 'negative revenue in a quarter worked out', L, num(L['quarter_revenue']).lt(-3e5) & L['quarter_derived'].fillna(False).astype(bool), c)
        L = L.sort_values(['isin', 'consolidated', 'pe'])
        rev = num(L['quarter_revenue'])
        G = L.groupby(['isin', 'consolidated'])
        med = rev.groupby([L['isin'], L['consolidated']]).transform('median')
        n = G['pe'].transform('size')
        self.check(t, 'quarter revenue 20x off the company\'s own median (over Rs 5 Cr)', L, n.ge(3) & ((rev > med * 20) & rev.gt(5e7) & med.gt(1e6) | (rev < med / 20) & med.gt(5e7)), c + ['kind'])
        sh = num(L['quarter_profit']) / num(L['quarter_eps_basic']).where(num(L['quarter_eps_basic']).abs() > .5)
        ms = sh.groupby([L['isin'], L['consolidated']]).transform('median')
        self.check(t, 'shares implied by profit / EPS 20x off the company\'s own median', L, n.ge(3) & ((sh / ms).gt(20) | (sh / ms).between(0, .05)), c)
        b = day(L['broadcast_date'])
        self.check(t, 'filed before the quarter ended', L, b < L['pe'], c)
        self.check(t, 'no quarter revenue', L, rev.isna(), c + ['xbrl_status', 'kind'])
        sec = self.read('clean/current/securities.parquet')
        big = sec[num(sec['market_cap']).ge(5e9) & sec['nse_symbol'].notna() & ~sec['is_sme'].astype(bool)]
        have = set(L.loc[L['pe'].eq(pd.Timestamp('2026-09-30')), 'isin']) | self.quarter_at_bse('bse_results', 'period_end')
        self.check(t, 'NSE company over Rs 500 Cr with no September 2026 quarter', big, ~big['isin'].isin(have), ['nse_symbol', 'bse_code', 'isin', 'display_name', 'market_cap'])

    def _holding(self, t, S):
        c = ['symbol', 'quarter_end', 'submission_date', 'promoter_holding_pct', 'public_holding_pct', 'employee_trust_pct', 'total_shares']
        S = S.copy()
        S['q'] = day(S['quarter_end'])
        self.check(t, 'two rows for a company and quarter', S, S.duplicated(['isin' if S['isin'].notna().all() else 'symbol', 'q'], keep=False), c + ['revised'])
        tot = num(S['promoter_holding_pct']).fillna(0) + num(S['public_holding_pct']).fillna(0) + num(S['employee_trust_pct']).fillna(0)
        self.check(t, 'promoter + public + trust is not 100', S, (tot - 100).abs().gt(1), c)
        kinds = [k for k in S.columns if k.endswith('_pct') and k.split('_pct')[0] in ('promoter', 'mf', 'insurance', 'banks_fi', 'aif', 'other_dii', 'fpi', 'other_foreign', 'govt', 'retail', 'hni', 'corporate', 'other_public', 'non_public_other')]
        k = S[kinds].apply(num)
        self.check(t, 'holder kinds do not add up to 100', S, (k.sum(axis=1) - 100).abs().gt(1) & k.notna().any(axis=1), c + kinds, k.notna().any(axis=1))
        self.check(t, 'read promoter % differs from the exchange\'s by over 1 point', S, (num(S['promoter_pct']) - num(S['promoter_holding_pct'])).abs().gt(1), c + ['promoter_pct'])
        self.check(t, 'pledge over 100% of the promoters\' holding', S, num(S['promoter_encumbered_pct']).gt(100.5) | num(S['promoter_pledge_pct']).gt(100.5), c + ['promoter_pledge_pct', 'promoter_encumbered_pct'])
        self.check(t, 'promoter % and shares disagree', S, (num(S['promoter_shares']) / num(S['pct_base_shares']) * 100 - num(S['promoter_pct'])).abs().gt(1), c + ['promoter_shares', 'promoter_pct'])
        self.check(t, 'quarter end not a quarter end', S, ~(S['q'].dt.is_quarter_end), c)
        self.check(t, 'filed before the quarter ended', S, day(S['submission_date']) < S['q'], c)
        self.check(t, 'the filing was not read', S, ~S['xbrl_status'].eq('ok'), c + ['xbrl_status', 'xbrl_error'])
        S = S.sort_values(['symbol', 'q'])
        g = S.groupby('symbol')
        for col, lim in (('promoter_holding_pct', 20), ('mf_pct', 10), ('fpi_pct', 15)):
            x = num(S[col])
            prev, nxt = x.groupby(S['symbol']).shift(), x.groupby(S['symbol']).shift(-1)
            self.check(t, f'{col} leaves by over {lim} points and comes back next quarter', S.assign(prev=prev, next=nxt), (x - prev).abs().gt(lim) & (x - nxt).abs().gt(lim) & (prev - nxt).abs().lt(lim / 4), ['symbol', 'quarter_end', 'prev', col, 'next', 'total_shares'])
        n = num(S['total_shares'])
        prev, nxt = n.groupby(S['symbol']).shift(), n.groupby(S['symbol']).shift(-1)
        self.check(t, 'share count leaves 3x and comes back', S.assign(prev=prev, next=nxt), ((n / prev).gt(3) | (n / prev).lt(1 / 3)) & (nxt / prev).between(.7, 1.4), ['symbol', 'quarter_end', 'prev', 'total_shares', 'next'])

    def t_shareholding(self):
        S = self.read('clean/current/shareholding.parquet')
        self._holding('shareholding', S)
        sec = self.read('clean/current/securities.parquet')
        big = sec[num(sec['market_cap']).ge(5e9) & sec['nse_symbol'].notna() & ~sec['is_sme'].astype(bool)]
        have = set(S.loc[day(S['quarter_end']).eq(pd.Timestamp('2026-09-30')), 'isin']) | self.quarter_at_bse('bse_shareholding', 'quarter_end')
        self.check('shareholding', 'NSE company over Rs 500 Cr with no September 2026 quarter', big, ~big['isin'].isin(have), ['nse_symbol', 'bse_code', 'isin', 'display_name', 'market_cap'])

    def t_bse_shareholding(self):
        self._holding('bse_shareholding', self.read('clean/current/bse_shareholding.parquet'))

    def _members(self, t, M, key, hold):
        c = ['symbol', 'quarter_end', 'shares', 'pct_of_company', 'type', 'section']
        base = num(M['shares']) / num(M['pct_of_company']) * 100
        g = base.where(num(M['pct_of_company']).gt(.5)).groupby(M['event_id']).transform('median')
        off = far(num(M['shares']) / g * 100, num(M['pct_of_company']), .1, .3)
        self.check(t, 'a holder\'s % does not follow from the shares', M, off, c)
        tot = num(M['pct_of_company']).groupby(M['event_id']).transform('sum')
        self.check(t, 'holders of one filing add up to over 100.5%', M, tot.gt(100.5), c)
        self.check(t, 'same holder, shares and filing twice', M, M.duplicated(['event_id', key, 'shares', 'section'], keep=False) & num(M['shares']).gt(0), c)
        self.check(t, 'no company matched', M, M['isin'].isna(), c)

    def t_promoter_group(self):
        for n in ('promoter_group', 'bse_promoter_group'):
            self._members(n, self.read(f'clean/current/{n}.parquet'), 'member_id', None)

    def t_public_holders(self):
        for n in ('public_holders', 'bse_public_holders'):
            H = self.read(f'clean/current/{n}.parquet')
            self._members(n, H, 'holder_key', None)
            c = ['symbol', 'quarter_end', 'type', 'category', 'shares', 'pct_of_company']
            from insiders_clean import public_holders
            ch = public_holders.changes(H, self.read('artifacts/prices_summary_slim.parquet'))
            pts = num(ch['pct_change'])
            self.check(n, 'said to have added half as much again while its % fell', ch, ch['change'].eq('added') & pts.lt(0) & (num(ch['shares_change']) > num(ch['prev_shares_now']) * .5), ['symbol', 'type', 'quarter_end', 'prev_shares', 'shares', 'prev_pct', 'pct_of_company'])
            self.check(n, 'bought or sold not known: the share count changed', ch, ch['change'].eq('unknown'), ['symbol', 'type', 'quarter_end', 'prev_shares', 'shares', 'prev_pct', 'pct_of_company'])
            self.check(n, 'holder type not known', H, H['type'].isna(), c)
            self.check(n, 'filing names holders in a section not read', H, H['holders_check'].eq('unmapped'), c)
            self.check(n, 'named holders add up to more than their category', H, H['holders_check'].eq('over_category'), c)

    def t_sast(self):
        for n in ('sast', 'bse_sast'):
            S = self.read(f'clean/current/{n}.parquet')
            c = ['symbol', 'transaction_date', 'broadcast_ts', 'action_type', 'shares_acquired', 'shares_sold', 'shares_after', 'pct_acquired', 'pct_sold', 'post_stake_pct', 'is_promoter']
            L = S[S['held_back_reason'].isna()]
            a, b = num(L['shares_acquired']), num(L['shares_sold'])
            self.check(n, 'repeated event', S, S['event_id'].duplicated(keep=False), c)
            self.check(n, 'live rows alike in holder, date and shares', L, L.duplicated(['symbol', 'acquirer_id', 'transaction_date', 'shares_acquired', 'shares_sold', 'post_stake_pct'], keep=False), c)
            self.check(n, 'neither bought nor sold', L, a.fillna(0).le(0) & b.fillna(0).le(0), c + ['mode'])
            self.check(n, 'stake after over 100%, or below 0', L, num(L['post_stake_pct']).gt(100) | num(L['post_stake_pct']).lt(0), c)
            r = num(L['shares_after']) / num(L['post_stake_pct']) * 100
            pa, ps = num(L['pct_acquired']), num(L['pct_sold'])
            for q, p, w in ((a, pa, 'bought'), (b, ps, 'sold')):
                self.check(n, f'% {w} does not follow from the shares (2x)', L, p.gt(.05) & q.gt(0) & ~(q / r * 100 / p).between(.5, 2) & r.gt(0) & np.isfinite(r), c, p.gt(.05) & r.gt(0))
            self.check(n, 'no company matched', L, L['isin'].isna(), c + ['company'])
            self.check(n, 'filed before the trade', L, day(L['broadcast_ts']) < day(L['transaction_date']), c)
            self.check(n, 'filed over 90 days after the trade', L, (day(L['broadcast_ts']) - day(L['transaction_date'])).dt.days.gt(90), c)
            self.check(n, 'promoter flag says no but the mode is inter-se', L, ~L['is_promoter'].astype(bool) & L['mode'].astype(str).str.contains('inter', case=False), c + ['mode'])

    DATED = ('insider_trades', 'deals', 'sast', 'bse_sast', 'depository_trades', 'encumbrances', 'bse_encumbrances', 'actions', 'bse_actions', 'meetings', 'bse_meetings',
             'results', 'bse_results', 'shareholding', 'bse_shareholding', 'preferential', 'qip', 'rights', 'buybacks', 'tenders', 'mf_holdings', 'mf_changes')

    def t_dates(self):
        """Every date column of every table: a value that is there and that pandas, reading the column in one go as the pages do, turns blank;
        and dates before 2015 or over a year ahead."""
        for t in self.DATED:
            try:
                T = self.read(f'clean/current/{t}.parquet')
            except Exception:  # noqa: BLE001 -- a table not built yet
                T = None
            if T is None or T.empty:
                continue
            for c in [c for c in T.columns if c.endswith(('_date', '_at', '_ts', '_from', '_to', '_end', '_public', '_day')) or c in ('date', 'day', 'month')]:
                v = T[c]
                if v.map(lambda x: isinstance(x, (int, float)) and x == x).any() or v.isna().all():
                    continue
                own, page = pd.to_datetime(v, errors='coerce', format='mixed', utc=True), pd.to_datetime(v, errors='coerce', utc=True)
                if own.isna().all():
                    continue
                lost, odd = v.notna() & own.notna() & page.isna(), (own < pd.Timestamp('2015-01-01', tz='UTC')) | (own > pd.Timestamp.now(tz='UTC') + pd.Timedelta(days=366))
                unread = v.notna() & v.astype(str).str.strip().ne('') & own.isna()
                for m, why in ((lost, 'a date a page reads as blank'), (unread, 'a date nobody can read'), (odd, 'a date before 2015 or over a year ahead')):
                    if m.any():
                        self.check(t, f'{c}: {why}', T.assign(value=v.astype(str)), m, [x for x in ('symbol', 'isin', 'value') if x == 'value' or x in T])

    def t_depository_trades(self):
        t, T = 'depository_trades', self.read('clean/current/depository_trades.parquet')
        if T is None or T.empty:
            print(f'note {t}: no table')
            return
        c = ['symbol', 'trade_date', 'made_public', 'side', 'route', 'shares', 'pct_of_company', 'shares_before', 'shares_after', 'pct_after']
        self.check(t, 'no company matched', T, T['isin'].isna(), c)
        self.check(t, 'the same trade twice', T, T.duplicated(['isin_filed', 'holder_id', 'trade_date', 'type_filed', 'shares', 'shares_after'], keep=False), c)
        moved = (num(T['shares_after']) - num(T['shares_before'])).abs()
        self.check(t, 'shares before and after do not differ by the trade', T, (moved - num(T['shares'])).abs().gt(1), c)
        self.check(t, 'made public before the trade', T, day(T['made_public']) < day(T['trade_date']), c)
        days = T.groupby(day(T['trade_date']))['event_id'].size().rename('trades').reset_index()
        self.check(t, 'weekday with under a tenth of the usual trades', days, days['trades'] < days['trades'].median() * .1, ['trade_date', 'trades'])

    def t_encumbrances(self):
        for t in ('encumbrances', 'bse_encumbrances'):
            E = self.read(f'clean/current/{t}.parquet')
            if E is None or E.empty:
                print(f'note {t}: no table')
                continue
            self._encumbrances(t, E)

    def _encumbrances(self, t, E):
        c = [x for x in ['symbol', 'bse_code', 'event_type', 'event_from', 'broadcast_date', 'shares', 'pct_of_company', 'encumbered_shares', 'encumbered_pct', 'pre_event_holding', 'pre_event_holding_pct', 'post_event_holding', 'post_event_holding_pct'] if x in E]
        self.check(t, 'no shares', E, ~num(E['shares']).gt(0), c)
        self.check(t, 'alike rows', E, E.duplicated(['symbol' if t == 'encumbrances' else 'bse_code', 'promoter_id', 'lender', 'event_type', 'event_from', 'shares'], keep=False), c)
        base = num(E['pre_event_holding']) / num(E['pre_event_holding_pct']) * 100
        self.check(t, '% of company does not follow from the shares (2x)', E, num(E['pct_of_company']).gt(.05) & ~(num(E['shares']) / base * 100 / num(E['pct_of_company'])).between(.5, 2) & np.isfinite(base), c)
        self.check(t, 'more pledged than held', E, num(E['shares']) > num(E['pre_event_holding']) * 1.01, c)
        self.check(t, 'over 90 days late', E, (day(E['broadcast_date']) - day(E['event_from'])).dt.days.gt(90), c)

    def t_actions(self):
        for n in ('actions', 'bse_actions'):
            A = self.read(f'clean/current/{n}.parquet')
            c = ['symbol', 'purpose', 'subject', 'ex_date', 'ratio', 'dividend_per_share', 'rights_issue_price']
            self.check(n, 'alike rows', A, A.duplicated(['isin', 'purpose', 'ex_date', 'subject'], keep=False), c)
            self.check(n, 'bonus or split without its ratio', A, A['purpose'].eq('bonus') & A['ratio'].isna() | A['purpose'].eq('split') & A['face_value_to'].isna(), c)
            self.check(n, 'dividend with no amount', A, A['purpose'].eq('dividend') & A['dividend_per_share'].isna(), c)
            px = self.last_close()
            if px is not None:
                m = A['isin'].map(px)
                self.check(n, 'dividend over 30% of the latest price', A.assign(close=m), num(A['dividend_per_share']) > m * .3, c + ['close'])
            self.check(n, 'purpose missing or other', A, A['purpose'].isna() | A['purpose'].isin(['other', '']), c)
        a, b = self.read('clean/current/actions.parquet'), self.read('clean/current/bse_actions.parquet')
        # a ratio the exchange typed wrong moves the past prices (Sical, 28 Dec 2026: 11:5 on both lists, 2:9 in the company's own notice)
        f = rights_against_shares(pd.concat([a, b], ignore_index=True), pd.concat(
            [self.read('clean/current/shareholding.parquet'), self.read('clean/current/bse_shareholding.parquet')], ignore_index=True))
        self.check('actions', 'rights ratio does not match the shares added', f, f['off'],
                   ['symbol', 'ex_date', 'ratio', 'rights_issue_price', 'offered', 'added', 'before_on', 'after_on'], show=60)
        k = ['bonus', 'split']
        n1, b1 = a[a['purpose'].isin(k)], b[b['purpose'].isin(k)]
        nse = set(self.read('clean/current/securities.parquet').loc[lambda d: d['nse_symbol'].notna(), 'isin'])
        x = b1[b1['isin'].isin(nse)]
        self.check('actions', 'bonus or split at BSE that NSE\'s table lacks', x, ~pd.MultiIndex.from_frame(x[['isin', 'purpose']]).isin(pd.MultiIndex.from_frame(n1[['isin', 'purpose']])), ['symbol', 'purpose', 'subject', 'ex_date'])

    def last_close(self):
        x = self.prices()
        if x is None:
            return None
        return x.sort_values('date').drop_duplicates('isin', keep='last').set_index('isin')['close']

    def t_meetings(self):
        for n in ('meetings', 'bse_meetings'):
            M = self.read(f'clean/current/{n}.parquet')
            c = ['symbol', 'meeting_date', 'purposes', 'description']
            self.check(n, 'alike rows', M, M.duplicated(['symbol', 'meeting_date', 'purposes'], keep=False), c)
            self.check(n, 'meeting over a year ahead', M, day(M['meeting_date']) > pd.Timestamp('2027-12-31'), c)
            self.check(n, 'no purpose read', M, M['purposes'].isna() | M['purposes'].astype(str).str.strip().eq(''), c)

    def t_issues(self):
        P = self.read('clean/current/preferential.parquet')
        c = ['symbol', 'stage', 'allotment_date', 'listing_date', 'offer_price', 'shares_allotted', 'amount_raised', 'amount_total', 'amount_unreliable']
        self.check('preferential', 'price zero', P, num(P['offer_price']).eq(0), c)
        full = num(P['shares_allotted']) * num(P['offer_price'])
        turned = ~far(P['amount_raised'], full * .75, .02)      # warrants turned into shares: a quarter was paid when they were issued
        self.check('preferential', 'raised is not shares x price', P, far(P['amount_raised'], full, .1, 1e5) & ~turned & ~P['amount_unreliable'].astype(bool), c)
        x = P[P['stage'].eq('listing')]
        self.check('preferential', 'listing rows alike in date, shares and price', x, x.duplicated(['symbol', 'allotment_date', 'shares_allotted', 'offer_price'], keep=False) & x['shares_allotted'].notna(), c)
        cap = self.read('clean/current/securities.parquet').set_index('isin')['market_cap']
        self.check('preferential', 'raised over the whole market cap', P.assign(mcap=num(P['isin'].map(cap))), num(P['amount_raised']) > num(P['isin'].map(cap)), c + ['mcap'])
        self.check('preferential', 'allotted before the site\'s first year', P, day(P['allotment_date']) < pd.Timestamp('2024-01-01'), c)
        A = self.read('clean/current/preferential_allottees.parquet')
        self.check('preferential_allottees', 'columns', A, [False] * len(A), A.columns)
        self.out('       columns: ' + ', '.join(A.columns))
        Q = self.read('clean/current/qip.parquet')
        c = ['symbol', 'stage', 'allotment_date', 'floor_price', 'issue_price', 'issue_vs_floor', 'shares_allotted', 'amount_raised', 'amount_unreliable']
        self.check('qip', 'issue price over 6% below, or 25% above, the floor', Q, num(Q['issue_vs_floor']).lt(-6) | num(Q['issue_vs_floor']).gt(25), c)
        self.check('qip', 'raised is not shares x price', Q, far(Q['amount_raised'], num(Q['shares_allotted']) * num(Q['issue_price']), .05, 1e5), c)
        self.check('qip', 'same company and allotment twice', Q[Q['stage'].eq('listing')], Q[Q['stage'].eq('listing')].duplicated(['isin', 'allotment_date'], keep=False), c)
        q = self.read('clean/current/qip_allottees.parquet')
        s = q.groupby('app_id').agg(symbol=('symbol', 'first'), listed=('shares', 'sum'), pct=('pct_of_issue', 'sum')).join(Q.set_index('app_id')['shares_allotted'])
        self.check('qip_allottees', 'allottees\' shares are not the issue\'s', s, far(s['listed'], s['shares_allotted'], .02), s.columns)
        R = self.read('clean/current/rights.parquet')
        self.check('rights', 'raised is not shares x price', R, far(R['amount_raised'], num(R['shares_allotted']) * num(R['offer_price']), .1, 1e5) & ~R['amount_unreliable'].astype(bool), ['symbol', 'offer_price', 'shares_allotted', 'amount_raised', 'amount_total'])
        self.check('rights', 'closed before it opened', R, day(R['issue_close_date']) < day(R['issue_open_date']), ['symbol', 'issue_open_date', 'issue_close_date'])

    def t_offers(self):
        B = self.read('clean/current/buybacks.parquet')
        c = ['symbol', 'route', 'offer_price', 'shares_sought', 'offer_value', 'shares_tendered', 'offer_open', 'offer_close', 'record_date', 'source']
        self.check('buybacks', 'value is not shares x price', B, far(B['offer_value'], num(B['shares_sought']) * num(B['offer_price']), .05), c)
        self.check('buybacks', 'no price', B, B['offer_price'].isna(), c)
        self.check('buybacks', 'no route', B, B['route'].isna(), c)
        self.check('buybacks', 'closed before it opened', B, day(B['offer_close']) < day(B['offer_open']), c)
        T = self.read('clean/current/tenders.parquet')
        c = ['symbol', 'offer_type', 'offer_price', 'shares_sought', 'shares_tendered', 'offer_open', 'offer_close']
        self.check('tenders', 'alike rows', T, T.duplicated(['symbol', 'offer_type', 'offer_open'], keep=False), c)
        self.check('tenders', 'closed before it opened', T, day(T['offer_close']) < day(T['offer_open']), c)
        n = T[day(T['offer_open']) >= START]
        self.check('tenders', 'in the site\'s window with no company matched', n, n['isin'].isna(), c + ['company'])

    def t_market_flows(self):
        M = self.read('clean/current/market_flows.parquet')
        c = ['date', 'source', 'segment', 'category', 'buy_cr', 'sell_cr', 'net_cr']
        self.check('market_flows', 'net is not buy - sell', M, far(M['net_cr'], num(M['buy_cr']) - num(M['sell_cr']), 0, .1), c)
        self.check('market_flows', 'repeated', M, M.duplicated(['date', 'source', 'segment', 'category'], keep=False), c)
        px = self.prices()
        if px is not None:
            days = sorted(px.loc[px['exchange'].eq('NSE') & (px['date'] >= START), 'date'].unique())
            for s, g in M.groupby('source'):
                h = set(day(g['date']))
                first = min(h)
                miss = pd.DataFrame({'date': [d for d in days if d not in h and d >= first]})
                self.check('market_flows', f'{s}: trading day missing since {first:%Y-%m-%d}', miss, [True] * len(miss), ['date'])
                if len(miss) > SHOW:
                    self.out('       all: ' + ' '.join(f'{d:%d%b%y}' for d in miss['date']))
        F = self.read('clean/current/fpi_sector_flows.parquet')
        g = F.groupby('fortnight_end').agg(sectors=('sector', 'nunique'), equity=('net_equity_cr', 'sum')).reset_index()
        self.check('fpi_sector_flows', 'fortnight with fewer sectors than usual', g, g['sectors'] < g['sectors'].median(), g.columns)
        prev = g.set_index('fortnight_end')
        p = F.groupby('prev_period_end')['prev_net_equity_cr'].sum()
        j = prev.join(p.rename('as_restated')).dropna().reset_index()
        self.check('fpi_sector_flows', 'fortnight\'s total differs from the next report\'s figure for it by over 5%', j, far(j['equity'], j['as_restated'], .05, 100), j.columns)

    def t_securities(self):
        S = self.read('clean/current/securities.parquet')
        c = ['isin', 'nse_symbol', 'bse_code', 'display_name', 'nse_market_cap', 'bse_market_cap', 'market_cap', 'sector', 'bse_group']
        self.check('securities', 'NSE symbol on two companies', S, S['nse_symbol'].notna() & S['nse_symbol'].duplicated(keep=False), c)
        self.check('securities', 'BSE code on two companies', S, S['bse_code'].notna() & S['bse_code'].duplicated(keep=False), c)
        self.check('securities', 'NSE and BSE market cap over 25% apart', S, far(S['nse_market_cap'], S['bse_market_cap'], .25), c)
        self.check('securities', 'no market cap', S, S['market_cap'].isna(), c)
        self.check('securities', 'market cap under Rs 1 Cr', S, num(S['market_cap']).lt(1e7), c)
        self.check('securities', 'same name on two ISINs', S, S['display_name'].duplicated(keep=False), c)
        h = self.read('clean/current/shareholding.parquet').assign(q=lambda d: day(d['quarter_end'])).sort_values('q').drop_duplicates('isin', keep='last').set_index('isin')['total_shares']
        px = self.last_close()
        if px is not None:
            x = S.assign(shares=num(S['isin'].map(h)), close=num(S['isin'].map(px)))
            x['shares_x_close'] = x['shares'] * x['close']
            self.check('securities', 'market cap over 30% off shares x close', x, far(x['shares_x_close'], x['market_cap'], .3), ['isin', 'nse_symbol', 'display_name', 'market_cap', 'shares_x_close', 'shares', 'close'], x['shares_x_close'].notna())
        I = self.read('clean/current/industry.parquet')
        big = S[num(S['market_cap']).ge(1e9)]
        j = big.merge(I[['isin', 'macro', 'sector', 'basic_industry', 'source']], on='isin', how='left', suffixes=('', '_ind'))
        self.check('industry', 'company over Rs 100 Cr with no full industry', j, j['basic_industry'].isna(), ['isin', 'nse_symbol', 'display_name', 'sector_ind', 'source', 'market_cap'])
        self.check('industry', 'company over Rs 100 Cr with no official sector', j, ~j['source'].isin(['nse', 'bse', 'paresh', 'nse_index']), ['isin', 'nse_symbol', 'display_name', 'sector_ind', 'source', 'market_cap'])
        self.check('industry', 'repeated company', I, I['isin'].duplicated(keep=False), I.columns)
        T = self.read('clean/current/tradability.parquet')
        self.check('tradability', 'last price over 10 days old', T, day(T['last_price_date']) < pd.Timestamp('2026-12-14'), ['symbol', 'series', 'last_price_date'])

    def quarter_at_bse(self, table, col, quarter='2026-09-30'):
        """Companies whose quarter is read from BSE's own list (NSE's list leaves out Abbott India, MCX and others)."""
        try:
            B = self.read(f'clean/current/{table}.parquet')
        except Exception:   # noqa: BLE001   not built yet
            return set()
        return set() if B is None or B.empty else set(B.loc[day(B[col]).eq(pd.Timestamp(quarter)), 'isin'].dropna())

    def t_left_isins(self):
        """A split or a merger gives a company a new ISIN: a table still on the old one shows half a history on its page."""
        S = self.read('clean/current/securities.parquet')
        now = S[S['market_cap'].notna()].drop_duplicates('nse_symbol').dropna(subset=['nse_symbol']).set_index('nse_symbol')['isin']
        code = S[S['market_cap'].notna()].dropna(subset=['bse_code']).drop_duplicates('bse_code').set_index('bse_code')['isin']
        own = S.drop_duplicates('isin').set_index('isin')
        cur = own['nse_symbol'].map(now).fillna(own['bse_code'].map(code))
        left = cur[cur.notna() & (cur != cur.index)]
        for t in ('insider_trades', 'deals', 'sast', 'bse_sast', 'encumbrances', 'actions', 'bse_actions', 'meetings', 'shareholding', 'bse_shareholding', 'results',
                  'preferential', 'rights', 'qip', 'tenders', 'buybacks', 'promoter_group', 'public_holders'):   # a fund's holding keeps the ISIN of its month-end
            try:
                X = self.read(f'clean/current/{t}.parquet')
            except Exception:   # noqa: BLE001
                continue
            if X is not None and 'isin' in X:
                self.check('left_isins', f'{t} rows on an ISIN the company has left', X, X['isin'].isin(left.index), ['symbol', 'isin'])

    def t_announcements(self):
        for n in ('announcement_reads', 'announcement_reads_history'):
            A = self.read(f'clean/current/{n}.parquet')
            self.check(n, 'repeated event', A, A['event_id'].duplicated(keep=False), ['symbol', 'broadcast_date', 'subject'])
            self.out('       status: ' + A['status'].value_counts().to_dict().__repr__())
            s = A.groupby('broadcast_date').size()
            self.out(f'       days {s.index.min()} to {s.index.max()}, {len(s)} days with any')

    # ---- the tables no check looked at until 28 Dec 2026 (CHECKLIST in Clean peek names any left) ----
    def t_universe(self):
        t, U, S = 'universe', self.read('clean/current/universe.parquet'), self.read('clean/current/securities.parquet')
        c = ['isin', 'nse_symbol', 'bse_code', 'market_cap', 'in_universe', 'why']
        self.check(t, 'ISIN twice', U, U['isin'].duplicated(keep=False), c)
        self.check(t, 'in or out against the Rs 100 Cr line', U, U['in_universe'].astype(bool) != num(U['market_cap']).ge(100e7), c)
        cap = U['isin'].map(num(S.drop_duplicates('isin').set_index('isin')['market_cap']))
        self.check(t, 'market cap not the security list\'s', U.assign(listed=cap), far(U['market_cap'], cap, .001) | (cap.notna() & num(U['market_cap']).isna()), [*c, 'listed'])
        live = U[U['nse_symbol'].notna() & num(U['market_cap']).notna()]
        self.check(t, 'one NSE symbol on two live ISINs', live, live['nse_symbol'].duplicated(keep=False), c)

    def t_bse_filed(self):
        for t in ('bse_reg31', 'bse_results_filed'):
            F = self.read(f'clean/current/{t}.parquet')
            c = ['nse_symbol', 'bse_code', 'broadcast_at', 'headline']
            self.check(t, 'the same filing twice', F, F['news_id'].duplicated(keep=False), c)
            self.check(t, 'no time made public', F, day(F['broadcast_at']).isna(), c)
            self.check(t, 'no company matched', F, F['isin'].isna(), c)
            self.check(t, 'no link to the filing', F, F['file_url'].isna(), c)
            self.check(t, 'made public in the future', F, day(F['broadcast_at']) > pd.Timestamp.now().normalize() + pd.Timedelta(days=1), c)
            n = F.groupby(day(F['broadcast_at'])).size()
            days = pd.bdate_range(n.index.min(), n.index.max())
            q = pd.DataFrame({'day': days, 'filings': n.reindex(days, fill_value=0).to_numpy()})
            run = q['filings'].eq(0).rolling(5).sum()
            self.check(t, 'five weekdays together with none', q, run.ge(5), ['day'])

    def t_daily_buybacks(self):
        t, B = 'daily_buybacks', self.read('clean/current/daily_buybacks.parquet')
        c = ['symbol', 'report_date', 'text']
        self.check(t, 'no company matched', B, B['isin'].isna() if 'isin' in B else B['symbol'].isna(), c)
        self.check(t, 'the same report twice', B, B.duplicated(['symbol', 'attachment'], keep=False) & B['attachment'].notna(), c)
        self.check(t, 'no date', B, day(B['report_date']).isna(), c)

    def t_lockins(self):
        t, L = 'preferential_lockins', self.read('clean/current/preferential_lockins.parquet')
        c = ['symbol', 'allotment_date', 'basis', 'months', 'who', 'shares', 'expires', 'period_filed']
        self.check(t, 'alike rows', L, L.duplicated(['app_id', 'basis', 'months', 'who', 'shares', 'expires'], keep=False), c)
        self.check(t, 'no company matched', L, L['isin'].isna(), c)
        self.check(t, 'no shares', L, ~num(L['shares']).gt(0), c)
        # it runs from the day trading was allowed, which can be a year after the allotment (ZTECH: May 2025, July 2026)
        since = day(L['trading_approval_date']).fillna(day(L['allotment_date']))
        self.check(t, 'ends before it begins', L, day(L['expires']) < since, c)
        gone = (day(L['expires']) - since).dt.days / 30.44
        self.check(t, 'end date does not follow from the months', L.assign(gone=gone), (gone - num(L['months'])).abs().gt(4), [*c, 'gone'])

    def t_mf_schemes(self):
        C, X = self.read('clean/current/mf_changes.parquet'), self.read('clean/current/mf_scheme_changes.parquet')
        t = 'mf_scheme_changes'
        key = ['amc', 'month', 'isin']
        c = ['amc', 'month', 'scheme', 'isin', 'shares_start', 'shares_end', 'change', 'status']
        self.check(t, 'one scheme and stock twice', X, X.duplicated(['amc', 'month', 'scheme_key', 'isin'], keep=False), c)
        self.check(t, 'change is not end less start', X, (num(X['shares_end']) - num(X['shares_start']) - num(X['change'])).abs().gt(2), c)
        self.check(t, 'below zero', X, num(X['shares_end']).lt(0) | num(X['shares_start']).lt(0), c)
        s = X.groupby(key, observed=True)[['shares_end']].sum().rename(columns={'shares_end': 'by_scheme'}).reset_index()
        m = C.merge(s, on=key, how='inner')
        self.check(t, 'schemes do not add up to the house', m, far(m['shares'], m['by_scheme'], .001, 5), [*key, 'shares', 'by_scheme'])
        t, M = 'mf_scheme_month', self.read('clean/current/mf_scheme_month.parquet')
        c = ['amc', 'month', 'scheme', 'net_cr', 'bought_cr', 'sold_cr', 'holdings', 'scheme_seen']
        self.check(t, 'one scheme twice', M, M.duplicated(['amc', 'month', 'scheme_key'] if 'scheme_key' in M else ['amc', 'month', 'scheme'], keep=False), c)
        sold = num(M['sold_cr']).abs()
        self.check(t, 'net is not bought less sold', M, (num(M['bought_cr']) - sold - num(M['net_cr'])).abs().gt(.5), c)
        self.check(t, 'bought or sold over Rs 5,000 Cr in a month', M, num(M['bought_cr']).gt(5000) | sold.gt(5000), c)
        self.check(t, 'moves that carry no price', M, num(M['unvalued']).gt(0), [*c[:3], 'unvalued'])
        t, V = 'mf_scheme_moves', self.read('clean/current/mf_scheme_moves.parquet')
        c = ['amc', 'month', 'scheme_key', 'isin', 'shares_start', 'shares_end', 'change_cr']
        self.check(t, 'one move twice', V, V.duplicated(['amc', 'month', 'scheme_key', 'isin'], keep=False), c)
        self.check(t, 'a rise that costs less than nothing', V, (num(V['shares_end']) - num(V['shares_start'])) * num(V['change_cr']) < 0, c)
        y = X.drop_duplicates(['amc', 'month', 'scheme_key', 'isin']).set_index(['amc', 'month', 'scheme_key', 'isin'])['shares_end']
        v = V.merge(y.rename('there').reset_index(), on=['amc', 'month', 'scheme_key', 'isin'], how='left')
        self.check(t, 'not the figure of the full table', v, v['there'].isna() | far(v['shares_end'], v['there'], .0001, 1), [*c, 'there'])

    def t_mf_stock(self):
        t, K, C = 'mf_stock_month', self.read('clean/current/mf_stock_month.parquet'), self.read('clean/current/mf_changes.parquet')
        c = ['month', 'house_kind', 'isin', 'all_houses_adding', 'all_houses_cutting', 'all_houses_holding', 'all_net', 'all_net_cr', 'price', 'total_shares']
        self.check(t, 'one stock and month twice', K, K.duplicated(['month', 'house_kind', 'isin'], keep=False), c)
        a = C.groupby(['month', 'house_kind', 'isin'], observed=True)['change'].sum().rename('by_house').reset_index()
        k = K.merge(a, on=['month', 'house_kind', 'isin'], how='left')
        self.check(t, 'houses do not add up to the stock', k, far(k['all_net'], k['by_house'], .001, 5), [*c[:3], 'all_net', 'by_house'])
        self.check(t, 'value is not shares x price', K, far(num(K['all_net']) * num(K['price']) / 1e7, K['all_net_cr'], .01, .05), c)
        self.check(t, 'no price', K, ~num(K['price']).gt(0), c)
        self.check(t, 'no share count for the company', K, ~num(K['total_shares']).gt(0), c)
        H = self.read('clean/current/mf_holdings.parquet')
        held = H[H['kind'].eq('mf')].groupby(['month', 'isin'], observed=True)['shares_gross'].sum().rename('held').reset_index()
        k = K[K['house_kind'].eq('mf')].merge(held, on=['month', 'isin'], how='inner')
        self.check(t, 'funds hold over 60% of the company', k, num(k['held']) > num(k['total_shares']) * .6, [*c[:3], 'held', 'total_shares'])
        p = K.sort_values('month').assign(before=lambda d: d.groupby(['isin', 'house_kind'], observed=True)['price'].shift())
        self.check(t, 'price 60% or more from the month before', p, (num(p['price']) / num(p['before'])).gt(2.5) | (num(p['price']) / num(p['before'])).lt(.4), [*c[:3], 'before', 'price'])

    def t_mf_entries_exits(self):
        """Read again from the plain holdings, not from the function that made the table."""
        t, E, H = 'mf_entries_exits', self.read('clean/current/mf_entries_exits.parquet'), self.read('clean/current/mf_holdings.parquet')
        E = E[E['left_out'].eq('')].assign(co=lambda d: d['isin'].str[3:7])
        c = ['month', 'amc', 'isin', 'name', 'kind', 'shares_before', 'shares_now', 'cut_pct', 'value_cr', 'pct_of_company']
        self.check(t, 'one house and company twice in a month', E, E.duplicated(['month', 'amc', 'co', 'side'], keep=False), c)
        h = H[num(H['active_gross']).gt(0.5)].assign(co=lambda d: d['isin'].str[3:7])
        first = h.groupby(['amc', 'co'], observed=True)['month'].min().rename('first_held').reset_index()
        now = h.groupby(['amc', 'co', 'month'], observed=True)['active_gross'].sum().rename('filed_now').reset_index()
        e = E.merge(first, on=['amc', 'co'], how='left').merge(now, on=['amc', 'co', 'month'], how='left')
        self.check(t, 'a first buy the house held before', e, e['side'].eq('in') & (e['first_held'].astype(str) < e['month'].astype(str)), [*c, 'first_held'])
        self.check(t, 'sold all, yet in the house\'s file', e, e['kind'].eq('exit') & e['filed_now'].notna(), [*c, 'filed_now'])
        self.check(t, 'over 10% of the company', E, num(E['pct_of_company']).gt(10), c)
        self.check(t, 'no price', E, num(E['value_cr']).isna(), c)
        # a company listed in the window files its first count after the next quarter-end; only an older one without a count is a fault
        self.check(t, 'no share count, though not newly listed', E, num(E['pct_of_company']).isna() & ~E['listed_new'].fillna(False).astype(bool), c)

    def t_mf_moves(self):
        """Purchases and sales that were neither (28 Dec 2026): futures read as shares, shares no one could trade, one share under two ISINs, selling explained away."""
        t, C, H = 'mf_changes', self.read('clean/current/mf_changes.parquet'), self.read('clean/current/mf_holdings.parquet')
        c = ['amc', 'month', 'isin', 'shares_before', 'shares', 'change', 'traded_from']
        px, end = self.prices(), pd.to_datetime(C['month'].astype(str) + '-01') + pd.offsets.MonthEnd(0)
        if px is not None:
            first = day(px['date']).groupby(px['isin'].astype(str).str[3:7]).min()
            f = C['isin'].astype(str).str[3:7].map(first)
            allotted = num(C['gross_before']).eq(0) & (f - end).dt.days.le(10)      # a public issue allotted days before it lists is paid for
            self.check(t, 'bought or sold in a share that had not traded yet', C.assign(traded_from=f), f.gt(end) & num(C['change']).ne(0) & ~allotted, c, f.gt(end))
        h = H.assign(g=num(H['shares_gross']), line=H['isin'].astype(str).str[:9])
        x = h[h['g'].gt(.5)]
        self.check('mf_holdings', 'one share under its old and its new ISIN in one house and month', x, x.duplicated(['amc', 'month', 'line'], keep=False), ['amc', 'month', 'isin', 'g', 'carried'])
        x = h.sort_values('month')
        g = x.groupby(['amc', 'isin'], observed=True)['g']
        b, a = g.shift(), g.shift(-1)
        self.check('mf_holdings', 'exactly doubled one month and back the next', x.assign(before=b, after=a), x['g'].eq(b * 2) & a.eq(b) & b.gt(0), ['amc', 'month', 'isin', 'before', 'g', 'after'])
        # against what the company itself files for the house at a quarter-end: futures counted as shares show here first
        from collectors.mf_portfolios.houses import HOUSES
        word = lambda v: v.fillna('').astype(str).str.upper().str.extract(r'([A-Z0-9]+)', expand=False)  # noqa: E731
        names = pd.DataFrame({'amc': [z.key for z in HOUSES if z.kind == 'mf'], 'w': word(pd.Series([z.name for z in HOUSES if z.kind == 'mf']))}).drop_duplicates('w', keep=False)
        P = pd.concat([self.read(f'clean/current/{n}.parquet')[['isin', 'quarter_end', 'type', 'holder_name_filed', 'shares']] for n in ('public_holders', 'bse_public_holders')], ignore_index=True)
        P = P[P['type'].astype(str).eq('mf')]
        P = P.assign(w=word(P['holder_name_filed']), month=day(P['quarter_end']).dt.strftime('%Y-%m'), filed=num(P['shares'])).drop_duplicates(['isin', 'month', 'w', 'filed']).merge(names, on='w')
        P = P.groupby(['amc', 'month', 'isin'], as_index=False)['filed'].sum()        # some companies name a house's schemes line by line
        m = h[num(h['carried']).fillna(0).eq(0)][['amc', 'month', 'isin', 'g']].merge(P, on=['amc', 'month', 'isin']) if 'carried' in h else h[['amc', 'month', 'isin', 'g']].merge(P, on=['amc', 'month', 'isin'])
        self.check('mf_holdings', 'a house over what the company files for it by a twentieth', m.assign(over=m['g'] / m['filed'] - 1).sort_values('over', ascending=False),
                   (m['g'] > m['filed'] * 1.05).reindex(m.assign(over=m['g'] / m['filed'] - 1).sort_values('over', ascending=False).index), ['amc', 'month', 'isin', 'g', 'filed', 'over'])
        E, S = self.read('clean/current/mf_entries_exits.parquet'), self.read('clean/current/mf_stock_month.parquet')
        n = S.assign(n=num(S['total_shares'])).groupby('isin')['n'].agg(['min', 'max'])
        e = E.assign(fewest=E['isin'].map(n['min']), most=E['isin'].map(n['max']))
        self.check('mf_entries_exits', 'selling left out as shares joined, though the company\'s share count did not fall', e, e['left_out'].eq('joined') & (e['fewest'] > e['most'] * .95),
                   ['amc', 'month', 'isin', 'shares_prev', 'shares_now', 'value_cr'], e['left_out'].eq('joined'))
        gone = num(S['all_net']).ne(0) & num(S['all_houses_holding']).eq(0)
        self.check('mf_stock_month', 'the last house sold out and the rupees are blank', S, gone & num(S['all_net_cr']).isna(), ['month', 'house_kind', 'isin', 'all_net'], gone)

    def t_mf_reading(self):
        t, V = 'mf_scheme_coverage', self.read('clean/current/mf_scheme_coverage.parquet')
        c = ['amc', 'month', 'schemes_read', 'equity_schemes_read', 'active_equity_read', 'amfi_equity', 'amfi_matched', 'flag']
        self.check(t, 'house and month twice', V, V.duplicated(['amc', 'month'], keep=False), c)
        self.check(t, 'fewer schemes than AMFI lists', V, V['flag'].fillna('').ne(''), c)
        v = V.sort_values('month').assign(before=lambda d: d.groupby('amc', observed=True)['active_equity_read'].shift())
        self.check(t, 'a fifth fewer active schemes than the month before', v, num(v['active_equity_read']) < num(v['before']) * .8, [*c, 'before'])
        have, months = set(zip(V['amc'], V['month'].astype(str))), sorted(V['month'].astype(str).unique())
        hole = [(a, m) for a in V['amc'].unique() for i, m in enumerate(months) if (a, m) not in have and i and i < len(months) - 1]
        hole = pd.DataFrame(hole, columns=['amc', 'month'])
        self.check(t, 'house with a month not held', hole, pd.Series(True, index=hole.index), ['amc', 'month'])
        # a house that all but vanishes for one month and comes back: a lone line in a month with no file reads as everything sold and bought again
        H = self.read('clean/current/mf_holdings.parquet')
        h = H.groupby(['amc', 'month'], observed=True)['value_lakh'].sum().rename('held').reset_index().sort_values('month')
        g = h.groupby('amc', observed=True)['held']
        self.check('mf_holdings', 'a house under a third of the month before and of the month after', h.assign(before=g.shift(), after=g.shift(-1)),
                   (h['held'] < g.shift() / 3) & (h['held'] < g.shift(-1) / 3), ['amc', 'month', 'before', 'held', 'after'])
        t, G = 'mf_coverage', self.read('clean/current/mf_coverage.parquet')
        self.check(t, 'funds seen under 85% of what companies file', G, num(G['weighted_ratio']).lt(.85), list(G.columns))
        t, U = 'mf_unread', self.read('clean/current/mf_unread.parquet')
        c = ['month', 'isin', 'filed', 'ours', 'seen', 'unread_pct', 'houses', 'flag', 'named', 'gap_houses']
        self.check(t, 'company twice', U, U['isin'].duplicated(keep=False), c)
        for f in sorted(x for x in U['flag'].dropna().unique() if x):
            self.check(t, f'flag: {f}', U.sort_values('unread_pct', ascending=False), U.sort_values('unread_pct', ascending=False)['flag'].eq(f), c)

    def t_past(self):
        t, M = 'past_moves', self.read('artifacts/past_moves.parquet')
        c = ['line', 'day', 'kind', 'side', 'value', 'pct', 'price', 'after_6M', 'after_12M']
        self.check(t, 'one move twice', M, M.duplicated(['line', 'day', 'kind', 'who', 'side', 'value'], keep=False), c)
        self.check(t, 'inside the live window or before 2016', M, day(M['day']).ge(START) | day(M['day']).lt('2016-01-01'), c)
        self.check(t, 'over Rs 20,000 Cr', M, num(M['value']).gt(20000e7), c)
        self.check(t, 'up 1,000% or more in six months', M, num(M['after_6M']).gt(1000), c)
        t, P = 'past_prices', self.read('artifacts/past_prices.parquet')
        P = P.assign(d=day(P['date'])).sort_values(['line', 'd'])
        r = num(P['close']) / num(P['close']).groupby(P['line']).shift()
        near = P['d'].sub(P.groupby('line')['d'].shift()).dt.days.le(45)
        self.check(t, 'one line and month twice', P, P.assign(m=P['d'].dt.to_period('M')).duplicated(['line', 'm'], keep=False), ['line', 'date', 'close'])
        self.check(t, 'no price', P, ~num(P['close']).gt(0), ['line', 'date', 'close'])
        self.check(t, 'three times or a third of the month before', P.assign(times=r), near & (r.gt(3) | r.lt(1 / 3)), ['line', 'date', 'close', 'times'])
        n = P.groupby(P['d'].dt.to_period('M')).size()
        n = pd.DataFrame({'month': n.index.astype(str), 'lines': n.to_numpy()})
        self.check(t, 'month with a tenth fewer companies than the one before', n, n['lines'] < n['lines'].shift() * .9, ['month', 'lines'])
        t, Y = 'past_years', self.read('artifacts/past_years.parquet')
        self.check(t, 'one line, year and kind twice', Y, Y.duplicated(['line', 'year', 'owner'], keep=False), list(Y.columns))
        self.check(t, 'below zero, or over Rs 50,000 Cr', Y, num(Y['bought']).lt(0) | num(Y['sold']).lt(0) | num(Y['bought']).gt(5e11) | num(Y['sold']).gt(5e11), list(Y.columns))

    def t_record(self):
        for t in ('track_events', 'forward_outcomes'):
            E = self.read(f'artifacts/{t}.parquet')
            c = ['signal', 'isin', 'day', 'why', 'entry_date', 'entry_price', 'value']
            self.check(t, 'one event twice', E, E.duplicated(['signal', 'isin', 'day'], keep=False), c)
            self.check(t, 'bought on or before the day it became public', E, day(E['entry_date']) <= day(E['day']), c)
            if 'why' in E:
                self.check(t, 'no price though it could be bought', E, E['why'].eq('ok') & ~num(E['entry_price']).gt(0), c)
            for r in [x for x in E if x.startswith('ret_')]:
                self.check(t, f'{r}: over +300% or under -90%', E, num(E[r]).gt(300) | num(E[r]).lt(-90), [*c, r])
        t, S = 'track_summary', self.read('artifacts/track_summary.parquet')
        c = ['signal', 'horizon', 'cases', 'months', 'mean_peer', 'low', 'high']
        self.check(t, 'one signal and horizon twice', S, S.duplicated(['signal', 'horizon'], keep=False), c)
        self.check(t, 'average outside its own range', S, num(S['mean_peer']).lt(num(S['low']) - .01) | num(S['mean_peer']).gt(num(S['high']) + .01), c)
        t, L = 'long_test', self.read('artifacts/long_test.parquet')
        c = ['signal', 'part', 'horizon', 'cases', 'mean', 'low', 'high', 'verdict']
        self.check(t, 'one line twice', L, L.duplicated(['signal', 'part', 'horizon'], keep=False), c)
        self.check(t, 'average outside its own range', L, num(L['mean']).lt(num(L['low']) - .01) | num(L['mean']).gt(num(L['high']) + .01), c)
        t, B, N = 'basket_positions', self.read('artifacts/basket_positions.parquet'), self.read('artifacts/basket_nav.parquet')
        c = ['isin', 'signal', 'day', 'entry_date', 'entry_price', 'status', 'ret']
        self.check(t, 'bought on or before the day it became public', B, day(B['entry_date']) <= day(B['day']), c)
        self.check(t, 'open twice in one company', B, B['status'].eq('open') & B.duplicated(['isin', 'status'], keep=False), c)
        self.check(t, 'over +300% or under -90%', B, num(B['ret']).gt(300) | num(B['ret']).lt(-90), c)
        n = N.sort_values('date').assign(step=lambda d: num(d['basket']).pct_change() * 100, days=lambda d: day(d['date']).diff().dt.days)
        self.check('basket_nav', 'moved 8% or more in a day', n, n['step'].abs().gt(8), ['date', 'basket', 'index', 'step'])
        self.check('basket_nav', 'more than five days between two points', n, n['days'].gt(5), ['date', 'days'])

    def t_every(self):
        """Every table the site can read, known to a check above or not: when it was written, its rows, exact copies, columns with
        nothing in them, numbers without end, its latest day, and share or rupee counts below zero."""
        for key, size, when in self.read('LIST'):
            try:
                T = self.read(key)
            except Exception as exc:  # noqa: BLE001
                self.out(f'FAIL {key}: not readable ({type(exc).__name__})')
                self.found.append((key, 'not readable', 1, 1))
                continue
            text = T.map(lambda x: str(x) if isinstance(x, (list, dict, np.ndarray)) else x) if len(T) < 300_000 else T
            try:
                copies = text.duplicated(keep='first')
            except TypeError:
                copies = pd.Series(False, index=T.index)
            blank = [c for c in T.columns if T[c].isna().all()] if len(T) else []
            last = {}
            for c in [c for c in T.columns if c in ('date', 'day', 'month', 'trade_date', 'broadcast_date', 'period_end', 'quarter_end', 'ex_date', 'as_of', 'price_date')]:
                v = pd.to_datetime(T[c].astype(str), errors='coerce', format='mixed', utc=True)
                if v.notna().any():
                    last[c] = f'{v.min():%Y-%m-%d}..{v.max():%Y-%m-%d}'
            self.out(f'     {key}: {len(T):,} rows, {size / 1e6:.1f} MB, written {when:%d %b %H:%M}; {last}' + (f'; all blank: {blank}' if blank else ''))
            if copies.any():
                self.check(key, 'exact copies of a row', T, copies, [c for c in ('symbol', 'isin', 'date', 'month', 'period_end') if c in T])
            nums = T.select_dtypes('number')
            endless = np.isinf(nums.astype('float64')) if len(nums.columns) else pd.DataFrame(index=T.index)
            for c in [c for c in endless.columns if endless[c].any()]:
                self.check(key, f'{c}: a number without end', T, endless[c], [x for x in ('symbol', 'isin', c) if x in T])
            for c in [c for c in nums.columns if re.search(r'^(shares|quantity|value|close|open|price|total_shares|market_cap|holding_before|holding_after|post_stake_pct|.*_holding_pct)$', c)]:
                if (nums[c] < 0).any():
                    self.check(key, f'{c}: below zero', T, nums[c] < 0, [x for x in ('symbol', 'isin', c) if x in T])

    def t_panel(self):
        """What the data panel of 28 Dec 2026 found, asked again every time."""
        from collectors.nse_events.parsers import dividend_amount
        from insiders_clean import insider, owners_now
        T, D, S = (self.read(f'clean/current/{x}.parquet') for x in ('insider_trades', 'deals', 'securities'))
        c = ['symbol', 'exchange', 'kind', 'side', 'quantity', 'price', 'trade_date_to', 'broadcast_date']
        again = insider.same_move_again(T)
        self.check('insider_trades', 'one move of a holding counted twice', T, T.index.to_series().isin(list(again)), c)
        passed = insider._passed(T) & T['kind'].isin(insider.MOVED)
        by_n = num(T['quantity']) / num(T['shares_at_trade']) * 100 if 'shares_at_trade' in T else pd.Series(np.nan, index=T.index)
        self.check('insider_trades', 'share of the company by rupees, not by the shares that moved', T, passed & far(T['pct_of_mcap'], by_n, .1, .1), c + ['pct_of_mcap'])
        P = self.read('artifacts/prices_summary_slim.parquet')
        x = P.merge(S[['isin', 'market_cap']].rename(columns={'market_cap': 'master'}), on='isin')
        self.check('prices_summary', 'company size is not the one of the company list', x, far(x['market_cap'], x['master'], .05), ['symbol', 'market_cap', 'master'])
        self.check('prices_summary', 'no size though the company list has one', x, num(x['market_cap']).isna() & num(x['master']).gt(0), ['symbol', 'isin', 'master'])
        if 'price_steps' in P:
            lost = P['last_split_date'].notna() & ~P['share_steps'].astype('string').fillna('').str.contains('=')
            self.check('prices_summary', 'a split without its step for the price paid', P, lost, ['symbol', 'last_split_date', 'last_split_factor'])
        # the shares counted against those the company's own results are spread over (HMT, 29 Dec 2026: 3.4 times); a split, a listing or an issue since explains most
        R = pd.concat([self.read(f'clean/current/{t}.parquet')[['isin', 'period_end', 'quarter_profit', 'quarter_profit_owners', 'quarter_eps_basic']] for t in ('results', 'bse_results')])
        R = R.assign(n=num(R['quarter_profit_owners']).fillna(num(R['quarter_profit'])) / num(R['quarter_eps_basic']).where(lambda v: v.abs().ge(.5)), end=day(R['period_end']))
        R = R[R['n'].gt(0) & R['end'].ge(R['end'].max() - pd.Timedelta(days=400))].groupby('isin').agg(by_results=('n', 'median'), low=('n', 'min'), high=('n', 'max'), quarters=('end', 'nunique'))
        x = P.merge(R[R['quarters'].ge(3) & R['high'].le(1.1 * R['low'])], left_on='isin', right_index=True)
        x = x[x['last_split_date'].isna() | day(x['last_split_date']).lt(pd.Timestamp.today() - pd.Timedelta(days=400))]
        x = x.assign(counted=num(x['market_cap']) / num(x['latest_close']))
        self.check('prices_summary', "company size on 1.5 times the shares of the company's own results, or two thirds", x, far(x['counted'], x['by_results'], .5) | far(x['by_results'], x['counted'], .5),
                   ['symbol', 'isin', 'market_cap', 'counted', 'by_results'])
        A = self.read('clean/current/actions.parquet')
        A = A[A['purpose'].eq('dividend')]
        self.check('actions', 'dividend differs from its own line', A.assign(line=A['subject'].map(dividend_amount)), far(A['dividend_per_share'], A['subject'].map(dividend_amount), .001), ['symbol', 'ex_date', 'dividend_per_share', 'subject'])
        ref = max(day(T['broadcast_date']).max(), day(D['date']).max())
        sold = owners_now.sales(D, T, ref)
        self.out(f'       {len(sold)} companies whose owners sold in large deals of a year with no insider filing (told on the company page from the deals)')
        m = D[D['is_primary'].astype(bool) & D['matched_pair'].notna()] if 'matched_pair' in D else D.iloc[0:0]
        both = m.groupby(['isin', 'date'])['side'].transform('nunique').eq(1)
        self.check('deals', 'a matched deal with one side only', m, both, ['symbol', 'date', 'side', 'quantity', 'price'])

    def t_slim(self):
        C = self.read('artifacts/company_snapshot.parquet')
        self.out('       company_snapshot columns: ' + ', '.join(C.columns))
        P = self.read('artifacts/prices_summary_slim.parquet')
        self.out('       prices_summary_slim columns: ' + ', '.join(P.columns))
        H = self.read('artifacts/price_history.parquet')
        self.out('       price_history columns: ' + ', '.join(H.columns))
        d, k = [x for x in H.columns if 'date' in x][0], [x for x in H.columns if 'isin' in x][0]
        v = [x for x in H.columns if x not in (d, k)][0]
        H = H.assign(d=day(H[d])).sort_values([k, 'd'])
        r = num(H[v]) / num(H[v]).groupby(H[k]).shift()
        self.check('price_history', 'point 60% or more from the one before', H.assign(times=r), r.gt(2.5) | r.lt(.4), [k, d, v, 'times'])


def run(r2, only=()) -> int:
    from r2_writer import BUCKET
    kept = {}

    def read(path):
        if path not in kept:
            if path == 'LIST':
                pages = r2.get_paginator('list_objects_v2')
                kept[path] = [(o['Key'], o['Size'], o['LastModified']) for pre in ('clean/current/', 'artifacts/')
                              for p in pages.paginate(Bucket=BUCKET, Prefix=pre) for o in p.get('Contents', []) if o['Key'].endswith('.parquet')]
            elif path == 'PRICES':
                from price_coverage import load_prefix
                from insiders_clean import adjust
                x = load_prefix(r2, BUCKET, 'prices/daily/')
                x['date'] = pd.to_datetime(x['date'])
                x = x.dropna(subset=['isin'])
                x = x[x['isin'].astype(str).str.match(r'INE.{4}(?:01|23|25)')]   # shares, and units of InvITs and REITs
                print('price columns:', ', '.join(x.columns))
                x = adjust.regular_series(x)
                x['_v'] = pd.to_numeric(x['value'], errors='coerce').fillna(0)
                x = x.sort_values('_v', ascending=False).drop_duplicates(['exchange', 'isin', 'date']).drop(columns='_v')
                kept[path] = x
            else:
                kept[path] = pd.read_parquet(io.BytesIO(r2.get_object(Bucket=BUCKET, Key=path)['Body'].read()))
        return kept[path]
    Audit(read).run(only)
    return 0
