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

`head`, `tiles`, `kpis`, `jump`, `deeper`, `question`, `table`, `chip`, `block_html`, `csv_button`, `footer`, `note_html` (short first, the rest under "More"), and, built ahead of the page batches (28 Nov, owner: sections ready as per benchmark): `stat_html` with `range_status` (a tile that carries its prior period and its place in its usual range, or says why not), `key_date_html`, `empty_html`, `band_html`, `workings_html`, `chart_block_html` (caption pair, source, method link, the table behind it), `heat_html`, `tabs_with_counts`, `sort_note`, and `ui/trade_table.py` (the one trade table). All are drawn with specimen numbers on the hidden `/kit` page. The template-to-page map is `docs/SITE_INVENTORY.md` part 5.

## CSV downloads, and what the sources' terms say

Wanted by the owner on every table. What the sources' own terms say, read on 28 Nov 2026 (not legal advice):

| Source | Read | What it says |
|---|---|---|
| AMFI (`amfiindia.com/terms-of-use`) | yes | "personal and non-commercial use only"; no publishing, no storing of a significant portion |
| NSDL FPI (`fpi.nsdl.co.in`, Terms and Condition pop-up) | yes, in a browser | "All proprietary rights in the information received shall remain the property of NSDL. Reproduction, redistribution and transmission of any information contained on the website are strictly prohibited." The text is an e-voting template (it defines "FPI" as an electronic ballot), but it is the site's published term |
| NSE, BSE, NSDL main site, SEBI | **no**: 502, 403, 502 and a refused connection from this environment (NSE and BSE refuse datacentre addresses) | unknown: read their footers by hand |

**Decided by the owner, 28 Nov 2026** ("don't worry about any portal and use it, I will take care"; `docs/PRODUCT.md`, Decisions): the site
keeps showing NSDL's figures with the source named, and CSV downloads are **on for every source** (`v4.CSV_DOWNLOADS = True`;
`NO_DOWNLOAD_SOURCES` is an empty hook; owner: "no limits for any websites"). The Foreign investors page carries them first (the two stock lists, the named holders, the day's deals); each
page gets its buttons as it moves onto the kit, from an `export_*` function that returns the table's rows as plain values.

## Order of the rebuild and where it stands

1. Kit and pilot: **Foreign investors** (done 28 Nov).
2. Batch 2 (28 Nov): **Dashboard** head, jump bar and the reading grid on `v4.kpis` (the rest of the Dashboard's sections still use their own
   markup); **Funds** head, tiles, question sections and tables, with the head moved above the filters; the search box's placeholder.
   Still to do on these two: the Dashboard's section tiles and charts, Funds' filter bar.
3. Batch 3 (28 Nov): the old helpers now draw with the kit, so one implementation serves about twenty pages: `ds.head` and `ds.stats`
   (Today, Insiders, Deals, Stakes, Situations, `more_pages`, the company page), `kit.head` and `kit.tiles` (Investors, Companies, Filings,
   Data health, Evidence, the entity page, Raises, Coming next, ...), `proto._qa` (Results, the company page, Today) and the Dashboard's
   question helper, whose evidence note is the quiet line of the reading grid. The old "on this page" links (`qa-toc`) take the kit's style.
   The bar above every page says "Data to <day>"; a page's own grey line no longer repeats the day. Not yet on the kit: the markup pages
   draw themselves (the Investors directory's head and tiles, the company page's head, `ds.section` cards, the Dashboard's tiles and charts).
4. Batch 4 (28 Nov): the pages that drew their own head markup now use the kit's head, and where the head held tiles, its tiles: Today,
   Insiders, Situations, Deals, Stakes, Data health, Calendar, Investors, Results (`proto.py`, `results.py`). Left on their own markup: the company
   page's verdict head, `ds.section` cards, the Dashboard's tiles and charts, the Investors directory's per-type lists.
5. Batch 5 (28 Nov): the **Glossary** page (`screens/glossary.py`, under More and linked in the footer): 25 terms in five groups, each with a plain
   definition, how this site uses it and where to see it; its numbers are the constants the pages apply (token buy, the clubbed bar, the SAST
   thresholds, the evidence rule), tested so they cannot drift. The Investors directory's tiles and section headings are the kit's.
   Batch 6 (28 Nov): the **Method** page (`screens/method.py`, under More and linked in the footer): what the site is, a table of every source
   with how often and what it does not cover, the window, what counts as an insider decision, how a trade is sized, what the evidence label
   means, what is not here yet, "not advice"; its figures are the code's constants (tested). The **company page head** is the kit's: the
   verdict is the headline, with a bar of the sign's colour (`head_html(tone=...)`, `lead_html` for the name and quote) and the kit's "On this
   page" links. Still on their own markup: `ds.section` cards, the Dashboard's tiles and charts, the Investors directory's per-type lists.
6. Results, Calendar, Filings, Companies, Investors, Data health, the company page (More): the parts below the head.
7. The global header (top bar, section strip, search, the counts line), then delete the five old stylesheets and `ds.py` / `proto.py` styling.

Done when: every page is on the kit and the one stylesheet, no page-specific CSS is left, each page has a before and after screenshot at
desktop and phone width in its PR (Site preview), and the owner has signed off page by page.
