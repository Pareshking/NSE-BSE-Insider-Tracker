"""What a test of signals back to 2016 could use, tried on a few days a year. Reads the exchanges, prints counts, saves
nothing and needs no storage credentials (owner, 26 Dec 2026: "run the price trial"; "why limit only to insiders").

Prices, three days a year: NSE's daily price file in the layout before UDiFF, BSE's, NSE's PR zip (is a market-cap file
in it?), NSE's index closes (which indices), and how many of that day's companies no longer trade.
Others, one window a year: SAST Reg 29 (5% holders), Reg 31 pledges, corporate actions, and shareholding patterns with
three of their XBRL files read (are the holders over 1% and the investor types there?).

One request at a time. A 401/403/429 ends that source for the run; a file that is absent is printed as absent.
"""
from __future__ import annotations

import argparse
import io
import sys
import time
import zipfile
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from collectors.nse_events import parsers  # noqa: E402
from collectors.nse_events.client import Blocked, NSEClient  # noqa: E402
from insiders_clean import index_close, market_cap, prices  # noqa: E402

UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/139.0 Safari/537.36'
ARCHIVE = 'https://nsearchives.nseindia.com/content'
FILES = {
    'NSE old': lambda d: '/'.join([ARCHIVE, 'historical/EQUITIES', f'{d:%Y}', f'{d:%b}'.upper(),
                                   'cm' + f'{d:%d%b%Y}'.upper() + 'bhav.csv.zip']),
    'NSE UDiFF': lambda d: f'{ARCHIVE}/cm/BhavCopy_NSE_CM_0_0_0_{d:%Y%m%d}_F_0000.csv.zip',
    'BSE old': lambda d: f'https://www.bseindia.com/download/BhavCopy/Equity/EQ_ISINCODE_{d:%d%m%y}.zip',
    'BSE UDiFF': lambda d: f'https://www.bseindia.com/download/BhavCopy/Equity/BhavCopy_BSE_CM_0_0_0_{d:%Y%m%d}_F_0000.CSV',
    'NSE PR zip': lambda d: f'https://archives.nseindia.com/archives/equities/bhavcopy/pr/PR{d:%d%m%y}.zip',
    'NSE indices': lambda d: f'{ARCHIVE}/indices/ind_close_all_{d:%d%m%Y}.csv',
}
SIZE_INDICES = ('Nifty 500', 'Nifty 100', 'Nifty Midcap 150', 'Nifty Smallcap 250', 'Nifty Microcap 250')
PAUSE = 1.0


def sample_days(year: int) -> list[date]:
    """The second Wednesday of February, July and November."""
    out = []
    for m in (2, 7, 11):
        d = date(year, m, 1)
        out.append(d + timedelta(days=(2 - d.weekday()) % 7 + 7))
    return out


def read_old(body: bytes) -> pd.DataFrame:
    """The price file before UDiFF (NSE or BSE), column names stripped and lower case, values as printed."""
    df = pd.read_csv(io.BytesIO(prices.csv_bytes(body)), dtype=str, keep_default_na=False)
    df.columns = [c.strip().lower() for c in df.columns]
    return df.loc[:, [c for c in df.columns if c and not c.startswith('unnamed')]]


def equity_isins(df: pd.DataFrame) -> set:
    """Company shares only: ISINs starting INE with security type 01 (positions 8-9)."""
    col = next((c for c in df.columns if c in ('isin', 'isin_code')), None)
    if col is None:
        return set()
    s = df[col].str.strip()
    return set(s[s.str.match(r'^INE\w{4}01\w{3}$')])


def issuers(isins) -> set:
    """The first seven characters name the company; a split or face-value change alters only what follows."""
    return {i[:7] for i in isins}


def describe(name: str, body: bytes, today: set) -> str:
    if name == 'NSE PR zip':
        with zipfile.ZipFile(io.BytesIO(body)) as z:
            kinds = sorted({market_cap.pr_kind(n) for n in z.namelist() if not n.endswith('/')})
        try:
            cap = market_cap.parse_mcap(body)
            return f'market cap for {int(cap["market_cap"].gt(0).sum())} of {len(cap)} lines; members {kinds}'
        except ValueError as e:
            return f'NO market cap ({str(e)[:60]}); members {kinds}'
    if name == 'NSE indices':
        ix = index_close.parse_index(body)
        have = {str(s).lower() for s in ix['symbol']}
        return (f'{len(ix)} indices; size indices present {[i for i in SIZE_INDICES if i.lower() in have]}'
                f'; names with 500: {[s for s in ix["symbol"] if "500" in s][:3]}')
    df = prices.parse_udiff(body) if 'UDiFF' in name else read_old(body)
    ids = equity_isins(df)
    gone = len(issuers(ids) - issuers(today)) if today else None
    return f'{len(df)} lines, {len(ids)} company shares, {gone} of those companies not trading now; columns {list(df.columns)}'


def get(session, url):
    r = session.get(url, timeout=45)
    if r.status_code in (401, 403, 429):
        raise Blocked(f'HTTP {r.status_code}')
    page = 'html' in (r.headers.get('Content-Type') or '').lower() or r.content.lstrip()[:1] == b'<'
    return None if r.status_code != 200 or not r.content or page else r.content


def try_day(session, name, day, stopped):
    """(day found, body): the day or one of the next three (a holiday has no file)."""
    for i in range(4):
        d = day + timedelta(days=i)
        if d.weekday() > 4:
            continue
        time.sleep(PAUSE)
        try:
            body = get(session, FILES[name](d))
        except Blocked as e:
            stopped[name] = str(e)
            return None, None
        except requests.RequestException as e:
            print(f'  {name} {d}: {type(e).__name__}', flush=True)
            continue
        if body is not None:
            return d, body
    return None, None


def run_prices(years):
    s = requests.Session()
    s.headers.update({'User-Agent': UA, 'Accept': '*/*'})
    stopped, today = {}, set()
    for name in ('NSE UDiFF', 'BSE UDiFF'):
        d, body = try_day(s, name, date.today() - timedelta(days=5), stopped)
        if body is not None:
            today |= equity_isins(prices.parse_udiff(body))
            print(f'now: {name} {d}, {len(today)} company shares so far', flush=True)
    for y in years:
        for day in sample_days(y):
            for name in FILES:
                if name in stopped or ('UDiFF' in name and y < 2024):
                    continue
                d, body = try_day(s, name, day, stopped)
                if name in stopped:
                    print(f'  {name}: STOPPED {stopped[name]}', flush=True)
                    continue
                try:
                    print(f'  {name} {d or day}: ' + ('absent' if body is None else describe(name, body, today)), flush=True)
                except Exception as e:  # noqa: BLE001 -- a layout not known is the finding, not a failure
                    print(f'  {name} {d}: not read ({type(e).__name__}: {str(e)[:120]})', flush=True)


def run_others(years, nse=None):
    nse = nse or NSEClient()
    for y in years:
        for label, call, a, b in (
                ('SAST Reg 29 (Feb)', nse.sast_reg29, date(y, 2, 1), date(y, 2, 28)),
                ('SAST Reg 31 pledges (Feb)', nse.encumbrances, date(y, 2, 1), date(y, 2, 28)),
                ('corporate actions (Aug)', nse.corporate_actions, date(y, 8, 1), date(y, 8, 31)),
                ('shareholding patterns (Jul)', nse.shareholding_filings, date(y, 7, 1), date(y, 7, 31))):
            try:
                rows = call(a, b) or []
                companies = len({r.get('symbol') for r in rows})
                line = f'{len(rows)} rows, {companies} companies'
                if label.startswith('SAST Reg 29') and rows:
                    p = parsers.parse_sast(rows)
                    line += f'; promoters {p["is_promoter"].astype("string").value_counts().to_dict()}; ' \
                            f'with stake after {int(p["post_stake_pct"].notna().sum())}'
                elif label.startswith('corporate') and rows:
                    text = pd.Series([str(r.get('subject') or '') for r in rows]).str.lower()
                    line += f'; splits {int(text.str.contains("split|sub-division").sum())}, bonus {int(text.str.contains("bonus").sum())}'
                print(f'  {label} {y}: {line}', flush=True)
                if y == years[0] and rows:
                    print(f'    fields {sorted({k for r in rows[:50] for k in r})}', flush=True)
                if label.startswith('shareholding') and rows:
                    holders(nse, rows, y)
            except Blocked as e:
                print(f'  STOPPED at {label} {y}: {e}', flush=True)
                return
            except Exception as e:  # noqa: BLE001 -- printed, the next window goes on
                print(f'  {label} {y}: not read ({type(e).__name__}: {str(e)[:120]})', flush=True)


def holders(nse, rows, y):
    lst = parsers.parse_shareholding_listing(rows)
    ok = lst[lst['xbrl_url'].astype('string').str.lower().str.endswith('.xml', na=False)]
    print(f'    XBRL link on {len(ok)} of {len(lst)}', flush=True)
    for _, r in ok.iloc[[0, len(ok) // 2, len(ok) - 1]].iterrows() if len(ok) >= 3 else ():
        try:
            xml = nse.xbrl(r['xbrl_url'])
            named, check = parsers.parse_shp_public_holders(xml)
            c = parsers.parse_shp_categories(xml)
            print(f'    {r["symbol"]}: {len(named)} public holders named, {check["check"]}; '
                  f'types {c.get("categories_check")}, mf {c.get("mf_pct")}, fpi {c.get("fpi_pct")}', flush=True)
        except Blocked:
            raise
        except Exception as e:  # noqa: BLE001
            print(f'    {r["symbol"]}: XBRL not read ({type(e).__name__}: {str(e)[:120]})', flush=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--years', default='2016-2024', help='FROM-TO')
    a = ap.parse_args(argv)
    lo, _, hi = a.years.partition('-')
    years = list(range(int(lo), int(hi or lo) + 1))
    print('PRICES', flush=True)
    run_prices(years)
    print('OTHERS', flush=True)
    run_others(years)
    return 0


if __name__ == '__main__':
    sys.exit(main())
