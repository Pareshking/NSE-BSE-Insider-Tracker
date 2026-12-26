"""Reads the PDFs of the insider filings listed by scripts/bse_old_insider.py (insiders_clean/old_insider_form.py says how, and what is not kept).

    python scripts/bse_old_read.py --from 2010-01-01 --to 2011-07-31

One file for each third of a month under research/early/bse/insider_read/, a row for every listed filing: read, or not read with the reason, and a row
for each trade of those read. A third is written whole or not at all. Resumable; months not listed yet are named and passed over. One download at a
time while the pages already here are read. The PDFs are not kept: they carry PANs and addresses, and stay on BSE's site.
"""
from __future__ import annotations

import argparse
import io
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import quote

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'scripts'))
from bse_old_insider import FIRST, LAST, PREFIX as LISTS  # noqa: E402
from collectors.bse.client import Blocked, BSEClient, Failed, Missing  # noqa: E402
from insiders_clean import old_insider_form as form  # noqa: E402

PREFIX = 'research/early/bse/insider_read/'
FILES = 'https://www.bseindia.com/xml-data/corpfiling/CorpAttachment/'
PACE = (1.5, 2.5)
AHEAD = 24                          # PDFs held while they wait to be read
KEEP = ['news_id', 'bse_code', 'published_at', 'subject']


def rows_of(f: dict, got: dict) -> list[dict]:
    base = {**{k: f[k] for k in KEEP}, 'status': got['status'], 'reason': got['reason'], 'pages': got['pages'], 'reader': form.VERSION}
    return [{**base, **t} for t in got['trades']] or [base]


def not_read(why: str) -> dict:
    return {'status': 'not read', 'reason': why, 'pages': 0, 'trades': []}


def read_part(bse, pool, filings: pd.DataFrame) -> pd.DataFrame:
    out, waiting = [], []

    def settle(down_to: int):
        while len(waiting) > down_to:
            f, job = waiting.pop(0)
            out.extend(rows_of(f, job.result(timeout=1800)))

    for f in filings.to_dict('records'):
        if not isinstance(f['attachment'], str) or not f['attachment'].strip():
            out.extend(rows_of(f, not_read('no PDF')))
            continue
        d = pd.Timestamp(f['published_at'])
        try:
            pdf = bse.fetch_url(f'{FILES}{d.year}/{d.month}/{quote(f["attachment"])}', {}, 'insider_pdf', file=True)
        except Missing:
            out.extend(rows_of(f, not_read('PDF not found')))
            continue
        waiting.append((f, pool.submit(form.read, pdf)))
        settle(AHEAD)
    settle(0)
    df = pd.DataFrame(out)
    if df['news_id'].nunique() != len(filings):
        raise Failed(f'{df["news_id"].nunique()} filings of {len(filings)}')
    return df


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--from', dest='start', type=date.fromisoformat, default=FIRST)
    ap.add_argument('--to', dest='end', type=date.fromisoformat, default=LAST)
    ap.add_argument('--minutes', type=int, default=270, help='no part is begun after this long')
    a = ap.parse_args(argv)
    if a.start.day != 1 or not FIRST <= a.start <= a.end <= LAST:
        ap.error(f'whole months from {FIRST} to {LAST}')
    import r2_writer
    client, bucket = r2_writer.r2_client(), r2_writer.BUCKET

    def has(key):
        return client.list_objects_v2(Bucket=bucket, Prefix=key, MaxKeys=1).get('KeyCount', 0)

    def finished(key):
        """Saved, and by today's reader: what an older one read is read again."""
        return has(key) and pd.read_parquet(io.BytesIO(client.get_object(Bucket=bucket, Key=key)['Body'].read()), columns=['reader'])['reader'].eq(form.VERSION).all()

    bse, began, bad, first = BSEClient(allow_in_page=False, pace=PACE), time.time(), 0, a.start
    with ProcessPoolExecutor() as pool:
        while first <= a.end:
            src = f'{LISTS}{first:%Y-%m}.parquet'
            if not has(src):
                bad += 1
                print(f'  {first:%Y-%m}: not listed yet', flush=True)
                first = (first + timedelta(days=32)).replace(day=1)
                continue
            df = pd.read_parquet(io.BytesIO(client.get_object(Bucket=bucket, Key=src)['Body'].read()))
            df = df[df['old_rules']].drop_duplicates('news_id')
            third = ((pd.to_datetime(df['published_at'], format='ISO8601').dt.day - 1) // 10).clip(upper=2)
            for n in range(3):
                key, part = f'{PREFIX}{first:%Y-%m}-{n + 1}.parquet', df[third == n]
                if part.empty or finished(key):
                    continue
                if time.time() - began > a.minutes * 60:
                    print(f'TIME UP before {first:%Y-%m}-{n + 1}: run again to go on', flush=True)
                    return 1 if bad else 0        # a planned stop is not a failure
                try:
                    got = read_part(bse, pool, part)
                except Blocked as e:
                    print(f'STOPPED: {e}', flush=True)
                    return 1
                except Failed as e:
                    bad += 1
                    print(f'  {first:%Y-%m}-{n + 1}: NOT written ({e})', flush=True)
                    continue
                buf = io.BytesIO()
                got.to_parquet(buf, index=False, compression='zstd')
                client.put_object(Bucket=bucket, Key=key, Body=buf.getvalue())
                one = got.drop_duplicates('news_id')
                ok = got[got['status'] == 'read']
                kinds = (ok['side'] + ' ' + ok['mode']).value_counts().to_dict() if len(ok) else {}
                print(f'  {first:%Y-%m}-{n + 1}: {len(part)} filings, {int((one["status"] == "read").sum())} read, {len(ok)} trades {kinds}, '
                      f'not read {dict(Counter(one.loc[one["status"] != "read", "reason"]))}, {(time.time() - began) / 60:.0f} min', flush=True)
            first = (first + timedelta(days=32)).replace(day=1)
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
