"""Inventory of the site, from the code: every page, its sections, the tables it reads; every clean table, the pages that read it, the
columns nothing on the site reads (owner, 28 Nov 2026: "make an inventory list of all the pages, section by section ... and tell me
data we already have and not using").

    python scripts/site_inventory.py            # rewrite the generated parts of docs/SITE_INVENTORY.md
    python scripts/site_inventory.py --check    # exit 1 if the file is out of date (a test runs this)

Static: it reads the source with `ast`, runs nothing and needs no data. What it finds is what the code names, so it can miss a
section drawn from a data-driven title; the hand-written parts of the doc cover what a script cannot judge (what is useful).
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / 'streamlit_app'
DOC = ROOT / 'docs' / 'SITE_INVENTORY.md'
M_PAGES, M_DATA = '<!-- generated:pages -->', '<!-- generated:data -->'
END = '<!-- /generated -->'

# ctx attribute -> clean table(s)
CTX = {'trades': ['insider_trades'], 'eligible': ['insider_trades'], 'deals': ['deals'], 'securities': ['securities'],
       'sast': ['sast', 'bse_sast'], 'actions': ['actions', 'bse_actions'], 'meetings': ['meetings'],
       'shareholding': ['shareholding', 'bse_shareholding'], 'preferential': ['preferential'], 'rights': ['rights'],
       'results': ['results'], 'encumbrances': ['encumbrances'], 'prices': ['prices (artifact)']}
HEADING_CALLS = {'section': 0, 'question': 0, 'question_html': 0, '_qa': 0, '_q': 0, 'card': 0, 'head_html': 1, 'head': 1, 'h1': 0, 'h2': 0}


def _str(node) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return ''.join(v.value if isinstance(v, ast.Constant) else '…' for v in node.values)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        a, b = _str(node.left), _str(node.right)
        return (a or '') + (b or '') if a is not None or b is not None else None
    return None


def _clean(t: str) -> str:
    t = re.sub(r'<[^>]+>', '', t)
    t = re.sub(r'\s+', ' ', t).strip()
    return t[:110] + ('…' if len(t) > 110 else '')


def tables_in_store() -> list[str]:
    src = (APP / 'data' / 'store.py').read_text(encoding='utf-8')
    names: list[str] = []
    for m in re.finditer(r"^TABLES\s*\+?=\s*\(([^)]*)\)", src, re.M):
        names += re.findall(r"'([a-z_0-9]+)'", m.group(1))
    return list(dict.fromkeys(names))


def pages() -> list[dict]:
    """Every st.Page(...) of app.py: module, function, title, address, hidden, menu group."""
    tree = ast.parse((APP / 'app.py').read_text(encoding='utf-8'))
    out = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == 'Page' and n.args:
            a = n.args[0]
            kw = {k.arg: k.value for k in n.keywords}
            title, url = _str(kw.get('title')) if 'title' in kw else None, _str(kw.get('url_path')) if 'url_path' in kw else None
            if isinstance(a, ast.Attribute) and isinstance(a.value, ast.Name) and title and url is not None:
                hidden = isinstance(kw.get('visibility'), ast.Constant) and kw['visibility'].value == 'hidden'
                out.append({'module': a.value.id, 'fn': a.attr, 'title': title, 'url': url or '(home)', 'hidden': hidden})
    return out


class Modules:
    def __init__(self) -> None:
        self.funcs: dict[str, dict[str, ast.FunctionDef]] = {}
        for f in sorted((APP / 'screens').glob('*.py')) + sorted((APP / 'screens' / 'plain').glob('*.py')):
            tree = ast.parse(f.read_text(encoding='utf-8'))
            self.funcs[('plain_' if f.parent.name == 'plain' and f.stem == 'company' else '') + f.stem] = {n.name: n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}

    def reach(self, module: str, fn: str) -> list[tuple[str, ast.FunctionDef]]:
        seen, todo, out = set(), [(module, fn)], []
        while todo:
            m, f = todo.pop()
            node = self.funcs.get(m, {}).get(f)
            if node is None or (m, f) in seen:
                continue
            seen.add((m, f))
            out.append((m, node))
            for c in ast.walk(node):   # a function named anywhere (called, passed in a list, mapped) is part of the page
                if isinstance(c, ast.Name) and c.id in self.funcs.get(m, {}) and c.id != f:
                    todo.append((m, c.id))
                elif isinstance(c, ast.Attribute) and isinstance(c.value, ast.Name) and c.value.id in self.funcs:
                    todo.append((c.value.id, c.attr))
        return out


def analyse(mods: Modules, tables: list[str], page: dict) -> dict:
    heads, tiles, used = [], [], set()
    for _, node in mods.reach(page['module'], page['fn']):
        for c in ast.walk(node):
            if isinstance(c, ast.Call):
                name = c.func.attr if isinstance(c.func, ast.Attribute) else c.func.id if isinstance(c.func, ast.Name) else ''
                if name in HEADING_CALLS and len(c.args) > HEADING_CALLS[name]:
                    s = _str(c.args[HEADING_CALLS[name]])
                    if s and len(s) > 3 and (name != 'card' or True):
                        heads.append(('Head' if name in ('head', 'head_html', 'h1') else 'Section', _clean(s)))
                if name in ('tiles', 'tiles_html', 'stats') and c.args and isinstance(c.args[0], ast.List):
                    labels = [_str(e.elts[0]) for e in c.args[0].elts if isinstance(e, ast.Tuple) and e.elts]
                    tiles.append([_clean(x) for x in labels if x])
                if name == 'html' or name == 'markdown':
                    s = _str(c.args[0]) if c.args else None
                    for h in re.findall(r'<h2[^>]*>([^<{]{4,})', s or ''):
                        heads.append(('Section', _clean(h)))
            if isinstance(c, ast.Constant) and isinstance(c.value, str) and c.value in tables:
                used.add(c.value)
            if isinstance(c, ast.Attribute) and isinstance(c.value, ast.Name) and c.value.id in ('ctx', 'c') and c.attr in CTX:
                used.update(CTX[c.attr])
    seen, uniq = set(), []
    for h in heads:
        if h not in seen:
            seen.add(h)
            uniq.append(h)
    return {'heads': uniq, 'tiles': tiles, 'tables': sorted(used)}


def table_usage(mods: Modules, tables: list[str]) -> dict[str, set]:
    """Which screen modules name each table (a string, or a ctx attribute that carries it)."""
    use: dict[str, set] = {t: set() for t in tables}
    for f in sorted((APP / 'screens').glob('*.py')) + sorted((APP / 'screens' / 'plain').glob('*.py')) + sorted((APP / 'ui').glob('*.py')) + [APP / 'app.py']:
        src = f.read_text(encoding='utf-8')
        for t in tables:
            if re.search(r"['\"]%s['\"]" % re.escape(t), src):
                use[t].add(f.stem)
        for attr, ts in CTX.items():
            if re.search(r'\b(ctx|c|ctx_)\.%s\b' % attr, src):
                for t in ts:
                    use.setdefault(t, set()).add(f.stem)
    return use


def dictionary_columns() -> dict[str, list[str]]:
    """table -> columns, from the data dictionary's sections whose heading names a table (### name — ...)."""
    out: dict[str, list[str]] = {}
    cur = None
    for line in (ROOT / 'docs' / 'DATA_DICTIONARY.md').read_text(encoding='utf-8').splitlines():
        m = re.match(r'#{2,3}\s+`?([a-z_0-9]+)`?\s*(?:—|-|\(|$)', line)
        if m:
            cur = m.group(1)
            continue
        if line.startswith('#'):
            cur = None
            continue
        r = re.match(r'\|\s*`([a-z_0-9]+)`', line)
        if r and cur:
            out.setdefault(cur, []).append(r.group(1))
    return out


def site_sources() -> str:
    parts = [p.read_text(encoding='utf-8') for p in sorted((APP).rglob('*.py'))]
    parts += [(ROOT / 'insiders_clean' / n).read_text(encoding='utf-8') for n in
              ('moves.py', 'ideas.py', 'signals.py', 'evidence.py', 'public_holders.py', 'investors.py', 'fund_managers.py', 'snapshot.py')
              if (ROOT / 'insiders_clean' / n).exists()]
    return '\n'.join(parts)


def build() -> tuple[str, str]:
    mods, tables = Modules(), tables_in_store()
    rows = []
    for p in pages():
        rows.append((p, analyse(mods, tables, p)))
    out = [f'_{len(rows)} pages ({sum(1 for p, _ in rows if not p["hidden"])} in the menu, {sum(1 for p, _ in rows if p["hidden"])} reachable by address). '
           'Generated by `scripts/site_inventory.py` from the code; sections are the headings the page function and the functions it calls draw._', '']
    for p, a in rows:
        out.append(f'### {p["title"]} · `/{"" if p["url"] == "(home)" else p["url"]}`' + (' · hidden' if p['hidden'] else '')
                   + f' · `{p["module"]}.{p["fn"]}`')
        if a['tables']:
            out.append('- Reads: ' + ', '.join(f'`{t}`' for t in a['tables']))
        for t in a['tiles']:
            if t:
                out.append('- Reading strip: ' + ' · '.join(t))
        for kind, h in a['heads']:
            out.append(f'- [ ] {kind}: {h}')
        out.append('')
    use = table_usage(mods, tables)
    cols = dictionary_columns()
    src = site_sources()
    d = ['| Table | Read by (site modules) | Columns in the dictionary | Not named anywhere in the site code |', '|---|---|---|---|']
    for t in tables:
        mods_used = sorted(use.get(t, []))
        cs = cols.get(t, [])
        unread = [c for c in cs if not re.search(r"['\"]%s['\"]" % re.escape(c), src)]
        d.append(f'| `{t}` | {", ".join(mods_used) if mods_used else "**nothing**"} | {len(cs) or "–"} | '
                 + (', '.join(f'`{c}`' for c in unread) if unread else ('–' if cs else 'not in the dictionary under this name')) + ' |')
    return '\n'.join(out), '\n'.join(d)


def render(text: str, pages_md: str, data_md: str) -> str:
    for marker, body in ((M_PAGES, pages_md), (M_DATA, data_md)):
        a = text.index(marker) + len(marker)
        b = text.index(END, a)
        text = text[:a] + '\n' + body + '\n' + text[b:]
    return text


def main(argv: list[str]) -> int:
    pages_md, data_md = build()
    cur = DOC.read_text(encoding='utf-8')
    new = render(cur, pages_md, data_md)
    if '--check' in argv:
        return 0 if new == cur else 1
    DOC.write_text(new, encoding='utf-8')
    print(f'{DOC.relative_to(ROOT)} updated')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
