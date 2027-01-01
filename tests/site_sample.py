"""Invented companies for looking at and testing the plain pages (design of 27 Dec 2026): no real company, person or figure. Laid over
the folder tests/test_ui_pages.data_dir builds, so every table the site reads is there. `python tests/site_sample.py FOLDER` writes one
to look at with scripts/dev_ui.py."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

REF = pd.Timestamp('2026-12-24')
# name, close, market cap Cr, a day's trade Cr, owners %, pledge %, sector, sales now / a year ago Cr, profit now / before / a year ago Cr
CO = [('Alpha Pipes', 2892, 36735, 92, 49, 0, 'Industrials', 3300, 2350, 262, 281, 164), ('Bravo Tiles', 141, 3177, 15, 60, 0, 'Consumer Discretionary', None, None, 40, 12, None),
      ('Charlie Homes', 83, 934, 4, 55, 0, 'Realty', 174, 150, 16, 15, 12), ('Delta Stores', 620, 4609, 20, 62, 0, 'Consumer Discretionary', 940, 789, 28, 25, 20),
      ('Echo Solar', 326, 1201, 6, 53, 94.5, 'Energy', 60, 70, 5, 6, 7), ('Foxtrot Capital', 57.57, 631, 5, 70, 0, 'Financial Services', 90, 68, 21, 21, 13),
      ('Golf Projects', 16, 751, 3, 24.5, 4.9, 'Industrials', 80, 51, 3, 4, 2), ('Hotel Labs', 180, 900, 8, 70, 91, 'Healthcare', 40, 38, 6, 6, 5),
      ('India Bank', 1500, 900000, 2000, 0, 0, 'Financial Services', 9000, 8000, 1800, 1700, 1600), ('Juliet Autos', 12000, 380000, 700, 58, 0, 'Consumer Discretionary', 42000, 37000, 2400, 3100, 3250),
      ('Kilo Steel', 700, 58000, 150, 61, 3, 'Materials', 10000, 9000, 800, 700, 650), ('Lima Power', 45, 480, 2, 40, 12, 'Energy', 30, 45, -4, -2, 3)]
ISIN = {n: f'INE9{i:02d}T010{i:02d}' for i, (n, *_) in enumerate(CO, 10)}
SYM = {n: n.split()[0].upper() + n.split()[1][0] for n, *_ in CO}
SHARES = {n: mc * 1e7 / c for n, c, mc, *_ in CO}
CLOSE = {n: c for n, c, *_ in CO}


def _frame(like: pd.DataFrame, rows: list[dict]) -> pd.DataFrame:
    """Rows in the columns of a real clean table; a column not given is blank."""
    new = pd.DataFrame(rows)
    for c in new.columns.intersection(like.columns):   # a date column keeps the type the real table has it in
        have = like[c].dropna()
        if len(have) and isinstance(new[c].iloc[0], pd.Timestamp) and like[c].dtype == object:
            new[c] = [None if pd.isna(v) else str(v.date()) if isinstance(have.iloc[0], str) else v.date() for v in new[c]]
    return pd.concat([like, new], ignore_index=True)


def trade(n, who, role, side, cr, day, price=None, filed=2):
    p = price or CLOSE[n]
    q = cr * 1e7 / p
    d = pd.Timestamp(day)
    return {'trade_id': f't-{n}-{who}-{side}-{day}', 'source_id': f's-{n}-{day}', 'exchange': 'nse', 'listed_on': 'nse', 'is_primary': True, 'isin': ISIN[n], 'security_match': 'isin',
            'company': n + ' Limited', 'nse_symbol': SYM[n], 'symbol': SYM[n], 'person_id': who.lower().replace(' ', '-'), 'person_name': who, 'person_role': role, 'person_role_source': 'filed',
            'side': side, 'kind': 'market', 'is_market': True, 'mode_raw': 'Market Purchase' if side == 'BUY' else 'Market Sale', 'quantity': q, 'value': cr * 1e7, 'value_filed': cr * 1e7,
            'signed_value': cr * 1e7 * (1 if side == 'BUY' else -1), 'price': p, 'market_cap': SHARES[n] * CLOSE[n], 'market_cap_at_trade': SHARES[n] * CLOSE[n], 'pct_of_mcap': cr * 1e7 / (SHARES[n] * CLOSE[n]) * 100,
            'holding_before': 1e6, 'holding_after': 1e6 + q * (1 if side == 'BUY' else -1), 'trade_date_from': d - pd.Timedelta(days=1), 'trade_date_to': d,
            'intimation_date': d, 'broadcast_date': d + pd.Timedelta(days=min(filed, 1)), 'insider_filed_late': False, 'company_filed_late': False, 'needs_review': False,
            'promoter_group_id': f'g-{n}' if role == 'promoter' else None}


def deal(n, buyer, btype, seller, stype, cr, day, price, feed='block'):
    out = []
    for who, typ, side in ((buyer, btype, 'BUY'), (seller, stype, 'SELL')):
        out.append({'deal_id': f'd-{n}-{who}-{side}-{day}', 'exchange': 'nse', 'listed_on': 'nse', 'is_primary': True, 'feeds': feed, 'date': pd.Timestamp(day), 'isin': ISIN[n], 'security_match': 'isin',
                    'company': n + ' Limited', 'nse_symbol': SYM[n], 'symbol': SYM[n], 'client_id': who.lower().replace(' ', '-'), 'client_name': who, 'client_is_market_maker': False, 'side': side,
                    'quantity': cr * 1e7 / price, 'price': float(price), 'value': cr * 1e7, 'signed_value': cr * 1e7 * (1 if side == 'BUY' else -1), 'market_cap': SHARES[n] * CLOSE[n],
                    'market_cap_at_trade': SHARES[n] * CLOSE[n], 'pct_of_mcap': cr * 1e7 / (SHARES[n] * CLOSE[n]) * 100, 'client_type': typ, 'client_type_confidence': 'high',
                    'investor_group': who, 'investor_group_id': who.lower().replace(' ', '-'), 'two_way_bought': 0.0, 'two_way_sold': 0.0, 'client_is_promoter': who == 'H Chemist', 'needs_review': False})
    return out


def first_and_exits() -> pd.DataFrame:
    """First buys and exits worked out by the clean layer's own function from invented month-ends, April to November 2026: every kind the page
    lists and some it leaves out."""
    from insiders_clean import mf_holdings as m
    months = [str(x) for x in pd.period_range('2026-04', '2026-11', freq='M')]
    P = {n: SHARES[n] / 100 for n in ISIN}   # 1% of the company
    every = 'India Bank'
    held = [('sbi', 'SBI Contra Fund', 'Kilo Steel', [0] * 7 + [.42]), ('axis', 'Axis Midcap Fund', 'Kilo Steel', [0] * 7 + [.3]), ('hdfc', 'HDFC Mid Cap Fund', 'Kilo Steel', [0] * 7 + [.3]), ('hdfc', 'HDFC Flexi Cap Fund', 'Kilo Steel', [0] * 7 + [.05]),
            ('sbi', 'SBI Small Cap Fund', 'Charlie Homes', [0] * 7 + [2.4]), ('dsp', 'DSP Small Cap Fund', 'Charlie Homes', [0] * 7 + [1.1]), ('tata', 'Tata Small Cap Fund', 'Bravo Tiles', [0] * 7 + [1.6]), ('icici', 'ICICI Prudential Value Fund', 'Golf Projects', [0] * 7 + [.9]),
            ('nippon', 'Nippon India Small Cap Fund', 'Echo Solar', [0] * 7 + [1.2]), ('axis', 'Axis Small Cap Fund', 'Echo Solar', [0] * 7 + [.8]), ('icici', 'ICICI Prudential Nifty 500 Index Fund', 'Kilo Steel', [0] * 7 + [.1]), ('sbi', 'SBI Contra Fund', 'Alpha Pipes', [.2, .2, 0, 0, 0, 0, 0, .3]),
            ('nippon', 'Nippon India Small Cap Fund', 'Hotel Labs', [1.8, 1.8, 1.5, 1.5, 1, .8, .4, 0]), ('dsp', 'DSP Small Cap Fund', 'Hotel Labs', [.6] * 7 + [0]), ('hdfc', 'HDFC Mid Cap Fund', 'Juliet Autos', [.5, .5, .5, .4, .4, .3, .2, .12]), ('axis', 'Axis Midcap Fund', 'Delta Stores', [1.1] * 6 + [.9, 0]),
            ('tata', 'Tata Small Cap Fund', 'Lima Power', [1.4, 1.4, 1.2, 1, .9, .6, .5, .3]), ('icici', 'ICICI Prudential Value Fund', 'Foxtrot Capital', [0] * 5 + [.7, .7, .7]), ('uti', 'UTI Value Fund', 'Alpha Pipes', [.3] * 7 + [0])]
    houses = {a: s for a, s, *_ in held}
    held += [(a, s, every, [.05] * 8) for a, s in houses.items()]
    sc = pd.DataFrame([{'amc': a, 'month': mo, 'scheme': s, 'scheme_key': s.lower(), 'isin': ISIN[n], 'name': n, 'shares': round(q * P[n]), 'value_lakh': round(q * P[n]) * CLOSE[n] / 1e5}
                       for a, s, n, qs in held for mo, q in zip(months, qs) if q and not (a == 'uti' and mo == '2026-11') and not (a == 'dsp' and mo < '2026-07')])
    sc['passive'] = m.is_passive(sc['scheme'])
    h = m.house_from_schemes(sc).assign(kind='mf')
    h['value_lakh'] = h['shares'] * h['name'].map(CLOSE) / 1e5
    trades = pd.DataFrame({'first': pd.Timestamp('2026-03-02'), 'last': REF}, index=list(ISIN.values()))
    trades.loc[ISIN['Echo Solar'], 'first'] = pd.Timestamp('2026-11-12')
    stock = pd.DataFrame([{'month': mo, 'isin': ISIN[n], 'house_kind': 'mf', 'total_shares': SHARES[n], 'placed_cr': 40. if n == 'Golf Projects' else 0.} for mo in months for n in ISIN])
    offers = pd.DataFrame([{'month': '2026-11', 'isin': ISIN['Delta Stores'], 'offer': 'buyback'}])
    return m.entries_exits(h, sc, stock=stock, traded=trades, offers=offers)


def write(root: Path) -> Path:
    cur, art = root / 'clean' / 'current', root / 'artifacts'
    art.mkdir(parents=True, exist_ok=True)
    rd = lambda n: pd.read_parquet(cur / f'{n}.parquet')  # noqa: E731
    out = lambda n, df: df.to_parquet(cur / f'{n}.parquet')  # noqa: E731
    out('securities', _frame(rd('securities'), [{'isin': ISIN[n], 'name': n.upper() + ' LIMITED', 'name_source': 'nse', 'nse_symbol': SYM[n], 'display_name': n, 'sector': s, 'industry': s,
                                                 'market_cap': mc * 1e7, 'nse_market_cap': mc * 1e7, 'is_sme': False, 'is_sme_listing': False} for n, c, mc, a, o, p, s, *_ in CO]))
    out('industry', pd.DataFrame([{'isin': ISIN[n], 'symbol': SYM[n], 'macro': s, 'sector': s, 'industry': s, 'basic_industry': f'{s} products', 'source': 'nse', 'as_of': REF} for n, c, mc, a, o, p, s, *_ in CO]))
    t = [trade('Alpha Pipes', f'Alpha {w} Pvt Ltd', 'promoter', 'BUY', v, d, 2947) for w, v, d in (('Holdings', 30, '2026-12-08'), ('Investments', 15, '2026-12-14'), ('Trading', 10, '2026-12-18'))]
    t += [trade('Bravo Tiles', 'Bravo Family LLP', 'promoter', 'BUY', 46.3 / 5, f'2026-12-{d}', 142) for d in (14, 16, 18, 21, 23)]
    t += [trade('Charlie Homes', 'C Builder', 'promoter', 'BUY', 9.2 / 4, f'2026-12-{d}', 82) for d in (15, 17, 21, 23)] + [trade('Delta Stores', 'D Shopkeeper', 'director', 'BUY', 11, '2026-12-22', 640)]
    t += [trade('Echo Solar', 'Echo Family LLP', 'promoter', 'BUY', 28.9, '2026-12-21', 315), trade('Echo Solar', 'Echo Family LLP', 'promoter', 'SELL', 42, '2026-11-02', 360),
          trade('Foxtrot Capital', 'F Owner', 'promoter', 'BUY', 1.6, '2026-12-23', 65), trade('India Bank', 'A Banker', 'director', 'SELL', 66, '2026-12-09', 1540),
          trade('Juliet Autos', 'J Officer', 'kmp', 'BUY', .4, '2026-12-22'), trade('Kilo Steel', 'Kilo Holdings Ltd', 'promoter', 'BUY', 120, '2026-12-11', 690), trade('Kilo Steel', 'Kilo Holdings Ltd', 'promoter', 'BUY', 40, '2026-05-11', 600),
          trade('Hotel Labs', 'H Chemist', 'promoter', 'SELL', 40, '2026-12-16', 190), trade('Lima Power', 'L Director', 'director', 'BUY', .3, '2026-12-22', 47)]
    out('insider_trades', _frame(rd('insider_trades'), t))
    d = (deal('Hotel Labs', 'Good Mutual Fund', 'mutual_fund', 'H Chemist', 'individual', 30, '2026-12-22', 195) + deal('Kilo Steel', 'Good Mutual Fund', 'mutual_fund', 'Far Away Fund', 'fpi', 700, '2026-12-21', 710)
         + deal('Foxtrot Capital', 'Some Person', 'individual', 'Far Away Fund', 'fpi', 20, '2026-12-18', 79) + deal('Golf Projects', 'Safe Insurance Co', 'insurer', 'Early Backer', 'pms_aif', 12, '2026-12-22', 17)
         + deal('Juliet Autos', 'Big Overseas Fund', 'fpi', 'Other Company Pvt Ltd', 'corporate', 900, '2026-12-23', 11900))
    out('deals', _frame(rd('deals'), d))
    sh, pg = [], []
    for k, (n, c, mc, adv, own, pl, *_) in enumerate(CO):
        for j, q in enumerate(('2025-12-31', '2026-03-31', '2026-06-30', '2026-09-30')):
            mf, fpi, ins = 8 + j * .4 * (1 if k % 2 else -1), 12 + j * .5 * (1 if k % 3 else -1), 4.0
            rest = 100 - own - mf - fpi - ins
            r = {'event_id': f'sh-{n}-{q}', 'record_id': f'{n}{q}', 'symbol': SYM[n], 'isin': ISIN[n], 'company': n + ' Limited', 'quarter_end': pd.Timestamp(q), 'submission_date': pd.Timestamp(q) + pd.Timedelta(days=18),
                 'promoter_holding_pct': float(own), 'public_holding_pct': 100.0 - own, 'promoter_pledge_pct': float(pl), 'total_shares': SHARES[n], 'promoter_shares': SHARES[n] * own / 100, 'pct_base_shares': SHARES[n],
                 'categories_status': 'ok', 'categories_check': 'match', 'xbrl_status': 'ok', 'members_status': 'ok'}
            for ty, v in (('promoter', own), ('mf', mf), ('fpi', fpi), ('insurer', ins), ('banks_fi', .2), ('pms_aif', .5), ('other_dii', .3), ('other_foreign', 0), ('govt', 0), ('retail', rest * .6), ('hni', rest * .2), ('corporate', rest * .1 - 1), ('other_public', rest * .1),
                          ('non_public_other', 0)):
                r[f'{ty}_pct'], r[f'{ty}_shares'] = float(v), SHARES[n] * v / 100
            sh.append(r)
        if own:
            pg += [{'symbol': SYM[n], 'isin': ISIN[n], 'company': n, 'quarter_end': pd.Timestamp('2026-09-30'), 'submission_date': pd.Timestamp('2026-10-18'), 'member_no': m, 'name': w, 'member_name': w, 'member_key': w.lower(), 'entity_type': 'Promoter',
                    'shares': SHARES[n] * own / 100 * f, 'pct_of_company': own * f, 'pct': own * f, 'pledged_shares': SHARES[n] * own / 100 * f * pl / 100, 'record_id': f'{n}2026-09-30', 'event_id': f'pg{n}{m}'} for m, (w, f) in enumerate(((f'{n} Holdings Ltd', .7), ('Founder Person', .3)))]
    out('shareholding', _frame(rd('shareholding'), sh))
    out('promoter_group', pd.DataFrame(pg))
    ph = rd('public_holders')
    out('public_holders', _frame(ph, [{'event_id': f'ph{n}{q}{w}', 'record_id': f'{n}{q}', 'symbol': SYM[n], 'isin': ISIN[n], 'company': n, 'quarter_end': pd.Timestamp(q), 'submission_date': pd.Timestamp(q) + pd.Timedelta(days=18),
                                       'holder_no': 1, 'holder_name_filed': w, 'holder_name': w, 'holder_key': w.lower(), 'type': ty, 'category': ty, 'shares': SHARES[n] * p / 100, 'pct_of_company': p, 'holders_check': 'match'}
                                      for n in ('Alpha Pipes', 'Bravo Tiles', 'Kilo Steel') for w, ty, ps in (('GOOD MUTUAL FUND', 'mf', (4.0, 4.5)), ('BIG OVERSEAS FUND', 'fpi', (3.0, 2.1)), ('PATIENT PERSON', 'hni', (1.6, 1.6)))
                                      for q, p in zip(('2026-06-30', '2026-09-30'), ps)]))
    res = []
    for n, c, mc, adv, own, pl, s, r1, r0, p1, p2, p0 in CO:
        for q, r, p in (('2025-09-30', r0, p0), ('2025-12-31', r0 and r0 * 1.02, p0 and p0 * 1.1), ('2026-03-31', r1 and r1 * .95, p2 * 1.5), ('2026-06-30', (r1 or 300) * .98, p2), ('2026-09-30', r1 or 330, p1)):
            if r is None or p is None:
                continue
            res.append({'event_id': f'r{n}{q}', 'seq_id': f'{n}{q}', 'symbol': SYM[n], 'company': n + ' Limited', 'isin': ISIN[n], 'company_display': n, 'period_end': pd.Timestamp(q), 'consolidated': 'Consolidated', 'audited': 'Un-Audited',
                        'broadcast_at': pd.Timestamp(q) + pd.Timedelta(days=40), 'broadcast_date': pd.Timestamp(q) + pd.Timedelta(days=40), 'kind': 'INDAS', 'xbrl_status': 'ok', 'quarter_revenue': r * 1e7, 'quarter_total_income': r * 1e7, 'quarter_profit': p * 1e7,
                        'quarter_profit_owners': p * 1e7, 'revenue_basis': 'ind_as_revenue', 'ytd_disagrees': False, 'superseded': False, 'quarter_derived': False, 'revision': None, 'period_type': 'Quarter'})
    out('results', pd.DataFrame(res))
    from insiders_clean import coming, holder_offers, takeovers, same_day
    from insiders_clean import mf_holdings as m
    houses = ['sbi', 'nippon', 'hdfc', 'icici', 'axis', 'uti', 'dsp', 'tata']
    rng = np.random.default_rng(7)
    def month(mo, step):
        return pd.DataFrame([{'amc': h, 'month': mo, 'isin': ISIN[n], 'name': n, 'shares': round(SHARES[n] * .01 * (1 + step * (.15 if (k + j) % 3 else -.12))), 'active_shares': round(SHARES[n] * .01 * (1 + step * (.15 if (k + j) % 3 else -.12))),
                              'value_lakh': SHARES[n] * .01 * CLOSE[n] / 1e5, 'kind': 'mf'} for k, n in enumerate(ISIN) for j, h in enumerate(houses[:2 + k % 7]) if n not in ('Foxtrot Capital', 'Echo Solar')])
    ch = pd.concat([m.changes(month(b, s + 1), month(a, s)) for s, (a, b) in enumerate((('2026-08', '2026-09'), ('2026-09', '2026-10'), ('2026-10', '2026-11')))], ignore_index=True)
    ch['house_kind'] = 'mf'
    out('mf_changes', ch)
    out('mf_stock_month', m.stock_months(ch))
    out('mf_entries_exits', first_and_exits())
    out('mf_coverage', pd.DataFrame([{'month': '2026-09', 'houses': 8, 'companies': 10, 'median_ratio': .9, 'weighted_ratio': .92}]))
    days = pd.bdate_range('2026-01-01', REF)
    fl = []
    for a, src, seg, cat, base in ((0, 'nsdl', 'equity', 'fpi', -300), (1, 'sebi', 'equity', 'mf', 900)):
        fl += [{'date': x, 'source': src, 'segment': seg, 'category': cat, 'buy_cr': 9000., 'sell_cr': 9000., 'net_cr': float(base + rng.normal(0, 1500)), 'provisional': False, 'date_basis': 'trade'} for x in days]
    fl += [{'date': x, 'source': 'nse', 'segment': 'cash_nse_bse_msei', 'category': c, 'buy_cr': 9000., 'sell_cr': 9000., 'net_cr': float(v), 'provisional': True, 'date_basis': 'trade'} for x in days[-25:] for c, v in (('fpi', rng.normal(200, 900)), ('dii', rng.normal(900, 900)))]
    out('market_flows', pd.DataFrame(fl))
    sec = ['Financial Services', 'Power', 'Healthcare', 'Automobile and Auto Components', 'Information Technology', 'Realty', 'Capital Goods']
    fs = []
    for e, b in (('2026-11-30', '2026-11-16'), ('2026-12-15', '2026-12-01')):
        v = [3200, -2900, 800, 700, -900, -500, 350]
        fs += [{'fortnight_end': pd.Timestamp(e), 'period_start': pd.Timestamp(b), 'sector': s, 'net_equity_cr': float(x), 'net_total_cr': float(x), 'auc_equity_cr': 1e6} for s, x in zip(sec + ['Grand Total'], v + [sum(v)])]
    out('fpi_sector_flows', pd.DataFrame(fs))
    off = lambda n, kind, state, day, **x: {'offer_id': f'{kind}:{SYM[n]}', 'kind': kind, 'symbol': SYM[n], 'isin': ISIN[n], 'company': n + ' Limited', 'state': state, 'announced_on': pd.Timestamp(day), 'read': True, 'file_url': 'https://nsearchives.nseindia.in/corporate/x.pdf', **x}  # noqa: E731
    out('coming_offers', pd.DataFrame([
        off('Juliet Autos', 'buyback', 'coming', '2026-12-22', route='tender', price=13000.0, shares=8e7, amount=3.4e10, pct_of_company=2.05, record_date=pd.Timestamp('2026-12-30'), last_day_to_buy=pd.Timestamp('2026-12-29'), needs_holders_vote=False, owners_take_part=True),
        off('Alpha Pipes', 'buyback', 'coming', '2026-12-11', route='tender', price=3300.0, amount=1.8e9, pct_of_company=5.99, needs_holders_vote=True, owners_take_part=False),
        off('Bravo Tiles', 'buyback', 'buying', '2026-12-18', route='market', max_price=170.0, amount=2.1e9, needs_holders_vote=False, owners_take_part=False),
        off('Kilo Steel', 'buyback', 'coming', '2026-12-20', read=False, reason='the filing is a scan with no text we could read'),
        off('Lima Power', 'qip', 'open', '2026-12-23', floor_price=13.41, max_discount=5.0),
        off('Foxtrot Capital', 'buyback', 'coming', '2026-12-24', route='market', max_price=1250.0, needs_holders_vote=False),
        off('Echo Solar', 'buyback', 'dropped', '2026-12-16', route='market', max_price=400.0)]).reindex(columns=coming.COLUMNS).assign(last_day_to_buy=lambda d: pd.to_datetime(d['last_day_to_buy'])))
    take = lambda n, state, day, **x: {'offer_id': f'{SYM[n]}:{day}', 'symbol': SYM[n], 'isin': ISIN[n], 'company': n + ' Limited', 'state': state, 'announced_on': pd.Timestamp(day), 'last_filed_on': pd.Timestamp(day), 'read': True, 'file_url': 'https://www.bseindia.com/xml-data/corpfiling/AttachLive/x.pdf', 'filed_on': pd.Timestamp(day), **x}  # noqa: E731
    out('takeover_offers', pd.DataFrame([
        take('Golf Projects', 'announced', '2026-12-15', stage='draft', price=18.0, shares=2e7, pct=26.0, buyer='Travel Holdings Limited', opens=pd.Timestamp('2027-02-05'), closes=pd.Timestamp('2027-02-18'), dates_firm=False, conditional=False, approvals=True),
        take('Hotel Labs', 'dates_set', '2026-11-03', stage='letter', price=150.0, shares=1e6, pct=26.0, buyers=3, opens=pd.Timestamp('2027-01-05'), closes=pd.Timestamp('2027-01-18'), dates_firm=True, conditional=False, approvals=False),
        take('Delta Stores', 'announced', '2026-12-24', stage='announced', read=False, reason='the filing is a scan with no text we could read')]).reindex(columns=takeovers.COLUMNS))
    hold = lambda n, kind, state, day, **x: {'offer_id': f'{kind}:{SYM[n]}:{day}', 'kind': kind, 'symbol': SYM[n], 'isin': ISIN[n], 'company': n + ' Limited', 'state': state, 'announced_on': pd.Timestamp(day), 'last_filed_on': pd.Timestamp(day), 'read': True, 'file_url': 'https://www.bseindia.com/xml-data/corpfiling/AttachHis/h.pdf', 'filed_on': pd.Timestamp(day)} | x  # noqa: E731
    D = pd.Timestamp
    out('holder_offers', holder_offers.shaped(pd.DataFrame([
        hold('Kilo Steel', 'rights', 'terms', '2026-12-18', price=CLOSE['Kilo Steel'] / 2, price_is='issue', new=1, held=4, amount=5e8, record_date=D('2027-01-05'), last_day_to_buy=D('2027-01-04'), opens=D('2027-01-12'), sell_by=D('2027-01-20'), closes=D('2027-01-25')),
        hold('Lima Power', 'rights', 'open', '2026-12-08', price=CLOSE['Lima Power'] * 1.2, price_is='issue', new=2, held=7, record_date=D('2026-12-14'), last_day_to_buy=D('2026-12-11'), opens=D('2026-12-21'), sell_by=D('2026-12-28'), closes=D('2026-12-31')),
        hold('Bravo Tiles', 'rights', 'planned', '2026-12-10', read=False, amount=9e8, reason='the filing gives no terms yet'),
        hold('Juliet Autos', 'delisting', 'dates_set', '2026-12-16', price=CLOSE['Juliet Autos'] * 1.1, price_is='floor', opens=D('2027-01-07'), closes=D('2027-01-13')),
        hold('Echo Solar', 'delisting', 'exit', '2026-12-02', price=90.0, price_is='exit', opens=D('2026-12-05'), closes=D('2027-12-04')),
        hold('Charlie Homes', 'rights', 'finished', '2026-12-04', price=CLOSE['Charlie Homes'] / 1.25, price_is='issue', new=3, held=10, amount=4e8, allotted_on=D('2026-12-04'), source='list')])))
    en = [('Hotel Labs', 'Creation', 64.3, '2026-12-07', 'Lender Finance Ltd'), ('Kilo Steel', 'Release', 2.0, '2026-12-10', 'Lender Finance Ltd')]
    out('encumbrances', pd.DataFrame([{'event_id': f'en{n}', 'symbol': SYM[n], 'company': n, 'isin': ISIN[n], 'event_type': k, 'encumbrance_type': 'Pledge', 'pct_of_company': p, 'shares': SHARES[n] * p / 100, 'broadcast_date': pd.Timestamp(x), 'broadcast_ts': pd.Timestamp(x),
                                       'event_date': pd.Timestamp(x), 'lender': l, 'holder_name': 'Owner Person', 'promoter_name': 'Owner Person', 'reason': 'Loan', 'post_pct_of_company': p} for n, k, p, x, l in en]))
    # a dividend announced and still ahead (IRCTC, 31 December 2026); BSE lists it too
    div = {'event_id': 'ca1', 'symbol': SYM['Alpha Pipes'], 'isin': ISIN['Alpha Pipes'], 'company': 'Alpha Pipes', 'purpose': 'dividend', 'subject': 'Interim Dividend - Rs 6 Per Share', 'ex_date': pd.Timestamp('2026-12-29'), 'record_date': pd.Timestamp('2026-12-29'), 'dividend_per_share': 6.0}
    out('coming_actions', pd.DataFrame([div]))
    out('bse_coming_actions', pd.DataFrame([div | {'event_id': 'cb1', 'subject': 'Interim Dividend - Rs. - 6.0000', 'on_nse': False}]))
    # read from the document the day it was filed: an owner's buy no list has yet, and a pledge
    fs = [('Alpha Pipes', 'Owner Person', 'Acquisition', .09, '2026-12-24'), ('Golf Projects', 'Second Owner', 'Sale', .09, '2026-12-23')]
    out('filed_stakes', pd.DataFrame([{'event_id': f'fs{n}', 'symbol': SYM[n], 'isin': ISIN[n], 'company': n, 'target_company': n, 'transaction_date': pd.Timestamp(x), 'trade_date_from': pd.Timestamp(x), 'trade_date_to': pd.Timestamp(x), 'acquirer_name': w, 'acquirer_id': 'F1',
                                       'is_promoter': True, 'regulation': '29(2)', 'action_type': k, 'mode': 'Open Market', 'is_market': True, 'shares_traded': SHARES[n] * q / 100, 'percent_equity_traded': q if k == 'Acquisition' else -q, 'post_stake_pct': 40.0,
                                       'broadcast_date': pd.Timestamp(x), 'broadcast_ts': pd.Timestamp(x), 'attachment': 'https://nsearchives.nseindia.com/corporate/x.pdf', 'listed_on': 'nse', 'source': 'filing', 'held_back_reason': None, 'holder_kind': 'holder', 'from_scan': n == 'Alpha Pipes'} for n, w, k, q, x in fs]).reindex(columns=same_day.STAKE_COLUMNS))
    out('filed_pledges', pd.DataFrame([{'event_id': 'fp1', 'symbol': SYM['Juliet Autos'], 'isin': ISIN['Juliet Autos'], 'company': 'Juliet Autos', 'promoter_name': 'Owner Person', 'promoter_id': 'F1', 'event_type': 'Creation', 'encumbrance_type': 'Pledge', 'shares': SHARES['Juliet Autos'] * .0054,
                                        'pct_of_company': .54, 'event_from': pd.Timestamp('2026-12-24'), 'event_to': pd.Timestamp('2026-12-24'), 'encumbered_shares': 0., 'encumbered_pct': 0., 'post_event_holding': SHARES['Juliet Autos'] * .0054, 'post_event_holding_pct': .54,
                                        'reporting_date': pd.Timestamp('2026-12-24'), 'broadcast_date': pd.Timestamp('2026-12-24'), 'attachment': 'https://nsearchives.nseindia.com/corporate/y.pdf', 'listed_on': 'nse', 'source': 'filing', 'from_scan': True}]).reindex(columns=same_day.PLEDGE_COLUMNS))
    out('filed_check', pd.DataFrame([{'event_id': f'fk{i}', 'isin': ISIN['Alpha Pipes'], 'symbol': SYM['Alpha Pipes'], 'company': 'Alpha Pipes', 'kind': 'trade', 'side': 'BUY', 'shares': 145350., 'day': pd.Timestamp('2026-12-22'), 'filed': pd.Timestamp('2026-12-24'),
                                      'result': r, 'what': q, 'source': 'insider list', 'data_shares': 145850., 'data_side': 'BUY', 'data_day': pd.Timestamp('2026-12-22'), 'data_market': True, 'from_scan': True} for i, (r, q) in enumerate((('same', None), ('differs', 'shares'), ('waiting', None)))]))
    out('tradability', pd.DataFrame([{'isin': ISIN[n], 'symbol': SYM[n], 'as_of': REF, 'trade_flags': f, 'trade_flag_notes': f} for n, f in (('Golf Projects', ['5% band']), ('Echo Solar', ['5% band']), ('Lima Power', ['LT-ASM I']))]))
    lk = rd('preferential_lockins')
    out('preferential_lockins', _frame(lk, [{'app_id': 'gx', 'isin': ISIN['Golf Projects'], 'symbol': SYM['Golf Projects'], 'company': 'Golf Projects', 'allotment_date': pd.Timestamp('2026-04-06'), 'trading_approval_date': pd.Timestamp('2026-07-06'),
                                             'basis': 'filed', 'who': 'Non-promoter', 'shares': SHARES['Golf Projects'] * .397, 'expires': pd.Timestamp('2027-01-06')}]))
    out('preferential', _frame(rd('preferential'), [{'event_id': 'pgx', 'app_id': 'gx', 'stage': 'listing', 'isin': ISIN['Golf Projects'], 'symbol': SYM['Golf Projects'], 'company': 'Golf Projects', 'posted_on': pd.Timestamp('2026-04-20'), 'offer_price': 10., 'shares_allotted': SHARES['Golf Projects'] * .19,
                                                     'allotment_date': pd.Timestamp('2026-04-06'), 'listing_date': pd.Timestamp('2026-07-06'), 'trading_approval_date': pd.Timestamp('2026-07-06'), 'amount_total': 9e8, 'amount_unreliable': False, 'lock_in_other_until': pd.Timestamp('2027-01-06')}]))
    sa = rd('sast')
    out('sast', _frame(sa, [{'event_id': f'sa{n}{w}', 'symbol': SYM[n], 'company': n, 'target_company': n, 'isin': ISIN[n], 'acquirer_name': w, 'acquirer_id': w.lower().replace(' ', '-'), 'is_promoter': False, 'regulation': '29(2)', 'action_type': 'Acquisition' if b > a else 'Sale',
                             'mode': 'Open Market', 'is_market': True, 'trade_date_from': pd.Timestamp(x), 'trade_date_to': pd.Timestamp(x), 'transaction_date': pd.Timestamp(x), 'pct_acquired': max(b - a, 0), 'pct_sold': max(a - b, 0), 'percent_equity_traded': b - a, 'post_stake_pct': b, 'broadcast_ts': f'{pd.Timestamp(x) + pd.Timedelta(days=2):%d-%b-%Y} 14:46',
                             'application_no': f'a{n}'} for n, w, a, b, x in (('Kilo Steel', 'Steady Steel Ltd', 0., 10.1, '2026-12-03'), ('Hotel Labs', 'H Chemist', 13.6, 4.9, '2026-12-16'), ('Golf Projects', 'Far Away Fund', 7.2, 2.0, '2026-12-09'))]))
    out('meetings', _frame(rd('meetings'), [{'event_id': f'm{n}', 'symbol': SYM[n], 'isin': ISIN[n], 'company': n, 'meeting_date': pd.Timestamp(x), 'purposes': 'fund raising' if p != 'Buyback' else 'buyback', 'results': False, 'dividend': False, 'buyback': p == 'Buyback', 'fund_raising': p != 'Buyback', 'nse_purpose': p, 'description': p,
                                             'intimation_ts': pd.Timestamp('2026-12-20'), 'raw_json': '[]'} for n, x, p in (('Juliet Autos', '2027-01-04', 'Buyback'), ('Lima Power', '2026-12-30', 'Fund Raising'))]))
    days = pd.bdate_range('2025-11-20', REF)
    hist = []
    for k, (n, c, *_) in enumerate(CO):
        w = np.cumsum(rng.normal(0, .012, len(days)))
        p = c * np.exp(w - w[-1])
        if n == 'Foxtrot Capital':
            p = np.where(np.arange(len(days)) < len(days) - 3, 79., [0] * (len(days) - 3) + [64.8, 60.5, c])
        first = 190 if n in ('Bravo Tiles', 'Charlie Homes', 'Delta Stores') else 0
        hist.append(pd.DataFrame({'isin': ISIN[n], 'date': days[first:], 'close': p[first:]}))
    hist = pd.concat(hist, ignore_index=True)
    hist.to_parquet(art / 'price_history.parquet')
    g = hist.groupby('isin')['close']
    px = pd.DataFrame([{'isin': ISIN[n], 'symbol': SYM[n], 'name': n, 'exchange': 'NSE', 'last_date': REF, 'latest_close': c, 'high_52w': g.max()[ISIN[n]], 'low_52w': g.min()[ISIN[n]], 'pct_off_high': c / g.max()[ISIN[n]] - 1, 'ret_90d': .1, 'ret_180d': .2,
                        'n_splits': 0, 'adv_20d': adv * 1e7, 'adv_sessions': 20, 'market_cap': mc * 1e7, 'mcap_rank': i + 1, 'mcap_bucket': 'Large' if mc > 100000 else 'Mid' if mc > 30000 else 'Small' if mc > 3000 else 'Micro'} for i, (n, c, mc, adv, *_) in enumerate(CO)])
    px.to_parquet(art / 'prices_summary_slim.parquet')
    snap = pd.DataFrame([{'isin': ISIN[n], 'symbol': SYM[n], 'company': n, 'latest_close': c, 'market_cap': mc * 1e7, 'mcap_bucket': px['mcap_bucket'].iloc[i], 'promoter': float(own), 'pledge': float(pl), 'mf': 8., 'fpi': 13.5, 'retail': 10., **{f'{x}_quarter': pd.Timestamp('2026-09-30') for x in ('promoter', 'pledge', 'mf', 'fpi', 'retail')},
                          'fpi_change_pts': .5 if i % 3 else -.5, 'mf_change_pts': .4, 'promoter_change_pts': 0., 'insider_buy_90d': 0., 'insider_sell_90d': 0., 'insider_net_90d': 0.} for i, (n, c, mc, adv, own, pl, *_) in enumerate(CO)])
    for k in ('insider_buy_90d', 'insider_sell_90d', 'insider_net_90d', 'promoter_buy_90d', 'promoter_sell_90d'):   # snapshot.py's flow columns
        if k not in snap:
            snap[k] = 0.0
    snap.loc[snap['isin'].eq(ISIN['Hotel Labs']), 'promoter_sell_90d'] = 40e7
    snap.to_parquet(art / 'company_snapshot.parquet')
    pd.DataFrame([{'line': ISIN[n][:9], 'year': y, 'owner': True, 'bought': b * 1e7, 'sold': s * 1e7} for n in ('Alpha Pipes', 'Kilo Steel', 'Foxtrot Capital') for y, b, s in ((2021, 12, 0), (2023, 0, 25), (2025, 5, 35))]).to_parquet(art / 'past_years.parquet')
    (root / 'clean' / 'latest.json').write_text(json.dumps({'date': str(REF.date()), 'report': 'local'}))
    return root


if __name__ == '__main__':
    write(Path(sys.argv[1]))
