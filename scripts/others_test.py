"""Everyone who is not an insider: placements, QIPs, stakes, buybacks, pledges, fund portfolios, foreign holdings (docs/OTHERS_TEST.md: the
rules, written before the first result). Reads only.

    python scripts/others_test.py --check     what is held, no return
"""
from __future__ import annotations

import sys

import pandas as pd

import research_test as rt
from research_test import Store, say

TABLES = ('preferential', 'preferential_allottees', 'qip', 'qip_allottees', 'rights', 'buybacks', 'tenders', 'sast', 'bse_sast', 'encumbrances', 'bse_reg31',
          'shareholding', 'public_holders', 'mf_stock_month', 'mf_changes', 'market_flows', 'fpi_sector_flows', 'deals', 'results')
FEW = ('stage', 'allottee_category', 'issue_category', 'instruments', 'mode', 'action_type', 'regulation', 'is_promoter', 'holder_kind', 'held_back_reason', 'event_type', 'route', 'house_kind',
       'month', 'quarter_end', 'categories_status', 'link_status', 'series', 'source', 'client_type', 'category')


def check(st: Store) -> None:
    have = set(st.keys('clean/current/'))
    for t in TABLES:
        k = f'clean/current/{t}.parquet'
        if k not in have:
            say(t, 'NOT THERE')
            continue
        d = st.read(k)
        say(f'== {t}: {len(d)} rows; columns {list(d.columns)}')
        for c in d:
            if any(w in c.lower() for w in ('date', 'posted', '_ts', 'broadcast', 'quarter_end')) and 'text' not in c:
                x = pd.to_datetime(d[c], errors='coerce', utc=True)
                if x.notna().any():
                    say(f'     {c}: {x.min():%d %b %Y} to {x.max():%d %b %Y}, {int(x.notna().sum())} filled')
            if c in FEW:
                say(f'     {c}: {d[c].astype(str).value_counts().head(16).to_dict()}')
    for p in ('research/early/bse/sast/', 'research/early/nse/bulk_deals/', 'research/early/nse/block_deals/', 'research/nse/bulk_deals/'):
        ks = st.keys(p)
        say(f'== {p}: {len(ks)} files, {ks[0][-20:] if ks else ""} to {ks[-1][-20:] if ks else ""}; columns {list(st.read(ks[-1]).columns) if ks else ""}')
    s = pd.concat(st.many('research/early/bse/sast/'), ignore_index=True)
    say(f'old SAST {len(s)} rows')
    for c in s:
        if s[c].astype(str).nunique() < 25:
            say(f'     {c}: {s[c].astype(str).value_counts().head(12).to_dict()}')


if __name__ == '__main__':
    import r2_writer
    check(Store(r2_writer.r2_client(), r2_writer.BUCKET))
