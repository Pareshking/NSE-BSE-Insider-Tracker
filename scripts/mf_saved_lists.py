"""The month's portfolio file addresses of the fund houses whose page refuses GitHub's runners (28 Dec 2026).

    python scripts/mf_saved_lists.py 2026-12        # on a machine the pages answer (a cloud session); then commit the file

Writes collectors/mf_portfolios/saved_lists.json, which the fund portfolio run reads (`houses._saved`): only addresses the
house's own page gives, never a guessed one. A month a page has no file for is left out and named. WhiteOak's page draws its list
from a JSON call; Bajaj's draws one month's links for each pick of its year and month lists, read in the installed browser.

Edelweiss's file server refuses the runners too, so its file is downloaded here, into collectors/mf_portfolios/saved_files (ignored by
git). Hand it to one run: commit it on a branch with `git add -f`, start "Mutual fund portfolios" on that branch (houses edelweiss, the
month, refetch), then take the commit off the branch. It never goes to main.
"""
from __future__ import annotations

import calendar
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from collectors.mf_portfolios import apis2, find  # noqa: E402

LISTS = ROOT / 'collectors' / 'mf_portfolios' / 'saved_lists.json'
BAJAJ = """
const { chromium } = require('playwright');
(async () => {
  const [year, month] = process.argv.slice(-2);
  const b = await chromium.launch(); const p = await b.newPage();
  const r = await p.goto('https://www.bajajamc.com/downloads', {waitUntil: 'domcontentloaded', timeout: 60000});
  if (r.status() !== 200) { console.error('HTTP ' + r.status()); process.exit(1); }
  await p.waitForTimeout(6000);
  await p.locator("a:text-is('Portfolio')").first().click();
  await p.waitForTimeout(2500);
  const s = p.locator('select');       // the 28th and 29th lists: financial year and month of the monthly portfolio
  await s.nth(27).selectOption({label: year}); await p.waitForTimeout(1500);
  await s.nth(28).selectOption({label: month}); await p.waitForTimeout(4000);
  for (const h of await p.$$eval('a[href]', a => a.map(x => x.href))) console.log(h);
  await b.close();
})();
"""


def whiteoak(month: str) -> list[str]:
    from collectors.mf_portfolios.find import House
    house = House('whiteoak', 'WhiteOak', '', mode='all', must=r'monthly portfolio', api=apis2.whiteoak)
    return find.candidates(apis2.whiteoak(month), month, house)


def bajaj(month: str) -> list[str]:
    y, m = int(month[:4]), int(month[5:])
    fy = y if m >= 4 else y - 1
    got = subprocess.run(['node', '-e', BAJAJ, '--', f'{fy}-{(fy + 1) % 100:02d}', calendar.month_name[m]], capture_output=True, text=True, timeout=180)
    if got.returncode:
        raise RuntimeError(got.stderr[:200])
    links = [('', u) for u in got.stdout.split() if re.search(r'monthly[-_]portfolio', u, re.I)]
    return find.candidates(links, month, find.House('bajaj', 'Bajaj', ''))


def edelweiss(month: str) -> list[str]:
    """Downloads the month's file; its name."""
    from urllib.parse import unquote

    import requests
    from collectors.mf_portfolios.houses import BY_KEY
    house, folder = BY_KEY['edelweiss'], LISTS.parent / 'saved_files'
    folder.mkdir(exist_ok=True)
    names = []
    for u in find.candidates(house.api(month), month, house):
        r = requests.get(u, headers={'User-Agent': find.UA}, timeout=180)
        r.raise_for_status()
        if r.content[:2] != b'PK':
            raise ValueError('the answer is not a workbook')
        names.append(unquote(u.rsplit('/', 1)[1]))
        (folder / names[-1]).write_bytes(r.content)
    return names


def main(months: list[str]) -> int:
    lists = json.loads(LISTS.read_text())
    missing = 0
    for month in months:
        for key, read in (('whiteoak', whiteoak), ('bajaj', bajaj), ('edelweiss', edelweiss)):
            try:
                urls = read(month)
            except Exception as exc:  # noqa: BLE001 -- one house's page must not cost the other's
                urls, why = [], f'{type(exc).__name__}: {exc}'[:200]
            else:
                why = 'no file for the month on the page'
            if urls and key != 'edelweiss':     # its file itself is kept, not the address
                lists.setdefault(key, {})[month] = urls
            missing += not urls
            print(f'{key} {month}: ' + (f'{len(urls)} files' if urls else why))
    LISTS.write_text(json.dumps(lists, indent=1) + '\n')
    return 1 if missing else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
