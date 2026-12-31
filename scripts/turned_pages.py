"""A second look at a scanned filing: each page is turned the right way up, its table lines are wiped out, and tesseract reads it at 300 dpi.

Many owners' forms are printed wide and scanned sideways. Read as they lie they give a page of single letters (Chambal, Tembo and
Shilpa Medicare, December 2026), and a poor text layer made by the scanner is no better. Used only when a filing's first reading
proves nothing; the figures must still add up by the reader's own rules."""
from __future__ import annotations

import os
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor

import numpy as np

MAX_PAGES = 12
# words every form or letter has: the way up with the most of them is the right one
COMMON = re.compile(r'\b(?:the|of|and|to|in|for|shares?|total|number|no|name|promoters?|company|target|capital|holding|encumbrance|encumbered|voting|rights|before|after|acquisition|sale|date|limited|regulation|details|stock|exchange)\b', re.I)


def _pixels(page, dpi: int, turn: int) -> np.ndarray:
    import pymupdf
    pix = page.get_pixmap(matrix=pymupdf.Matrix(dpi / 72, dpi / 72).prerotate(turn), colorspace=pymupdf.csGRAY, alpha=False)
    return np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.stride)[:, :pix.width].copy()


def _ink(a: np.ndarray) -> np.ndarray:
    return a < 150


def _long(ink: np.ndarray, n: int) -> np.ndarray:
    """The dark pixels that stand in an unbroken run of n or more along a row."""
    if ink.shape[1] <= n:
        return np.zeros_like(ink)
    c = np.cumsum(np.pad(ink.astype(np.int32), ((0, 0), (1, 0))), axis=1)
    full = c[:, n:] - c[:, :-n] == n   # a run starts here
    d = np.zeros((ink.shape[0], ink.shape[1] + 1), dtype=np.int32)
    d[:, :full.shape[1]] += full
    d[:, n:n + full.shape[1]] -= full
    return np.cumsum(d, axis=1)[:, :-1] > 0


def without_lines(a: np.ndarray, n: int = 110) -> np.ndarray:
    """The page with its table's lines made white: a line touching a figure is read as one of its digits."""
    ink = _ink(a)
    out = a.copy()
    out[_long(ink, n) | _long(ink.T, n).T] = 255
    return out


def _read(a: np.ndarray, dpi: int, psm: int) -> str:
    body = f'P5 {a.shape[1]} {a.shape[0]} 255\n'.encode() + a.tobytes()
    try:
        r = subprocess.run(['tesseract', '-', '-', '--dpi', str(dpi), '--psm', str(psm)], input=body, capture_output=True, timeout=90, check=False,
                           env={**os.environ, 'OMP_THREAD_LIMIT': '1', 'OMP_NUM_THREADS': '1'})
    except (OSError, subprocess.SubprocessError):
        return ''
    return r.stdout.decode('utf-8', errors='replace')


def way_up(looks: dict) -> int:
    """The turn whose text has the most ordinary words; as it lies unless another is clearly better."""
    n = {t: len(COMMON.findall(x)) for t, x in looks.items()}
    best = max(n, key=n.get)
    return best if n[best] > n[0] * 1.3 + 3 else 0


def texts(data: bytes) -> list[str]:
    """The filing's text read again, twice: with the table's lines wiped out, and with them. [] when it cannot be drawn or is long."""
    import pymupdf
    if data[:4] != b'%PDF':
        return []
    with pymupdf.open(stream=data, filetype='pdf') as pdf:
        if not 0 < len(pdf) <= MAX_PAGES:
            return []
        with ThreadPoolExecutor(4) as pool:
            small = [{t: _pixels(p, 130, t) for t in (0, 90, 180, 270)} for p in pdf]
            asked = [(i, t, pool.submit(_read, a, 130, 6)) for i, one in enumerate(small) for t, a in one.items()]
            looks: dict = {}
            for i, t, f in asked:
                looks.setdefault(i, {})[t] = f.result()
            pages = [_pixels(p, 300, way_up(looks[i])) for i, p in enumerate(pdf)]
            clean = [pool.submit(_read, without_lines(a), 300, 6) for a in pages]
            plain = [pool.submit(_read, a, 300, 6) for a in pages]
            return ['\f'.join(f.result() for f in fs) for fs in (clean, plain)]
