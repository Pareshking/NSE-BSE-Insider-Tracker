"""The page readers for scanned filings: Indra and OpenOCRv2 read every scan, OCRia-nano when those two do not settle it.

Chosen on real takeover forms (docs/TODO.md, 31 Dec 2026). No reader is trusted alone: `same_day_filings.read_one` keeps a figure only
when two readings agree. Each reader is a program of its own (its packages: scripts/setup_readers.sh), started with none of this job's
passwords and with no network, because a filing holds tax numbers and home addresses. The text comes back to this process and is never
kept or printed.

    python scripts/scan_readers.py --serve indra        (one reader; used by `Readers`, not by hand)
"""
from __future__ import annotations

import argparse
import json
import os
import re
import selectors
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HOME = Path(os.environ.get('SCAN_READERS') or Path.home() / 'scan_readers')   # one folder of packages a reader
FIRST, THEN = ('indra', 'openocr'), 'ocria'
MAX_PAGES = 25            # a longer scan is not read, and says so (CLAUDE.md rule 8)
START, PER_PAGE = 120, 40   # seconds a reader may take to start, and for one page
OPENOCR = '36b196a78beb0964a2714b638598170da871249b'   # the release tested
WORDS = re.compile(r'\b(?:the|of|and|to|in|for|shares?|total|number|name|promoters?|company|target|capital|holding|encumbrance|voting|rights|before|after|acquisition|sale|date|limited|regulation|details|stock|exchange)\b', re.I)


class ReadersDown(RuntimeError):
    """Fewer than two readers work: a scan cannot be checked now, which says nothing about the scan."""


# ---- this process: which filings are scans, and asking the readers -----------------------------------------------------------------

def pages(data: bytes) -> tuple[int, bool]:
    """(pages, whether any of them is a picture: no text of its own, a text layer a scanner made, or mangled text)."""
    if data[:4] != b'%PDF':
        return 0, False
    import pymupdf
    from announcement_sample import _page_needs_ocr
    try:
        pdf = pymupdf.open(stream=data, filetype='pdf')
    except Exception:  # noqa: BLE001 -- a file PyMuPDF cannot open cannot be drawn for a reader either
        return 0, False
    with pdf:
        return len(pdf), any(_page_needs_ocr(p.get_text('text', sort=True)) or _pictured(p) for p in pdf)


def _pictured(page) -> bool:
    whole = abs(page.rect.width * page.rect.height) or 1
    return any(abs((r & page.rect).width * (r & page.rect).height) > .6 * whole for im in page.get_images() for r in page.get_image_rects(im[0]))


def _alone(python: str, name: str) -> list[str]:
    """The command for a reader with no network and only the variables it needs."""
    cut = ([] if os.geteuid() == 0 else ['sudo', '-n']) + ['unshare', '-n']
    return [*cut, 'env', '-i', f'PATH={os.environ.get("PATH", "/usr/bin:/bin")}', f'HOME={Path.home()}', 'HF_HUB_OFFLINE=1', 'PYTHONUNBUFFERED=1',
            python, str(Path(__file__).resolve()), '--serve', name]


class Readers:
    """The three readers, each started when first asked for."""

    def __init__(self, home: Path = HOME, command=_alone):
        self.home, self.command, self.on, self.broken = Path(home), command, {}, {}

    def _start(self, name: str):
        if name in self.on or name in self.broken:
            return self.on.get(name)
        try:
            p = subprocess.Popen(self.command(str(self.home / name / 'bin' / 'python'), name), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        except OSError as exc:
            self.broken[name] = type(exc).__name__
            return None
        if self._line(p, START) != {'ready': name}:
            p.kill()
            self.broken[name] = 'did not start'
            return None
        self.on[name] = p
        return p

    @staticmethod
    def _line(p, seconds: float):
        with selectors.DefaultSelector() as s:
            s.register(p.stdout, selectors.EVENT_READ)
            if not s.select(seconds):
                return None
        try:
            return json.loads(p.stdout.readline())
        except ValueError:
            return None

    def ready(self) -> list[str]:
        """The readers that work. Fewer than two: ReadersDown."""
        up = [n for n in (*FIRST, THEN) if self._start(n)]
        if len(up) < 2:
            raise ReadersDown(', '.join(f'{k}: {v}' for k, v in self.broken.items()))
        return up

    def ask(self, names, data: bytes, n: int) -> dict[str, str]:
        """reader -> the filing's text; '' from one that failed on it (it is started again for the next)."""
        out = {}
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / 'f.pdf'
            f.write_bytes(data)
            asked = []
            for name in names:
                p = self._start(name)
                if p is None:
                    continue
                try:
                    p.stdin.write(f'{f}\n')
                    p.stdin.flush()
                    asked.append((name, p))
                except OSError:
                    self.on.pop(name, None)
            end = time.monotonic() + PER_PAGE * max(1, n)
            for name, p in asked:
                got = self._line(p, max(1.0, end - time.monotonic()))
                if not isinstance(got, dict) or 'text' not in got:
                    p.kill()
                    self.on.pop(name, None)
                    got = {}
                out[name] = got.get('text', '')
        return out

    def close(self) -> None:
        for p in self.on.values():
            p.stdin.close()
            try:
                p.wait(10)
            except subprocess.TimeoutExpired:
                p.kill()
        self.on = {}


def installed(home: Path = HOME) -> bool:
    return sum((home / n / 'bin' / 'python').exists() for n in (*FIRST, THEN)) >= 2 and shutil.which('unshare') is not None


# ---- a reader's own process ---------------------------------------------------------------------------------------------------------

def rows(boxes: list) -> str:
    """Words with their places -> lines of text: what stands level on the page makes one line, as a table's row must."""
    b = sorted(((min(p[1] for p in q) + max(p[1] for p in q)) / 2, min(p[0] for p in q), max(p[0] for p in q), max(p[1] for p in q) - min(p[1] for p in q), str(t)) for q, t in boxes if str(t).strip())
    if not b:
        return ''
    high = statistics.median(x[3] for x in b)
    lines, cur = [], [b[0]]
    for x in b[1:]:
        if x[0] - statistics.mean(y[0] for y in cur[-4:]) > high * .55:
            lines.append(cur)
            cur = []
        cur.append(x)
    out = []
    for line in [*lines, cur]:
        line.sort(key=lambda x: x[1])
        s, end = '', None
        for _, x0, x1, _, t in line:
            s += ('' if end is None else '   ' if x0 - end > high * 1.5 else ' ') + t
            end = x1
        out.append(s)
    return '\n'.join(out)


def _pixels(page, turn: int = 0, dpi: int = 200):
    import numpy as np
    import pymupdf
    pix = page.get_pixmap(matrix=pymupdf.Matrix(dpi / 72, dpi / 72).prerotate(turn), colorspace=pymupdf.csGRAY, alpha=False)
    return np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.stride)[:, :pix.width].copy()


def _as_pdf(a) -> bytes:
    import pymupdf
    pix = pymupdf.Pixmap(pymupdf.csGRAY, a.shape[1], a.shape[0], a.tobytes(), False)
    pix.set_dpi(200, 200)
    with pymupdf.open(stream=pix.tobytes('png'), filetype='png') as d:
        return d.convert_to_pdf()


def _engine(name: str):
    """A page's picture -> its text."""
    if name == 'indra':
        import indra_ocr
        c = indra_ocr.load(threads=2)

        def read(a):
            with tempfile.TemporaryDirectory() as d:
                f = Path(d) / 'p.pdf'
                f.write_bytes(_as_pdf(a))
                return rows([([(x[0], x[1]), (x[2], x[3])], ln.text) for _, page in c.convert(str(f)) for ln in page.lines for x in [ln.box]])
        return read
    if name == 'openocr':
        import numpy as np
        from openocrv2_cpu import OpenOCRv2
        o = OpenOCRv2(kind='ctc', precision='int8', num_threads=2, revision=OPENOCR, local_files_only=True)
        return lambda a: rows([(r['quad'].tolist(), r['text']) for r in o(np.repeat(a[:, :, None], 3, axis=2), color='rgb')['regions']])
    from liteparse import LiteParse
    p = LiteParse(quiet=True, ocr_backend='ocria-nano', output_format='text')
    return lambda a: p.parse(_as_pdf(a)).text


def text(path: str, read) -> str:
    """Every page as a picture, never the filing's own text layer; one that gives few ordinary words is turned and read again."""
    import pymupdf
    out = []
    with pymupdf.open(path) as pdf:
        for page in pdf:
            best = read(_pixels(page))
            if len(WORDS.findall(best)) < 8:
                best = max([best, *(read(_pixels(page, t)) for t in (90, 270, 180))], key=lambda s: len(WORDS.findall(s)))
            out.append(best)
    return '\f'.join(out)


def serve(name: str) -> None:
    say = os.fdopen(os.dup(1), 'w')      # whatever a reader prints of its own goes elsewhere
    os.dup2(2, 1)
    read = _engine(name)
    print(json.dumps({'ready': name}), file=say, flush=True)
    for line in sys.stdin:
        try:
            got = {'text': text(line.strip(), read)}
        except Exception as exc:  # noqa: BLE001 -- one page a reader chokes on is one reading less, not the end of the run
            got = {'text': '', 'error': type(exc).__name__}
        print(json.dumps(got), file=say, flush=True)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--serve', required=True, choices=[*FIRST, THEN])
    serve(ap.parse_args().serve)
