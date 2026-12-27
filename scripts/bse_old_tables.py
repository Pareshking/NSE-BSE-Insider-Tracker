"""BSE's own tables of old disclosures, as BSE gives them: no PDF is read.

    python scripts/bse_old_tables.py --what insider92 --from 2009-04-01 --to 2015-12-31    insider trades under the 1992 rules
    python scripts/bse_old_tables.py --what insider15 --from 2015-05-01 --to 2015-12-31    the same under the 2015 rules
    python scripts/bse_old_tables.py --what sast --from 2010-01-01 --to 2015-12-31         takeover-code disclosures

One file a month under research/early/bse/{what}/, every column as sent. insider92 is the table behind BSE's page "Insider Trading 1992"
(www.bseindia.com/corporates/insider-trading); it goes by the day BSE published. Each month is asked whole and in two halves, and the three must agree.
sast goes by first acquisition date, over the nightly's own tilings, because BSE answers some windows [] although they hold rows. Resumable; a month is
written whole or not at all, and one with no row is named, not saved. The first refusal stops the run.
"""
from __future__ import annotations

import argparse
import io
import sys
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'scripts'))
from collectors.bse.client import Blocked, BSEClient, Failed, ymd  # noqa: E402
from collectors.bse.events import sast_window  # noqa: E402

PREFIX = 'research/early/bse/'
FIRST, LAST = date(2009, 1, 1), date(2025, 9, 30)      # the live tables begin in October 2025
PACE = (1.5, 2.5)
PAN = r'\b[A-Za-z]{5}\d{4}[A-Za-z]\b'
CUT = 1024                          # bytes of BSE's insider file when it is cut inside its header


def insider92(bse, a: date, b: date) -> list[dict]:
    """Only rows published in [a, b]: a few of April 2009 without a clause come with other windows' answers as well."""
    got = bse._json('GetCorpAction_InsiderTrading_ng/w', {'SCRIP_CD': '', 'fromDt': ymd(a), 'Todt': ymd(b), 'FlagDur': '', 'FLD_TYPEFILTER': ''},
                    'insider_1992', {'from': a.isoformat(), 'to': b.isoformat()})
    return [r for r in got if a.isoformat() <= str(r['BroadcastDTtm'])[:10] <= b.isoformat()]


def insider15(bse, a: date, b: date) -> list[dict]:
    """BSE answers some days with nothing, or with a file cut inside its header, which looks like a day without filings (5 and 8 Oct 2015).
    None is believed only when BSE's own search of the same days says none; otherwise Failed."""
    q = {'scripCode': '', 'Regulation': '', 'fromDT': ymd(a), 'ToDate': ymd(b), 'Isdefault': '2'}
    span = {'from': a.isoformat(), 'to': b.isoformat()}
    body = bse.get('Corp_Regulation_DownloadCSV_ng/w', q, 'insider_csv', span)
    got = [] if len(body) <= CUT else pd.read_csv(io.BytesIO(body), dtype=str, index_col=False, keep_default_na=False).to_dict('records')
    if not got:
        said = bse._payload('getCorp_Regulation_ng/w', q, 'insider_search', span)
        if not isinstance(said, dict) or said.get('Table') != []:
            raise Failed(f'{a} to {b}: BSE gives no file and does not say there is none')
    return got


def insider15_month(bse, a: date, b: date) -> list[dict]:
    """The month; if BSE cannot give it at once, day by day, every row then naming the days BSE did not give (`days_missing`)."""
    try:
        return [{**r, 'days_missing': ''} for r in in_halves(insider15, bse, a, b)]
    except Failed as e:
        print(f'  {a:%Y-%m}: day by day ({e})', flush=True)
    out, lost = [], []
    for k in range((b - a).days + 1):
        d = a + timedelta(days=k)
        for _ in range(3):
            try:
                out += insider15(bse, d, d)
                break
            except Failed:
                pass
        else:
            lost.append(d.isoformat())
    print(f'  {a:%Y-%m}: days BSE does not give: {lost or "none"}', flush=True)
    return [{**r, 'days_missing': ','.join(lost)} for r in out]


def rows(found: list[dict]) -> Counter:
    """Without Modified_date: BSE gives the same row another one when asked over another window (Mar 2012), so it is not to be relied on."""
    return Counter(str([(k, v) for k, v in r.items() if k != 'Modified_date']) for r in found)


def in_halves(ask, bse, a: date, b: date) -> list[dict]:
    """The month's rows, if its two halves hold the same ones: an answer cut short is not taken."""
    mid = a + timedelta(days=14)
    whole, halves = ask(bse, a, b), ask(bse, a, mid) + ask(bse, mid + timedelta(days=1), b)
    if rows(whole) != rows(halves):
        raise Failed(f'{len(whole)} rows in the month, {len(halves)} in its two halves')
    return whole


WHAT = {'insider92': lambda bse, a, b: in_halves(insider92, bse, a, b), 'insider15': insider15_month,
        'sast': lambda bse, a, b: sast_window(bse, a, b, {})}


def month_of(bse, what: str, first: date) -> pd.DataFrame:
    end = (first + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    df = pd.DataFrame(WHAT[what](bse, first, end))
    # a tax number typed into a free field is not kept
    return df.astype('string').replace(PAN, 'XXXXXXXXXX', regex=True) if len(df) else df


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--what', choices=list(WHAT), required=True)
    ap.add_argument('--from', dest='start', type=date.fromisoformat, required=True)
    ap.add_argument('--to', dest='end', type=date.fromisoformat, required=True)
    a = ap.parse_args(argv)
    if a.start.day != 1 or not FIRST <= a.start <= a.end <= LAST:
        ap.error(f'whole months from {FIRST} to {LAST}')
    import r2_writer
    client, bucket = r2_writer.r2_client(), r2_writer.BUCKET
    bse, first, bad, total = BSEClient(allow_in_page=False, pace=PACE), a.start, 0, 0
    while first <= a.end:
        key, nxt = f'{PREFIX}{a.what}/{first:%Y-%m}.parquet', (first + timedelta(days=32)).replace(day=1)
        if not client.list_objects_v2(Bucket=bucket, Prefix=key, MaxKeys=1).get('KeyCount', 0):
            try:
                df, why = month_of(bse, a.what, first), 'no row'
            except Blocked as e:
                print(f'STOPPED: {e}', flush=True)
                return 1
            except Failed as e:
                df, why = pd.DataFrame(), str(e)
            if df.empty:
                bad += 1
                print(f'  {first:%Y-%m}: NOT written ({why})', flush=True)
            else:
                buf = io.BytesIO()
                df.to_parquet(buf, index=False, compression='zstd')
                client.put_object(Bucket=bucket, Key=key, Body=buf.getvalue())
                total += len(df)
                side = next((c for c in ('Buy_Sell', 'Acq_Sale') if c in df), None)
                print(f'  {first:%Y-%m}: {len(df)} rows, {df.iloc[:, 0].nunique()} companies'
                      + (f', {df[side].str.strip().value_counts().to_dict()}' if side else ''), flush=True)
        first = nxt
    print(f'saved {total} rows, {bad} months not written', flush=True)
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
