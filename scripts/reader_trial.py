"""Trial of new page readers (Indra, OpenOCRv2, OCRia-nano, PP-OCRv6, Caspian) on real takeover filings. Reads R2, writes nothing; prints figures only.

One reader per process (--engine), each with its own packages. The filings' text is never printed: only what the form reader takes from it."""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import statistics
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
WORDS = re.compile(r'\b(?:the|of|and|to|in|for|shares?|total|number|name|promoters?|company|target|capital|holding|encumbrance|voting|rights|before|after|acquisition|sale|date|limited|regulation|details|stock|exchange)\b', re.I)


def rows(boxes: list) -> str:
    """Words with their places -> lines of text, the way tesseract gives a table: words level with one another make one line."""
    b = sorted(((min(p[1] for p in q) + max(p[1] for p in q)) / 2, min(p[0] for p in q), max(p[0] for p in q), max(p[1] for p in q) - min(p[1] for p in q), t) for q, t in boxes if str(t).strip())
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
            s += ('' if end is None else '   ' if x0 - end > high * 1.5 else ' ') + str(t)
            end = x1
        out.append(s)
    return '\n'.join(out)


def engine(name: str):
    """page picture (grey) -> text"""
    if name == 'caspian':
        import cv2
        from pulse_caspian_ocr import CaspianOCRMini
        r = CaspianOCRMini(precision='balanced', threads=2, **({'model_dir': os.environ['CASPIAN_DIR']} if os.environ.get('CASPIAN_DIR') else {}))
        return lambda a: rows([(w['polygon'], w['text']) for w in r.read_image(cv2.cvtColor(a, cv2.COLOR_GRAY2BGR))['words']])
    if name == 'ppocr':
        import cv2
        from rapidocr import RapidOCR
        e = RapidOCR(params={'EngineConfig.onnxruntime.intra_op_num_threads': 2, 'Global.log_level': 'error'})

        def read(a):
            x = e(cv2.cvtColor(a, cv2.COLOR_GRAY2BGR))
            return rows(list(zip(x.boxes.tolist(), x.txts))) if x.boxes is not None else ''
        return read
    if name == 'indra':
        import indra_ocr
        import pymupdf
        c = indra_ocr.load(threads=2)

        def read(a):
            pix = pymupdf.Pixmap(pymupdf.csGRAY, a.shape[1], a.shape[0], a.tobytes(), False)
            pix.set_dpi(200, 200)
            f = Path(os.environ.get('TMPDIR', '/tmp')) / f'indra_{os.getpid()}.pdf'
            with pymupdf.open(stream=pix.tobytes('png'), filetype='png') as d:
                f.write_bytes(d.convert_to_pdf())
            try:
                return rows([([(x[0], x[1]), (x[2], x[3])], ln.text) for _, page in c.convert(str(f)) for ln in page.lines for x in [ln.box]])
            finally:
                f.unlink()
        return read
    if name == 'openocr':
        import cv2
        from openocrv2_cpu import OpenOCRv2
        o = OpenOCRv2(kind='ctc', precision='int8', num_threads=2, local_files_only=True)
        return lambda a: rows([(r['quad'].tolist(), r['text']) for r in o(cv2.cvtColor(a, cv2.COLOR_GRAY2BGR), color='bgr')['regions']])
    if name == 'ocria':
        import pymupdf
        from liteparse import LiteParse
        p = LiteParse(quiet=True, ocr_backend='ocria-nano', output_format=os.environ.get('RIA', 'text'))

        def read(a):
            pix = pymupdf.Pixmap(pymupdf.csGRAY, a.shape[1], a.shape[0], a.tobytes(), False)
            pix.set_dpi(200, 200)
            with pymupdf.open(stream=pix.tobytes('png'), filetype='png') as d:
                return p.parse(d.convert_to_pdf()).text
        return read
    import turned_pages
    return lambda a: turned_pages._read(a, 200, 6)


def text(data: bytes, read) -> tuple[str, int]:
    """Every page as a picture, never the filing's own text layer; a page that gives few ordinary words is turned."""
    import pymupdf
    import turned_pages
    out = []
    with pymupdf.open(stream=data, filetype='pdf') as pdf:
        for page in list(pdf)[:12]:
            best = read(turned_pages._pixels(page, 200, 0))
            if len(WORDS.findall(best)) < 8:
                best = max([best, *(read(turned_pages._pixels(page, 200, t)) for t in (90, 270, 180))], key=lambda s: len(WORDS.findall(s)))
            out.append(best)
    return '\f'.join(out), len(out)


def figures(stakes: list, pledges: list) -> list:
    n = lambda v: None if v is None or v != v else int(round(float(v)))  # noqa: E731
    d = lambda v: str(v)[:10]  # noqa: E731
    return sorted([['T', r['action_type'], n(r['shares_traded']), n(r['shares_after']), d(r['trade_date_to'])] for r in stakes]
                  + [['P', r['event_type'], n(r['shares']), n(r['post_event_holding']), d(r['event_from'])] for r in pledges], key=str)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--engine', required=True)
    ap.add_argument('--folder', required=True)
    ap.add_argument('--fetch', type=int, default=0, help='first save this many unread scans and as many read ones to the folder')
    a = ap.parse_args()
    folder = Path(a.folder)
    if a.fetch:
        import announcement_sample
        from clean_writer import read_parquet
        from r2_writer import r2_client
        from same_day_filings import PAUSE, READS_KEY
        announcement_sample.log = lambda *_: None
        folder.mkdir(parents=True, exist_ok=True)
        r = read_parquet(r2_client(), READS_KEY).sort_values('broadcast_at', ascending=False)
        bad = r[r['status'].eq('not_read') & ~r['reason'].astype(str).str.contains('letter|nothing|no trade|nil', case=False)]
        print(bad['reason'].value_counts().to_string())
        known = os.environ.get('KNOWN', '').split(',')
        good = r[r['status'].eq('ok') & r['symbol'].isin(known)]
        for k, (_, row) in enumerate([*bad.drop_duplicates('symbol').head(a.fetch).iterrows(), *good.drop_duplicates('symbol').head(a.fetch).iterrows()]):
            try:
                data = announcement_sample.download(row['file_url'])
            except Exception as exc:  # noqa: BLE001
                code = getattr(getattr(exc, 'response', None), 'status_code', None)
                print(row['symbol'], 'not downloaded', code or type(exc).__name__)
                if code in (401, 403, 429):
                    break
                continue
            (folder / f'{k:02d}.pdf').write_bytes(data)
            (folder / f'{k:02d}.json').write_text(json.dumps({c: None if v is None or v != v else str(v) for c, v in row.items()}))
            time.sleep(PAUSE[row['exchange']])
        return 0
    from insiders_clean import same_day
    with contextlib.redirect_stdout(sys.stderr):
        read = engine(a.engine)
    for f in sorted(folder.glob('*.pdf')):
        row = json.loads(f.with_suffix('.json').read_text())
        old = json.loads(row['rows']) if row.get('rows') else {'stakes': [], 'pledges': []}
        t = time.time()
        try:
            with contextlib.redirect_stdout(sys.stderr):
                keep = Path(os.environ['SAVE']) / f'{a.engine}_{f.stem}.txt' if os.environ.get('SAVE') else None   # on my own machine only
                words, pages = (keep.read_text(), 0) if keep and keep.exists() else text(f.read_bytes(), read)
                if keep:
                    keep.write_text(words)
            reason, stakes, pledges = same_day.read(words, row)
        except Exception as exc:  # noqa: BLE001
            reason, stakes, pledges, pages = f'broke: {type(exc).__name__}', [], [], 0
        now = figures(stakes, pledges) if not reason else []
        print('RT ' + json.dumps({'f': f.stem, 'symbol': row['symbol'], 'about': row['about'], 'e': a.engine, 'was': row['status'], 'why': row['reason'] if row['status'] != 'ok' else '', 's': round(time.time() - t, 1), 'pages': pages,
                                  'reason': reason or 'READ', 'now': now, 'old': figures(old['stakes'], old['pledges'])}, default=str), flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
