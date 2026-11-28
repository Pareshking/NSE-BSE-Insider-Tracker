# Benchmark review: tipsheet.markets (28 Nov 2026)

Step 1 of TODO item 20 (the page-by-page redesign; owner, 28 Nov 2026: "check all the pages of the benchmark, our own theme
file, common elements across the pages, more beautiful"). Principles are taken, not its look, wording, colours or code
(as `docs/DESIGN_V3.md`, "Redesign of Today", 12 Nov). The site is an NSE market-data and macro research site with about
70 pages in 12 sections; it has no insider-trades page.

## What was read, and what could not be seen

13 public pages were fetched as text (markdown) on 28 Nov 2026 by a delegated reader: home, `/indices/`,
`/indices/nifty-50/`, `/events/`, `/flows/`, `/ownership/`, `/funds/`, `/questions/price/`, `/activity/cash/`, `/fo/`,
`/about/`, `/glossary/`, `/search/` (a shell: results are drawn by script). Several long pages were read only in part
(verbatim for the first ~40k characters, a summary for the rest; the end of `/events/` not at all).

**Not visible in that form, so not stated here:** font families and sizes, the exact colours and palette, column layout and
spacing, the page's HTML head and media queries, and what it does on a phone. Charts are drawn by script, so chart types
come from captions and text alternatives. **Step 1 is not finished until those are looked at in a browser** (a screenshot
pass at desktop and phone width; the repo's Site preview and Playwright do this for our own pages).

## Page kinds and what each does

| Kind (page) | What it does | Take |
|---|---|---|
| Home | A dated headline of the day's news ("The Nifty 50 fell 1.1%; ..."), a dek with two figures, then small charts on one scale, a row of "Today" chips with sparklines, ranked top-5 lists, an agenda of what is coming, then long sections with a jump list | The news as the first line; a data-date pill; one shared scale for charts that are compared |
| List (`/indices/`) | A counted dek; segmented tabs with counts; a Returns / Trend-and-risk toggle; a search box; sortable columns; a row-count line; "Show all 125" | Tabs with counts, a view toggle, "N shown, sorted by X", preview then show-all |
| Detail (`/indices/nifty-50/`) | Name as the headline, a fact-led dek, a data date, five stat tiles (trend, rank, below high, valuation percentile, 1-year return), then sections in a fixed order: returns, year by year, falls, holding periods, risk, valuation, holdings, models, sources | One fixed section order for every company; stat tiles that carry their own context |
| Calendar (`/events/`) | Four key-date tiles ("in N days"), a universe toggle (Top 200 / 500 / All), event-type legend chips, a month switch and a week grid, rows of ticker, name and event type | Key dates as tiles; a universe toggle; a legend that is also the filter |
| Flows (`/flows/`) | A question as the headline, one KPI with "what it is / how to read it", a usual-range band, then question-headed sections and tables; a bulk and block deals table with show-all | Question headings; a caption pair on every chart |
| Ownership (`/ownership/`) | Five tiles (FII, DII, MF, retail, promoter), each with the value, the same a year ago and a status tag ("record high", "inside its usual range"); pledge bands then a sortable table; a "workings" block (method, data, read with) | Every number against its prior period and its usual range; a dash for no value, explained |
| Funds (`/funds/`) | Eight at-a-glance tiles with a period label and a percentile phrase; charts with a stated finding, slope, n | A tile is never a bare number |
| Verdict (`/questions/price/`) | A question, a one-word verdict from a vote of measures, a three-point scale with today, a month ago and a year ago, evidence rows tagged Primary / Supporting / Context | The evidence list and role tags; **not** the one-word verdict (below) |
| About, Glossary | A reading-width page of method, sources, what is not published, "not advice"; a glossary with a plain definition, how the site uses the term, an example and cross-links | A glossary (lakh, crore, SAST, promoter group, PIT) and one method page |

## Components it names, and ours today

Page head (eyebrow, headline, dek, audience line, data date); stat tile (label, figure, prior-year line, percentile or usual range);
chart block (finding, chart, "What it is", "How to read it", source line, Method link, a control row: Table, CSV, JSON, Share image);
sortable table with "Show all N rows", a dash for no value and an oldest-first toggle; heatmap table; segmented tabs with counts;
ranked top-5 list; key-date tile; role tag and status tag; top bar with a data-date pill and a section strip under it; footer sitemap.

Ours: `ui/ds.py` (`head`, `stats`, `section`, tags), `ui/kit.py`, `ui/table.py`, `screens/proto.py` (`_qa`, `_table`, `_strip`, `_chip`),
`ui/charts.py`, `ui/lwchart.py`, tokens in `ui/theme.py` and five stylesheets. The same part is drawn in more than one place (a stat tile is
`ds.stats` on some pages and `dashboard._card` on the Dashboard; a table is `ui/table.py` through `kit.table` on some pages and `proto._table` on others): the redesign's shared kit is one of each.

## Take (principles, mapped to this site)

1. **Dated sentence first.** Every page opens on a finding in words with its date, then one line of context (we do this on Today, Funds and Foreign investors; make it the page head everywhere).
2. **A number is never alone.** Each tile shows the same figure for the period before and where it sits against its usual range. Needs history: insiders and deals from 8 Oct 2025 only, so "usual range" is a short window and says so.
3. **A caption pair and a source line on every chart**: what it is, how to read it, where it comes from (our "evidence status" rule, `docs/PRODUCT.md`, goes here as a tag beside it).
4. **Tabs with counts and one view toggle** for filtering, a search box on long lists, "N shown, sorted by X", preview then show-all.
5. **A fixed section order on the company page**, so a reader learns it once.
6. **Shallow navigation.** Our bar already holds 8 pages and a More menu; keep it.
7. **A glossary and one method page** instead of jargon inline; units (lakh, crore) explained once.
8. **A dash for no value, explained in a line** (we use one already on Funds).

## Do not take

- **Verdict words from a vote of measures** ("Expensive"). Our rule is that every signal shows its evidence status and nothing is ranked above what the track record supports (`docs/PRODUCT.md`, rules 4 and 7).
- **The repeated full sitemap** (about 150 links on every page). It buries the content.
- **19-column tables with no grouping.** Ours need a column-visibility control and a sticky first column on a phone.
- **Statistics jargon on the first screen** (test names, registration ids). Method belongs one layer down.
- **Chart pages that are empty without script.** Keep a table beside each chart.
- **The first-person voice** of its About page.

## Decisions for the owner (before page 1 is rebuilt)

1. **Look.** Keep the 19 Nov look (white page, ruled sections, a serif for headlines) and rebuild the parts on one kit, or move the look as well? The benchmark's look is not known from text (see above).
2. **Dark theme.** The benchmark has one. Tokens in `ui/theme.py` can carry it; it doubles the screenshot checks.
3. **Download and share controls** (Table, CSV, JSON, image) on every chart: they are cheap to add and expose our clean tables. Wanted? The data is the exchanges' own; the repo is public (CLAUDE.md rule 3).
4. **A glossary page and a method page** in the bar, under More, or only in the footer.
5. **Order of the rebuild.** Proposed: the kit first (page head, tile, chart block, table, tags, empty state), then Dashboard, Today, Funds, Foreign investors, Insiders, Deals, Stakes, Situations, then the More pages and the company page.
