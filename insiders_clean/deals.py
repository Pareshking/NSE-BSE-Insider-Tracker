"""Bulk and block deals -> the clean `deals` table.

Grain: one row per client, security, day and side ("leg"). That is the
grain every signal needs (a fund's footprint, net flow in a stock), and the
one a reader recognises: ACMEUNIV's three same-day buys by one client are
one decision, shown as one line with `trades` = 3.

Steps, each counted in the cleaning report:
1. Same trade in both feeds. NSE and BSE each publish a bulk and a block
   feed, and one execution can appear in both (Ather Energy, 28 Aug 2026:
   one deal shown as Bulk SELL + Bulk BUY + Block SELL + Block BUY). Same
   exchange, client, security, day, side, quantity and price in both feeds
   -> one row, `feeds` = 'block,bulk'.
2. Same-day roll-up: legs with the same client, security, day and side are
   summed; price becomes the volume-weighted average.
3. NSE and BSE legs are separate executions (each exchange publishes the
   deals done on its own platform): both are primary and both count. Equal
   legs on the two exchanges are marked `same_size_on_other_exchange`.
4. `counterparties`: who was on the other side in that security that day,
   so a promoter's block sale shows who bought it.
5. `matched_pair` / `matched_client`: one buyer and one seller (different
   clients) of the same quantity at the same price that day: one transfer.

Intraday round trips (same client buying and selling the same size on the
same day) are flagged by scripts/r2_writer.py (`intraday_round_trip`), kept
in the raw layer, and excluded here with a counted reason. A client that
bought and sold unequal amounts the same day is netted to the difference
(`_net_two_way_days`, reason `same_day_both_sides_netted`).
"""
from __future__ import annotations

import hashlib
import json
import re

import numpy as np
import pandas as pd

from . import market_cap
from .dates import parse_dates
from .entities import add_entity_columns, per_group
from .insider import VALUE_SHARE_OF_MCAP_REVIEW, _col, _num
from .missing import as_flag, present
from .participants import classify
from .securities import SecurityMaster, display_name

MAX_COUNTERPARTIES = 5
# Market makers and arbitrage desks. On NSE bulk/block deals from 09 Jul to
# 07 Oct 2026, 31 clients with 50+ legs made 62% of all legs, and 30 of them
# bought and sold within 20% of the same value (Junomoneta, QE Securities,
# HRTI, Microcurves, NK Securities, iRage, AlphaGrep, Jump ...). They supply
# liquidity; they are not building positions, so they are labelled and kept
# out of signals. Measured per calendar quarter, so a fund that buys one
# year and sells the next is not mistaken for one.
MM_MIN_LEGS_PER_QUARTER = 40
MM_MIN_BALANCE = 0.8
ROUND_TRIP_QTY_TOLERANCE = 0.01   # as scripts/r2_writer.py: bought and sold within 1% is a round trip


def _id(parts) -> str:
    return hashlib.sha1('|'.join('' if p is None else str(p) for p in parts).encode()).hexdigest()[:16]


CSV_SOURCES = ('nse_nightly_deals_csv', 'nse_historical_deals_csv')


def _drop_json_copies(raw: pd.DataFrame, report) -> pd.DataFrame:
    """The nightly collector used to read the JSON form of NSE's deals feed
    (capped at 70 rows a call) and now reads the uncapped CSV. A deal both
    forms returned is in the archive twice with different row ids. Where a CSV
    row and an older-form row agree on exchange, feed, day, symbol, client,
    side, quantity and price, the older-form copy goes (counted). Only across
    forms: rows of one form are never compared with each other. (Rows with
    identical content share a row id, so the archive keeps them once whatever
    the form; the raw bytes in raw_v2 keep every line.)"""
    if 'source' not in raw.columns:
        return raw
    src = raw['source'].astype('string')
    is_csv = src.isin(CSV_SOURCES).fillna(False).to_numpy(dtype=bool, copy=True)
    if not is_csv.any() or is_csv.all():
        return raw
    client = (_col(raw, 'canonical_client').astype('string').str.upper()
              .str.replace(r'[^A-Z0-9]+', ' ', regex=True).str.strip())
    key = (raw['exchange'].astype(str) + '|' + raw['category'].astype(str) + '|'
           + parse_dates(_col(raw, 'canonical_event_date', 'BD_DT_DATE')).astype(str) + '|'
           + _col(raw, 'canonical_symbol', 'BD_SYMBOL').astype(str) + '|' + client.astype(str) + '|'
           + _col(raw, 'canonical_side').astype(str) + '|' + _num(_col(raw, 'canonical_quantity')).astype(str)
           + '|' + _num(_col(raw, 'canonical_price')).round(2).astype(str))
    csv_keys = set(key[is_csv])
    older_copy = (~is_csv) & key.isin(csv_keys).to_numpy(dtype=bool, copy=True)
    if older_copy.any():
        report.removed('deals', 'same_deal_in_older_json_form', _col(raw.loc[older_copy], 'canonical_event_id'))
        raw = raw.loc[~older_copy]
    return raw


def _net_two_way_days(legs: pd.DataFrame, report) -> pd.DataFrame:
    """One client that bought and sold the same security on the same day, in amounts more than
    ROUND_TRIP_QTY_TOLERANCE apart (so not a round trip), changed its holding only by the difference. Shown gross,
    its larger leg led Today with itself as "the other side" (19 Nov 2026: Millworks Technologies, LRSD Capital
    Private Limited, Sell 3.19% · other side: LRSD Capital Private Limited, BSE bulk; SC Agrotech, Pravinbhai
    Bharatbhai Gohil; GRP, Bellwether Capital). The day is netted: the smaller side's legs are removed, counted as
    `same_day_both_sides_netted` (the archive keeps them), and the larger side's legs keep their price and are scaled
    to the net quantity. `two_way_bought` and `two_way_sold` keep the day's gross shares on the kept legs.

    The same client is the same `client_id` (entity_key: spelling and company-suffix variants only), as for round
    trips; two names that only look alike are two clients and are never netted. Market makers keep their gross legs
    (labelled and out of signals already). Judged across exchanges and feeds, as the round-trip rule is."""
    legs = legs.copy()
    legs['two_way_bought'] = np.nan
    legs['two_way_sold'] = np.nan
    if legs.empty:
        return legs
    day_client = ['security_key', 'client_id', 'date']
    mm = legs['client_is_market_maker'].astype(bool)
    qty = legs['quantity'].where(legs['quantity'] > 0)
    keys = [legs[k] for k in day_client]
    bought = qty.where(legs['side'].eq('BUY')).groupby(keys, dropna=True).transform('sum')
    sold = qty.where(legs['side'].eq('SELL')).groupby(keys, dropna=True).transform('sum')
    two_way = ((bought > 0) & (sold > 0)).fillna(False) & legs[day_client].notna().all(axis=1) & ~mm
    if not two_way.any():
        return legs
    bigger = np.where(bought > sold, 'BUY', 'SELL')
    smaller_leg = two_way & legs['side'].ne(pd.Series(bigger, index=legs.index))
    kept_leg = two_way & ~smaller_leg
    big_qty = np.maximum(bought, sold)
    factor = ((big_qty - np.minimum(bought, sold)) / big_qty).where(kept_leg)
    # The removed legs' exchange rows are listed on the kept leg of the same client-day, for the audit trail.
    gid = legs.groupby(day_client, dropna=True, sort=False).ngroup()
    moved_ids: dict = {}
    for g, ids in zip(gid[smaller_leg], legs.loc[smaller_leg, 'source_ids']):
        moved_ids.setdefault(g, []).extend(json.loads(ids))
    report.removed('deals', 'same_day_both_sides_netted', legs.loc[smaller_leg, 'deal_id'])
    t = report.table('deals')
    t['two_way_days_netted'] = int(gid[two_way].nunique())
    legs.loc[kept_leg, 'two_way_bought'] = bought[kept_leg]
    legs.loc[kept_leg, 'two_way_sold'] = sold[kept_leg]
    for c in ('quantity', 'value'):
        legs.loc[kept_leg, c] = legs.loc[kept_leg, c] * factor[kept_leg]
    first_kept = legs.index[kept_leg][~gid[kept_leg].duplicated().to_numpy()]
    for i in first_kept:
        extra = moved_ids.get(gid[i])
        if extra:
            legs.at[i, 'source_ids'] = json.dumps(json.loads(legs.at[i, 'source_ids']) + extra)
            legs.at[i, 'trades'] = legs.at[i, 'trades'] + len(extra)
    legs['signed_value'] = legs['value'] * legs['side'].map({'BUY': 1, 'SELL': -1})
    legs['pct_of_mcap'] = market_cap.share_of_company(legs['quantity'], legs['value'], legs)
    return legs.loc[~smaller_leg].reset_index(drop=True)


# First words that say nothing about who the client is ("The MTBJ Ltd", "Shree ...", "India ...").
_NO_NAME = {'the', 'of', 'and', 'for', 'm', 's', 'ms', 'a', 'shree', 'shri', 'sri', 'sai', 'om', 'jai', 'new', 'india', 'indian', 'global', 'national', 'bank', 'life',
            'capital', 'small', 'first', 'united', 'universal', 'international', 'asia', 'asian', 'emerging', 'government'}
_OTHERS_MONEY = {'mutual_fund', 'insurer', 'pension'}


def one_group(a, b) -> bool:
    """Do two client names open with the same distinctive word, neither of them a person's? Only asked of a matched pair (one
    buyer, one seller, the same shares at the same price): then it is one arm of a group handing shares to another
    ("Citigroup Global Markets Mauritius" to "... Singapore", 28 Dec 2026). A fund house's scheme and its sister insurer
    hold different people's money, so those stay two parties."""
    word = lambda n: next((w for w in re.sub(r'[^a-z0-9]+', ' ', str(n).lower()).split() if w not in _NO_NAME and len(w) > 1), None)  # noqa: E731
    if word(a) is None or word(a) != word(b):
        return False
    x, y = classify(a)[0], classify(b)[0]
    return 'individual' not in (x, y) and (x == y or not {x, y} & _OTHERS_MONEY)


def clean_deals(raw: pd.DataFrame, master: SecurityMaster, report, run_date,
                market_cap_daily: pd.DataFrame | None = None, bse_caps: tuple | None = None) -> pd.DataFrame:
    """canonical bulk + block rows (both exchanges; `exchange` and
    `category` columns) -> clean deals. `market_cap_daily`
    (insiders_clean.market_cap.load_daily) dates the market cap behind
    `pct_of_mcap`; without it every leg takes the latest."""
    t = report.table('deals')
    if raw is None or raw.empty:
        return pd.DataFrame()
    t['input_rows'] += len(raw)
    # Intraday round trips are flagged by the writer, never dropped from raw;
    # they are excluded here, counted, and the archive keeps them.
    if 'intraday_round_trip' in raw.columns:
        rt = as_flag(raw['intraday_round_trip'])
        if rt.any():
            report.removed('deals', 'intraday_round_trip', _col(raw.loc[rt], 'canonical_event_id'))
            raw = raw.loc[~rt]
        if raw.empty:
            return pd.DataFrame()
    raw = _drop_json_copies(raw, report)
    df = pd.DataFrame(index=raw.index)
    df['source_id'] = _col(raw, 'canonical_event_id')
    df['exchange'] = raw['exchange'].astype(str).str.lower()
    df['feed'] = raw['category'].astype(str).str.replace('_deals', '', regex=False)
    df['symbol'] = _col(raw, 'canonical_symbol', 'BD_SYMBOL', 'security_code')
    df['company_raw'] = _col(raw, 'canonical_company', 'BD_SCRIP_NAME', 'company')
    df['client_raw'] = _col(raw, 'canonical_client', 'BD_CLIENT_NAME', 'person')
    df['side'] = _col(raw, 'canonical_side')
    df['quantity'] = _num(_col(raw, 'canonical_quantity'))
    df['price'] = _num(_col(raw, 'canonical_price'))
    df['date'] = parse_dates(_col(raw, 'canonical_event_date', 'BD_DT_DATE', 'event_date'))
    df = add_entity_columns(df, 'client_raw', prefix='client')

    resolved = [master.resolve(ex, s, name=nm, day=d) for ex, s, nm, d in zip(df['exchange'], df['symbol'], df['company_raw'], df['date'])]
    writer_isin = [master.writer_isin(w, s, nm) for w, s, nm in zip(_col(raw, 'canonical_isin'), df['symbol'], df['company_raw'])]
    df['isin'] = [r[0] or (w if present(w) else None) for r, w in zip(resolved, writer_isin)]
    df['security_match'] = [r[1] if r[0] or not present(w) else 'writer_isin' for r, w in zip(resolved, writer_isin)]
    df['security_key'] = df['isin'].fillna(df['exchange'] + ':' + df['symbol'].astype(str))
    report.unmatched(df.loc[df['isin'].isna(), ['exchange', 'symbol', 'company_raw']]
                     .rename(columns={'company_raw': 'name'}).astype(str).drop_duplicates()
                     .assign(table='deals').to_dict('records'))

    # 1. same execution in both feeds
    trade_key = ['exchange', 'security_key', 'client_id', 'date', 'side', 'quantity', 'price']
    # Lines alike in one feed are that many trades, not copies (28 Dec 2026: two funds of one house whose names clean to one client, Meesho's
    # block day; one client's two equal sales, CP Plus): the first line of a feed pairs with the first of the other, the second with the
    # second. NSE's nightly file and its history file are one feed read in two forms, so they pair the same way, and so does a line the
    # exchange later sent spelled otherwise: last seen on an earlier day than its fellow, it was in another file.
    seen = _col(raw, 'last_seen').astype('string').fillna('')
    df['form'] = df['feed'] + '|' + (_col(raw, 'source').astype('string').fillna('') + '|' + seen).where(df['exchange'].eq('nse'), seen)
    df['nth'] = df.groupby(trade_key + ['form'], dropna=False, sort=False).cumcount()
    trade_key = trade_key + ['nth']
    df = df.sort_values('feed', kind='stable')  # 'block' before 'bulk': the block copy is kept
    g = df.groupby(trade_key, dropna=False, sort=False)
    feeds = pd.Series(per_group(g.ngroup().to_numpy(), df['feed'], lambda c: ','.join(sorted(set(c)))),
                      dtype=object)[g.ngroup().to_numpy()].set_axis(df.index)
    dup = df.duplicated(subset=trade_key, keep='first')
    report.removed('deals', 'same_trade_in_both_feeds', df.loc[dup, 'source_id'])
    df = df.assign(feeds=feeds)[~dup].copy()

    # 1b. a bulk row that is the day's total of the client's block legs. The bulk feed gives a client's whole day,
    # block-window trades included; the block feed gives each block trade (IIFL Finance on BSE, 18 Nov 2026: FIH
    # Mauritius's one bulk SELL of 5,65,33,166 and its 34 block SELLs of 5,32,91,546, one per buyer, were added into
    # 10.98 cr shares, 23.98% of the company, twice the 5.65 cr its buyers took). When one client-day-side on one
    # exchange has rows from both feeds that step 1 could not pair, the feed with the larger total stands for the
    # day and the other's rows are dropped, counted.
    side_key = ['exchange', 'security_key', 'client_id', 'date', 'side']
    has_bulk, has_block = df['feeds'].str.contains('bulk'), df['feeds'].str.contains('block')
    only_bulk, only_block = has_bulk & ~has_block, has_block & ~has_bulk
    q = df['quantity']
    by = [df[k] for k in side_key]
    bulk_total = q.where(has_bulk, 0).groupby(by, dropna=False).transform('sum')
    block_total = q.where(has_block, 0).groupby(by, dropna=False).transform('sum')
    n_only_bulk = only_bulk.groupby(by, dropna=False).transform('sum')
    n_only_block = only_block.groupby(by, dropna=False).transform('sum')
    mixed = (n_only_bulk > 0) & (n_only_block > 0)
    inside = mixed & ((only_block & (bulk_total >= block_total)) | (only_bulk & (bulk_total < block_total)))
    report.removed('deals', 'block_legs_inside_bulk_total', df.loc[inside, 'source_id'])
    df = df.assign(feeds=df['feeds'].mask(mixed, 'block,bulk'))[~inside].copy()

    # 2. same-day roll-up per client, security, day, side
    df['value'] = df['quantity'] * df['price']
    leg_key = ['exchange', 'security_key', 'client_id', 'date', 'side']
    g = df.groupby(leg_key, dropna=False, sort=False)
    legs = g.agg(isin=('isin', 'first'), security_match=('security_match', 'first'),
                 symbol=('symbol', 'first'), company_raw=('company_raw', 'first'),
                 client_name=('client_name', 'first'), quantity=('quantity', 'sum'),
                 value=('value', 'sum'), trades=('source_id', 'size')).reset_index()
    codes = g.ngroup().to_numpy()  # same group order as the agg (sort=False)
    legs['feeds'] = per_group(codes, df['feeds'], lambda c: ','.join(sorted({f for v in c for f in v.split(',')})))
    legs['source_ids'] = per_group(codes, df['source_id'], lambda c: json.dumps(list(c)))
    rolled = len(df) - len(legs)
    if rolled:
        t['rolled_up_rows'] = t.get('rolled_up_rows', 0) + int(rolled)
    legs['price'] = (legs['value'] / legs['quantity']).where(legs['quantity'] > 0)

    recs = {i: master.record(i) for i in legs['isin'].dropna().unique()}
    legs['company'] = [(recs.get(i) or {}).get('display_name') or display_name(c)
                       for i, c in zip(legs['isin'], legs['company_raw'])]
    legs['nse_symbol'] = legs['isin'].map(lambda i: (recs.get(i) or {}).get('nse_symbol'))
    legs['bse_code'] = legs['isin'].map(lambda i: (recs.get(i) or {}).get('bse_code'))
    legs['market_cap'] = pd.to_numeric(legs['isin'].map(lambda i: (recs.get(i) or {}).get('market_cap')),
                                       errors='coerce')
    # % of market cap on the deal's day (NSE's daily mcap file); `market_cap` stays the latest (audit W1).
    at = market_cap.at_trade_date(legs['nse_symbol'], legs['date'], market_cap_daily, legs['market_cap'],
                                  fallback_symbols=legs['symbol'].where(legs['exchange'].eq('nse')))
    if bse_caps is not None:   # a company NSE did not list that day: shares in issue x the BSE close of the day (market_cap.from_shares)
        at = market_cap.from_shares(at, legs['isin'], legs['date'], *bse_caps[:2], steps=bse_caps[2] if len(bse_caps) > 2 else None)
        at = market_cap.filed_ahead(at, legs['isin'], legs['date'], bse_caps[0], bse_caps[2] if len(bse_caps) > 2 else None)
    for c in at.columns:
        legs[c] = at[c].to_numpy()
    t['market_cap_basis'] = {str(k): int(v) for k, v in legs['market_cap_basis'].value_counts().items()}
    legs['pct_of_mcap'] = market_cap.share_of_company(legs['quantity'], legs['value'], legs)
    legs['signed_value'] = legs['value'] * legs['side'].map({'BUY': 1, 'SELL': -1})
    legs['deal_id'] = [_id(p) for p in zip(legs['exchange'], legs['security_key'], legs['client_id'],
                                            legs['date'], legs['side'])]

    # Market makers, per client per quarter, each quarter judged on the 91 days
    # ending at its last day -- or at the latest deal for the quarter still
    # running. Counting only the quarter's own days failed at a quarter start:
    # on 07 Oct 2026, seven days into Q4, no desk had 40 legs yet, and QE
    # Securities, iRage, HRTI and Junomoneta showed up as "handshakes".
    dates = pd.to_datetime(legs['date'])
    quarter = dates.dt.to_period('Q')
    latest = dates.max()
    side_val = legs.assign(_buy=legs['value'].where(legs['side'] == 'BUY', 0.0),
                           _sell=legs['value'].where(legs['side'] == 'SELL', 0.0))
    is_mm, mm_clients = {}, set()  # dict lookups: a Series.get per leg is slow on a full history
    for q in quarter.dropna().unique():
        end = min(q.end_time.normalize(), latest)
        win = side_val[(dates > end - pd.Timedelta(days=91)) & (dates <= end)]
        per = win.groupby('client_id').agg(n=('deal_id', 'size'), b=('_buy', 'sum'), s=('_sell', 'sum'))
        balance = per[['b', 's']].min(axis=1) / per[['b', 's']].max(axis=1).replace(0, np.nan)
        for c in per.index[(per['n'] >= MM_MIN_LEGS_PER_QUARTER) & (balance >= MM_MIN_BALANCE)]:
            is_mm[(c, q)] = True
            mm_clients.add(c)
    legs['client_is_market_maker'] = [bool(is_mm.get((c, q), False)) for c, q in zip(legs['client_id'], quarter)]
    t['market_maker_clients'] = sorted(mm_clients)[:50]
    t['market_maker_legs'] = int(legs['client_is_market_maker'].sum())

    # Intraday round trips across exchanges and feeds. The writer flags a same-day, same-client, equal-size buy and
    # sell within one exchange and one feed of one run; a buy on one exchange and the sell of the same size on the
    # other, or legs in different runs, slipped through (Silverleaf Capital, 23 Jun 2026: Rs 3.96 Cr bought and sold).
    # No ownership changes hands, so every leg of such a client-security-day is excluded here, counted with its reason;
    # the archive keeps them. Judged on the day's total quantity, as the writer does (ROUND_TRIP_QTY_TOLERANCE).
    day_client = ['security_key', 'client_id', 'date']
    qty = legs['quantity'].where(legs['quantity'] > 0)
    bought = qty.where(legs['side'].eq('BUY')).groupby([legs[k] for k in day_client], dropna=True).transform('sum')
    sold = qty.where(legs['side'].eq('SELL')).groupby([legs[k] for k in day_client], dropna=True).transform('sum')
    trip = (bought > 0) & (sold > 0) & ((bought - sold).abs() / np.maximum(bought, sold) <= ROUND_TRIP_QTY_TOLERANCE)
    trip = trip.fillna(False) & legs[day_client].notna().all(axis=1)
    if trip.any():
        report.removed('deals', 'intraday_round_trip_across_exchanges', legs.loc[trip, 'deal_id'])
        legs = legs.loc[~trip].reset_index(drop=True)
    legs = _net_two_way_days(legs, report)

    # 4. other side of the tape in that security that day
    day_key = ['exchange', 'security_key', 'date']
    # Real buyers and sellers first, market makers after them.
    ranked = (legs.dropna(subset=['client_name'])
              .sort_values(['client_is_market_maker', 'value'], ascending=[True, False]))
    gs = ranked.groupby(day_key + ['side'], dropna=False)
    by_side = pd.Series(per_group(gs.ngroup().to_numpy(), ranked['client_name'],
                                  lambda c: '; '.join(c[:MAX_COUNTERPARTIES])),
                        index=gs.size().index, dtype=object)
    opposite = legs['side'].map({'BUY': 'SELL', 'SELL': 'BUY'})
    names_by_side = by_side.to_dict()
    # A missing date is looked up as before (the index holds it as NaN).
    legs['counterparties'] = [(names_by_side.get((e, k, d, o)) if d is not None else by_side.get((e, k, d, o)))
                              if o else None for e, k, d, o in
                              zip(legs['exchange'], legs['security_key'], legs['date'], opposite)]

    # 5. Matched pairs (12 Nov 2026, from the raw exchange data): one buyer and one seller, different clients, same
    # exchange, security and day, the same quantity at the same price (within 0.05%). PRAZIM TRADING -> PI OPPORTUNITIES
    # AIF V in five stocks on 21 Oct 2026; SERUM INSTITUTE -> POONAWALLA AVIATION. One transfer between two parties, not
    # two independent market trades: both legs get `matched_pair` (a shared id) and `matched_client` (the other side).
    # Whether the two are one group is not decidable from the deal row; the pages decide that with the promoter list.
    legs['matched_pair'] = None
    legs['matched_client'] = None
    k = legs.dropna(subset=['date', 'side', 'quantity', 'price']).reset_index()
    buys = k[k['side'] == 'BUY'][['index'] + day_key + ['quantity', 'price', 'client_id', 'client_name']]
    sells = k[k['side'] == 'SELL'][['index'] + day_key + ['quantity', 'price', 'client_id', 'client_name']]
    m = buys.merge(sells, on=day_key + ['quantity'], suffixes=('_b', '_s'))
    m = m[(m['client_id_b'] != m['client_id_s']) & ((m['price_b'] - m['price_s']).abs() <= 0.0005 * m['price_b'])]
    # Only one-to-one pairs: a leg that could pair with two others is left alone.
    m = m[~m['index_b'].duplicated(keep=False) & ~m['index_s'].duplicated(keep=False)]
    for ib, is_, nb, ns in zip(m['index_b'], m['index_s'], m['client_name_b'], m['client_name_s']):
        pid = _id(['pair', legs.at[ib, 'deal_id'], legs.at[is_, 'deal_id']])
        legs.at[ib, 'matched_pair'], legs.at[ib, 'matched_client'] = pid, ns
        legs.at[is_, 'matched_pair'], legs.at[is_, 'matched_client'] = pid, nb
    t['matched_pairs'] = int(len(m))

    # 3. NSE and BSE legs are separate executions. Each exchange publishes the
    # bulk and block deals done on its own platform (the 0.5% bulk test is per
    # exchange), so a client's NSE leg and BSE leg on one day are two trades,
    # even of equal size: both stay primary and both count (audit W8). The
    # columns `is_primary`, `primary_id` and `listed_on` stay for the tables'
    # shape; equal-size legs on the other exchange are only marked
    # (`same_size_on_other_exchange`) and counted, for the production check.
    legs['is_primary'] = True
    legs['primary_id'] = None
    legs['listed_on'] = legs['exchange']
    # One arm of a group to another: nobody bought and nobody sold, so neither leg counts (`is_primary` false). Both stay in
    # the table, the pages show them as one group transfer (28 Dec 2026: WF Asian, Rs 597 Cr of Aptus; Valiant, 24 Dec; Japan's
    # pension fund changing trustee on 24 Jun, 17 stocks. All were on the lists as a buyer and a seller).
    legs['same_group'] = [bool(present(o)) and one_group(n, o) for n, o in zip(legs['client_name'], legs['matched_client'])]
    legs.loc[legs['same_group'], 'is_primary'] = False
    t['same_group_transfers'] = int(legs['same_group'].sum()) // 2
    twin_key = ['isin', 'client_id', 'date', 'side', 'quantity']
    keyed = legs.dropna(subset=['isin', 'client_id', 'date', 'side', 'quantity'])
    both = keyed.groupby(twin_key)['exchange'].transform('nunique') > 1
    legs['same_size_on_other_exchange'] = False
    legs.loc[both[both].index, 'same_size_on_other_exchange'] = True
    twins = keyed[both]
    same_price = (twins.groupby(twin_key)['price'].transform(lambda p: p.max() - p.min())
                  <= 0.0005 * twins['price']) if len(twins) else pd.Series(dtype=bool)
    t['same_size_on_both_exchanges'] = {'legs': int(both.sum()), 'legs_at_the_same_price': int(same_price.sum())}

    flags = [[] for _ in range(len(legs))]

    def flag(mask, name):
        for i in np.flatnonzero(np.asarray(mask.fillna(False), dtype=bool)):
            flags[i].append(name)

    rights = legs['security_match'].eq('rights_entitlement')
    t['rights_entitlement_rows'] = int(rights.sum())
    flag(rights, 'rights_entitlement')
    flag(legs['isin'].isna() & ~rights, 'unmatched_security')
    flag(~(legs['price'] > 0) | ~(legs['quantity'] > 0), 'missing_price_or_quantity')
    flag(legs['side'].isna(), 'missing_side')
    flag(legs['pct_of_mcap'] > VALUE_SHARE_OF_MCAP_REVIEW * 100, 'value_over_25pct_of_mcap')
    flag(pd.to_datetime(legs['date']) > pd.Timestamp(run_date), 'date_in_future')
    legs['flags'] = [','.join(f) for f in flags]
    legs['needs_review'] = legs['flags'] != ''
    report.flagged('deals', flags)

    cols = ['deal_id', 'exchange', 'listed_on', 'is_primary', 'primary_id', 'feeds', 'date',
            'isin', 'security_match', 'company', 'nse_symbol', 'bse_code', 'symbol',
            'client_id', 'client_name', 'client_is_market_maker', 'side', 'quantity', 'price', 'value', 'signed_value',
            'trades', 'market_cap', 'market_cap_at_trade', 'market_cap_date', 'market_cap_basis', 'shares_at_trade', 'pct_of_mcap',
            'same_size_on_other_exchange', 'counterparties', 'matched_pair', 'matched_client', 'same_group', 'source_ids',
            'two_way_bought', 'two_way_sold', 'flags', 'needs_review']
    out = legs[cols].reset_index(drop=True)
    t['output_rows'] += len(out)
    t['by_exchange'] = out['exchange'].value_counts().to_dict()
    return out
