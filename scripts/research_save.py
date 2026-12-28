"""The long history for testing signals and, once tested, for the site: prices, index closes, splits and bonuses from 2016.

    python scripts/research_save.py --what nse      # NSE prices, index closes, corporate actions
    python scripts/research_save.py --what bse      # BSE prices
    python scripts/research_save.py --what bse-actions   # BSE's corporate actions, for the years a company was on BSE alone
    python scripts/research_save.py --what nse-early    # NSE, 2010-2015, under research/early/ so that no test from 2016 reads it

Writes only under research/ (docs/CLEAN_LAYER.md, Backfill), one file per month, company shares only, prices as printed on
the day. The exchange's own file is not kept: it stays at its address (owner, 26 Dec 2026: "keeping only the cleaned
prices"). Resumable: a month whose file is there is skipped. A day with no file is a holiday, counted; a day that failed is
named, and its month is not written, so the next run asks again. Stops on a 401/403/429. Prices from 1 January 2025 are
already in prices/daily/.
"""
from __future__ import annotations

import argparse
import io
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'scripts'))
from collectors.nse_events import parsers  # noqa: E402
from collectors.nse_events.client import Blocked, NSEClient  # noqa: E402
from insiders_clean import index_close, prices  # noqa: E402
from long_history_trial import FILES, UA  # noqa: E402

START, END = date(2016, 1, 1), date(2024, 12, 31)
UDIFF_FROM = date(2024, 7, 8)   # the old files end that week; the other layout is asked where one is absent
# Weekend sessions NSE held (Muhurat, Budget, disaster-recovery days); a day listed here with no file is counted absent.
WEEKEND = [date(2016, 10, 30), date(2019, 10, 27), date(2020, 2, 1), date(2020, 11, 14), date(2023, 11, 12),
           date(2024, 1, 20), date(2024, 3, 2), date(2024, 5, 18)]
SHARES = r'^IN[E9]\w{4}01\w{3}$'     # company shares: not funds, bonds, warrants or rights entitlements
EARLY = (date(2010, 1, 1), date(2015, 12, 31))
# Every Saturday of those years is asked (NSE held several sessions on one) and the one Sunday Muhurat session
EARLY_SUNDAYS = [date(2013, 11, 3)]
NO_ISIN_UNTIL = date(2011, 12, 31)   # NSE's file had no ISIN in Feb 2011 and had one in Jul 2011
COMPANY_SERIES = ('EQ', 'BE', 'BZ', 'BL', 'SM', 'ST')   # where there is no ISIN: company shares and exchange-traded funds alike
PRICE_COLS = ['date', 'exchange', 'isin', 'symbol', 'series', 'open', 'high', 'low', 'close', 'prev_close', 'volume', 'value']
PAUSE = 0.5


def key(kind: str, month: str) -> str:
    return f'research/{"early/" if month < f"{START:%Y-%m}" else ""}{kind}/{month}.parquet'


def exists(client, bucket, k) -> bool:
    return client.list_objects_v2(Bucket=bucket, Prefix=k, MaxKeys=1).get('KeyCount', 0) > 0


def fresh(client, bucket, k, days=7) -> bool:
    """Saved in the last `days`: a rerun for one missing month must not ask NSE's API again for what it gave an hour ago."""
    got = client.list_objects_v2(Bucket=bucket, Prefix=k, MaxKeys=1).get('Contents') or []
    return bool(got) and datetime.now(timezone.utc) - got[0]['LastModified'] < timedelta(days=days)


def put(client, bucket, k, df):
    buf = io.BytesIO()
    df.to_parquet(buf, index=False, compression='zstd')
    client.put_object(Bucket=bucket, Key=k, Body=buf.getvalue())
    return buf.tell()


def fetch(session, url, sleep=time.sleep):
    """The body, or None where the exchange says there is no file (404, or BSE's web page with status 200). Any other
    answer is tried three times and then raised: a server error is never read as a holiday."""
    last = None
    for i in range(3):
        sleep(PAUSE * (1 + 6 * i))
        try:
            r = session.get(url, timeout=45)
        except requests.RequestException as e:
            last = e
            continue
        if r.status_code in (401, 403, 429):
            raise Blocked(f'HTTP {r.status_code} for {url}')
        if r.status_code == 404:
            return None
        if r.status_code == 200 and r.content:
            page = 'html' in (r.headers.get('Content-Type') or '').lower() or r.content.lstrip()[:1] == b'<'
            return None if page else r.content
        last = RuntimeError(f'HTTP {r.status_code}, {len(r.content)} bytes')
    raise last


def price_day(session, exchange: str, d: date, sleep=time.sleep) -> pd.DataFrame | None:
    order = ('UDiFF', 'old') if d >= UDIFF_FROM else ('old', 'UDiFF') if d.year == 2024 else ('old',)
    for layout in order:
        body = fetch(session, FILES[f'{exchange} {layout}'](d), sleep)
        if body is None:
            continue
        df = prices.parse_udiff(body, exchange) if layout == 'UDiFF' else prices.parse_old_bhav(body, exchange, d, no_isin=d <= NO_ISIN_UNTIL)
        for x in df.attrs.get('broken_lines', []):
            print(f'  {exchange} {d}: broken line in the exchange\'s file, left out: {x[:200]}', flush=True)
        blank = d <= NO_ISIN_UNTIL and df['isin'].eq('').all()
        df = df[df['series'].isin(COMPANY_SERIES)] if blank else df[df['isin'].str.match(SHARES)]
        df = df[df['date'] == pd.Timestamp(d)]
        if df.empty:
            raise ValueError('a file with no company share of that day')
        return df[PRICE_COLS].reset_index(drop=True)
    return None


def index_day(session, d: date, sleep=time.sleep) -> pd.DataFrame | None:
    body = fetch(session, FILES['NSE indices'](d), sleep)
    if body is None:
        return None
    df = index_close.parse_index(body)
    df = df[df['date'] == pd.Timestamp(d)]
    if df.empty:
        raise ValueError('a file with no index of that day')
    return df


def month_days(start: date, end: date) -> dict:
    out: dict = {}
    d = start
    while d <= end:
        if d.weekday() < 5 or d in WEEKEND or (d < START and (d.weekday() == 5 or d in EARLY_SUNDAYS)):
            out.setdefault(f'{d:%Y-%m}', []).append(d)
        d += timedelta(days=1)
    return out


def save_months(client, bucket, kind, day_fn, start, end, log=print) -> dict:
    t = {'months': 0, 'already': 0, 'days': 0, 'no_file': 0, 'rows': 0, 'bytes': 0, 'failed_days': []}
    for month, days in month_days(start, end).items():
        k = key(kind, month)
        if exists(client, bucket, k):
            t['already'] += 1
            continue
        frames, failed = [], []
        for d in days:
            try:
                df = day_fn(d)
            except Blocked:
                raise
            except Exception as e:  # noqa: BLE001 -- named; its month waits for the next run
                failed.append(f'{d}: {type(e).__name__}: {str(e)[:100]}')
                continue
            if df is None:
                t['no_file'] += 1
            else:
                t['days'] += 1
                frames.append(df)
        t['failed_days'] += failed
        if failed or not frames:
            log(f'  {kind} {month}: NOT written ({len(frames)} days, failed {failed})', flush=True)
            continue
        df = pd.concat(frames, ignore_index=True)
        t['bytes'] += put(client, bucket, k, df)
        t['rows'] += len(df)
        t['months'] += 1
        log(f'  {kind} {month}: {len(frames)} sessions, {len(df)} rows', flush=True)
    log(f'{kind}: {t}', flush=True)
    return t


def save_actions(client, bucket, start, end, nse=None, log=print) -> int:
    """Every corporate action by ex-date, both NSE boards, a quarter a call."""
    nse, n = nse or NSEClient(), 0
    for y in range(start.year, end.year + 1):
        k = f'research/{"early/" if y < START.year else ""}nse/actions/{y}.parquet'
        if exists(client, bucket, k) and (y < date.today().year or fresh(client, bucket, k)):
            continue
        frames = []
        for q in range(4):
            a = date(y, 3 * q + 1, 1)
            b = min(date(y + (q == 3), (3 * q + 4) if q < 3 else 1, 1) - timedelta(days=1), end)
            if a > end:
                break
            for index in ('equities', 'sme'):
                df, _ = parsers.parse_corporate_actions(nse.corporate_actions(a, b, index=index), keep_all=True)
                frames.append(df)
        df = pd.concat([f for f in frames if len(f)], ignore_index=True).drop_duplicates('event_id', keep='last')
        put(client, bucket, k, df)
        n += len(df)
        log(f'  actions {y}: {len(df)} rows, {df["purpose"].value_counts().to_dict()}', flush=True)
    return n


def save_bse_actions(client, bucket, start: date, end: date, bse=None, log=print) -> int:
    """Every corporate action BSE lists, by ex-date, a month a call, one file a year. NSE's list has nothing for the years a
    company was on BSE alone: 28 Dec 2026, some 450 one-day falls of 40% and more were left in the ten-year prices, Avantel's
    split and bonus of 2023 and Waaree Renewable's split of 2024 among them. A year is written only when every month answered."""
    from collectors.bse.client import BSEClient
    from collectors.bse.parsers import parse_actions
    bse, n = bse or BSEClient(allow_in_page=False, pace=(1.5, 2.5)), 0
    for y in range(start.year, end.year + 1):
        k = f'research/bse/actions/{y}.parquet'
        if exists(client, bucket, k) and (y < date.today().year or fresh(client, bucket, k)):
            continue
        frames, got = [], []
        for m in range(1, 13):
            a = date(y, m, 1)
            if a > end:
                break
            b = min(date(y + m // 12, m % 12 + 1, 1) - timedelta(days=1), end)
            rows = bse.actions(a, b)
            got.append(len(rows))
            frames.append(parse_actions(rows, keep_all=True)[0])
        df = pd.concat([f for f in frames if len(f)], ignore_index=True).drop_duplicates('event_id', keep='last')
        put(client, bucket, k, df)
        n += len(df)
        log(f'  BSE actions {y}: {len(df)} rows, listed by month {got}, {df["purpose"].value_counts().to_dict()}', flush=True)
    return n


def save_issues(client, bucket, start: date, end: date, nse=None, log=print) -> int:
    """NSE's own lists of preferential issues, rights and QIPs, both stages, half a year at a time (no XBRL: a list row has the category, amount, offer
    price and shares). One file a list; a list is written only when every window answered."""
    from collectors.nse_events.client import NSEClient
    from insiders_clean import issues
    nse = nse or NSEClient()
    for kind in issues.KINDS:
        for stage in ('in_principle', 'listing'):
            parts, a = [], start
            while a <= end:
                b = min(end, (a + timedelta(days=183)).replace(day=1) - timedelta(days=1))
                j = nse.get(nse.further_issues_url(kind, stage, a, b))
                rows = j.get('data', []) if isinstance(j, dict) else j
                parts.append(issues.filing_rows(kind, stage, rows))
                log(f'  {kind} {stage} {a} to {b}: {len(rows)} listed')
                a = b + timedelta(days=1)
            d = pd.concat([x for x in parts if len(x)], ignore_index=True).drop_duplicates('event_id') if any(map(len, parts)) else pd.DataFrame()
            if len(d):
                put(client, bucket, f'research/nse/issues/{kind}-{stage}.parquet', d)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--what', choices=('nse', 'bse', 'bse-actions', 'nse-early', 'nse-issues'), required=True)
    ap.add_argument('--from', dest='start', type=date.fromisoformat)
    ap.add_argument('--to', dest='end', type=date.fromisoformat)
    a = ap.parse_args(argv)
    early = a.what == 'nse-early'
    lo, hi = EARLY if early else (START, END)
    a.start, a.end, a.what = a.start or lo, a.end or hi, 'nse' if early else a.what
    if not (lo <= a.start <= a.end <= (hi if early else date.max)):
        ap.error(f'{lo} to {hi} only')
    import r2_writer
    client, bucket = r2_writer.r2_client(), r2_writer.BUCKET
    if a.what == 'nse-issues':
        try:
            return save_issues(client, bucket, date(2022, 12, 1), date(2025, 9, 30))      # nothing before Dec 2022 (asked from 2016, 27 Dec 2026)
        except Blocked as e:
            print(f'STOPPED: {e}')
            return 1
    if a.what == 'bse-actions':
        from collectors.bse.client import Blocked as Refused
        try:
            return 0 if save_bse_actions(client, bucket, START, date.today()) >= 0 else 1
        except Refused as e:
            print(f'STOPPED: {e}')
            return 1
    s = requests.Session()
    s.headers.update({'User-Agent': UA, 'Accept': '*/*'})
    bad = 0
    try:
        if a.what == 'nse':
            save_actions(client, bucket, a.start, a.end if early else date.today())
            bad += len(save_months(client, bucket, 'nse/indices', lambda d: index_day(s, d), a.start, a.end)['failed_days'])
        ex = a.what.upper()
        bad += len(save_months(client, bucket, f'{a.what}/prices', lambda d: price_day(s, ex, d), a.start, a.end)['failed_days'])
    except Blocked as e:
        print(f'STOPPED: {e}')
        return 1
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
