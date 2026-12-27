"""The site's one theme (redesign of 12 Nov 2026, owner: "flat, minimal and subtle colours across the theme ...
use theme.py and bring everything there so in future one line change would work across the website").

Every colour, font, size, radius and spacing the site draws with is a token here. The stylesheets (ui/insiders.css,
ui/table.css, ui/ds.css) use only `var(--token)`; the charts (ui/lwchart.py, ui/charts.py) read `C` below. Change a
value here and every page follows. Nothing else in the code base sets a colour.
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

import streamlit as st

HERE = Path(__file__).resolve().parent

# ---- Colour: a warm-neutral page, near-black ink, one muted accent, muted green and red for buying and selling only,
# muted amber for "needs a look". Tints are the same hues at low strength, for backgrounds only.
COLORS = {
    # Look of 19 Nov 2026 (owner: "why can't we have such beautiful site", pointing at paresh.streamlit.app): a white
    # page, sections set apart by rules rather than grey cards, a serif for headlines and answers.
    'bg': '#FFFFFF',            # the page
    'surface': '#FFFFFF',       # a card (now the page itself: sections are ruled, not boxed)
    'subtle': '#F1F2F6',        # a quiet fill: avatars, date badges, a neutral chip
    'hover': '#F8F9FB',         # a row under the pointer
    'line': '#EEF0F3',          # hairlines between rows inside a card
    'line-strong': '#E3E6EA',   # an input's edge, a table head's rule
    'rule': '#E3E6EA',
    'rule-strong': '#1B1B1B',   # the rule over a section and under the menu
    'ink': '#111827',           # text
    'ink-2': '#4B5563',         # secondary text
    'ink-3': '#6B7280',         # labels, notes
    'ink-4': '#A3A9B3',         # a dash, an empty value
    'accent': '#1F5FA8',        # links, the selected control, the brand mark
    'accent-ink': '#1F4F8A',
    'accent-tint': '#EEF3FA',
    'buy': '#1F7A45',     'buy-tint': '#EAF4EE',
    'sell': '#A8481F',    'sell-tint': '#F8EDE7',
    'warn': '#B45309',    'warn-tint': '#FEF5E6',  'warn-ink': '#92400E',
    'nse': '#5B4A8B',     'bse': '#2F6F7E',        # exchange marks
    'on-accent': '#FFFFFF',     # text on a filled accent chip
    'range-lo': '#F6DCD2', 'range-mid': '#E9EBEF', 'range-hi': '#CFEBDA',   # the 52-week bar, low to high
    # Dashboard charts (19 Nov 2026): one hue per flow series, the bars' sign shows buying or selling
    'series-fpi': '#1F5FA8', 'series-mf': '#8A6D3B', 'series-dii': '#5B4A8B',
    # Company page (19 Nov 2026): the ownership mix, one muted hue per group (promoters darkest, the crowd lightest),
    # the results band on the price chart and the SAST marker.
    'own-promoter': '#22324A', 'own-mf': '#1F5FA8', 'own-insurance': '#7FA6D6', 'own-fpi': '#2F7E6F', 'own-dii': '#9CC8B9',
    'own-retail': '#D9B76E', 'own-others': '#D3D7DD',
    'band': '#F4EAD2', 'mark-sast': '#6B4FA0',
    # The plain kit (27 Dec 2026, ui/plain.py): ink, muted text, lines, one blue for buying, one orange for selling and warnings
    'p-ink': '#111B2E', 'p-mute': '#52607A', 'p-line': '#DCE2EB', 'p-blue': '#1D5FBF', 'p-blue2': '#6A90CF', 'p-warn': '#A9460F', 'p-grey': '#7A869C',
    'p-track': '#EAEEF4', 'p-navy': '#0F2F63', 'p-blue3': '#9DB7E3', 'p-blue4': '#C7D6EF', 'p-grey2': '#B4BDCB', 'p-grey3': '#DDE3EC',
}

FONTS = {
    'ui': "'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif",
    'mono': "'Geist Mono', ui-monospace, SFMono-Regular, Menlo, monospace",
    'display': "'Source Serif 4', Georgia, 'Times New Roman', serif",   # headlines, section questions and their answers
    'f-text': "'IBM Plex Sans', Arial, sans-serif", 'f-head': "'Schibsted Grotesk', Arial, sans-serif",   # the plain kit
}
FONT_LINK = ('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Geist+Mono:wght@400..600'
             '&family=Source+Serif+4:opsz,wght@8..60,400;8..60,500&family=IBM+Plex+Sans:wght@400;500;600&family=Schibsted+Grotesk:wght@500;600;700&display=swap')

# ---- Type scale (px): one per role. Headline is the page's news line; title a section's; the rest by use.
TYPE = {
    'fs-headline': '44px', 'fs-headline-phone': '30px', 'fs-question': '24px', 'fs-answer': '28px',
    'fs-title': '17px', 'fs-card': '15px', 'fs-body': '14px', 'fs-small': '12.5px', 'fs-label': '11px',
    'fs-stat': '28px', 'fs-stat-phone': '22px',
    # Redesign of 28 Nov 2026 (ui/v4.py, docs/DESIGN_V4.md): a larger editorial scale for the pages rebuilt on the new kit
    'fs-v4-headline': 'clamp(30px, 3.6vw, 48px)', 'fs-v4-dek': '20px', 'fs-v4-dek-phone': '17px', 'fs-v4-numeral': '34px',
    'fs-v4-numeral-phone': '26px',
    'fw-regular': '400', 'fw-medium': '500', 'fw-strong': '600', 'fw-stat': '600',
}

# ---- Space and shape: flat (no shadows), small radius, a 4 px grid.
SPACE = {
    'radius': '8px', 'radius-sm': '6px', 'radius-pill': '4px', 'shadow': 'none',
    'card-pad': '22px 24px', 'card-pad-phone': '18px',
    'gap-1': '4px', 'gap-2': '8px', 'gap-3': '12px', 'gap-4': '16px', 'gap-5': '24px', 'gap-6': '36px',
    'gutter': '40px', 'gutter-phone': '14px', 'row-h': '44px', 'page-max': '1280px',
}

# For Python drawing code (charts): the same values by name.
C = dict(COLORS)
C.update(FONTS)


def css_vars() -> str:
    tokens = {**COLORS, **{k: v for k, v in FONTS.items()}, **TYPE, **SPACE}
    return ':root{' + ''.join(f'--{k}:{v};' for k, v in tokens.items()) + '}'


def _css() -> str:
    # Keyed on the stylesheets' modification times: a changed .css reaches the running site without a restart (12 Nov).
    return _css_for(tuple((HERE / f).stat().st_mtime for f in CSS_FILES))


# v4.css is the one stylesheet the redesign grows into (docs/DESIGN_V4.md): pages move onto it one at a time, and when the last
# has moved the five before it are deleted.
CSS_FILES = ('insiders.css', 'table.css', 'ds.css', 'dt.css', 'look.css', 'v4.css', 'plain.css')


@lru_cache(maxsize=2)
def _css_for(_mtimes: tuple) -> str:
    """The stylesheets without comments or blank lines. st.markdown passes a <style> block through untouched only while
    it has no blank line: at the first one Markdown ends the HTML block and prints the rest as text."""
    text = css_vars() + '\n' + '\n'.join((HERE / f).read_text(encoding='utf-8') for f in CSS_FILES)
    text = re.sub(r'/\*.*?\*/', '', text, flags=re.DOTALL)
    return '\n'.join(line.strip() for line in text.splitlines() if line.strip())


def inject() -> None:
    # st.markdown, not st.html: st.html sanitises away <style> and <link>.
    st.markdown('<link rel="preconnect" href="https://fonts.googleapis.com">'
                '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
                f'<link href="{FONT_LINK}" rel="stylesheet"><style>\n{_css()}\n</style>', unsafe_allow_html=True)


# ---- Streamlit's own widgets read .streamlit/config.toml, which cannot import this file. `streamlit_theme()` is
# that [theme] block from the tokens above; `python scripts/sync_theme.py` writes it into both config files, and
# tests/test_theme.py fails when they drift, so a token changed here reaches the widgets too.
def streamlit_theme() -> dict:
    return {
        'base': 'light', 'primaryColor': COLORS['accent'], 'backgroundColor': COLORS['bg'],
        'secondaryBackgroundColor': COLORS['surface'], 'textColor': COLORS['ink'], 'linkColor': COLORS['accent-ink'],
        'linkUnderline': False, 'borderColor': COLORS['line-strong'], 'showWidgetBorder': True, 'baseRadius': SPACE['radius-sm'],
        'greenColor': COLORS['buy'], 'redColor': COLORS['sell'], 'orangeColor': COLORS['warn'],
        'dataframeHeaderBackgroundColor': COLORS['subtle'],
        # Streamlit accepts one family per font URL (StreamlitInvalidThemeOptionError otherwise).
        'font': 'Inter:https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap, sans-serif',
        'codeFont': "'Geist Mono':https://fonts.googleapis.com/css2?family=Geist+Mono:wght@400..600&display=swap, monospace",
    }


def theme_toml() -> str:
    def val(v):
        return 'true' if v is True else 'false' if v is False else '"' + str(v).replace('"', '\\"') + '"'
    return ('[theme]\n# Written by scripts/sync_theme.py from streamlit_app/ui/theme.py: change the tokens there, not here.\n'
            + ''.join(f'{k} = {val(v)}\n' for k, v in streamlit_theme().items()))
