"""Nightly cleaning step: canonical/ in R2 -> archive/ and clean/ in R2.

Runs after r2_writer.py in the R2 Storage Write workflow.

1. Archive. For each (exchange, category), today's canonical Parquet is
   merged into archive/canonical/{exchange}/{category}.parquet, which holds
   each source record once (insiders_clean/archive.py). The first run builds
   the archive from every dated canonical file already in the bucket.
2. Clean. The clean tables are rebuilt from the whole archive, with:
   * NSE's equity lists (main board + SME), fetched now; a copy is kept at
     reference/security_lists/{date}/ so a failed fetch falls back to the
     last good copy;
   * BSE's securities list from the market-cap reference file the writer
     stores (reference/market_cap/{date}/data.json);
   * the trading calendar at reference/nse_calendar.json (kept current by
     scripts/update_calendar.py, which runs just before this);
   * each session's traded range from our own price layer
     (prices/daily/{nse|bse}/YYYY-MM.parquet, the months of the product
     window), read only, for the insider price check. Missing or unreadable
     months are noted; with no prices the clean step runs and says so;
   * NSE's daily market cap (marketcap/daily/nse/YYYY-MM.parquet), read
     only, so % of market cap is taken on the trade's day (the latest
     market cap where no dated one exists).
3. Write clean/current/{insider_trades,deals,securities}.parquet (the full
   history the site reads), clean/reports/{date}.json, and last
   clean/latest.json -- so a reader never follows the pointer to a
   half-written run.
"""
from __future__ import annotations

import io
import json
import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'scripts'))

from r2_writer import BUCKET, SECURITY_MASTER_PATH, TARGET_DATE, r2_client

from insiders_clean import adjust, archive, day_range, issues, market_cap, promoter_group, second_source, symbols, trading_window, units
from insiders_clean.bse_events import with_bse
from insiders_clean.calendar import Calendar, seed_state
from insiders_clean.pipeline import PRODUCT_START, run

CATEGORIES = ('insider_trading', 'bulk_deals', 'block_deals')
LOOKBACK_DAYS = 10
NSE_LISTS = {
    'nse_equity.csv': 'https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv',
    'nse_sme_equity.csv': 'https://nsearchives.nseindia.com/emerge/corporates/content/SME_EQUITY_L.csv',
}
CALENDAR_KEY = 'reference/nse_calendar.json'


def archive_prefix(exchange, category):
    return f'archive/canonical/{exchange}/{category}/'


def archive_state_key(exchange, category):
    return archive_prefix(exchange, category) + '_state.json'


# 15 Nov 2026 (owner: bring the bucket down): these are stored gzipped at {key}.gz; a read of the plain key falls back.
GZ_PREFIXES = ('raw/', 'reference/market_cap/')


def get(client, key) -> bytes | None:
    try:
        return client.get_object(Bucket=BUCKET, Key=key)['Body'].read()
    except client.exceptions.NoSuchKey:
        pass
    if not key.startswith(GZ_PREFIXES) or key.endswith('.gz'):
        return None
    try:
        import gzip
        return gzip.decompress(client.get_object(Bucket=BUCKET, Key=key + '.gz')['Body'].read())
    except client.exceptions.NoSuchKey:
        return None


def get_blob(client, key) -> bytes | None:
    """A raw_v2 blob by its fetch record's `blob_key`: the bytes as sent, whether kept plain or gzipped at key + .gz."""
    from insiders_clean.raw_store import read_blob
    return read_blob(lambda k: get(client, k), key)


def put(client, key, body: bytes, content_type: str):
    client.put_object(Bucket=BUCKET, Key=key, Body=body, ContentType=content_type)


def put_parquet(client, key, df: pd.DataFrame):
    buf = io.BytesIO()
    df.to_parquet(buf, index=False, compression='zstd')
    put(client, key, buf.getvalue(), 'application/octet-stream')


def list_keys(client, prefix):
    keys, token = [], None
    while True:
        kw = {'Bucket': BUCKET, 'Prefix': prefix}
        if token:
            kw['ContinuationToken'] = token
        resp = client.list_objects_v2(**kw)
        keys += [o['Key'] for o in resp.get('Contents', [])]
        if not resp.get('IsTruncated'):
            return keys
        token = resp['NextContinuationToken']


def dated_canonical(client, exchange, category):
    """[(date, key)] of every dated canonical file for this dataset."""
    prefix = f'canonical/{exchange}/{category}/'
    out = []
    for key in list_keys(client, prefix):
        parts = key[len(prefix):].split('/')
        if len(parts) == 2 and parts[1] == 'data.parquet':
            out.append((parts[0], key))
    return sorted(out)


def read_parquet(client, key):
    body = get(client, key)
    return pd.read_parquet(io.BytesIO(body)) if body is not None else None


def read_archive(client, exchange, category) -> pd.DataFrame | None:
    """Every partition of one dataset's archive, concatenated."""
    keys = [k for k in list_keys(client, archive_prefix(exchange, category)) if k.endswith('.parquet')]
    frames = [read_parquet(client, k) for k in sorted(keys)]
    frames = [f for f in frames if f is not None and not f.empty]
    return pd.concat(frames, ignore_index=True) if frames else None


def update_archive(client, exchange, category, notes, report_archive):
    """Merge today's canonical file (or, on the first run, every dated file)
    into the partitioned archive. Returns the whole archive as one frame."""
    prefix = archive_prefix(exchange, category)
    state_body = get(client, archive_state_key(exchange, category))
    state = json.loads(state_body) if state_body else None
    touched, added = {}, 0

    def load(part):
        if part in touched:
            return touched[part]
        return read_parquet(client, f'{prefix}{part}.parquet')

    if state is None:
        files = dated_canonical(client, exchange, category)
        for day, k in files:
            parts, n = archive.merge_partitioned(load, read_parquet(client, k), day, category)
            touched.update(parts)
            added += n
        if files:
            notes.append(f'{exchange}/{category}: archive built from {len(files)} dated files')
    today = read_parquet(client, f'canonical/{exchange}/{category}/{TARGET_DATE}/data.parquet')
    written_today = today is not None
    if written_today:
        parts, n = archive.merge_partitioned(load, today, TARGET_DATE, category)
        touched.update(parts)
        added += n
    elif state is not None:
        notes.append(f'{exchange}/{category}: nothing written today; archive unchanged')

    for part, frame in touched.items():
        put_parquet(client, f'{prefix}{part}.parquet', frame)
    arch = read_archive(client, exchange, category)
    if arch is not None:
        # last_merged says which dated snapshots the archive has absorbed
        # (r2_retention). Backfilled rows carry the backfill's run date as
        # last_seen, so they never count here; other keys in the state (the
        # backfill's own entry) are kept.
        nightly = arch[~archive.from_history(arch)]
        if written_today:
            last = TARGET_DATE
        elif state is not None:
            last = state.get('last_merged', '')
        else:
            last = str(nightly['last_seen'].max()) if not nightly.empty else ''
        new_state = {**(state or {}), 'last_merged': max(last, (state or {}).get('last_merged', '')),
                     'records': len(arch), 'partitions_written_today': sorted(touched)}
        put(client, archive_state_key(exchange, category), json.dumps(new_state).encode(), 'application/json')
    withdrawn = int(archive.possibly_withdrawn(arch, TARGET_DATE).sum()) if written_today and arch is not None else None
    report_archive[f'{exchange}/{category}'] = {
        'records': 0 if arch is None else len(arch), 'new_today': added,
        'partitions_written': sorted(touched), 'written_today': written_today,
        'possibly_withdrawn_at_source': withdrawn}
    return arch


def nse_lists(client, run_day: str, notes: list):
    frames = []
    for name, url in NSE_LISTS.items():
        body = None
        try:
            resp = requests.get(url, headers={'User-Agent': 'Mozilla/5.0'}, timeout=30)
            if resp.status_code == 200 and resp.content.startswith(b'SYMBOL'):
                body = resp.content
                put(client, f'reference/security_lists/{run_day}/{name}', body, 'text/csv')
        except requests.RequestException:
            pass
        if body is None:
            body = last_good(client, f'reference/security_lists/{{day}}/{name}', date.fromisoformat(run_day))
            notes.append(f'{name}: fetch failed, used last stored copy' if body
                         else f'{name}: fetch failed and no stored copy; NSE identity from other sources only')
        if body:
            frame = pd.read_csv(io.BytesIO(body), dtype=str, keep_default_na=False)
            # Keep the source board explicit: SME rows must not be treated as main-board issuers.
            frame['source_market'] = 'sme' if name == 'nse_sme_equity.csv' else 'equities'
            frames.append(frame)
    return frames


BSE_ISSUES = 'archive/bse_events/issues/all.parquet'
ISSUE_ARCHIVE = 'archive/nse_events/issues/'   # collectors/nse_events/run_daily.py, stream `issues`


def issue_prices(client, filings: pd.DataFrame | None) -> tuple[pd.DataFrame | None, dict]:
    """Daily NSE and BSE prices for the months the ICDR estimate needs, and
    ISIN -> split/bonus dates in them (insiders_clean/adjust.py)."""
    months = issues.price_months(filings)
    frames = [read_parquet(client, f'prices/daily/{ex}/{m}.parquet') for ex in ('nse', 'bse') for m in months]
    frames = [f for f in frames if f is not None and not f.empty]
    if not frames:
        return None, {}
    px = pd.concat(frames, ignore_index=True)
    px = px[px['isin'].isin(set(filings.loc[filings['kind'] == 'preferential', 'isin'].dropna()))]
    px['date'] = pd.to_datetime(px['date'], errors='coerce')
    acts = [a for a in (read_parquet(client, f'clean/current/{t}.parquet') for t in ('actions', 'bse_actions'))
            if a is not None and not a.empty]
    f = adjust.implied_factors(px, actions=pd.concat(acts, ignore_index=True) if acts else None)
    f = f[f['kind'] == 'split_bonus']
    return px, {i: list(g['date']) for i, g in f.groupby('isin')}


def issue_tables(client) -> tuple[dict, dict]:
    """NSE preferential and rights issues and QIPs -> clean tables. NSE's
    latest-100 lists are kept as daily canonical snapshots; the nightly NSE
    events job also archives every filing by date window with its parsed XBRL
    (archive/nse_events/issues/). Both are stacked (insiders_clean/issues.py)."""
    tables, report = {}, {}
    keys = sorted(k for k in list_keys(client, ISSUE_ARCHIVE) if k.endswith('.parquet'))
    parts = [f for f in (read_parquet(client, k) for k in keys) if f is not None and not f.empty]
    filings = pd.concat(parts, ignore_index=True) if parts else None
    bse, on_both = issues.not_on_nse(read_parquet(client, BSE_ISSUES), filings)   # collectors/bse/issues.py, 27 Dec 2026
    if bse is not None and not bse.empty:
        filings = bse if filings is None else pd.concat([filings, bse], ignore_index=True)
        report['bse_filings'] = {'added': len(bse), 'on_nse_too': on_both}
    filings, report['amounts_typed_in_rupees'] = issues.rupees_typed_as_lakhs(filings)
    daily, splits = issue_prices(client, filings)
    facts = issues.xbrl_facts(filings)
    for kind, category in (('preferential', 'preferential_issue'), ('rights', 'rights_issue')):
        keys = sorted(k for k in list_keys(client, f'canonical/nse/{category}/') if k.endswith('data.parquet'))
        frames = [f for f in (read_parquet(client, k) for k in keys) if f is not None and not f.empty]
        df, rep = issues.clean_issues(pd.concat(frames, ignore_index=True) if frames else None, kind,
                                      filings, daily, splits)
        rep['snapshots'] = len(frames)
        if kind == 'preferential' and not df.empty:
            lines = issues.lock_in_lines(df, facts)
            df = issues.with_lock_in_basis(df, lines)
            tables['preferential_lockins'] = lines
            tables['preferential_allottees'] = issues.allottee_rows(df, facts)
            rep['lock_in_lines'] = {k: int(v) for k, v in lines['basis'].value_counts().items()}
            rep['allottee_rows'] = len(tables['preferential_allottees'])
        report[kind] = rep
        if not df.empty:
            tables[kind] = df
    qip, qip_allottees, report['qip'] = issues.clean_qip(filings)
    if not qip.empty:
        tables['qip'], tables['qip_allottees'] = qip, qip_allottees
    return tables, report


def last_good(client, pattern, run_day: date, include_today=False):
    start = 0 if include_today else 1
    for back in range(start, LOOKBACK_DAYS + 1):
        body = get(client, pattern.format(day=(run_day - timedelta(days=back)).isoformat()))
        if body:
            return body
    return None


def load_price_ranges(client, run_day: date, notes: list):
    """Day ranges for every month of the product window, read only.
    Returns (ranges or None, info for the report)."""
    try:
        ranges, info = day_range.load(lambda k: get(client, k), day_range.months_between(PRODUCT_START, run_day))
    except Exception as e:  # noqa: BLE001 -- prices feed a check, never a reason to fail the clean step
        notes.append(f'price layer not read ({type(e).__name__}: {e}); price check not run')
        return None, {'error': f'{type(e).__name__}: {e}'}
    if ranges is None:
        notes.append('no price-layer months found; price check not run')
    if info.get('months_unreadable'):
        notes.append(f'price layer: {len(info["months_unreadable"])} month file(s) unreadable, their days unchecked')
    return ranges, info


def load_market_cap_daily(client, run_day: date, notes: list):
    """NSE's daily market caps (marketcap/daily/nse/YYYY-MM.parquet, written by
    scripts/price_backfill.py) for the months of the product window, read only.
    Returns (frame or None, info for the report)."""
    try:
        daily, info = market_cap.load_daily(lambda k: get(client, k), day_range.months_between(PRODUCT_START, run_day))
    except Exception as e:  # noqa: BLE001 -- dated market caps refine a figure, never a reason to fail
        notes.append(f'daily market-cap layer not read ({type(e).__name__}: {e}); % of market cap on the latest')
        return None, {'error': f'{type(e).__name__}: {e}'}
    if daily is None:
        notes.append('no daily market-cap months found; % of market cap on the latest market cap')
    if info.get('months_unreadable'):
        notes.append(f'market-cap layer: {len(info["months_unreadable"])} month file(s) unreadable')
    return daily, info


def load_bse_caps(client, run_day: date, notes: list):
    """(shares in issue by quarter, BSE closes, filed splits and bonuses) for the market cap of a company NSE does not list on a trade's day, read
    only: the shareholding tables of the last run and the BSE price layer. Returns (tuple or None, info for the report)."""
    try:
        shares = market_cap.shares_frame(read_parquet(client, 'clean/current/bse_shareholding.parquet'),
                                         read_parquet(client, 'clean/current/shareholding.parquet'))
        closes, info = market_cap.load_bse_closes(lambda k: get(client, k), day_range.months_between(PRODUCT_START, run_day))
    except Exception as e:  # noqa: BLE001 -- a dated cap refines a figure, never a reason to fail
        notes.append(f'BSE-only market caps not dated ({type(e).__name__}: {e}); they keep the latest')
        return None, {'error': f'{type(e).__name__}: {e}'}
    info['isins_with_shares'] = int(shares['isin'].nunique()) if len(shares) else 0
    if closes is None or shares.empty:
        notes.append('no BSE closes or no shares in issue: a BSE-only company keeps the latest market cap')
        return None, info
    acts = [a for a in (read_parquet(client, f'clean/current/{t}.parquet') for t in ('actions', 'bse_actions')) if a is not None and not a.empty]
    steps = market_cap.split_steps(pd.concat(acts, ignore_index=True) if acts else None)
    info['splits_and_bonuses'] = len(steps)
    shares = market_cap.counted_after(shares, steps)
    filed = [t for t in (read_parquet(client, f'clean/current/{t}.parquet') for t in ('results', 'bse_results')) if t is not None and not t.empty]
    need = ['isin', 'period_end', 'quarter_profit', 'quarter_profit_owners', 'quarter_eps_basic', 'superseded']
    shares = market_cap.counted_by_results(shares, pd.concat([t[[c for c in need if c in t]] for t in filed], ignore_index=True) if filed else None,
                                           steps, read_parquet(client, 'clean/current/securities.parquet'), closes)
    if 'by_results' in shares and shares['by_results'].any():
        info['share_counts_denied_by_results'] = sorted(shares.loc[shares['by_results'], 'isin'].unique())
        print('share counts taken from results, not from the shareholding filing:', info['share_counts_denied_by_results'])
    return (shares, closes, steps), info


def main():
    client = r2_client()
    run_day = date.fromisoformat(TARGET_DATE)
    notes, archive_report = [], {}

    canonical = {}
    for ex in ('nse', 'bse'):
        for cat in CATEGORIES:
            arch = update_archive(client, ex, cat, notes, archive_report)
            if arch is not None and not arch.empty:
                canonical[(ex, cat)] = arch

    mcap_body = last_good(client, 'reference/market_cap/{day}/data.json', run_day, include_today=True)
    market_cap_rows = json.loads(mcap_body) if mcap_body else []
    if not mcap_body:
        notes.append('no market-cap file in the last 10 days: no BSE list, no % of market cap')

    cal_body = get(client, CALENDAR_KEY)
    calendar_state = json.loads(cal_body) if cal_body else seed_state()
    if not cal_body:
        notes.append('trading calendar not in R2 yet; used the seed in reference_data/')

    vr_path = ROOT / SECURITY_MASTER_PATH
    vr_master = pd.read_csv(vr_path, dtype=str, keep_default_na=False) if vr_path.exists() else None

    ranges, price_info = load_price_ranges(client, run_day, notes)
    try:
        spans = symbols.load(lambda k: get(client, k), day_range.months_between(PRODUCT_START, run_day))
    except Exception as e:  # noqa: BLE001 -- today's list still resolves most; noted, never a failed clean step
        spans = None
        notes.append(f'symbols by day not read ({type(e).__name__}: {e})')
    mcap_daily, mcap_info = load_market_cap_daily(client, run_day, notes)
    bse_caps, bse_caps_info = load_bse_caps(client, run_day, notes)
    group = read_parquet(client, 'clean/current/promoter_group.parquet')  # NSE events collector; None until its first run
    bse_group = read_parquet(client, 'clean/current/bse_promoter_group.parquet')  # BSE-only companies (collectors/bse/events.py)
    if bse_group is not None and not bse_group.empty:
        group = bse_group if group is None or group.empty else pd.concat([group, bse_group], ignore_index=True)
        notes.append(f"promoter-group lists: {len(bse_group)} member rows of BSE-only companies added to NSE's")
    if group is None:
        notes.append('no promoter-group lists yet (clean/current/promoter_group.parquet): no filing linked')
    tables, report = run(canonical, TARGET_DATE, calendar_state, vr_master=vr_master,
                         nse_lists=nse_lists(client, TARGET_DATE, notes), market_cap_rows=market_cap_rows,
                         price_ranges=ranges, promoter_group=group, market_cap_daily=mcap_daily, bse_caps=bse_caps, symbol_spans=spans)
    if tables.get('insider_trades') is not None and len(tables['insider_trades']):
        try:
            tables['insider_trades'], report['route_from_second_source'] = second_source.correct_routes(
                tables['insider_trades'], read_parquet(client, 'clean/current/depository_trades.parquet'), read_parquet(client, 'clean/current/tenders.parquet'), tables.get('deals'))
            print('route from a second source:', report['route_from_second_source'])
        except Exception as exc:  # noqa: BLE001 -- the filing's own word stands
            notes.append(f'routes not checked against the depositories ({type(exc).__name__}: {exc})')
    for name in ('insider_trades', 'deals'):
        if tables.get(name) is not None and 'security_match' in tables[name]:
            how = tables[name]['security_match'].value_counts().to_dict()
            print(f'{name}: company found by {how}')
    report['price_layer'] = price_info
    report['bse_market_cap_layer'] = bse_caps_info
    report['market_cap_layer'] = mcap_info
    try:  # a failure here must never stop the insider and deal tables
        issue_out, report['issues'] = issue_tables(client)
        tables.update(issue_out)
        report['issues']['isin_replaced'] = issues.current_isins(tables, tables.get('securities'))
        if tables.get('preferential_allottees') is not None:
            tables['preferential_allottees'], report['issues']['allottee_promoters'] = promoter_group.mark_allottee_promoters(
                tables['preferential_allottees'], group, tables.get('insider_trades'))
    except Exception as exc:  # noqa: BLE001
        report['notes'].append(f'issues: failed ({type(exc).__name__}: {exc})')
    try:  # results dates: NSE's meetings plus the BSE meetings NSE has not got; never stops the insider table
        nse_meetings = read_parquet(client, 'clean/current/meetings.parquet')
        nse_meetings = pd.DataFrame() if nse_meetings is None else nse_meetings
        meetings = with_bse(nse_meetings, read_parquet(client, 'clean/current/bse_meetings.parquet'))
        tables['insider_trades'], report['trading_window'] = trading_window.attach(
            tables['insider_trades'], meetings, Calendar.from_state(calendar_state), today=run_day)
        report['trading_window']['meetings_read'] = {'nse': len(nse_meetings),
                                                     'bse_not_on_nse': len(meetings) - len(nse_meetings)}
    except Exception as exc:  # noqa: BLE001
        report['notes'].append(f'trading window: failed ({type(exc).__name__}: {exc})')
    report['archive'] = archive_report
    report['notes'] = notes + report['notes']

    written = {}
    for name, df in tables.items():
        key = f'clean/current/{name}.parquet'
        put_parquet(client, key, df)
        written[name] = {'key': key, 'rows': len(df)}
        found = units.check(df)   # percent columns in one unit and in range (C5, 13 Nov 2026): counted, nothing changed
        if found:
            written[name]['pct_check'] = found
            report['notes'].append(f'{name}: percent columns out of unit or range: ' + ', '.join(
                f"{c} ({v['out_of_range']} out of range{', looks like fractions' if v['looks_like_fractions'] else ''})"
                for c, v in found.items()))
    report['written'] = written
    put(client, f'clean/reports/{TARGET_DATE}.json', json.dumps(report, indent=2, default=str).encode(),
        'application/json')
    put(client, 'clean/latest.json',
        json.dumps({'date': TARGET_DATE, 'tables': written, 'report': f'clean/reports/{TARGET_DATE}.json'}).encode(),
        'application/json')

    for name, a in archive_report.items():
        print(f'  archive {name}: {a["records"]} records, {a["new_today"]} new')
    for name, w in written.items():
        print(f'  WRITE clean/current/{name}: {w["rows"]} rows')
    for table, t in report['tables'].items():
        print(f'  {table}: {t["input_rows"]} in -> {t["output_rows"]} out; '
              f'removed {sum(r["count"] for r in t["removed"].values())}; flagged {t["flagged"]}')
    print(f'  unmatched securities: {len(report["unmatched_securities"])}')
    checks = report['tables'].get('insider_trades', {}).get('data_checks')
    if checks:
        print(f'  insider holding check (market): {checks["holding"]["market"]}')
        print(f'  insider price check (market): {checks["price"]["market"]}; price layer {price_info}')
        print(f'  insider holding-only disclosures: {checks["holding_only"]["count"]} '
              f'(filed as {checks["holding_only"]["filed_as"]})')
    gov = report['tables'].get('insider_trades', {}).get('government_offers_for_sale')
    if gov:
        print(f'  government stake sales read as offers for sale (NSE and BSE rows counted apart): {gov["count"]}')
        for g in gov['examples']:
            print(f'    {g["company"]} ({g["exchange"]}, {g["trade_date_to"]}): {g["person"]}, {"value not usable" if g["value_cr"] is None else "Rs " + str(g["value_cr"]) + " Cr"}')
    if report.get('promoter_group_link'):
        print(f'  promoter-group link: {report["promoter_group_link"]}')
    for kind, r in report.get('issues', {}).items():
        print(f'  issues/{kind}: {r}')
    print(f'  trading window: {report.get("trading_window")}')
    for table, t in report['tables'].items():
        for reason, r in t.get('removed', {}).items():
            print(f'  removed {table}/{reason}: {r["count"]}')
        b = t.get('removal_breakdown')
        if b:
            print(f'  {table} copies: by exchange {b["by_exchange"]}; same filing ID {b["same_filing_id"]}, '
                  f'different filing ID {b["different_filing_id"]}, no filing ID {b["no_filing_id"]}')
            print(f'  {table} fields that differ between kept and removed copies: {b["differing_fields"]}')
    for n in report['notes']:
        print(f'  note: {n}')


if __name__ == '__main__':
    main()
