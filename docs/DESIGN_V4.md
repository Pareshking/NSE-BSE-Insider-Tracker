# Design V4: the page-by-page redesign (28 Nov 2026)

Owner, 28 Nov 2026: "complete website redesign page by page, reference tipsheet.markets ... our own theme file and common elements
across the pages, more beautiful"; "change look and kit together"; "light only now, tokens ready"; "add CSV on every table now"
(held, below). TODO item 20. The benchmark review is `docs/BENCHMARK_TIPSHEET.md`; the earlier designs are `docs/DESIGN_V3.md`
(12 Nov, Today) and `docs/REVAMP_PLAN.md`.

## What it is

One theme file, one set of components, one stylesheet, and pages moved onto them one at a time.

- **Theme**: `ui/theme.py` already holds every token (colour, type, space) and syncs Streamlit's own widgets; `tests/test_theme.py`
  keeps colour out of every other file. V4 adds an editorial type scale (`fs-v4-*`) and nothing else there.
- **Components**: `ui/v4.py`. Builders return HTML (testable); the same names without `_html` draw with `st.html`.
- **Stylesheet**: `ui/v4.css`: tokens only, no `!important`, every class prefixed `v4-`. It loads last. The five older stylesheets
  (`insiders.css`, `table.css`, `ds.css`, `dt.css`, `look.css`; `look.css` overrides `ds.css` with `!important`, which is why a visual
  change used to mean fighting three files) stay until the last page has moved, then are deleted.
- **Migration rule**: a page moves by replacing its head, tiles, question sections, tables and chips with the V4 ones. Pages not yet
  moved do not change. A page changes only in its look: numbers, evidence status and rules (`docs/PRODUCT.md`) stay.

## The look (what changed from the 19 Nov look, what did not)

Kept: white page, hairline rules instead of boxes, serif for headlines, one muted accent, green and red only for a sign, flat, no shadows.
Changed, from the benchmark's browser pass (`docs/BENCHMARK_TIPSHEET.md`):

| | 19 Nov look | V4 |
|---|---|---|
| Headline | 44px serif | up to 48px serif (`clamp(30px, 3.6vw, 48px)`), a dated sentence |
| Above the headline | a grey kicker | an eyebrow: the section's dot and name |
| Dek | 16.5px | 20px, at most two sentences, then a small line: who it is for, the data date, the sources |
| Stat tile | a card with a sans number | flush on hairlines, a 34px serif numeral coloured for its sign only, a context line that carries the prior period |
| Section | a bold sans title | the question in serif, the answer at 20px, why and how in 12.5px grey |
| Navigation in the page | a row of links | "On this page" bar; "Go deeper" links to related pages under a rule in the section's hue |
| Chart | a chart | a block: title, what it is, the chart, how to read it, source (`v4.block_html`) |

Section hues (`v4.css`, `data-sec`): funds, foreign, deals, stakes each have one dot colour drawn from tokens that already exist; they are
never the buy, sell or warn colours. Light theme only for now; tokens are named by role so a dark block can be added later.

## Components (`ui/v4.py`)

`head`, `tiles`, `kpis` (a tile with its change, sparkline and evidence line), `jump`, `deeper`, `question`, `table`, `chip`, `block_html`, `csv_button`. Not yet built: segmented tabs with counts, a
sortable table with show-all, key-date tile, empty state, heatmap table, the global header (top bar, section strip, search), the glossary
page. Each is built when the first page that needs it moves.

## CSV downloads

Wanted by the owner on every table. `v4.csv_button` exists and is **off** (`v4.CSV_DOWNLOADS = False`) because the sources' terms are not known:
on 28 Nov only AMFI's could be read ("personal and non-commercial use only"; no publishing, no storing a significant portion), and NSE, BSE,
NSDL and SEBI answered 503, 403 or a DNS failure to the reader, so they are unread, not permitted. AMFI-derived tables never get a button
whatever the flag says (`NO_DOWNLOAD_SOURCES`). Turning it on is one line, after the owner has read the footers of those sites by hand.

## Order of the rebuild and where it stands

1. Kit and pilot: **Foreign investors** (done 28 Nov).
2. Batch 2 (28 Nov): **Dashboard** head, jump bar and the reading grid on `v4.kpis` (the rest of the Dashboard's sections still use their own
   markup); **Funds** head, tiles, question sections and tables, with the head moved above the filters; the search box's placeholder.
   Still to do on these two: the Dashboard's section tiles and charts, Funds' filter bar.
3. Today, Insiders, Deals, Stakes, Situations (the top bar).
4. Results, Calendar, Filings, Companies, Investors, Data health, the company page (More).
5. The global header (top bar, section strip, search, the counts line), then delete the five old stylesheets and `ds.py` / `proto.py` styling.

Done when: every page is on the kit and the one stylesheet, no page-specific CSS is left, each page has a before and after screenshot at
desktop and phone width in its PR (Site preview), and the owner has signed off page by page.
