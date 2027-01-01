# Data checklist

Every table the site reads, checked one by one on 28 December 2026 (owner: "prepare list of what data we are having, let's have inventory of it, make a check list and check and clean one by one").

Run again: `CHECKLIST` in Clean peek (rows, dates and holes by month) and `SITE_AUDIT` (what is wrong inside each table).

Row counts were taken on 28 December, evening; those of the 16 tables rebuilt after the panel on 29 December.

60 tables: 31 checked with nothing left to mend, 27 with a fault mended and checked again, 1 partly complete, 2 stopped.

A panel of five experts and a sceptic went over the same tables later that day and found faults in 16 tables marked done here. The first check had looked at each table alone; most of these faults show only when two tables are set side by side.

## What insiders, big holders and large investors did

| Table | What it is | From | Rows | Companies | First | Last | Status | Note |
|---|---|---|--:|--:|---|---|---|---|
| `insider_trades` | Insider filings (promoters, directors, staff) | NSE, BSE | 29,813 | 1,812 | 2025-10-08 | 2026-12-28 | Fault mended and checked | NSE filings of 3 May to 9 June 2026 were never fetched; filings over 90 days late were dropped; a renamed company's filings counted twice (Sanginita, now Agastya). Panel, 28 Dec: the panel found 88 copies counted, share of the company wrong after splits, family moves typed as market sales |
| `deals` | Bulk and block deals | NSE, BSE | 36,794 | 3,115 | 2025-10-08 | 2026-12-28 | Fault mended and checked | BSE deals began only on 31 Aug 2026; now from Oct 2025. Panel, 28 Dec: 19 equal lines lost; share of the company ten times too high in small companies |
| `sast` | Stake filings of 5%+ holders | NSE | 5,495 | 1,132 | 2021-03-31 | 2026-12-22 | Fault mended and checked | Held only from Sept 2026; now from Oct 2025. The same trade filed twice is one row |
| `bse_sast` | Stake filings, BSE, and crossings the depositories report | BSE, NSDL and CDSL | 12,506 | 2,395 | 2025-01-16 | 2026-12-24 | Checked | BSE keys few in by hand from Dec 2026; the depositories' reports cover the rest |
| `depository_trades` | Every trade by promoters and 5%+ holders | NSDL and CDSL, through BSE | 106,092 | 1,867 | 2025-10-08 | 2026-12-25 | Fault mended and checked | Keyed by the trade since 28 Dec: BSE's own row numbers are given out afresh and had overwritten 4,700 trades (read again, 1,06,092). Thin 12 to 16 Oct 2026 at the source |
| `encumbrances` | Promoter pledges | NSE | 981 | 207 | 2023-06-03 | 2026-12-02 | Fault mended and checked | NSE's list says nothing after 2 Dec 2026; BSE's covers it. Panel, 28 Dec: pledges changed since the quarter were not shown |
| `bse_encumbrances` | Promoter pledges only on BSE | BSE | 1,015 | 136 | 2025-10-08 | 2026-12-26 | Checked |  |
| `bse_reg31` | Pledge filings as listed | BSE | 2,018 | 268 | 2025-10-08 | 2026-12-26 | Checked | 3 of 2,018 match no company |

## Who owns the company

| Table | What it is | From | Rows | Companies | First | Last | Status | Note |
|---|---|---|--:|--:|---|---|---|---|
| `shareholding` | Shareholding by quarter | NSE | 12,423 | 2,472 | 2025-09-16 | 2026-12-28 | Fault mended and checked | BSE Ltd read as failed for four quarters (another file format); 12 company-quarters have no figures file at NSE, now read from BSE |
| `bse_shareholding` | Shareholding, companies NSE does not list | BSE | 17,438 | 3,616 | 2025-07-01 | 2026-12-28 | Checked | 26 small filings give no total; older filings of small companies still being read (1,285 left) |
| `promoter_group` | Each promoter's holding | NSE | 296,516 | 2,422 | 2025-09-16 | 2026-12-28 | Checked |  |
| `bse_promoter_group` | Each promoter's holding | BSE | 169,890 | 3,526 | 2025-07-01 | 2026-12-28 | Checked |  |
| `public_holders` | Public holders over 1% | NSE | 60,686 | 2,355 | 2025-09-16 | 2026-12-28 | Fault mended and checked | Panel, 28 Dec: a split read as a holder selling. Rebuilt 29 Dec 17:38 UTC: Tech Mahindra's holders are compared after its bonus |
| `bse_public_holders` | Public holders over 1% | BSE | 106,191 | 3,457 | 2025-07-01 | 2026-12-28 | Fault mended and checked | One filing kept under BSE's code and its short name (Bright Outdoor, Sep 2026): its holders were counted twice. Right since the nightly run of 29 Dec, 18:55 UTC |

## Funds

| Table | What it is | From | Rows | Companies | First | Last | Status | Note |
|---|---|---|--:|--:|---|---|---|---|
| `mf_holdings` | What each fund house holds, month by month | The houses' own files | 252,293 | 1,525 | 2025-10-01 | 2026-11-01 | Fault mended and checked | JioBlackRock Oct 2025 to Mar 2026, Abakkus Jan, SBI Pension Feb and ICICI Pension Jul 2026 added. Houses not read yet are listed below. Panel, 28 Dec: futures signs read wrong in some houses |
| `mf_changes` | What each house bought and sold | Worked out from holdings | 239,354 | 1,521 | 2025-11-01 | 2026-11-01 | Fault mended and checked | A fund short a future took shares off its house's other funds; shares carried into a month with no file (Edelweiss, May 2026) read as sold and bought back. Panel, 28 Dec: the same |
| `mf_stock_month` | All houses together, by share and month | Worked out | 19,618 | 1,521 | 2025-11-01 | 2026-11-01 | Fault mended and checked | "% of the company" was blank for months before an ISIN change (Kotak Bank). Panel, 28 Dec: the same |
| `mf_entries_exits` | First buys, full exits and cuts of 70% or more, by fund house | Worked out | 10,766 |  | 2026-06-01 | 2026-11-01 | Fault mended and checked | Old cuts were told again every month with the whole fall in rupees (7,177 shown rows to 5,569; 5,543 on 29 Dec, the other 5,223 kept with the reason they are not shown). 23 rows match the houses' own files (PPFAS, Quant, DSP). 69 rows have no share of the company yet, nearly all new listings. Panel, 28 Dec: the same |
| `mf_scheme_changes` | The same, fund by fund | Worked out | 1,147,351 | 1,521 | 2025-11-01 | 2026-11-01 | Fault mended and checked | Adds up to the houses. Panel, 28 Dec: the same |
| `mf_scheme_month` | Each fund's month | Worked out | 16,756 |  | 2025-11-01 | 2026-11-01 | Fault mended and checked | Large months checked against the files (HDFC Flexi Cap, Feb 2026). Panel, 28 Dec: the same |
| `mf_scheme_moves` | The site's copy of the moves | Worked out | 216,110 | 1,240 | 2025-12-01 | 2026-11-01 | Fault mended and checked | Panel, 28 Dec: the same |
| `mf_scheme_coverage` | Funds read against AMFI's list | AMFI | 705 |  | 2025-10-01 | 2026-11-01 | Checked |  |
| `mf_coverage` | Funds seen against what companies file | Shareholding | 4 |  | 2025-12-01 | 2026-09-01 | Checked |  |
| `mf_unread` | Shares held by houses we do not read | Shareholding | 1,966 | 1,966 | 2025-12-01 | 2026-09-01 | Checked | 39 companies mostly unread, nearly all long delisted funds in old registers |

## Results and events

| Table | What it is | From | Rows | Companies | First | Last | Status | Note |
|---|---|---|--:|--:|---|---|---|---|
| `results` | Quarterly results | NSE | 31,725 | 2,467 | 2025-04-08 | 2026-12-28 | Fault mended and checked | A filing sent again with no figures hid the first one's (L&T, March 2025). Panel, 28 Dec: 30 later filings carried another quarter's figure. Rebuilt 29 Dec 17:37 UTC: 34 later filings held back, Titagarh's and MWL's quarters filled |
| `bse_results` | Quarterly results filed with BSE only | BSE | 8,442 | 808 | 2025-04-01 | 2026-12-28 | Checked |  |
| `bse_results_filed` | Results filings as listed | BSE | 23,611 | 4,759 | 2025-10-08 | 2026-12-26 | Checked | 1,423 of 23,611 are companies on no list we hold (not on the site) |
| `meetings` | Board meetings | NSE | 15,569 | 2,474 | 2025-07-01 | 2027-02-12 | Checked |  |
| `bse_meetings` | Board meetings | BSE | 29,943 | 4,908 | 2025-07-01 | 2027-02-12 | Checked |  |
| `actions` | Dividends, splits, bonuses, rights | NSE | 2,367 | 1,568 | 2025-10-08 | 2026-12-29 | Fault mended and checked | Sical's rights ratio typed wrong at both exchanges (11:5 for 2:9). Panel, 28 Dec: second dividend on one line lost (D-Link 27.50 and Linde 12, right since the run of 29 Dec 17:33 UTC) |
| `bse_actions` | Dividends, splits, bonuses, rights | BSE | 2,694 | 1,840 | 2025-10-09 | 2026-12-24 | Fault mended and checked | Rights issues without terms: 55 filled from a public list, used on prices only where the exchange own move agrees; 8 partly paid issues and one withdrawn left out |
| `announcement_reads` | Announcements read by the model | NSE, BSE | 4,045 | 1,604 | 2026-09-01 | 2026-10-21 | Stopped | Reader parked since 21 Oct 2026 |
| `announcement_reads_history` | The same, earlier | NSE, BSE | 10,590 | 464 | 2026-01-01 | 2026-08-21 | Stopped | Reader parked |

## Money raised and returned

| Table | What it is | From | Rows | Companies | First | Last | Status | Note |
|---|---|---|--:|--:|---|---|---|---|
| `preferential` | Private placements | NSE, BSE | 2,282 | 1,081 | 2023-05-08 | 2026-12-17 | Checked |  |
| `preferential_allottees` | Who was allotted | NSE, BSE | 19,350 | 825 | 2024-09-02 | 2026-12-25 | Checked |  |
| `preferential_lockins` | When the shares can be sold | NSE, BSE | 1,546 | 685 | 2023-05-08 | 2026-12-17 | Checked | 20 rows filed with no shares |
| `qip` | Placements with institutions | NSE, BSE | 166 | 83 | 2025-04-11 | 2026-12-26 | Checked |  |
| `qip_allottees` | Who bought them | NSE, BSE | 4,132 | 77 | 2025-04-11 | 2026-12-26 | Checked |  |
| `rights` | Rights issues | NSE, BSE | 222 | 110 | 2023-09-17 | 2026-12-17 | Checked |  |
| `buybacks` | Buybacks | NSE, BSE | 68 | 67 | 2025-11-14 | 2026-12-10 | Checked |  |
| `coming_offers` | Buybacks and share sales announced | NSE, BSE | 46 | 44 | 2026-08-31 | 2026-12-28 | Fault mended and checked | BSE-only companies added 30 Dec: 8 files read, 1 offer (Bluechip Tex, price withheld) |
| `coming_actions`, `bse_coming_actions` | Dividends, splits and record dates ahead | NSE, BSE | - | - | next 60 days | | New 31 Dec 2026 | Until then both lists were asked only up to today, so nothing showed before its day (IRCTC) |
| `filed_stakes`, `filed_pledges` | Owners' trades and pledges read from the filing itself, until the exchanges list them | NSE, BSE | - | - | last 14 days | | New 30 Dec 2026 | A filing is read in full or marked not read with the reason (`clean/reports/same_day/`) |
| `cross_check` | Two of our own tables that disagree | our tables | - | - | every evening | | New 1 Jan 2027 | The count is on the About page |
| `filed_check` | Those readings beside the exchanges' own data | as above | - | - | every reading | | New 1 Jan 2027 | Differences are on the About page |
| `daily_buybacks` | Daily buyback reports | NSE | 516 | 13 | 2026-08-13 | 2026-12-28 | Checked | Begins Aug 2026: SEBI reopened buybacks on the exchange on 1 August 2026 |
| `tenders` | Buyback, takeover and delisting offers | NSE | 241 | 149 |  |  | Checked |  |

## Market

| Table | What it is | From | Rows | Companies | First | Last | Status | Note |
|---|---|---|--:|--:|---|---|---|---|
| `market_flows` | Foreign, domestic and fund money by day | NSE, NSDL, SEBI | 8,069 |  | 2025-10-08 | 2026-12-28 | Partly | SEBI blank 24 Jul, 6 Nov, 1, 4 and 18 Dec; NSE gives domestic flows for the current day only |
| `fpi_sector_flows` | Foreign money by sector, fortnightly | NSDL | 725 |  |  |  | Checked |  |
| `price_history` | Daily prices, 13 months | NSE, BSE | 821,155 | 3,312 | 2025-11-24 | 2026-12-28 | Checked |  |
| `prices_summary_slim` | Latest price and returns | NSE, BSE | 11,911 | 11,911 | 2025-01-01 | 2026-12-28 | Fault mended and checked | Panel, 28 Dec: price paid not on the chart's basis after some splits |
| `tradability` | Shares under watch | NSE | 3,671 | 3,671 | 2026-10-05 | 2026-12-28 | Checked |  |

## Companies

| Table | What it is | From | Rows | Companies | First | Last | Status | Note |
|---|---|---|--:|--:|---|---|---|---|
| `securities` | Every company and its codes | NSE, BSE | 5,824 | 5,824 |  |  | Fault mended and checked | Panel, 28 Dec: two sizes for one company. HMT files 3.4 times its real shares: 1,814 Cr by its results, not 6,140 |
| `universe` | Companies of Rs 100 Cr and more | Worked out | 5,824 | 5,824 |  |  | Fault mended and checked | Panel, 28 Dec: the same |
| `industry` | Four-level industry | NSE, BSE | 5,812 | 5,812 |  |  | Fault mended and checked | NSE's four levels for every company it lists; one spelling a level |
| `company_snapshot` | One line a company | Worked out | 3,312 | 3,312 | 2026-10-09 | 2026-12-28 | Checked |  |

## Evidence and past

| Table | What it is | From | Rows | Companies | First | Last | Status | Note |
|---|---|---|--:|--:|---|---|---|---|
| `track_events` | Each signal and what followed | Worked out | 2,522 | 879 | 2025-10-09 | 2026-12-28 | Checked |  |
| `track_summary` | The signals' record | Worked out | 47 |  |  |  | Checked |  |
| `forward_outcomes` | Signals recorded as they came | Worked out | 533 | 325 | 2026-10-06 | 2026-12-28 | Fault mended and checked | One Kapston sale counted twice |
| `basket_positions` | Model basket | Worked out | 114 | 114 | 2026-10-06 | 2026-12-28 | Checked |  |
| `basket_nav` | Model basket by day | Worked out | 57 |  | 2026-10-06 | 2026-12-28 | Checked |  |
| `long_test` | Ten-year test | Worked out | 860 |  |  |  | Fault mended and checked | Splits and bonuses of BSE-only years were missing from its prices; 95 of 28.5 lakh daily moves now differ from the owner's Paresh file |
| `past_prices` | Month-end prices from 2016 | NSE, BSE | 316,416 |  | 2016-01-11 | 2026-12-24 | Fault mended and checked | The same |
| `past_moves` | Insider and large trades from 2016 | NSE, BSE | 66,267 |  |  |  | Fault mended and checked | Returns after each trade carry the same fault |
| `past_years` | Bought and sold by year | NSE, BSE | 6,578 |  |  |  | Checked |  |

## Still missing, and what would fill it

| What | Missing | Way to fill it |
|---|---|---|
| Baroda BNP funds | Oct 2025 to Sep 2026 | The house's "Monthly Portfolio - all funds" Excel for each month (with quantities; the "Holdings and Exposure" sheet has percentages only). Ask its investor service by email, or download on a phone |
| Union, Angel One funds | All months | The monthly portfolio Excel of each fund; factsheets carry percentages only |
| Navi funds | Before Nov 2026 | One link of any fund a month is enough to find that month's others |
| Bandhan funds | Two funds of Dec 2025 (Innovation, Multi Asset Allocation) | Their page gives no file; November's holdings stand in, marked |
| Edelweiss funds | May 2026 | The month's file |
| Aditya Birla | April 2026 futures | The month's derivatives sheet |
| Pension funds: Kotak, UTI, Tata | All months | The monthly holdings from each site; Kotak and UTI show a browser check, not got round; Tata's list does not load |
| Shareholding | Omkar Speciality Chemicals, June 2026 (the other 11 quarters NSE has no figures for are read from BSE) | A filing at either exchange; none is there |
| Mutual fund flows by day | 24 Jul, 6 Nov, 1, 4 and 18 Dec blank at SEBI | Nothing to fetch; asked again each night |
| Domestic flows by day | Before about mid October 2026 | NSE gives the current day only; no official past list found |
| Announcement reader | After 21 Oct 2026 | Parked by the owner |
