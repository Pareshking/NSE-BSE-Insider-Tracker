# Data checklist

Every table the site reads, checked one by one on 28 December 2026 (owner: "prepare list of what data we are having, let's have inventory of it, make a check list and check and clean one by one").

Run again: `CHECKLIST` in Clean peek (rows, dates and holes by month) and `SITE_AUDIT` (what is wrong inside each table).

Row counts were taken on 28 December before the missing months were filled.

59 tables: 42 checked with nothing left to mend, 11 with a fault found and mended on 28 December whose rebuilt table is still to be checked, 4 partly complete, 2 stopped.

## What insiders, big holders and large investors did

| Table | What it is | From | Rows | Companies | First | Last | Status | Note |
|---|---|---|--:|--:|---|---|---|---|
| `insider_trades` | Insider filings (promoters, directors, staff) | NSE, BSE | 28,584 | 1,800 | 2025-10-08 | 2026-12-24 | Fault mended, rebuilt table to be checked | NSE filings of 3 May to 9 June 2026 were never fetched; filings made over 90 days late were dropped |
| `deals` | Bulk and block deals | NSE, BSE | 23,519 | 2,369 | 2025-10-08 | 2026-12-24 | Fault mended, rebuilt table to be checked | BSE deals began only on 31 Aug 2026; being fetched from Oct 2025 |
| `sast` | Stake filings of 5%+ holders | NSE | 957 | 392 | 2025-01-29 | 2026-12-22 | Fault mended, rebuilt table to be checked | Held only from Sept 2026; now from Oct 2025. The same trade filed twice is one row |
| `bse_sast` | Stake filings, BSE, and crossings the depositories report | BSE, NSDL and CDSL | 12,671 | 2,401 | 2025-01-16 | 2026-12-24 | Checked | BSE keys few in by hand from Dec 2026; the depositories' reports cover the rest |
| `depository_trades` | Every trade by promoters and 5%+ holders | NSDL and CDSL, through BSE | 106,092 | 1,859 | 2025-10-08 | 2026-12-25 | Checked | Thin 12 to 16 Oct 2026 at the source |
| `encumbrances` | Promoter pledges | NSE | 981 | 207 | 2023-06-03 | 2026-12-02 | Checked | NSE's list says nothing after 2 Dec 2026; BSE's covers it |
| `bse_encumbrances` | Promoter pledges only on BSE | BSE | 999 | 134 | 2025-10-08 | 2026-12-22 | Checked |  |
| `bse_reg31` | Pledge filings as listed | BSE | 2,018 | 268 | 2025-10-08 | 2026-12-26 | Checked | 3 of 2,018 match no company |

## Who owns the company

| Table | What it is | From | Rows | Companies | First | Last | Status | Note |
|---|---|---|--:|--:|---|---|---|---|
| `shareholding` | Shareholding by quarter | NSE | 12,422 | 2,472 | 2025-09-16 | 2026-12-26 | Fault mended, rebuilt table to be checked | BSE Ltd read as failed for four quarters (another file format); 12 company-quarters have no figures file at NSE, now read from BSE |
| `bse_shareholding` | Shareholding, companies NSE does not list | BSE | 16,352 | 2,634 | 2025-07-01 | 2026-12-27 | Checked | 26 small filings give no total |
| `promoter_group` | Each promoter's holding | NSE | 296,448 | 2,422 | 2025-09-16 | 2026-12-26 | Checked |  |
| `bse_promoter_group` | Each promoter's holding | BSE | 140,353 | 2,582 | 2025-07-01 | 2026-12-25 | Checked |  |
| `public_holders` | Public holders over 1% | NSE | 60,639 | 2,354 | 2025-09-16 | 2026-12-26 | Checked |  |
| `bse_public_holders` | Public holders over 1% | BSE | 100,721 | 2,529 | 2025-07-01 | 2026-12-27 | Checked |  |

## Funds

| Table | What it is | From | Rows | Companies | First | Last | Status | Note |
|---|---|---|--:|--:|---|---|---|---|
| `mf_holdings` | What each fund house holds, month by month | The houses' own files | 243,034 | 1,524 | 2025-10-01 | 2026-11-01 | Partly | Houses not read yet are listed below |
| `mf_changes` | What each house bought and sold | Worked out from holdings | 228,498 | 1,520 | 2025-11-01 | 2026-11-01 | Fault mended, rebuilt table to be checked | A fund short a future took shares off its house's other funds (Tata and Kotak: Airtel, Adani Enterprises) |
| `mf_stock_month` | All houses together, by share and month | Worked out | 19,361 | 1,520 | 2025-11-01 | 2026-11-01 | Fault mended, rebuilt table to be checked | "% of the company" was blank for months before an ISIN change (Kotak Bank) |
| `mf_scheme_changes` | The same, fund by fund | Worked out | 1,110,054 | 1,520 | 2025-11-01 | 2026-11-01 | Checked | Adds up to the houses |
| `mf_scheme_month` | Each fund's month | Worked out | 16,297 |  | 2025-11-01 | 2026-11-01 | Checked | Large months checked against the files (HDFC Flexi Cap, Feb 2026) |
| `mf_scheme_moves` | The site's copy of the moves | Worked out | 206,783 | 1,251 | 2025-12-01 | 2026-11-01 | Checked |  |
| `mf_scheme_coverage` | Funds read against AMFI's list | AMFI | 692 |  | 2025-10-01 | 2026-11-01 | Partly | Bandhan October 2025 is short |
| `mf_coverage` | Funds seen against what companies file | Shareholding | 14 |  | 2025-10-01 | 2026-11-01 | Checked |  |
| `mf_unread` | Shares held by houses we do not read | Shareholding | 2,010 | 2,010 | 2025-10-01 | 2026-11-01 | Checked | 39 companies mostly unread, nearly all long delisted funds in old registers |

## Results and events

| Table | What it is | From | Rows | Companies | First | Last | Status | Note |
|---|---|---|--:|--:|---|---|---|---|
| `results` | Quarterly results | NSE | 31,722 | 2,467 | 2025-04-08 | 2026-12-26 | Checked |  |
| `bse_results` | Quarterly results filed with BSE only | BSE | 8,441 | 808 | 2025-04-01 | 2026-12-21 | Checked |  |
| `bse_results_filed` | Results filings as listed | BSE | 23,611 | 4,759 | 2025-10-08 | 2026-12-26 | Checked | 1,423 of 23,611 are companies on no list we hold (not on the site) |
| `meetings` | Board meetings | NSE | 15,556 | 2,474 | 2025-07-01 | 2027-02-12 | Checked |  |
| `bse_meetings` | Board meetings | BSE | 29,943 | 4,876 | 2025-07-01 | 2027-02-12 | Checked |  |
| `actions` | Dividends, splits, bonuses, rights | NSE | 2,365 | 1,568 | 2025-10-08 | 2026-12-24 | Checked |  |
| `bse_actions` | Dividends, splits, bonuses, rights | BSE | 2,694 | 1,840 | 2025-10-09 | 2026-12-24 | Checked |  |
| `announcement_reads` | Announcements read by the model | NSE, BSE | 4,045 | 1,604 | 2026-09-01 | 2026-10-21 | Stopped | Reader parked since 21 Oct 2026 |
| `announcement_reads_history` | The same, earlier | NSE, BSE | 10,590 | 464 | 2026-01-01 | 2026-08-21 | Stopped | Reader parked |

## Money raised and returned

| Table | What it is | From | Rows | Companies | First | Last | Status | Note |
|---|---|---|--:|--:|---|---|---|---|
| `preferential` | Private placements | NSE, BSE | 2,278 | 1,081 | 2023-05-08 | 2026-12-17 | Checked |  |
| `preferential_allottees` | Who was allotted | NSE, BSE | 19,265 | 824 | 2024-09-02 | 2026-12-24 | Checked |  |
| `preferential_lockins` | When the shares can be sold | NSE, BSE | 1,545 | 685 | 2023-05-08 | 2026-12-17 | Checked | 20 rows filed with no shares |
| `qip` | Placements with institutions | NSE, BSE | 165 | 83 | 2025-04-11 | 2026-12-17 | Checked |  |
| `qip_allottees` | Who bought them | NSE, BSE | 4,067 | 76 | 2025-04-11 | 2026-12-17 | Checked |  |
| `rights` | Rights issues | NSE, BSE | 222 | 110 | 2023-09-17 | 2026-12-17 | Checked |  |
| `buybacks` | Buybacks | NSE, BSE | 67 | 66 | 2025-11-14 | 2026-12-10 | Checked |  |
| `daily_buybacks` | Daily buyback reports | NSE | 301 | 12 | 2026-10-05 | 2026-12-24 | Fault mended, rebuilt table to be checked | Held only from Oct 2026; asked again from Oct 2025 |
| `tenders` | Buyback, takeover and delisting offers | NSE | 241 | 149 |  |  | Checked |  |

## Market

| Table | What it is | From | Rows | Companies | First | Last | Status | Note |
|---|---|---|--:|--:|---|---|---|---|
| `market_flows` | Foreign, domestic and fund money by day | NSE, NSDL, SEBI | 8,040 |  | 2025-10-08 | 2026-12-24 | Partly | SEBI blank 24 Jul, 6 Nov, 1, 4 and 18 Dec; NSE gives domestic flows for the current day only |
| `fpi_sector_flows` | Foreign money by sector, fortnightly | NSDL | 725 |  |  |  | Checked |  |
| `price_history` | Daily prices, 13 months | NSE, BSE | 555,091 | 2,238 | 2025-11-19 | 2026-12-24 | Checked |  |
| `prices_summary_slim` | Latest price and returns | NSE, BSE | 11,899 | 11,899 | 2025-01-01 | 2026-12-24 | Checked |  |
| `tradability` | Shares under watch | NSE | 3,665 | 3,665 | 2026-10-05 | 2026-12-24 | Checked |  |

## Companies

| Table | What it is | From | Rows | Companies | First | Last | Status | Note |
|---|---|---|--:|--:|---|---|---|---|
| `securities` | Every company and its codes | NSE, BSE | 5,785 | 5,785 |  |  | Checked |  |
| `universe` | Companies of Rs 100 Cr and more | Worked out | 5,785 | 5,785 |  |  | Checked |  |
| `industry` | Four-level industry | NSE, BSE | 5,800 | 5,800 |  |  | Partly | A rebuild is queued for 418 names |
| `company_snapshot` | One line a company | Worked out | 3,301 | 3,301 | 2026-10-09 | 2026-12-24 | Checked |  |

## Evidence and past

| Table | What it is | From | Rows | Companies | First | Last | Status | Note |
|---|---|---|--:|--:|---|---|---|---|
| `track_events` | Each signal and what followed | Worked out | 2,428 | 827 | 2025-10-09 | 2026-12-24 | Checked |  |
| `track_summary` | The signals' record | Worked out | 47 |  |  |  | Checked |  |
| `forward_outcomes` | Signals recorded as they came | Worked out | 528 | 322 | 2026-10-06 | 2026-12-24 | Fault mended, rebuilt table to be checked | One Kapston sale counted twice |
| `basket_positions` | Model basket | Worked out | 108 | 108 | 2026-10-06 | 2026-12-24 | Checked |  |
| `basket_nav` | Model basket by day | Worked out | 56 |  | 2026-10-06 | 2026-12-24 | Checked |  |
| `long_test` | Ten-year test | Worked out | 860 |  |  |  | Fault mended, rebuilt table to be checked | Splits and bonuses of BSE-only years were missing from its prices; 95 of 28.5 lakh daily moves now differ from the owner's Paresh file |
| `past_prices` | Month-end prices from 2016 | NSE, BSE | 316,470 |  | 2016-01-11 | 2026-12-24 | Fault mended, rebuilt table to be checked | The same |
| `past_moves` | Insider and large trades from 2016 | NSE, BSE | 66,271 |  |  |  | Fault mended, rebuilt table to be checked | Returns after each trade carry the same fault |
| `past_years` | Bought and sold by year | NSE, BSE | 6,583 |  |  |  | Checked |  |

## Still missing, and what would fill it

| What | Missing | Way to fill it |
|---|---|---|
| Baroda BNP funds | Oct 2025 to Sep 2026 | The house's "Monthly Portfolio - all funds" Excel for each month (with quantities; the "Holdings and Exposure" sheet has percentages only). Ask its investor service by email, or download on a phone |
| Union, Angel One funds | All months | The monthly portfolio Excel of each fund; factsheets carry percentages only |
| Navi funds | Before Nov 2026 | One link of any fund a month is enough to find that month's others |
| Bandhan funds | Two funds of Dec 2025 (Innovation, Multi Asset Allocation) | Their page gives no file; November's holdings stand in, marked |
| Edelweiss funds | May 2026 | The month's file |
| JioBlackRock funds | Before Apr 2026 | The months' files |
| Abakkus funds | Jan 2026 | The month's file |
| Aditya Birla | April 2026 futures | The month's derivatives sheet |
| Pension funds: HDFC, UTI, Max Life, Kotak, Tata | All months | The monthly holdings from each site; UTI shows a browser check, not got round |
| Pension funds: SBI, ICICI | Feb 2026 (SBI), Jul 2026 (ICICI) | The month's file |
| Shareholding | 12 company-quarters with no figures file at NSE | BSE's filing for the same quarter |
| Mutual fund flows by day | 24 Jul, 6 Nov, 1, 4 and 18 Dec blank at SEBI | Nothing to fetch; asked again each night |
| Domestic flows by day | Before about mid October 2026 | NSE gives the current day only; no official past list found |
| Announcement reader | After 21 Oct 2026 | Parked by the owner |
