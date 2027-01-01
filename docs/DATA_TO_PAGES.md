# From data to pages

Pages are derived from the data, not the other way round (owner, 08 Oct 2026).
Step 1 lists every dataset, available or pending, with what it really holds.
Step 2 lists what each dataset (alone or joined) can tell an investor. Step 3
turns those answers into sections. Step 4 groups sections into pages by when
and why an investor opens them. A section is built only when its data is in;
until then it is listed here as pending, not replaced with something else.

Status: **In** = collected and cleaned; **Raw** = collected, not cleaned;
**Pending** = not collected yet (see `docs/TODO.md`).

## Step 1: datasets

| # | Dataset | Fields that matter | Coverage | Status |
|---|---|---|---|---|
| D1 | Insider trades (SEBI PIT) | person, role (19% blank), mode, side, shares, value, holding before/after, trade dates, intimation date (NSE; BSE from its insider CSV), broadcast time (BSE: day only) | NSE from 03 May 2026 nightly; BSE nightly (page capture + the last 10 days from BSE's insider CSV) | In |
| D1h | Insider trades, history | same, older names | NSE 08 Oct 2025 - 02 May 2026 (the one-year window); BSE from 08 Oct 2025 (BSE's insider CSV, `scripts/bse_history_backfill.py`) | NSE In (backfill 08 Oct); BSE coded 12 Oct, waits on the BSE History Backfill run |
| D2 | Bulk and block deals | client, side, shares, price, date, feed | NSE + BSE, 90-day window nightly | In |
| D2h | Bulk and block, history | same | NSE from 08 Oct 2025; nightly now reads the uncapped CSV. BSE from 08 Oct 2025 (`BulkDealData_ng`), and its last 10 days nightly | NSE In (backfill 08 Oct, redone 09 Oct); BSE coded 12 Oct, waits on the BSE History Backfill run |
| D3 | SAST Reg 29 | acquirer, promoter flag, 29(1)/29(2), action, mode, shares and % acquired/sold, stake after | NSE, from 07 Oct 2026 (10-day windows); BSE from 08 Oct 2025 (history run) and 30-day windows nightly, a disclosure on both shown once | NSE In; BSE coded 12 Oct |
| D4 | Corporate actions | purpose (buyback, bonus, split, rights, dividend), ex/record date, ratio, rights premium (NSE only), dividend | NSE, from 07 Oct 2026; BSE from 08 Oct 2025 (history run) and nightly, an action on both shown once | NSE In; BSE coded 12 Oct |
| D4b | Buybacks | tender offers: offer price, shares sought and tendered, offer dates (NSE tender-offer list, from 2015); open market: daily buyback reports (no price); matched to D4 by symbol and record date | NSE, nightly (12 Oct 2026) | In (open-market price only in PDFs) |
| D5 | Board meetings | meeting date, purposes (results, dividend, buyback, bonus, fund raising, split, rights, preferential) | NSE, up to 60 days ahead; past months by backfill (`--from`, from 01 Jul 2025) | In |
| D6 | Shareholding pattern | promoter %, public % (free float), employee trusts %, promoter pledged and encumbered shares (XBRL); promoter 0% as filed where a company has no promoter group | NSE, latest quarter of every company (TODO F) | In |
| D6m | Promoter-group members | every promoter and promoter-group member by name, sub-category (individual or HUF, body corporate, trust, government, foreign), shares, % (Table II of the same XBRL); insider filings linked by identity (`promoter_group_id`) | NSE; new filings nightly, latest quarter of every company after the catch-up | In (from 12 Oct 2026; catch-up run after merge) |
| D7 | Preferential issues | in-principle: board date, allottee category, consideration, amount; XBRL: instruments, securities proposed, ICDR minimum price and relevant date as filed, every proposed allottee; listing: offer price, shares allotted, allotment, listing and trading-approval dates; XBRL: filed lock-in lines | NSE latest 100 per stage a day as snapshots, plus every filing by date window from 12 Oct 2026 (NSE events job, history by a `--days 550` run); BSE has no amounts or prices | Clean (12 Oct, `insiders_clean/issues.py`); XBRL from the first issues run |
| D8 | Rights issues | in-principle: board date, amount, consideration; listing stage | as D7 (XBRL not read: it adds only the security type) | Clean (12 Oct) |
| D8q | QIPs | in-principle: board and shareholder approval dates, amount; listing: bid dates, relevant date, floor and issue price, discount, shares, allottee count, amount; XBRL: each allottee with category and % of the issue | NSE filings by date window (`corporate-further-issues-qip`, confirmed 12 Oct 2026) | Clean (12 Oct, `issues.clean_qip`) |
| D9 | Market cap | per symbol, daily | NSE PR file + BSE list | In |
| D10 | Securities | ISIN, NSE symbol, BSE code, name, sector, industry, size bucket | NSE/BSE lists nightly + VR export | In |
| D10i | Industry classification | four official levels (macro, sector, industry, basic industry) per ISIN, with the source (NSE, else BSE, else the VR export) | NSE quote API and BSE quote header (BSE 4 at a time), at most 400 per exchange a night (`scripts/industry.py`, from 19 Nov 2026). 21 Nov: 4,835 companies with four levels; 867 NSE-only companies on the VR export's two (NSE refuses GitHub's runners); 40 with no class | In (Results, Funds, Dashboard filters and sectors) |
| D11 | Prices | daily OHLC, volume, value, prev close; split/bonus adjusted summary (close, 52-week high/low, 90/180-day change, size bucket) | NSE + BSE UDiFF bhavcopy from 1 Jan 2025, nightly; NSE daily market cap; Nifty 500 and other NSE index closes | In: on every page with a price (CMP, 52W range, × a day's trade); adjusted for splits, bonuses and filed demergers (`docs/CLEAN_LAYER.md`, Price adjustment) |
| D12 | Trading calendar | NSE sessions, special sessions | from 30 Sep 2024, extends nightly | In |
| D13 | Measured outcomes | returns after each signal from broadcast time, after costs, with case counts | from D1h + D2h + D11 | Pending (TODO 7) |
| D15 | Tradability | NSE ASM / GSM / ESM stage, IBC code, trade for trade, SME, price band, circuit-locked days (20 sessions) | NSE, daily snapshots from 12 Oct 2026; series and circuit days from the bhavcopy | In (no suspended list: NSE's ends in 2012) |
| D16 | Announcements (Reg 30 and the rest) | subject, NSE one-line text / BSE category, subcategory and headline, attachment link and size, broadcast time, market (NSE main board, NSE SME, BSE) | NSE (both boards) and BSE, nightly (`announcement-collect.yml`, no AI) | Raw and archive; no page reads it (the reader is parked, 15 Nov) |
| D16r | Announcement reads | per filing: category, values each with its quote and evidence (`exact` or `table`), values held back with the reason, second reader's agreement, reader and prompt version; read once across exchanges | useful groups of today and yesterday, companies of Rs 100 Cr and up | Off: AI cards off the site from 21 Oct, reader parked 15 Nov; `/filings` redirects to Today. Tables kept (`announcement_reads`) |
| D14 | Named-investor aliases | curated list mapping spellings of known investors and funds to one name (`insiders_clean/investor_aliases.csv`) | grows as names are checked | In (`investor_group` on deals) |
| D17 | Results | quarter and year to date: revenue (each layout's own line, `revenue_basis`), profit, EPS; standalone and consolidated; revisions | NSE integrated-filing XBRL, broadcasts from 8 Apr 2025; banks and insurers from 20 Nov 2026, Ind AS 117 insurers and same-period contexts from 21 Nov (rebuild pending) | In (NSE only; BSE-only companies not read) |
| D18 | Fund month-end portfolios | per house, scheme and ISIN: shares, value; changes month on month; AMFI scheme count check | 44 mutual fund houses and 7 NPS pension fund managers (`collectors/mf_portfolios/houses.py`); not collected and why: `houses.NOT_COLLECTED` | In (equity lines only) |
| D19 | Market flows | NSE provisional FII/DII a day, NSDL FPI daily and fortnightly by sector, SEBI mutual fund trends | nightly from 19 Nov 2026 (NSE's provisional figures: the latest day only, no history); history by the Market flows backfill from 2025-10-08 (`market-flows.yml`; its run not confirmed here) | In |
| D20 | Public shareholders over 1% | holder, type, shares, % of the company, per quarter (shareholding XBRL Tables III and IV) | NSE companies; BSE-only not read | In |
| D21 | Encumbrances (SAST Reg 31) | lender, pledge type, shares, % of the company, holding after | NSE | In (Stakes) |

## Step 2: what the data can answer

| Investor question | From | Status |
|---|---|---|
| Is this insider trade a real decision to buy or sell? | D1 mode and side | In |
| Is it big for this company? | D1 value with D9 (% of mcap), D6 (% of float), D1 holding change | In; % of float partial |
| Is one person building a position over weeks? | D1 per person, 30/90 days | In |
| Are several decision-makers buying together? | D1 roles, D6m (the promoter group counts once), 30 days | In |
| Is the buyer someone who trades every year at the same time (routine)? | D1h, 3 years per person | Pending (D1h) |
| Did they disclose on time? | D1 dates with D12 | In (NSE) |
| Who took the other side of a big sale, and was the seller a promoter? | D2 pairs with D1 roles | In |
| Which funds are accumulating, and in which small caps? | D2 without market makers, D9 | In |
| Is an outside fund or investor crossing 5% or adding 2%+? | D3 | In |
| Is the promoter borrowing against shares? Is it rising? | D6 pledge %; D1 pledge filings | Partial (D6 coverage) |
| Is the company about to raise money, buy back, split? | D5 | In |
| Did the insider buy as soon as the trading window reopened after results? | D1 with D5 results dates, D12 | In (marked; to be measured) |
| Did promoters get shares cheap or pay up? | D7 offer price with D11 (ICDR minimum, market price) | In vs the market price now; ICDR minimum pending (D11 VWAP) |
| When can preferential shares be sold (supply overhang)? | D7 trading-approval date + lock-in rule (promoters 18 months, others 6) | In, for allotments matched to their approval |

| Did promoters get shares cheap or pay up? | D7 offer price with the filed ICDR minimum, our VWAP estimate (D11) and the market price | In: filed minimum on matched allotments, our estimate where the relevant date is filed and 90 sessions are in D11 |
| Who gets the shares? | D7 In-Principle XBRL allottees | In (promoter status per allottee is not filed; the issue's category is shown) |
| When can preferential shares be sold (supply overhang)? | D7 filed lock-in lines, else the rule (promoters 18 months, others 6) from trading approval | In: filed lines for any allotment with a parsed XBRL; the rule for matched ones |
| Who bought a QIP, at what discount? | D8q | In |
| Rights issue terms and dates | D4 ratio/premium, D8 stages | D4 In, D8 pending |
| Buyback price vs market, tender or open market | D4b + D11 | In (tender price vs the market now; open-market price not in structured data) |
| Where is the price vs the 52-week high and 200-day average? What did the insider pay vs now? | D1 price with D11 | Pending (D11) |
| Has this kind of signal worked before? This person? This fund? | D13 | Pending |

## Step 3: sections (each from the answers above)

| Section | Built from | Status |
|---|---|---|
| S1 Open-market insider buys and sells, sized (% of mcap, % of float, holding change), tranches combined | D1, D9, D6 | In (float partial) |
| S2 Non-market filings archive (ESOP, gifts, transfers, preferential, schemes) | D1 | In |
| S3 Pledge filings | D1 | In |
| S4 Spotlight: one person 0.15%+ of mcap in 30 days | D1 | In |
| S5 Float absorbers: 0.5%+ in 90 days | D1 | In |
| S6 Clusters: 2+ decision-makers (the promoter group once, each director/KMP once) | D1, D6m | In |
| S7 Promoter selling | D1 | In |
| S8 Late filings, by X trading days, per step | D1, D12 | In (NSE) |
| S9 Handshakes: seller, absorbing buyers, promoter seller flag | D2, D1 | In |
| S10 Funds accumulating small caps | D2, D9 | In |
| S11 Fund / person footprint across companies | D1, D2 | In |
| S12 Outside 5% holders moving (SAST) | D3 | In |
| S13 Promoter holding and pledge, latest quarter and trend | D6 | Partial |
| S14 Upcoming catalysts: fund raising, preferential, buyback, bonus, split, results | D5 | In |
| S15 Corporate actions: rights (ratio, price), bonus, split, dividend, buyback (price vs market, route) | D4, D4b, D11 | In |
| S25 Window-open buys: open-market buys in the first 5 sessions after the trading window reopened | D1, D5, D12 | In (mark and filter on Insider trades, Company timeline) |
| S16 Preferential pipeline: announced, approved, allotted, listed; promoter or not; amount | D7 | In (NSE; allottee and amount only where the allotment is matched to its approval) |
| S17 Preferential price vs ICDR minimum and market | D7, D11 | In vs the market price now; ICDR minimum pending (needs VWAP) |
| S18 Lock-in expiry calendar | D7 | In (matched records only; promoters 18 months, others 6, from trading approval) |

| S15 Corporate actions: rights (ratio, price), bonus, split, dividend, buyback | D4 | In |
| S16 Preferential pipeline: announced, approved, allotted, listed; promoter or not; amount; proposed allottees | D7 | In (NSE; allottee category, amount and filed minimum only where the allotment is matched to its approval) |
| S17 Preferential price vs ICDR minimum and market | D7, D11 | In: filed minimum, our 90/10-session VWAP estimate beside it (labelled), market price now |
| S18 Lock-in expiry calendar | D7 | In: filed lock-in lines where the listing XBRL has them, the rule (promoters 18 months, others 6) on matched records otherwise, labelled |
| S18q QIPs: approvals, allotments (issue vs floor price, discount, amount), allottees by category | D8q | In (Capital raises page; not yet on the Company page) |
| S19 Price context: CMP vs 52W high and 200-day average, price paid vs today | D1, D11 | Pending |
| S20 Price chart with filings marked at broadcast date | D11, D1-D5 | Pending |
| S21 Track record by signal, person and fund | D13 | Pending |
| S22 Data health: removed, held back, unmatched, calendar | cleaning report | In |
| S23 Held back for a look, with reasons | D1 flags | In |
| S24 Named-investor tracking | D2, D3, D14 | Pending |
| S25 Tradability badges: amber flags under the company name on Screener, Actions, Latest session and Company; a column for signals, never a filter | D15 | In |

## Step 4: pages, grouped by when and why an investor opens them

The plan of 08 Oct 2026, kept as written; the pages on the site now are in "The site on 21 Nov 2026" below.

| Page | Why it is opened | Sections |
|---|---|---|
| Today | Every morning: what happened in the last session | S1 (session), S4 crossed today, S6 formed today, S9 (session), S12 (session), S14 (next days), S23 |
| Screener | Looking for ideas: which companies show accumulation now | One row per company combining S1, S4, S5, S6, S7, S13 badges; S19 columns when D11 is in |
| Insider trades | Checking filings in detail | S1, S2, S3, S8, S25 |
| Deals & stakes | Following institutional money | S9, S10, S12, S24 later |
| Capital raises | Dilution and funding terms | S14, S15, S16-S18, S18q |
| Company | Deciding on one stock | S1, S7, S9, S12, S13, S14, S15, S16, S19, S20 for that company, one timeline; before 8 Oct 2025 the ten-year history (`artifacts/past_*.parquet`) |
| Person or fund | Judging who is buying | S11, S21 for that name |
| Track record | Trusting a signal | S21 |
| Data | Trusting the numbers | S22 |

## The site from 27 Dec 2026 (`streamlit_app/screens/plain/`)

The plain pages read the same clean tables as the full ones; `docs/SITE_INVENTORY.md` lists the tables behind each. `screens/facts.py` joins one company's facts once (trades, funds, foreign holders, results, pledges,
shares coming free) and `insiders_clean/plain_words.py` turns them into sentences, so This week, My stocks and the company page cannot disagree.

## The site on 21 Nov 2026 (`streamlit_app/app.py`, `streamlit_app/data/store.py`)

Every page reads `clean/current/{table}.parquet` (cut to the study universe on read) and the precompute artifacts
(`artifacts/prices_summary_slim.parquet`, `artifacts/company_snapshot.parquet`, `artifacts/track_summary.parquet`).
`screens/ctx.py` loads the common set: `insider_trades`, `deals`, `securities`, `sast`, `bse_sast`, `actions`,
`bse_actions`, `meetings`, `shareholding`, `bse_shareholding`, `preferential`, `rights`, `tradability`, `encumbrances`,
`results`, and the price summary. Dated pages share one date control (`ui/dates.py`: presets, Custom range, in the
address as `?range=` or `?from=&to=`; Today a single day, `?day=`; the Calendar runs forward), clamped to the product
window (from 8 Oct 2025).

| Page (address) | Tables | Date control |
|---|---|---|
| Dashboard (`/`, default) | `insider_trades`, `deals`, `sast`, `results`, `market_flows`, `fpi_sector_flows`, `mf_stock_month`, `industry` (else `securities` sectors), `meetings`, `actions`, track summary | range, default 1M (insider, deal and SAST figures); own tabs on flows (day, week, month, quarter), funds (month-ends) and FPI sectors (fortnights); results keep their season |
| Today (`/today`) | the ctx set, `market_flows`, `mf_stock_month` | one day |
| Ideas (`/ideas`, 17 Dec 2026) | the ctx set (eligible insider trades, `shareholding` with BSE's, `deals`, `results`, price summary), `tradability`, `bse_results_filed`, track summary; its buy and avoid cards are stamped nightly into `ledger/ideas/` (precompute) | none: the last 30 days of filings, 14 of deals, 90 for others' selling |
| Insiders (`/insiders`) | `insider_trades`, price summary; `filed_stakes` for "Just filed" (owners' market trades the insider list does not have yet) | range |
| Funds (`/funds`) | `mf_stock_month`, `mf_changes`, `mf_scheme_month`, `mf_scheme_moves`, `mf_scheme_coverage`, `industry`, `deals` (month to date), `shareholding`, `mf_unread` (stocks held mostly by houses we don't read), price summary | month end, or 3/6/12-month windows, or YTD |
| New and exits (`/new-and-exits`, 28 Dec 2026) | `mf_entries_exits` (everything on the page: rows, reasons left out, houses compared), price summary and `industry` for the size and sector filters | month end, the last 6 |
| Foreign investors (`/foreign-investors`, 28 Nov 2026) | `market_flows` (NSDL daily, NSE latest day), `fpi_sector_flows`, company snapshot (`fpi`, `fpi_change_pts`, `fpi_quarter`, `market_cap`, `mcap_bucket`), `public_holders` (type `fpi`), `deals` (client type `fpi`, month to date, 1W to 1Y), `shareholding` (FPI % two and four quarters back), `industry`, price summary | tabs per part, cut as its source is released: flows by day, week, month or quarter; sectors a fortnight, 1M (default) to 1Y; holdings 1, 2 or 4 quarters; deals month to date, 1W to 1Y |
| Deals (`/deals`) | `deals` | range |
| Stakes (`/stakes`) | `sast`, `bse_sast`, `encumbrances`, with `filed_stakes` and `filed_pledges` until those lists have the filing, `bse_reg31` (BSE's Reg 31 filings, listed with the PDF, not read) | range |
| Offers (`/offers`) and Warnings (`/warnings`): Coming up, buying from the market, new shares on sale | `coming_offers`, last price paid from `qip` | today on |
| Offers, Dates and the company page: takeover offers | `takeover_offers`, `shareholding` (how much of the public's shares the offer could take), prices | offers that are on; the fixed dates only on Dates |
| Offers, Dates and the company page: rights issues, leaving the exchange | `holder_offers`, prices (what a right is worth and what doing nothing costs: arithmetic on today's price) | on or planned; finished BSE-only rights issues join the "To shareholders" list, 90 days |
| Situations (`/situations`) | `tenders`, `rights`, `qip`, `preferential` | range, default 3M |
| Results (`/results`) | `results`, `industry` (else `securities`), price summary (size bucket) | a financial-year quarter |
| Calendar (`/calendar`) | `meetings`, `actions`, `preferential`, `preferential_lockins`, `buybacks` | forward range |
| Filings (`/filings-all`) | the ctx set, `buybacks`, `preferential_allottees`, `preferential_lockins`, `qip`, `qip_allottees` | range, or one day |
| Companies (`/company?symbol=`; a BSE code for BSE-only companies) | the ctx set, `promoter_group`, `public_holders`, `mf_stock_month`, `mf_changes`, `mf_unread`, `buybacks`, `preferential_allottees`, `qip`, `bse_results_filed` (when NSE has no quarter: the BSE filings, not read), company snapshot, price history | range |
| Investors (`/investors`) | `deals` (`insiders_clean/investors.py`) | range |
| Data health (`/data-health`) | the nightly reports (`reports/nse_events/latest_all.json`, `clean/reports/`) | – |
| People & funds (`/entity?id=`, hidden) | the ctx set, `public_holders` | range |
| Hidden, at their addresses: Watchlist, Screener, Raises, Holders, Sectors, Risks, Investor flows, Evidence, Data quality | as built 12 Nov (`screens/more_pages.py`, `pages.py`, `investors.py`, `track_record.py`, `data_status.py`) | – |

`store.TABLES` (it sizes the table cache) lists the tables above except `tenders`, which Situations reads all the
same. Not on any page: the announcement tables (reader parked), `mf_scheme_changes` (too large for the site's memory;
`mf_scheme_moves` is its cut).

## What this changes (08 Oct plan)

- Today gains S12 (outside 5% holders) and S14 (catalysts in the next days):
  both are in, and neither was on the page.
- Capital raises waits for D7/D8 cleaning for its core (S16-S18); until then
  it shows S14 and S15 and states that the pipeline is pending.
- Cleaning D7/D8 (TODO 11) moves up: it unlocks three sections, and its data
  (offer price, allotment and trading-approval dates) is already collected.
- Shareholding coverage (TODO 5) moves up: % of float and pledge appear on
  four pages.

## Data the card context needs (16 Oct; design in `docs/ANNOUNCEMENT_READER.md`)

| Context | Data | Source | State |
|---|---|---|---|
| Size against revenue, growth, margins | Quarterly results, 12 quarters | NSE integrated-filing XBRL (Ind AS); banks, NBFCs, insurers and BSE-only companies still to do | Partial (one year) |
| Debt before and after, net worth, cash | Balance sheet lines with their dates | The same XBRL | Not extracted |
| Dilution, warrants | Shares outstanding, outstanding warrants and convertibles | Shareholding XBRL; preferential in-principle XBRL | Shares yes; convertibles not checked |
| Discount or premium to market | Price, market cap, volume-weighted reference price | Our price layer | Have (BSE-only names have no market cap) |
| Order book, capacity, ratings over time | Ledger of earlier cards | The reader's own cards | Not built |
| Management commentary, guidance | Concall transcripts, presentations | Exchange filings (archived since 15 Oct, text cached) | Collected, not read |
| Subsidiaries, segments, risks | Annual reports | Source not probed | Not collected |
