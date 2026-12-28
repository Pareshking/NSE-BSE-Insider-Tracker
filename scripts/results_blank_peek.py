"""RESULTS_BLANK: results filings with revenue and no profit in the table: can the profit be added up from the file's own lines (28 Dec 2026)?
Tried first on the filings that give the total. Read only; companies, dates, tags and figures only."""
import io
import json

import pandas as pd
from clean_writer import list_keys
from r2_writer import BUCKET

from insiders_clean import results

CONT, DISC = 'ProfitLossForPeriodFromContinuingOperations', 'ProfitLossFromDiscontinuedOperationsAfterTax'
SHARE = 'ShareOfProfitLossOfAssociatesAndJointVenturesAccountedForUsingEquityMethod'


def run(r2) -> int:
    pd.set_option('display.width', 250, 'display.max_columns', 40, 'display.max_rows', 200)
    get = lambda k: pd.read_parquet(io.BytesIO(r2.get_object(Bucket=BUCKET, Key=k)['Body'].read()))   # noqa: E731
    a = pd.concat([get(k) for k in list_keys(r2, 'archive/nse_events/results/') if k.endswith('.parquet')], ignore_index=True)
    a = a[a['xbrl_status'].eq('ok')]
    out, tags = [], {}
    for r in a.itertuples():
        p = json.loads(r.xbrl_json)
        for part, ctx in zip(('quarter', 'ytd'), results.periods(p)):
            f = results.same_period(p, ctx)
            if CONT not in f and 'RevenueFromOperations' not in f:
                continue
            n = lambda t: f.get(t) if isinstance(f.get(t), float) else None   # noqa: E731
            row = {'symbol': r.symbol, 'end': r.period_end, 'basis': r.consolidated, 'part': part, 'total': n('ProfitLossForPeriod'), 'cont': n(CONT), 'disc': n(DISC),
                   'share': n(SHARE), 'net': n('NetMovementInRegulatoryDeferralAccountBalancesRelatedToProfitOrLossAndTheRelatedDeferredTaxMovement'), 'owners': n('ProfitOrLossAttributableToOwnersOfParent'),
                   'tci': n('ComprehensiveIncomeForThePeriod'), 'oci': n('OtherComprehensiveIncomeNetOfTaxes'), 'eps': n('BasicEarningsLossPerShareFromContinuingAndDiscontinuedOperations')}
            out.append(row)
            if row['total'] is None:
                for t, v in f.items():
                    if 'Profit' in t or 'Comprehensive' in t:
                        tags[t] = tags.get(t, 0) + 1
                if r.symbol in ('LT', 'SWIGGY', 'DALBHARAT') and part == 'quarter':
                    print(r.symbol, r.period_end, r.consolidated, {t: v for t, v in f.items() if 'Profit' in t or 'Comprehensive' in t or 'Earning' in t})
    d = pd.DataFrame(out)
    print('periods', len(d), 'with a total', int(d['total'].notna().sum()), 'without', int(d['total'].isna().sum()))
    z = d.fillna({'disc': 0., 'share': 0., 'net': 0., 'oci': 0.})
    has = z[z['total'].notna() & z['cont'].notna()]
    for name, s in (('continuing + discontinued', has['cont'] + has['disc']), ('+ associates', has['cont'] + has['disc'] + has['share']), ('all income - other', has['tci'] - has['oci'])):
        ok = (s - has['total']).abs() <= (has['total'].abs() * .001).clip(lower=1.1e5)
        print(name, 'equals the total in', int(ok.sum()), 'of', len(has), round(ok.mean(), 4), '; with associates not nil', round(ok[has['share'].ne(0)].mean(), 4), int(has['share'].ne(0).sum()))
    m = z[z['total'].isna()]
    print('\nwithout a total: with continuing', int(m['cont'].notna().sum()), 'with all income', int(m['tci'].notna().sum()))
    s1, s2 = m['cont'] + m['disc'], m['cont'] + m['disc'] + m['share']
    t2 = m['tci'] - m['oci']
    near = lambda x, y: ((x - y).abs() <= (y.abs() * .001).clip(lower=1.1e5))   # noqa: E731
    print('cont+disc agrees with all income - other:', int(near(s1, t2).sum()), '; with associates:', int(near(s2, t2).sum()), 'of', int(t2.notna().sum()))
    print(m[~near(s1, t2) & ~near(s2, t2)].head(40).to_string())
    print(sorted(tags.items(), key=lambda kv: -kv[1])[:40])
    return 0
