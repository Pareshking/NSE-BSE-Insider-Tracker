"""Insider filings under the rules of 1992 (before 15 May 2015), which neither exchange's insider feed holds: the list of them, from BSE's announcements feed.

    python scripts/bse_old_insider.py --from 2010-01-01 --to 2011-07-31

BSE published each as an announcement with a PDF, mostly a scan (docs/CLEAN_LAYER.md, "Insider filings of 2010 to 2015"). This saves the list only:
which company, when, and where the PDF is; one file a month under research/early/bse/insider_list/. A month is written when every day of it holds as
many rows as BSE counts for it, or not at all. Resumable. One call at a time, the client's usual pace, no browser: BSE's refusal stops the run.
"""
from __future__ import annotations

import argparse
import io
import re
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'scripts'))
from collectors.bse.client import Blocked, BSEClient, Failed, ymd  # noqa: E402

FIRST, LAST = date(2010, 1, 1), date(2015, 5, 31)
CATEGORY = 'Insider Trading / SAST'      # BSE's own; empty in the first months tried (Feb 2010 to Feb 2011), when all sat under 'Others'
WHOLE_UNTIL = date(2011, 7, 31)          # BSE was still moving to it: on 26 Mar 2010 it held 1 filing and 'Others' 175. Later: 2 in 9 days
WANTED = re.compile(r'insider\s+trading|\bSAST\b|substantial\s+acquisition', re.IGNORECASE)
PREFIX = 'research/early/bse/insider_list/'
PAGE = 50
COLS = {'NEWSID': 'news_id', 'SCRIP_CD': 'bse_code', 'SLONGNAME': 'company_now', 'NEWS_DT': 'published_at', 'NEWSSUB': 'subject', 'HEADLINE': 'headline',
        'CATEGORYNAME': 'category', 'SUBCATNAME': 'subcategory', 'ATTACHMENTNAME': 'attachment', 'PDFFLAG': 'pdf_flag'}


def page(bse, day: date, category: str, n: int) -> tuple[list[dict], int]:
    got = bse._payload('AnnSubCategoryGetData/w', {'pageno': n, 'strCat': category, 'strPrevDate': ymd(day), 'strScrip': '', 'strSearch': 'P',
                                                   'strToDate': ymd(day), 'strType': 'C', 'subcategory': '-1'}, 'announcements', None)
    if not isinstance(got, dict) or not isinstance(got.get('Table'), list):
        raise Failed(f'{day}: no row list ({str(got)[:80]})')
    count = (got.get('Table1') or [{}])[0].get('ROWCNT')
    if count is None:
        raise Failed(f'{day}: no count')
    return got['Table'], int(count)


def all_pages(bse, day: date, category: str) -> tuple[dict, int]:
    """The day's differing rows and BSE's count. A filing listed twice with another file status is two rows here, as in BSE's count (9 Dec 2010)."""
    rows, count = page(bse, day, category, 1)
    for n in range(2, (count + PAGE - 1) // PAGE + 1):
        rows = rows + page(bse, day, category, n)[0]
    return {repr(sorted(r.items())): r for r in rows}, count


def whole_day(bse, day: date, category: str) -> list[dict]:
    """Every filing of the day, or Failed when its rows are not as many as BSE counts. Filings of one second can swap places between two pages, so that
    one is given twice and another never (28 Apr 2011): the day is then also asked for by category, where the pages break elsewhere."""
    rows, count = all_pages(bse, day, category)
    if len(rows) < count and category == '-1':
        for name in sorted({CATEGORY, *(r['CATEGORYNAME'] for r in rows.values() if r.get('CATEGORYNAME'))}):
            rows.update(all_pages(bse, day, name)[0])
    if len(rows) != count:
        raise Failed(f'{day} {category}: {len(rows)} rows of {count}')
    return list({r['NEWSID']: r for r in rows.values()}.values())


def day_rows(bse, day: date) -> tuple[list[dict], str]:
    rows = whole_day(bse, day, CATEGORY) if day > WHOLE_UNTIL else []
    if rows:
        return rows, 'category'
    return [r for r in whole_day(bse, day, '-1') if r.get('CATEGORYNAME') == CATEGORY or WANTED.search(f'{r.get("NEWSSUB")} {r.get("HEADLINE")}')], 'all'


def finished(client, bucket: str, key: str, first: date) -> bool:
    """Saved already, and by today's rule: a month up to WHOLE_UNTIL that was taken by category is taken again, whole."""
    if not client.list_objects_v2(Bucket=bucket, Prefix=key, MaxKeys=1).get('KeyCount', 0):
        return False
    if first > WHOLE_UNTIL:
        return True
    body = client.get_object(Bucket=bucket, Key=key)['Body'].read()
    return not pd.read_parquet(io.BytesIO(body), columns=['found_by'])['found_by'].eq('category').any()


def month_of(bse, first: date, last: date) -> tuple[pd.DataFrame, dict]:
    out, how, d = [], {'category': 0, 'all': 0}, first
    while d <= last:
        rows, via = day_rows(bse, d)
        how[via] += bool(rows)
        out += [{**{new: r.get(old) for old, new in COLS.items()}, 'found_by': via} for r in rows]
        d += timedelta(days=1)
    df = pd.DataFrame(out, columns=[*COLS.values(), 'found_by']).astype('string')
    df['old_rules'] = df['subject'].str.contains(r'insider trading\) regulations,? 1992', case=False, regex=True).fillna(False)
    return df, how


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--from', dest='start', type=date.fromisoformat, default=FIRST)
    ap.add_argument('--to', dest='end', type=date.fromisoformat, default=LAST)
    ap.add_argument('--minutes', type=int, default=300, help='no month is begun after this long')
    a = ap.parse_args(argv)
    if a.start.day != 1 or not FIRST <= a.start <= a.end <= LAST:
        ap.error(f'whole months from {FIRST} to {LAST}')
    import r2_writer
    client, bucket = r2_writer.r2_client(), r2_writer.BUCKET
    bse, began, bad, first = BSEClient(allow_in_page=False), time.time(), 0, a.start
    while first <= a.end:
        nxt = (first + timedelta(days=32)).replace(day=1)
        key = f'{PREFIX}{first:%Y-%m}.parquet'
        if finished(client, bucket, key, first):
            print(f'  {first:%Y-%m}: already', flush=True)
        elif time.time() - began > a.minutes * 60:
            print(f'TIME UP before {first:%Y-%m}: run again to go on', flush=True)
            return 1 if bad else 0        # a planned stop is not a failure
        else:
            try:
                df, how = month_of(bse, first, nxt - timedelta(days=1))
                buf = io.BytesIO()
                df.to_parquet(buf, index=False, compression='zstd')
                client.put_object(Bucket=bucket, Key=key, Body=buf.getvalue())
                print(f'  {first:%Y-%m}: {len(df)} filings, {int(df["old_rules"].sum())} under the insider rules of 1992 at {df.loc[df["old_rules"], "bse_code"].nunique()} '
                      f'companies, no PDF {int(df["attachment"].fillna("").eq("").sum())}, days by {how}, pdf flags {df["pdf_flag"].value_counts().to_dict()}', flush=True)
            except Blocked as e:
                print(f'STOPPED: {e}', flush=True)
                return 1
            except Failed as e:
                bad += 1
                print(f'  {first:%Y-%m}: NOT written ({e})', flush=True)
        first = nxt
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
