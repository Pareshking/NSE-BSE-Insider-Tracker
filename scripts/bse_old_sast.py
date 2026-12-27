"""BSE's own table of takeover-code (SAST) disclosures, 2010 to 7 Oct 2025, as BSE gives it: no PDF is read.

    python scripts/bse_old_sast.py --from 2010-01-01 --to 2015-12-31

One file a month (by first acquisition date) under research/early/bse/sast/, every column as sent. Asked by the nightly's own tilings
(collectors/bse/events.py sast_window), because BSE answers some windows [] although they hold rows. Resumable; a month is written whole or not at all;
a month with no row is named, not saved. The first refusal stops the run.
"""
from __future__ import annotations

import argparse
import io
import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'scripts'))
from collectors.bse.client import Blocked, BSEClient, Failed  # noqa: E402
from collectors.bse.events import sast_window  # noqa: E402

PREFIX = 'research/early/bse/sast/'
FIRST, LAST = date(2010, 1, 1), date(2025, 9, 30)      # the live tables begin in October 2025
PACE = (1.5, 2.5)


def month_of(bse, first: date) -> pd.DataFrame:
    end = (first + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    df = pd.DataFrame(sast_window(bse, first, end, {}))
    return df.astype('string') if len(df) else df


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--from', dest='start', type=date.fromisoformat, default=FIRST)
    ap.add_argument('--to', dest='end', type=date.fromisoformat, default=date(2015, 12, 31))
    a = ap.parse_args(argv)
    if a.start.day != 1 or not FIRST <= a.start <= a.end <= LAST:
        ap.error(f'whole months from {FIRST} to {LAST}')
    import r2_writer
    client, bucket = r2_writer.r2_client(), r2_writer.BUCKET
    bse, first, bad, total = BSEClient(allow_in_page=False, pace=PACE), a.start, 0, 0
    while first <= a.end:
        key, nxt = f'{PREFIX}{first:%Y-%m}.parquet', (first + timedelta(days=32)).replace(day=1)
        if not client.list_objects_v2(Bucket=bucket, Prefix=key, MaxKeys=1).get('KeyCount', 0):
            try:
                df = month_of(bse, first)
            except Blocked as e:
                print(f'STOPPED: {e}', flush=True)
                return 1
            except Failed as e:
                df = None
                print(f'  {first:%Y-%m}: NOT written ({e})', flush=True)
            if df is None or df.empty:
                bad += 1
                if df is not None:
                    print(f'  {first:%Y-%m}: NOT written (no row)', flush=True)
            else:
                buf = io.BytesIO()
                df.to_parquet(buf, index=False, compression='zstd')
                client.put_object(Bucket=bucket, Key=key, Body=buf.getvalue())
                total += len(df)
                print(f'  {first:%Y-%m}: {len(df)} rows, {df["scrip_code"].nunique()} companies, '
                      f'{df["Acq_Sale"].str.strip().value_counts().to_dict()}', flush=True)
        first = nxt
    print(f'saved {total} rows, {bad} months not written', flush=True)
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
