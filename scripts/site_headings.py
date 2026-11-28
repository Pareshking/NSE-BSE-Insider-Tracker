"""The headings each page draws on a running site, in order (owner, 28 Nov 2026: the inventory must not miss sections).

    python scripts/dev_ui.py FOLDER &            # or any running site
    python scripts/site_headings.py [BASE_URL]   # default http://localhost:8501; rewrites the "rendered" block of docs/SITE_INVENTORY.md

`scripts/site_inventory.py` reads the code, so a heading built from data (a Dashboard card, an Insiders story list, a Results table) is
invisible to it. This reads the page as drawn: headings, reading-strip labels, KPI labels, tab and control labels. Run it on real data
and a section that only appears with data shows up; on the test folder (tests/test_ui_pages.py's fixture) sections that need more data are
absent, so a section here is proof it exists and its absence is not proof that it does not. Needs playwright; not part of the tests.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import site_inventory as si  # noqa: E402

M_REND = '<!-- generated:rendered -->'
JS = """() => {
  const sel = ['h1', '.v4-q', '.ds-ch h2', '.dt-h2', 'h2', 'h3', '.v4-tile .l', '.v4-kpi .l', '.bl-h', '.ds-sub', '.v4-jump a',
               '[data-testid="stExpander"] summary', '[data-baseweb="tab"]', '[data-testid="stButtonGroup"] button'];
  const seen = new Set(), out = [];
  for (const s of sel) for (const e of document.querySelectorAll(s)) {
    const t = (e.innerText || '').replace(/\\s+/g, ' ').trim();
    const k = s.split(' ').pop() + '|' + t;
    if (t && t.length < 140 && !seen.has(k)) { seen.add(k); out.push([s, t]); }
  }
  return out;
}"""
KIND = {'h1': 'Headline', '.v4-q': 'Question', '.ds-ch h2': 'Section', '.dt-h2': 'Section', 'h2': 'Section', 'h3': 'Block',
        '.v4-tile .l': 'Tile', '.v4-kpi .l': 'KPI', '.bl-h': 'List', '.ds-sub': 'Sub-block', '.v4-jump a': 'Jump link',
        '[data-testid="stExpander"] summary': 'Expander', '[data-baseweb="tab"]': 'Tab', '[data-testid="stButtonGroup"] button': 'Control'}


def write(lines: list[str]) -> None:
    doc = si.DOC.read_text(encoding='utf-8')
    a = doc.index(M_REND) + len(M_REND)
    z = doc.index(si.END, a)
    si.DOC.write_text(doc[:a] + '\n' + '\n'.join(lines) + '\n' + doc[z:], encoding='utf-8')
    print('rendered block updated')


def from_json(path: str, base: str) -> None:
    """The same block from a capture made with Node's playwright: {page title: [[selector, text], ...]} in page order."""
    import json
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    lines = [f'_Read from {base} on the test folder by `scripts/site_headings.py --from-json`; a section absent here may only need more data._', '']
    for title, items in data.items():
        lines.append(f'### {title}')
        for sel, t in items:
            if KIND[sel] not in {'Jump link', 'Control'}:
                lines.append(f'- {KIND[sel]}: {t}')
        lines.append('')
    write(lines)


def main(base: str) -> None:
    from playwright.sync_api import sync_playwright
    pages = [p for p in si.pages()]
    lines = [f'_Read from {base} by `scripts/site_headings.py`; a section absent here may only need more data._', '']
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        page = b.new_page(viewport={'width': 1440, 'height': 2400})
        for p in pages:
            path = '' if p['url'] == '(home)' else p['url']
            if path == 'company':
                path += '?symbol=HCLTECH'
            page.goto(f'{base.rstrip("/")}/{path}', wait_until='networkidle')
            try:
                page.wait_for_selector('.v4-foot', timeout=40000)
            except Exception:  # noqa: BLE001 -- a page that never finishes is recorded as such
                lines.append(f'### {p["title"]}\n- did not finish drawing in 40 s\n')
                continue
            items = page.evaluate(JS)
            lines.append(f'### {p["title"]} · `/{path.split("?")[0]}`')
            skip = {'Jump link', 'Control'}
            for sel, t in items:
                if KIND[sel] not in skip:
                    lines.append(f'- {KIND[sel]}: {t}')
            lines.append('')
        b.close()
    write(lines)


if __name__ == '__main__':
    if '--from-json' in sys.argv:
        from_json(sys.argv[sys.argv.index('--from-json') + 1], sys.argv[1] if not sys.argv[1].startswith('--') else 'a running site')
    else:
        main(sys.argv[1] if len(sys.argv) > 1 else 'http://localhost:8501')
