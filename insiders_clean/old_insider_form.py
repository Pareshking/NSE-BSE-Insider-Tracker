"""Reads a scanned insider form of the 1992 rules (forms C and D; docs/CLEAN_LAYER.md, "Insider filings of 2010 to 2015").

Every such form runs left to right: holding before, dates, mode, holding after, broker, exchange, quantity, value. A trade is taken only when three
numbers standing in that order agree: after = before plus or minus quantity. The order gives buy or sell. Anything else is "not read", with the reason.

The forms carry PANs and home addresses. Nothing from the name column leaves this module but which of a few fixed role words it holds; no text of the
page is returned, and the page images live in a temporary folder that is deleted.
"""
from __future__ import annotations

import collections
import csv
import io
import os
import re
import subprocess
import tempfile

VERSION = '1'
MAX_PAGES = 15
NUM = re.compile(r'\d[\d,.]*\d|\d')
HEAD = re.compile(r'share|acqui|holding|purchase|sale|market|regulation|company|name|date|equity|disclos|intimation|voting', re.I)
OTHER = re.compile(r'esop|esos|esps|option|gift|off.?\W*market|inter\W*se|allot|amalg|merger|bonus|right|warrant|preferen|transmi|conver|pledg|private|block|transfer', re.I)
ROLES = ('promoter', 'director', 'chairman', 'officer', 'secretary', 'employee', 'president', 'manager', 'wife', 'huf', 'limited', 'ltd', 'trust')
DATE = re.compile(r'\b\d{1,2}(?:st|nd|rd|th)?[\s./-]+(?:\d{1,2}|[A-Za-z]{3,9})[\s.,/-]+(?:20)?1[0-5]\b')
MONEY = re.compile(r'\d[\d,]*(?:\.\d+)?')


def label(cell: str) -> str:
    """What the mode box says: a market trade only when it says so and names nothing else."""
    c = cell.lower()
    if OTHER.search(c):
        return 'other'
    if re.search(r'market|mkt', c):
        sale, buy = re.search(r'\bsal|\bsell|sold|dispos', c), re.search('purch|buy|bought|acqui', c)
        return 'market sale' if sale and not buy else 'market buy' if buy and not sale else 'market'
    return ''


def ints(ws) -> list[tuple]:
    out = []
    for t, x, y, w, h in ws:
        for m in NUM.findall(re.sub(r'/-|/=|\.00\b', '', t)):
            d = m.replace(',', '').rstrip('.')
            if d.isdigit() and 2 <= len(d) <= 12:
                out.append((int(d), x, y, w, h))
    return out


def trades(ws, W: int, H: int) -> dict[tuple, dict]:
    """(before, after, quantity) -> what stands beside them. `ws`: words as (text, left, top, width, height)."""
    n, by, out = ints(ws), collections.defaultdict(list), {}
    for k in n:
        by[k[0]].append(k)
    for b in n:
        if b[1] > .5 * W or not b[0]:
            continue
        for a in n:
            if not a[0] or a[0] == b[0] or not b[1] + .12 * W < a[1] < .8 * W or abs(a[2] - b[2]) > .25 * H:
                continue
            q = abs(a[0] - b[0])
            if q < 10 or max(a[0], b[0]) < 100:
                continue
            for k in by.get(q, ()):
                if k[1] <= a[1] + .08 * W or k[2] < min(a[2], b[2]) - .08 * H:
                    continue
                y0, y1 = min(b[2], a[2]) - .02 * H, max(b[2], a[2]) + .09 * H
                row = sorted((w for w in ws if y0 < w[2] < y1), key=lambda w: (round(w[2] / (.012 * H)), w[1]))
                mid = ' '.join(w[0] for w in row if b[1] + b[3] < w[1] + w[3] / 2 < a[1] - .005 * W)
                left = ' '.join(w[0] for w in row if w[1] < b[1]).lower()
                right = ' '.join(w[0] for w in row if w[1] > k[1] + k[3] / 2 and abs(w[2] - k[2]) < .03 * H)
                got = {'mode': label(mid), 'dates': sorted(set(DATE.findall(mid))), 'roles': [r for r in ROLES if r in left],
                       'values': [float(v.replace(',', '')) for v in MONEY.findall(right)][:4], 'lakh': bool(re.search(r'la[ck]', right, re.I))}
                key = (b[0], a[0], q)
                old = out.get(key)
                if old is None or (len(got['mode']), len(got['dates']), len(got['values'])) > (len(old['mode']), len(old['dates']), len(old['values'])):
                    out[key] = got
    return out


def _words(png: str, psm: int) -> list[tuple]:
    r = subprocess.run(['tesseract', png, '-', '--psm', str(psm), 'tsv'], capture_output=True, text=True, timeout=180, env={**os.environ, 'OMP_THREAD_LIMIT': '1'})
    if r.returncode:
        raise RuntimeError(f'tesseract: {r.stderr[:100]}')
    return [(w['text'], int(w['left']), int(w['top']), int(w['width']), int(w['height']))
            for w in csv.DictReader(io.StringIO(r.stdout), delimiter='\t', quoting=csv.QUOTE_NONE) if (w.get('text') or '').strip()]


def _page(pg, folder: str) -> tuple[int, dict]:
    import pymupdf
    best, f = None, os.path.join(folder, 'p.png')
    for rot in (0, 90, 270):
        z = min(300 / 72, 4200 / max(pg.rect.width, pg.rect.height))
        pm = pg.get_pixmap(matrix=pymupdf.Matrix(z, z).prerotate(rot), colorspace=pymupdf.csGRAY)
        pm.save(f)
        ws = _words(f, 6)
        score = sum(bool(HEAD.search(w[0])) for w in ws)
        if best is None or score > best[0]:
            best = (score, pm, ws)
        if score >= 15:
            break
    score, pm, ws = best
    out = trades(ws, pm.width, pm.height)
    if score >= 6:
        pm.save(f)
        for psm in (11, 4):
            if psm == 4 and out:
                break
            for key, got in trades(_words(f, psm), pm.width, pm.height).items():
                if key not in out or len(got['mode']) > len(out[key]['mode']):
                    out[key] = got
    return score, out


def read(pdf: bytes) -> dict:
    """{'status': 'read' or 'not read', 'reason', 'pages', 'trades': [...]}; `read` means at least one trade of it agrees with itself."""
    import pymupdf
    try:
        doc = pymupdf.open(stream=pdf, filetype='pdf')
        n = len(doc)
    except Exception:  # noqa: BLE001 -- a broken file is a filing not read, not a stopped run
        return {'status': 'not read', 'reason': 'the file does not open', 'pages': 0, 'trades': []}
    if n > MAX_PAGES:
        return {'status': 'not read', 'reason': f'over {MAX_PAGES} pages', 'pages': n, 'trades': []}
    found, top = {}, 0
    try:
        with tempfile.TemporaryDirectory() as folder:
            for k, pg in enumerate(doc):
                score, got = _page(pg, folder)
                top = max(top, score)
                for key, v in got.items():
                    found.setdefault(key, dict(v, page=k + 1))
    except Exception as e:  # noqa: BLE001
        return {'status': 'not read', 'reason': f'reading failed ({type(e).__name__})', 'pages': n, 'trades': []}
    if not found:
        return {'status': 'not read', 'reason': 'no trade that adds up' if top >= 6 else 'not legible as a form', 'pages': n, 'trades': []}
    return {'status': 'read', 'reason': '', 'pages': n,
            'trades': [{'before': b, 'after': a, 'quantity': q, 'side': 'buy' if a > b else 'sell', **v} for (b, a, q), v in found.items()]}
