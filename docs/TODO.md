# To do

What is open, in order, and how we will know each is done. Update this the
same day something is promised, started or finished. Pages follow the data:
`docs/DATA_TO_PAGES.md` maps each dataset to the sections it unlocks.

The earlier body of this file (every dated section to 20 Nov 2026, with run numbers) is kept word for word in
`docs/TODO_DONE.md`. Rewritten 21 Nov 2026 from `main` at 3b6f6fd (#321).

## Owner's decisions, 11 Dec 2026 (one at a time, with research)

1. External trigger for the nightly: **parked** (site-sync item a below).
2. ESOP exercises: **stay dropped** (the exercise-then-sale idea kept as a lead under Parked).
3. Filing text to NSE: **keep up to 4 at once** (item 10).
4. BSE-only holders over 1%: **built** (#347; the catch-up run is item 12's next step).
5. Year-on-year before Apr 2025: **not done** (item 16).
6. Unused data: **the 28 Nov plan stands** (`docs/SITE_INVENTORY.md` 4a); "insider buying at a 52-week high" ships as not measured.
7. R2 deletions: **nothing deleted**; the inventory's claim that `raw/` and `canonical/` were the old layout was wrong, corrected
   (`docs/SITE_INVENTORY.md` part 6).
8. Fund-house access requests: the owner's to send (item 6).

## Home page redesign (owner, 2 Jan 2027: "make home page render first. Code will come later")
- [x] Render drawn, computer and phone, real figures of 1 Jan, checked line by line against the live pages.
- [ ] Owner's word on the order of the parts and the length; then the code. Order drawn: every buy of the week as a dot by price paid against price now; four cases with what is against each; owners and funds both bought; if you own one of these; who sold; dates; one line for every other page.
- [ ] Before the code: APL Apollo's offer (2,301.40 against 1,538) checked against its document; Gretex's daily prices (none since early December); fund flow against SEBI's figure.

## Deals as a list, not a sentence (owner, 1 Jan 2027, with a sample list)

- [x] Big deals page: the day's deals first, a line for each buyer and seller (Buy or Sell, full name, kind, shares, price, amount); who bought and sold over the week is below. A kind we only guessed is left out.
      The same lines for large deals on a company's page.
- [x] Insiders page (owner, same evening): the same list, first on the page; each person's own amount, and what the same people did the other way on its own line.
      Found on the way: the date box kept the first list's week, so every longer list (30 days, 90 days) showed seven days of it. Mended for every page.

## The blind sample (owner, 1 Jan 2027, 3 pm): large deals, fund files, offers

Drawn at random and read from the exchange's or fund house's own file first, then set beside ours, both ways (`scripts/blind_wide.py`;
`BLIND_DEALS:SEED`, `BLIND_FUNDS:SEED`, `BLIND_OFFERS:1|2|3|9`, `BLIND_PARTLY` in Clean peek). Another seed draws another sample.

- [x] Large deals: 15 days, 3,137 lines of NSE and BSE. None wrong, none missing, none extra (9 left over are the check's own: a company with two ISINs, a client spelled two ways).
- [x] Fund files: 109 house-months of 56 houses, about 35,000 holdings, 168,443 scheme lines. None misread. One kind missing: partly paid shares, now added (`mf_holdings.add_partly_paid`):
      5.3 crore of Airtel (Rs 8,000 Cr, Feb 2026), Adani Enterprises (Rs 1,100 Cr), Ola, Fusion, Spandana. Paid up in March 2026, they read as fund buying.
      Not checked: 13 house-months of small houses whose file of that month is not stored, and the months we never had (Union, Angel One, most of Baroda).
- [x] Offers we hold: 73 of 200 days read beside their filing. No wrong price, size or date seen in what the filing's text shows. Missing terms mended: 4 of 25 tender record dates (now also from NSE's list), a floor
      price in a scan, the new size after a raised price. A market buyback's price shown as a fixed one (SIS) was noted as mended but was not: mended with the takeover build below.
- [x] **Takeover offers, from the day they are announced** (owner, 1 Jan 2027, "after 8PM IST"; "merge it once the trial checks out"). NSE's list starts on the day an offer opens; the offer's own papers on BSE (NSE where BSE does
      not list the company; SEBI's newest 25 as a second copy) are now read after each announcement collection: `insiders_clean/takeovers.py`, `scripts/takeover_offers.py`, table `takeover_offers`. On Offers, Dates and company pages.
      First full read checked on 1 Jan 2027: 71 offers, the 18 older filings left over were read by that night's run (69 offers); Oseaspre's and 509917's are open to 12 Jan. An offer inside its planned days without an opening notice (Castrol India) is no longer said to have passed; a registration number typed into a name is not shown. A first plan still running when the opening notice came (531301, Ramgopal Polytex) no longer replaces the letter's days.
- [x] **Rights issues while they run, and offers to leave the exchange** (owner, 2 Jan 2027, "Don't ask and fix everything you find"). NSE's rights list fills in only after the shares are listed, so no page showed a rights issue, of either exchange, while
      a holder could act. Read from the filings after each announcement collection: `insiders_clean/holder_offers.py`, `scripts/holder_offers.py`, table `holder_offers`. On Offers, Dates and company pages, with what a right is worth and what
      doing nothing costs. Finished issues that NSE's list leaves out (BSE only, and its small-company market) join the "To shareholders" list. Takeover rows say what ₹1 lakh put in today gains if everyone hands in.
- [ ] 506981 (Blue Chip Tex) has no buyback price: the scan is unreadable there. Closed QIPs without an issue price in `coming_offers`: 6 on 2 Jan 2027, five of them (CGCL, AEGISLOG, INOXGREEN, ADANIENSOL, KIMS) in `qip` from NSE's listing filing, which is what the pages show; DIACABS (closed 28 Jul) has no listing filing at NSE.

## The slow audit (owner, 1 Jan 2027: "one slow audit of our codes to find out issues")

Five steps, all faults collected first and mended together. New features waited until it was done.

- [x] 1. Our own tables against each other (`insiders_clean/cross_check.py`). Now runs every evening; the count is on the About page. Left open below.
- [x] 2. Past days replayed (`scripts/replay_check.py`, `REPLAY` in Clean peek).
- [x] 3. The rules and the pages read by checkers who had not written them, each finding measured on the real tables before anything was changed.
- [x] 4. Nothing lost: every insider filing NSE listed since 11 Jul 2026 (3,301) is in the archive; all 7,182 trades in the files themselves set
      beside the site (`AUDIT_FILINGS`). The stored answers of both exchanges against our tables (Raw coverage audit).
- [x] 5. Blind sample against NSE's own files (`BLIND:SEED`, `scripts/blind_sample.py`): results 28 of 29 readable right, shareholding 15 of 15, new share issues 10 of 12.

Left, with the reason:

- [ ] Lock-in of a promoter's shares above 20% of the company is 6 months, not 18 (SEBI ICDR Reg 167): the filing does not say which shares are which, so 18 months is shown for all.
- [ ] 89 dividends and splits stand on one exchange's list only; 14 rights issues on the action list have no terms of their own (Mahapexltd's year is typed wrong).
- [x] Board met, no result found: RNBDENIMS, MUTHOOTMF and SANDHAR had filed their September quarter on 5 Nov; the later meetings were not for a quarter's figures. BRNL (14 and 28 Nov): none of its results is in the exchanges' data.
- [ ] `announcement_reads` stops on 21 Oct: the model reader is parked; no main page reads it.
- [ ] First evening of the nightly comparison (1 Jan 2027), 1,371 rows: 64 only an older symbol, 1,277 in one table and not the other (1,054 owners' trades of the insider
      list or the depositories without a partner), 30 say different things: 26 new-share issues not yet in the share count, 2 rights prices (KRISHIVAL: 105 was the first payment of 300, mended 2 Jan; DELPHIFX: BSE 191; NSE's line carried the face value after its later split, so ours read 183, mended by rule 2 Jan, `rights_terms.face_of_the_day`), one dividend (ANDHRSUGAR 1.4 / 1.2: NSE's line gives the whole and its special part, added twice; 1.2 from the run of 2 Jan evening), one pledge (KMCSHIL: pledged 4 Aug and 4 Sep by BSE's pledge page, filed 14 Oct; its September shareholding says none pledged. The company's own two filings disagree, and the pledge is shown).
- [x] The blind sample once a month (`blind-sample.yml`, the 3rd, from 2 Jan 2027): trades, results, shareholdings, share issues and deals (tried on 2 Jan: NSE answered with a web page for a while at 03:30 IST, so it asks again). Offers and funds stay by hand: a person has to read those filings.
- [x] Deals alike to the last digit, counted too few on 24 Sep 2026 (BSE; no file was saved for 11 Sep to 1 Oct; found by the monthly check): every BSE and NSE deal day since
  8 Oct 2025 asked for again on 2 Jan 2027 (96 BSE lines added). Every day then set beside the saved lists (`BLIND_SAVED`, asks no exchange): 61,344 lines, 21 of our rows said otherwise on 14
  days, all but one a way of adding up (one client under two spellings, funds of one house, a right listed under its ISIN). Open: NSE 24 Sep INE00XB01019, 38,493 bought, only with us.

## Same-day filings: data first, documents second (owner, 31 Dec 2026)

Measured (`MACHINE_DATA` in Clean peek, `scripts/machine_data_peek.py`; 14 days to 30 Dec): of 313 stake readings, 142 stand as data in the
insider list or the depositories' reports with the same company, shares and side, and 65 more have other rows there for the same company
within four days. Of 56 pledge readings, 35 stand on BSE's pledge page. The depositories' trades are public within two days for nine in
ten. NSE's and BSE's own takeover lists are weeks behind (one match in 313). 535667's 18 unread pledge scans are on BSE's pledge page as data.

- [ ] 1. No new rule for reading documents until 2 to 7 are done.
- [ ] 2. Data first: a trade or pledge is taken from the insider list, the depositories' reports or BSE's pledge page wherever it is there; the document is opened only for what none of them has. BSE's pledge page is asked for every company with a new pledge filing. Done when no document is opened for a filing the data already holds. State on 2 Jan 2027: the data already wins in every table (a reading leaves as soon as a list has the trade, or has it with other figures), and BSE's pledge page is asked every night for each company whose filing no list holds. What is left is time only: some documents are opened though the data has them.
- [x] 3. A row read from a scan says so and links to the filing (Insiders, Stakes, Pledges, the company page and its first sentences; 2 Jan 2027).
- [x] 4. A row read from a scan does not touch a company's verdict or Ideas until a data source has it. Ideas and verdicts read the insider list, which holds no filing read by us; the one place a scan counted, a holder's stake in "Owners and others bought", leaves it out (2 Jan 2027). A pledge read from a scan is still shown as a caution.
- [x] 5. Every night each document reading is set beside the data that has come since: shares, day, side. Every difference is listed; the data wins. Built 1 Jan 2027 (`insiders_clean/filed_check.py`, `filed_check` table, the About page; `FILED_CHECK` in Clean peek).
- [ ] 6. About 100 filings drawn at random, read from the originals by a checker who has not seen our answers: a measured error rate, clean text and scans apart.
- [ ] 7. Pass mark: at most 1 wrong in 100 for clean text. If scans fail it, they stay alerts.
- [x] 8. A changed reading rule prints every stored row it changes before it goes live (Announcement collection on the branch with offers_only and `layouts` = `trial`; the nightly run prints the same list; 2 Jan 2027); every mistake found becomes a test.
- [ ] 9. The same blind sample for pledges. Shareholding runs monthly; funds and offers were done by hand on 1 Jan 2027.

### Page readers tested on real scans (owner asked, 31 Dec 2026). Nothing switched yet

Step 1, 8 real form pages plus damaged copies of them (sideways, tilted photo, bad fax); answers read off the pages by eye. Different share counts read right, of 26, and wrong ones printed:

| Reader | Clean | Photo | Fax | Wrong on fax | s a page |
|---|---|---|---|---|---|
| Indra 1.3.1 | 26 | 26 | 19 | 13 | 1 |
| OpenOCRv2-CPU (CTC, INT8) | 26 | 26 | 21 | 10 | 13 |
| OCRia-nano (LiteParse 2.26.0) | 26 | 26 | 19 | 9 | 2 |
| PP-OCRv6 small (RapidOCR 3.10.1) | 26 | 26 | 17 | 12 | 8 |
| Caspian OCR Mini 1.0.3 | 26 | 23 | 13 | 17 | 3 |
| Tesseract (live) | 23 | 14 | 9 | 20 | 1.5 |

ShunyaOCR v1 read 4 of 69 figures on clean pages: out. DT-OCR 1.0 (Q8, 4 pages): 67-92 s a page and it left out a whole pledge row on BlackBuck's form (5,90,000 shares): out.

Step 2, 36 real filings through our own form reader (24 the live run could not read, 12 it could):

| Reader | Of 24 unread, now read | Of 12 read, same figures |
|---|---|---|
| Indra | 6 | 9 |
| OpenOCRv2 | 6 | 8 |
| OCRia-nano | 4 | 7 |
| PP-OCRv6 | 4 | 7 (and one with 3 of 4 rows missing) |

Indra, OpenOCRv2 and OCRia never gave different figures for one filing. NEOGEN: all four give the giver's side of a gift, the site has the receiver's. No answers from outside for the newly read ones: agreement is the only check so far.

Built (owner said yes, 31 Dec 2026): `scripts/scan_readers.py`. Indra and OpenOCRv2 read each scan, OCRia when they do not settle it; a figure is kept only when two readings agree (the text layer a scanner made counts as one); typed documents are read from their own text; Tesseract is gone from this job. Every filing of the last 14 days is checked again once. A row off a scan says so on the site until an exchange's list has the trade (step 3 above). 17 of the 24 stay unread with every reader: letters without a form, or our form rules (BlackBuck's two lenders in one event). Still to do: steps 4 to 9, and the same readers for the offers' filings (`scripts/coming_offers.py` still uses Tesseract).

Found in the live re-read (1 Jan 2027 IST): the two readings had to agree on the figures but not on how the shares were traded, so one reader's "open market" was enough: 543860, where one owner's 60% passed to two others, showed as owners buying in the market. Now "on the market" needs two readings with none against it (OCRia settles it), and is never believed off a scan where the group's purchases and sales of the day are the same shares or an owner takes 25% or more. The scans read under the old rule as market trades are opened once more.

The full re-read ended 1 Jan 2027, 03:00 IST: 255 trades to 261, 44 pledges to 47, nothing left over. RPEL's and Aarnav's new figures equal the exchange's own list. Two more faults found and mended (version 14): the readers print a name above its label, so "NSE Company Symbol: RPEL" was every seller's name and two of three equal sales went as copies; and VSSL's "28.01.2021 — 21.12.2026" (six years of purchases) had been shown as one day's. Readings that may hold either are opened once more.

Found against the owner's market note of 1 Jan 2027: a tender buyback was called over at its letter of offer or the day after its record date, which is when holders begin to hand in shares (Vedanta Aluminium, Rs 425, open 1 to 7 Jan; Kama Holdings next). State `hand_in` added, with the days from `buybacks`, and "For holders: hand in your shares" on Offers. The note's other lines agree with our tables; its large deals were those of 30 December.

## Every table checked, night of 27-28 Dec 2026 (owner: "we need to clean each and every data, not just fund but all other data on site")

Read-only audit: Clean peek, `SITE_AUDIT` (all), `COPIES`, `COPIES2`. Rules in `docs/CLEAN_LAYER.md`, ways round in `docs/WORKAROUNDS.md`.
- [x] 29 Dec: data panel (quant, filings, funds, forensic, investor) and a sceptic: findings mended (#452 to #456, `docs/CLEAN_LAYER.md`, "What the data panel found"), tables rebuilt, live figures looked at again.
- [x] 29 Dec, 23:10 IST: `results`, `bse_results`, `actions`, `public_holders` rebuilt after the panel's fixes and looked at: later filings held (Rajesh Exports, Taj GVK, Asian Star), Titagarh's and MWL's quarters filled, D-Link 27.50, Linde 12, Tech Mahindra's holders across its bonus.
- [x] 30 Dec, 00:05 IST: the main pages kept the first copy of the data until the site restarted (a key Streamlit ignores, since #442 on 28 Dec): they said 28 December while the tables held 29 December. They now follow the files. A page test that depended on the real date is pinned to its sample's day.
- [x] 30 Dec, evening: the main pages moved to 30 December by themselves after the nightly run, with no merge in between.
- [x] `bse_public_holders`: Bright Outdoor's September 2026 holders stood twice; five rows, once each, after the nightly run of 29 Dec.
- [ ] Small fixes are collected and go live with the nightly run; no rebuild for one figure (owner, 29 Dec 2026).
- [x] 29 Dec, owner's choices: special dividends stay on the price line; where a later results filing gives no quarter, the earlier one stands (live with the nightly run).
- [x] 29 Dec: Offers shows announced buybacks before their record date, buybacks from the market and share sales open now, read from the filings (`coming_offers`); Big deals opens on the latest day; an open share sale is on Warnings.
- [ ] The next check also looks at `coming_offers`: read again by the evening collection, PC Jeweller's sale once it closes.
- [x] 30 Dec: `coming_offers` reads the companies listed on BSE alone too. In a year two announced a buyback (Puretrop Fruits, April; Bluechip Tex, December, under Rs 100 Cr) and none a QIP, so the page shows none today.
- [x] 30 Dec, run by hand in the morning: all 8 BSE files read, no refusal. Bluechip Tex: over, record date 9 Dec 2026, amount Rs 3.25 Cr.
- [ ] Bluechip Tex's price: withheld, because the reader's price, shares and amount do not agree. Not on the site (under Rs 100 Cr). Look at its text when a BSE-only buyback of size appears.
- [x] 30 Dec: Big deals said 'A bought from B' with one side's amount even when the two differ (Hubtown: Rs 62.6 Cr sold beside a buyer of Rs 16.8 Cr; PNGS Reva; Dollar). Each side now has its own amount, and an owner is called one.
- [x] 30 Dec: 423 companies have an NSE symbol and file nothing on NSE (Abbott India, Bayer CropScience, Kama Holdings); their buybacks are read from BSE. Found through Kama Holdings (Rs 2,500, last day to buy 31 Dec), which the first BSE-only rule skipped.
- [x] 30 Dec: owners' buying and pledges are read from the document the day it is filed (`filed_stakes`, `filed_pledges`; HFCL, Edelweiss Financial, Jeena Sikho, EMS). Before, they came with the exchanges' own lists, one to three weeks later, and Edelweiss's letters never.
- [x] 30 Dec, three runs on real filings (24 on NSE; 148 of 422 on BSE; no refusal): 87 read, 85 not read with the reason. Medplus's first pledge rows were wrong (neighbouring rows added up by chance): an event now takes its figure from its own row and it must fit the printed percentage; every pledge was read again.
- [x] 30 Dec, evening: two runs, no refusal; 220 of the last 14 days' 449 filings read, 180 not read with the reason, 49 left for the next run. BSE-only buybacks: 24 filings, no refusal; Bluechip Tex still over, price withheld.
- [x] 30 Dec, nightly run: BSE's insider page answered nothing and its corporate-action list came as a web page, so BSE's insider trades, actions, meetings and holdings stayed at 29 December. The next run asks again for 10 and 30 days. Its waiting second copy was replaced by the slim-assets job (one waiting run per group). Filled at 22:00 UTC the same night: 139 insider rows, 2 actions, 28 meetings and 6 holdings added, no refusal.
- [x] 31 Dec: dividends, splits and record dates show on Dates before their day. NSE's and BSE's action lists were asked only up to today (found through IRCTC's Rs 6 dividend); now 60 days ahead, in their own tables so no price is adjusted early.
- [x] 31 Dec: 66 takeover forms marked "figures do not add up": the reader now takes forms without a heading, split numbers, tiny first holdings, sales of everything, and one number lost by a scan where the percentages leave one answer. What stays unread says why.
- [x] 31 Dec: Shalimar Paints' promoter shown for an hour as having sold 52.85%: its shares had not moved, new ones were issued. Such a form is now "no shares moved"; every reading is made again by the corrected rule, the doubtful ones first.
- [x] `coming_offers`: DCW's `shares` read 2.0, the face value (31 Dec 2026).
- [x] A dividend on both exchanges showed twice on its own day (Ircon, RVNL): one row, NSE's words (31 Dec 2026).
- [ ] Same-day filings not read: sideways scans are now turned and read twice (31 Dec 2026). What stays unread is a scan whose day, name or figures cannot be made out, or a letter with no table (NCC, Kesoram, KCP); the reason is kept with each (`archive/same_day/reads.parquet`). The lender's name is still not kept. Counts: `clean/reports/same_day/`.
- [x] 30 Dec, 09:05 IST check: every table and main page live. The keep-alive job had failed since the redesign with the site up: it looked for the old pages' words; it now knows the new ones.
- [x] 30 Dec: SBI Mutual Fund in Dalmia Bharat, 29 Dec (Rs 263.89 Cr in the news as a purchase): NSE's file has it buying and selling the same shares at the same price, so it is rightly left out.
- [ ] Monthly on the 11th, fund files of five houses: owner's choice.
- [x] 28 Dec, 13:24 UTC: the live site was down for a few minutes, over its host's memory limit. One copy of each table, read again only when its file changes; the phone's bottom menu is clear of the host's badge, which every visitor sees.
- [x] 28 Dec, first real run of New and exits: 446 of November's 997 exits were houses already down to 30% before that month, listed again for a small sale with everything sold since the peak as the rupees. A cut is now told once, and rupees and % are the month's own sale. Share counts of an ISIN changed after the last month-end (Bosch) are found by company and class.
- [x] 28 Dec: pension funds: HDFC (95,571 Cr of shares in November) and DSP (3,528 Cr) read for all 14 months; Max Life is no longer a pension manager. Left: Kotak and UTI (browser checks), Tata (its list does not load).
- [x] 28 Dec: JioBlackRock Oct 2025 to Mar 2026, Abakkus Jan, SBI Pension Feb, ICICI Pension Jul 2026 read from the houses' own sites (9 of 9). `MF_FLOWS` after it: May 2026 56,060 Cr on the site against SEBI's 60,597 (it had read as a sale); June 62,750 against 50,643 and July 31,250 against 11,598 stay unexplained.
- [x] 28 Dec: a renamed company's filings counted twice (Sanginita, now Agastya): 0 of 18,462 counted rows alike after the 13:57 UTC clean run.
- [x] 28 Dec: 65 active BSE companies have no market cap in BSE's list, so they are not in `securities` and their holder rows stay unmatched. Closed: `archive/industry/bse.parquet` has their ISINs but no name and no market cap, and the site shows Rs 100 Cr and more only, so adding them would change no page.
- [x] 28 Dec: depository trades keyed by the trade, not by BSE's row number, which is given out afresh (about 4,700 older trades had been overwritten: 106,092 rows fell to 101,376). The whole period read again: 106,092, 1,867 companies, no trading day without a row. `CHECKLIST` now names any table with fewer rows than `docs/DATA_CHECKLIST.md` last wrote down.
- [x] 28 Dec: New and exits (`/new-and-exits`) and its table `mf_entries_exits`: rebuilt after two faults (old cuts told again each month; share counts under a changed ISIN), 5,569 rows. 15 rows, then the eight largest November exits of Quant and DSP, match the houses' own files. `SITE_AUDIT:mf_entries_exits` finds no first buy that was held before, no exit still in a file and nothing twice.
- [ ] Angel One's files (index and gold funds) answer 403 to GitHub and to the cloud session alike, links from the owner included (28 Dec): only a file the owner attaches would do. Last in line.
- [x] 28 Dec: 55 rights issues without terms filled from a public list (`reference_data/rights_terms_found.csv`), used on prices only where the exchange's own move agrees; all 55 written, and Maruti Interior's 12 Mar 2026 fall of 70% is now a 4.8% rise (`PRICES:SPITZE`). Partly paid issues (8) and Geetanjali Credit (withdrawn?) left out. BSE's filing for 531502 is inverted (15:44 for 44:15): put right the same day, below.
- [x] 28 Dec: rights ratios checked against the shares each company added (`SITE_AUDIT:actions`, 136 issues): 17 differ. Two are typed wrong by the exchange and corrected (`reference_data/rights_ratio_corrected.csv`): Sical is 2:9, not 11:5 (18 Feb 2026 now reads as a fall of about 13%, not as no change), and Esaar 44:15. The other 15 stand: allotted after the next count (7), partly taken up, or promoters not taking part (Prabha, Viceroy, Steelco, Automobile Products), where a holder's own entitlement is still the filed ratio.
- [x] 28 Dec: the company page said "no market trade by an owner in any year we hold" for companies with trades before October 2025: it asked for the ten-year file by a wrong name.
- [x] Trust deals under unrelated companies, rights entitlements as shares, one trade on two exchanges read as two, stale market caps (#386).
- [x] Rights issues in prices, GICL's split and bonus, trust distributions, contradictory results and stake filings, repeated allotments (#387).
- [x] Older trust distributions read from their stored line at every rebuild.
- [ ] Rebuild after each merge: Clean only, NSE events (all), R2 storage (its BSE step), Precompute; then the audit again, before and after.
- [x] Shareholding: the 3,028 NSE filings listed and not read are read; none pending (12,406 of 12,440; the other 34 have no data file at NSE or a damaged one) (28 Dec, run 52206191414).
- [x] Rights issues only BSE names: terms from the companies' listing filings on BSE (`collectors/bse/rights.py`).
- [x] 28 Dec: NSE's own sector for its SME companies from the index company's member lists (532 companies).
- [ ] Industry and basic industry of the 727 NSE-only companies: read from NSE's new quote address in a cloud session (28 Dec, `reference_data/nse_industry.csv`); 714 of 725 answered; ten have no live series at NSE (renamed or delisted) and APSISAERO has no class there yet; the owner's Paresh list (`paresh_industry.csv`) stands only where neither exchange answered: 26 of 384 differed from NSE; to be checked on the site after the next Industry build. New listings: `scripts/nse_industry_list.py` once a month.
- [x] Results filed only with BSE: read from BSE's own XBRL (`collectors/bse/results.py`, workflow BSE results).
- [x] Buyback prices and routes from the companies' own filings on BSE; pledges filed with BSE alone (`collectors/bse/offers.py`).
- [x] Depository trade reports (promoters and 5%+ holders, every trade): collected, and the crossings no filing covers join the SAST table.
- [x] 28 Dec: insider filings checked against the depositories' record row by row. No double count: filed holdings run on from one row to the next; the depositories leave out members under 5%. Fixed there: shares that come back within 15 days (107 flagged rows), promoter to promoter (543 rows, a transfer), promoters reported as ordinary holders.
- [x] 28 Dec: results typed in the wrong unit (crores as lakhs) put right when revenue and shares implied by EPS agree on the factor (`results.wrong_unit`), or the year's own sum says so (Navneet, #409). Ten times out needs a proof with no share count in it: three right filings had been changed (#410).
- [x] 28 Dec: fund buying in mergers: J.B. Chemicals into Torrent Pharma (July: 4,504 Cr "sold", 5,308 Cr "bought") and GSPL into Gujarat Gas (May: 3,819 Cr "bought") were shares given for shares; read from the schemes now. The site's own monthly figure is within 2,700 Cr of SEBI's in six of thirteen months (April 30,692 against 30,594), 3,900 to 11,400 Cr off in six (some houses are not read: Kotak, Union, Navi, Angel One; Edelweiss was not when this was measured). July stays 15,800 Cr above: 24,200 Cr of QIPs that month, 8,900 Cr of them in the funds' counts and none in SEBI's, and 24 July is blank at SEBI; about 7,000 Cr is not explained. June's 8,900 Cr is 5,000 Cr QIPs.
- [x] 28 Dec: insider trades from before a company's ISIN changed (about 150 market trades: CC Avenue, Kirloskar Pneumatic, Kapston, Krishana) are checked against that day's prices, which sit under the old ISIN; a BSE-only company's market cap at trade the same.
- [x] 28 Dec, the whole-site check (305 checks, 120 flags, each looked at): most flags are lawful; the real faults are fixed. Vedanta's demerged companies, which five houses listed two months late, no longer read as sold in April and bought in June (`mf_holdings.carry_demerged`); fund coverage reads quarter-end filings only; "% of company" for companies on BSE alone (MCX, Abbott, Bayer); partly paid shares are not a company of their own; results files that failed once are asked for again (L&T's March 2025); nil quarter revenue beside a year with some is a blank; Jayaswal Neco's pledges counted once; Natco's Rs 32 a share held; Rubfila's and Malu Paper's promoter % from the filing itself; a lock-in line typed twice counts once.
- [ ] After the next rebuilds: check each of those on the site. Depository trades are few on about 48 weekdays: `DEPOSITORY_DAYS` (Clean peek) tells missing trades from quiet days.
- [x] 28 Dec: 132 BSE shareholding filings with the promoter's share count left empty are read when the other holders make up every share.
- [x] 28 Dec: 18 more insider rows counted on both exchanges (Siemens' 1,160 Cr sale, IndoStar's 257 Cr allotment: another name and another kind) joined (#407). Five of Sasken's staff sales stay apart: name or value differs.
- [x] 28 Dec: fund futures under a company's other name or older ISIN matched (Eternal / Zomato, NBCC, REC, Ambuja, Kotak Bank; #408); TRUST's March 2026 file read again (5 equity schemes, not 1).
- [ ] Baroda BNP Paribas, Oct 2025 - Sep 2026: not to be had (`docs/WORKAROUNDS.md`, Still shut).
- [x] 28 Dec: results of 843 BSE-only companies read (8,335 files, none failed); September 2026 missing for companies over Rs 500 Cr: 131 to 6, all newly listed.
- [ ] 12-16 Oct 2026: BSE's depository list holds 81 trades for the week (a usual day has 130); the source itself is thin, asked again every Friday for 80 days.
- [x] 28 Dec: 1,029 preferential issues at BSE-only companies; pledges of all 111 waiting BSE companies; partly paid lines (IN9...) joined to their company in the depository trades; a check of every date column.
- [x] 28 Dec: BSE's stale results lists asked again until the due quarter is held; market cap of HMT and Shalimar Paints from all shares x price; old ISINs moved to today's.
- [x] 28 Dec: WhiteOak and Bajaj Finserv funds read (62,400 Cr in November), addresses from `scripts/mf_saved_lists.py`, **to run in a cloud session after the 10th of each month**. Kotak too since 28 Dec (its own file server, addresses from the link index). Navi for November (the owner's link); **October 2025 to October 2026 wait for one link a month from its page, and each new month after the 10th**. Still not read: Union, Angel One.
- [ ] 28 Dec, found by reading every live page: share issues had stopped being rebuilt (one mistyped date in a BSE filing); large deals between two arms of one group counted as a buyer and a seller (about 145 pairs: WF Asian, Citigroup, Valiant, Japan's pension fund); a holder spelled another way shown as one gone and one new (over 200 pairs); the calendar's "today" was the last filing's day; 1,060 companies had a price and no price line. Fixed in code, **to be checked on the site after the next clean and precompute**. Not faults: 3M India as Small (rank 251-500), E2E's issue price (compared after its split; now says so), the deal count (338 rows added into another row of the same day; now says so).
- [ ] 28 Dec: index funds named by a code counted as a manager's buying (Edelweiss, Zerodha, HSBC June to October), and seven hybrids counted as index or arbitrage funds by a word in their description (HDFC, Invesco Equity Savings; Nippon, JM, Bank of India, Capitalmind multi-asset; 360 ONE balanced): fixed in code, the houses' months read again from the stored files, then checked.
- [ ] 28 Dec: Edelweiss Mutual Fund (77,100 Cr of shares) read from its own files, **its file to be fetched in a cloud session after the 10th of each month** with WhiteOak's and Bajaj's lists; Bandhan's ten missing months read one scheme at a time; 25 house-months that were missing though filed (The Wealth Company from Oct 2025, Abakkus May and Aug, 360 ONE Apr and Jun, Helios and Capitalmind Feb, Samco Apr, Zerodha before Jul 2026) can be found now: to be fetched, then checked by the house-by-month table.
- [ ] 28 Dec: `docs/DATA_CHECKLIST.md`, all 59 tables one by one (owner: "make a check list and check and clean one by one"). Ten-year prices (471 false one-day moves to 170), fund shorts, stakes filed twice, 12 quarters from BSE: merged (#429), **tables to be rebuilt, then checked and the list marked**.
- [ ] Depository trades from 2018 (2.7 lakh rows on BSE) for the research files; no page shows the daily trades below a threshold yet.
- [x] Preferential issues of BSE-only companies (`collectors/bse/issues.py`). QIPs are not worth a reader: 3 of BSE's 52 since Oct 2025 are of companies not on NSE.
- [ ] SEBI's fund page blank on 25 Sep, 14 Oct, 23 Nov, 21-24 Dec 2026; NSE's FII/DII on 3 Dec 2026.
- [x] 28 Dec, live pages read against the tables by three helpers: block sales shown as purchases (ITC, Paytm, Adani), lenders' pledge filings shown as stake buys, profits blank or wrongly held (L&T, Swiggy, Dalmia), LIC and fund houses "new above 1%", Vedanta against its undivided self, shares passed to an owner read as holders selling, oil and gas split in two, Navi called unread, two different "years of profit": fixed (`docs/CLEAN_LAYER.md`, last section). Next: rebuild results and SAST, then read the pages again.

## Redesign by three specialists, 27 Dec 2026 (owner: "Must have a quant fund manager"; "un learn Backtest etc" for now; "don't drop anything without asking"; the invited specialists decide)

- Design on the canvas, then **built on the site the same day** (below). A fund manager, an investor and a data designer wrote briefs and vote on the pages (two of three decides). Every set of data keeps a page;
  the test results stay on their own page and off the others until the owner says otherwise.
- **Found on the live site while reading it; checked on the real tables (run 52128908358), 27 Dec**. They show on the site after the merge, a Clean run and a rebuild of the fund tables:
  - [x] Today says "three quarters" of the insider selling is Raghav Productivity; the figures give 97% (255.00 of 261.82 Cr). **Share worded by the figure ("nearly all" at 97%).**
  - [x] Raghav's sale is 3.23% on Insiders and 2.78% on Deals: a deal's share of the company divides rupees at the deal price by value at today's price. Divide shares by shares. **Shares over shares.**
  - [x] Onix Solar shows 28.86 Cr bought on Insiders and 15.18 net on Ideas; the first list should say the same side also sold. **A net seller over the 90 days before is marked and never a buy card.**
  - [x] HSBC's renamed schemes read as about 19,000 Cr bought and the same sold ("Which schemes bought and sold"). Joined by holdings: 104 names of 1,381, 27 houses, 14 months. August's false buying fell from 8,93,069 to 24,217 Cr. **April and May 2026 still show about 2.2 and 2.05 lakh Cr: not explained.**
  - [x] "SBI Focused Equity Fund" shows as new and gone in Hatsun because its name changed by a letter. **Same rule.**
  - [x] Hatsun's founder is a director in one filing and a promoter in another, so "Promoters alone" reads 0. **Counted by the promoter group, not the role filed.**
  - [x] Vedanta Power: Power Finance Corporation's +56.38 points may be loan security, not a purchase. Stakes puts it first. **Held back as a lender's or trustee's holding (security for a loan).**
  - [x] Niraj Cement's one move of 21.44 points is listed more than once on Stakes. **Re-filings joined: 13 of 974 on NSE, 236 of 8,672 on BSE. The 18 Nov sale under two sellers cannot be proved and stays.**
  - [x] Healthcare Global: Risks says promoters pledged; the filings seen say "pledge invoked" for a designated person. **No error: the pledge is as filed.**
  - [x] Hubtown: 279.28 in a deal on 21 Dec, 159.47 on 24 Dec. Confirm the price. **No error: four lower circuits, 276.83, 221.47, 177.18, 159.47.**
  - [x] "No red flags" cannot be proven for a company with a BSE pledge filing we list but have not read (147 of them; Varmora Granito, 22 Dec, is one). Say "not read". **Said as "not read".**
  - [x] Price now is missing on most Deals rows; the site has the prices. **Filled from the site's prices.**
  - [x] "First in 12 months" shows for companies whose prices and filings start only in September 2026 (Varmora Granito, Pranav Constructions, SS Retail). Say the history is short. **Says "since listing" when prices cover less than a year.**
  - [x] Onix Solar: the owner's company and one large holder trade the same shares back and forth (Oct to Dec 2026). The buy should not read as a plain insider buy. **Round trips with one holder are named and are not a plain buy.**
  - [x] Supreme Industries' results for the quarter to 30 Sep 2025 are dated 18 Nov 2026 and 5 Jan 2026 in "Every filing". Confirm the dates. **No error: the quarter was filed again on 5 Jan and 18 Nov 2026.**
  - [x] Ideas shows Arihant Capital's buy without saying the price fell 27% in three days around it (79.06 to 57.57, 21 to 24 Dec). Cards should show a sharp recent fall. **A fall of 20% or more within a week is the first thing said.**
- **Design redone and voted, 27 Dec**: 27 pages, phone first. Each company page has the price with owners' trades marked, sales and profit by quarter, owners, funds, holders over 1% and every filing.
  Votes: one company opens the home page, evidence behind one link, six words instead of six bars, full searchable lists kept, Arihant moved to "Be careful" (3 of 3).
- **Built, 27 Dec** (owner: "yes, fix the errors first then build the design"): This week, My stocks, a plain company page, Evidence and its 14 pages (`streamlit_app/screens/plain/`, kit `ui/plain.py`). The items
  the design lacked are in: flows by month, insiders' net by day, one fund house's whole list, foreign holdings by sector, all companies owners and funds both bought, filters by size, sector and date, CSV download.
  Every older page stays, at its address or at "-full". My stocks lives in the reader's browser, never with us.
- **Read on real data, 27 Dec (run 52133996632), and fixed**: Offers showed the price since an issue the wrong way round (Hubtown "38% higher" is 27% lower); SAIL said no owner sold above the Government's 4,510 Cr sale;
  HDFC Life's 50% was a warning though it is the owners' own holding; owners selling to owners of the same company counted as owners' buying and selling (Network18, 1,954 Cr that week); owners' moves off the
  exchange led Stakes (now a list of their own); the Dashboard read each result one at a time (26 s, now 8).
- **Funds' months against SEBI's own figure** (`scripts/clean_peek.py` MF_FLOWS, MF_GAP, MF_REBUILD; ways round in `docs/WORKAROUNDS.md`). No FII/DII double count: our figure is month-end holdings compared, not trades.
  - [x] TVS Holdings' Sep 2026 action read as 47 shares for one (73,202 Cr of false selling); MCX's new ISIN; hedges of HDFC (Jan) and Aditya Birla (from Apr): arbitrage schemes are wholly hedged.
  - [x] Aditya Birla's stock futures worked out from its filed price and share of net assets (from Apr 2026) and matched by ticker (to Mar); WhiteOak's named beside 'Short'; two contracts on one stock capped together (28 Dec).
  - [x] Insider trades counted twice: a second BSE copy under another label (TICL, NCL Industries) and a filing whose value was corrected later (NPST, 4.8 Cr). Pledge % that contradicts its shares worked out from the shares (Thyrocare 0.00% -> 60.93%).
  - [x] Compared on SEBI's basis: shares as filed, bought or sold in the market. SEBI's page still has no figure for 24 Jul and 6 Nov 2026; the page names such days.
  - [x] A scheme with no file for a month (Invesco Midcap, March) is carried, not sold and bought back. Old Bridge's March from its half-yearly statement.
  - [x] April and May's 2.2 lakh Cr in "Which schemes": Motilal's 66 schemes read under one wrong name; the reader is fixed, its months are read again after the merge.
  - [x] 28 Dec, June and July 2026: the QIP filings name the funds and their shares, so placements come off by name (4,462 Cr in June, 11,952 in July; Adani Enterprises 7,020). About 7,600 Cr a month is left with no filing that names it; the page says so, and names SEBI's days that are too small to be whole (`docs/WORKAROUNDS.md`).
  - [ ] November 2026: ours is about 19,560 Cr below SEBI's. Looked at 28 Dec: ICICI's own files show about 20,000 Cr sold (not a reading fault), Navi is not read, 6 November is blank at SEBI. Index funds and ETFs bought 1,055 Cr against 8,000 to 28,000 in other months: ETF units given back for shares would leave no trade, but over 13 months the gap follows ETF flows only loosely (0.56), so not proved.
  - [ ] Invesco's site refuses us since 27 Dec (403): its December 2026 file may not come in January.
- Open: debt and cash are not collected.

## Everyone who is not an insider, 27 Dec 2026 (owner: "Have you checked what data we already have? How useful it is? Their Backtest?")

- **Done**: funds, foreign holders, bulk and block deals, stake filings, placements, QIPs, rights, pledges and buybacks tested (`docs/OTHERS_TEST.md`, run 52106985715). Nothing passes. Indian funds' big
  deals come closest (15.0% a year from 2024 against 6.8 for the Nifty 500, but 6.5 against 8.1 in 2010-15). Shares bought in bulk by individuals or ordinary companies lagged in every stretch since 2010.
- **Saved for it**: BSE's stake filings Jan 2016 to Sep 2025 (`research/early/bse/sast/`) and NSE's placement, QIP and rights lists from Dec 2022 (`research/nse/issues/`).
- Open: put it on the site (funds' deals as a second list, the warning on bulk buyers, the result on the Evidence page) with the redesign, once the owner agrees the design. Nothing is removed from the site or R2.
- Design, 27 Dec: the 17 visible pages become five: This week, the company checklist, My stocks, All data and Does it work. All data holds Insiders, Funds, Big deals, Warnings, Offers and dates, Results, About the data.
  Every section keeps its data; each filter says what the test of that kind of trade showed. Design only: the live site is unchanged.
- Open: the Stakes page marks ICICI Prudential Mutual Fund as a promoter of Maruti Suzuki (filed 2 Dec): find out whether the filing or our reading is wrong.
- Open: cards should name who sold in a big deal; the deals table has the name.
- Open: run it again as months of fund and foreign holdings add up; one year cannot settle those.
- Parked (owner, 27 Dec: "extra options"): a free Gemini reader on 10-20 shortlisted companies, to add reasons and red flags with a quote each. It may push a name down, not create an idea, until its own record shows otherwise.

## Which framework, 26 Dec 2026 (owner: "ignore near high etc rules, follow only signal"; "one Backtest isnt enough")

- **Done**: insider buying alone (`docs/PORTFOLIO_TEST.md`) and 85 frameworks of Rs 500 Cr and up (`docs/FRAMEWORKS.md`). The site's present rule stays ahead, narrowly; 2026 was weak.
- **Done**: Rs 500 Cr as the floor for "Worth reading" (owner, 26 Dec: "yes, limit it to 500 Cr").
- **Started**: history from 2010 (owner, 26 Dec: "Have a data from 2010 onwards so we can have proper Backtest"). Reading what the exchanges serve for 2010-2015 first: NSE's
  insider filings begin 19 Nov 2015; BSE keeps the disclosures under the 1992 rules on a page of their own. Prices, index closes, corporate actions and deals: being saved under
  `research/early/` (`docs/CLEAN_LAYER.md`). **27 Dec: BSE has the insider trades of 2009-2015 as a table, not only as PDFs** (251 of 265 trades read from PDFs are in it, all on the same side), so the
  reading of scans is stopped and its scripts removed. Saved with BSE's SAST table (`scripts/bse_old_tables.py`); 5 and 8 Oct 2015 are missing at BSE. **Backtest run 27 Dec** (`docs/EARLY_TEST.md`, run 52043499798): 17.8% a year against
  8.1 for the Nifty 500, passes; Rs 500 Cr or more 13.3. But only level with random companies near their high (ahead of 68% and 37%), and 2014 made most of it. No signal changed.
- **Done 27 Dec**: both portfolio tests on the Evidence page, random strong shares beside them, year by year (`insiders_clean/backtests.py`).
- Next: rights issues adjusted on the live site as in the history.
- **Done 27 Dec**: Rs 500 Cr and up against random strong shares (`docs/PORTFOLIO_TEST.md`, run 52048804501): ahead of 98% from 2020, 57.5% begun in 2024, 37% in 2010-15. The lead is one stretch of three; no signal changed.
- Waiting for data: mutual fund portfolios (from Oct 2025) and quarterly FPI and fund holdings (from mid-2025) cannot be tested from 2020 until older
  shareholding filings are read (their older XBRL needs its own reader).

## Evidence on a longer history, 26 Dec 2026 (owner: "yes, start with step 1 and the 2016 trial fetch")

Done: the Ideas section renamed and the owner/director split (`docs/SIGNALS.md`). In order, next:
1. **Trial fetch of NSE insider filings, Jan 2016 to Dec 2025: done 26 Dec** (run 51895886832, nothing written). All 40
   quarters answered: 3,33,048 filings, about 60,000 market trades by promoters, directors and KMP, 12,995 buys and 15,335
   sales of Rs 25 lakh or more (filings, before copies and tranches are joined). A public time and a holding on nearly all of
   them, a value on 95-100% a quarter. Not checked: NSE's own count per quarter. BSE-only companies are not in it.
2. Done 26 Dec (owner: "yes, save the filings and run the price trial"; "why to limit only to insiders, why not others?"):
   the 3,33,048 filings are in `research/nse/insider_trading/` (run 51898640869; `docs/CLEAN_LAYER.md`, Backfill). Trials, nothing
   written (runs 51899542960, 51900358090, 51900588188; three days a year for prices, one month a year for the rest):
   - NSE prices: every sampled day of 2016-2024 (old layout to Feb 2024, UDiFF after). BSE: absent on the three days of 2016,
     present from Feb 2017. About 270 of the 1,500 companies on NSE in 2016 do not trade now: the ones today's record cannot see.
   - Market cap on the day: only from between Nov 2023 and Feb 2024. Before that size needs shares from the filings (open).
   - Nifty 500 and 100 on every sampled day, Midcap 150 and Smallcap 250 from Jul 2016, Microcap 250 from Jul 2021.
   - Bulk deals 1,28,901 rows and block deals 9,523 for 2016-2025. Bulk one-way buys by a name read as a mutual fund: 634 in ten years.
   - SAST Reg 29, Reg 31 pledges, corporate actions: answered in each year. Shareholding lists too; their XBRL links start
     between Jul 2017 and Jul 2018, and our parser read none of the 21 sampled files (older layout): holders over 1% need a parser.
   Storing since 26 Dec (owner: "yes, save the prices and deals and run the first test"; limit raised to 4 GB; "my idea was the site will
   have better historical data"): `scripts/research_save.py` (NSE and BSE prices 2016-2024, index closes, corporate actions from 2016)
   and the deals of 2016-2025. After the test: put the history itself on the site (company pages first).
   Built 26 Dec (owner: "add the ten-year history to company pages meanwhile"): `insiders_clean/past.py` and the Company page's "What did they do
   before?". It draws once the test run has written `artifacts/past_*.parquet`; rebuild by the same run (by hand, no schedule yet).
   All eight faults corrected in the live record as well (`docs/LONG_TEST.md`); after the merge, run Clean only and then Precompute slim assets
   once, or the Evidence labels read "not measured" until the nightly.
3. Test (`docs/LONG_TEST.md`: rules written before the first run, and eight faults found in the present method): delisted companies kept, size taken on the filing day (today the record drops companies under Rs 100 Cr *now*,
   455 of 2,864 events on 25 Dec, which can hide the ones that collapsed), a same-size index, year by year, rules set on the
   earlier years and checked once on the later.
   **Run 26 Dec** (51910273705, checks 51911945321): four of fifteen hold, all insider buys: promoter near the 52-week high (+11.1 at six
   months), 2+ decision-makers (+6.7), one person 0.15%+ (+4.2), promoter or owner (+3.7, only +1.8 in 2022-25). Director buys, sales, funds'
   deals and big investors do not. Tables in `docs/LONG_TEST.md`. Splits missed in 2016-2018
   corrected the same day and the test run again (51913940583): no verdict changed. The dry run put 52 companies under Worth
   reading; owner, 26 Dec: near-high and cluster buys only (`cards.BUY_KINDS`), the rest to research.
   **Portfolio from 2020** (owner, 26 Dec; `docs/PORTFOLIO_TEST.md`, run 51938523690): main board, 25 slots, six months: 39.1% a year against 13.3 for the
   Nifty 500 and 29.8 for random companies near their high; 7.7 against 7.1 for the Smallcap 250 in 2026. On Evidence since 27 Dec. Next: adjust rights issues on the live site as the history does.
4. Results go on the site (owner, 26 Dec: "if we are doing amazing work, it must be added on site"): every signal tested, the ones
   that failed too, by year, on Evidence; only what holds on the later years may rank a company on Ideas.
5. The card does not yet say who sold: Hatsun's founder bought 2,49,000 of his 2,59,350 shares in one block from Malabar Select Fund.

## Period tabs on charts, 24 Dec 2026 (owner: "1D, 1W, Month, quarter, YTD etc views"; "our charts should be based on source data release or structure")

Built: `ui/dates.period_tabs` and `screens/period_logic.py`; YTD (from 1 January) added to the shared date control and Funds.
A tab redraws its own section only. The tabs of each part are in `docs/DATA_TO_PAGES.md`. Rules: no period finer than the
source's release (NSDL sectors are fortnightly: no day or week, opens on 1M); a period the data does not reach is not offered;
a missing fortnight is named. Left alone on purpose: Ideas and the Dashboard's "smart money agrees" (their windows are part of
the rule), results (a season), coming up (the Calendar has the longer view). Checked 24 Dec on real data (Site preview, run 51506664205).

Sector figures reconciled 24 Dec 2026: NSDL's 24 reports (31 Dec 2025 to 15 Dec 2026) read afresh through our parser equal a table the
owner found on a forum in all 244 month cells compared, and the site's YTD by sector. The sectors include primary buying: they add to
-1,16,660 Cr for 1 Jan to 15 Dec against NSDL's daily equity total (every route) of -1,16,656; the exchange route alone is -2,04,108.
DII by sector (the forum's second table) is not collected; its source is not known.

Found on the live site after the merge, 24 Dec: the Daily tab showed "Mutual funds ₹0 (18 Dec)". SEBI prints zeros for a day it has
no trades for (shares: 7 of 300 dates since Oct 2025, among them 1, 4 and 18 Dec 2026). The clean table now keeps such a day blank, the
report names it, and the Daily tab shows the last day with figures and names the days without. Done and checked live 24 Dec (#372).
Same section, 24 Dec: a source whose data starts inside the latest bar says so in the headline ("DIIs ... (since 18 Nov)" on the Quarterly
tab: NSE gives the latest day only, so DIIs begin with the nightly), and the fixed "about two weeks behind" for SEBI is gone.
A bar the data starts inside (DIIs in November and Oct–Dec 26, every source in Oct–Dec 25) is pale with an outline, on the Dashboard and
Foreign investors, and its tooltip gives the days it covers.
On a phone each bar now keeps to its own slot (they were 14 px whatever the width, so neighbours overlapped),
and the legend takes two rows ("DIIs (NSE)" was cut off).

## Insider headline: the Government's sale and concentration, 24 Dec 2026 (owner: "check the biggest sales behind that headline")

The Dashboard said insiders were net sellers of Rs 14,232 Cr in 30 days; six sales were 94% of the selling and the largest (SAIL,
Rs 4,510 Cr) was the Government's offer for sale. Built: government stake sales are offers for sale in the clean layer (out of the
totals, named in the nightly report), and the headline says when five companies made up 75% or more. Live once the clean tables are
rebuilt (the nightly, or Clean only by hand). Open: check the filings' own mode and price (SAIL is stored at Rs 157.0 a share against
a floor of Rs 148; NSE refused requests from the session's machine). Longer periods will move too: every such sale since Oct 2025 leaves.
First rebuild (24 Dec): 22 rows, 12 sales at 11 companies. Five rows skipped the face-value check and showed a wrong value; fixed the
same day, so the value no longer shows. SAIL's page then said no promoter had sold: company pages now name the Government's sales (in shares
where the value is not usable), and an offer for sale is its own kind in "Every filing", shown without picking it.

## Early schedule slots, 11 Dec 2026 (owner)

On 9 and 10 Dec GitHub started every scheduled run in this repo 12-14 hours late (the nightly due 18:07 UTC started
07:33 next day; Industry due 02:43 started 17:15), and the hourly watchdog was just as late, so nothing caught it; the
nightly was started by hand at 04:16 UTC on 10 Dec. Owner: schedule earlier so a run that is that late still lands by
IST morning. Each nightly workflow now has an early slot as well as the evening one: R2 Storage Write 10:37 UTC (16:07
IST), NSE events 10:07 (15:37), Announcement collection 11:15 (16:45). When GitHub is on time the early run takes the
day so far and the evening run the rest (every collector re-reads a window of days, so nothing taken early stays
short); when both are late, the first to start does the work and the other skips (the guard reads both slots,
`scripts/nightly_watchdog.py` `WATCHED`). Announcement collection has no guard: a second run re-reads its 3 days and
merges by event_id. Industry (02:43 UTC, changes slowly) is unchanged. If GitHub drops a whole night rather than
delaying it, only a trigger outside GitHub helps (item a below).

## Site keep-alive, 17 Dec 2026 (owner: "Delay is fine")

The site slept because Streamlit Community Cloud puts an app to sleep after 12 hours with no visitor (docs.streamlit.io,
"App hibernation", read 17 Dec 2026); nothing in this repo had ever opened it. A bare HTTP request is not a visit (the
app answers it with a login redirect), so `scripts/site_keepalive.py` opens the site in Chromium, presses "Yes, get this
app back up!" when the sleep page shows, waits for a page to draw and stays 30 s. Workflow `site-keepalive.yml`, every
2 hours at :23 and by hand; it holds no secret. GitHub's late and dropped scheduled runs (below) mean the site can
still sleep if several slots in a row are lost; the parked external trigger (item a) would close that. Checked on 17 Dec
against the live site while it was awake; the wake button path is tested on the page text only (`tests/test_site_keepalive.py`)
until a run meets the sleep page.

## Data fixes before the Ideas page, 17 Dec 2026 (owner: "start the data fixes. Existing pages stays, add new page")

Found while reading a week of the site's own data for the sample front page (artifact, 17 Dec). In order:

1. **Net buys against sales, done.** Skipper's promoter group showed as a buyer of Rs 6.99 Cr and a seller of Rs 32.44 Cr
   on the same day (25 Nov). `ideas.decisions` now nets each decision-maker's two sides over the period: the row is on
   the side both the rupees and the shares net to, with the net amount (`gross_value`, `other_value`, `other_shares`
   kept; "net of Rs X bought/sold" on Today, Filings and the company page); a wash, or rupees and shares pointing
   opposite ways, is on neither side; a net under the bar is clubbed. The track record nets a promoter group's (or a
   director's) buys and sales made public on the same day (`track._net_side`), so a churn day is no longer a promoter
   buy; `RULES_VERSION` 2026-12-17, so the forward record marks rows from this rule on. Expect the Evidence numbers to
   move slightly at the next Precompute. Not netted yet: spotlight and cluster (buys only, per person).
2. **Shares on one basis across a split, done.** Kapston's promoter sold on 20 Nov and 5 Dec (Rs 5 shares) and on 11 Dec
   (Re 1 shares, after the 1:5 split of 10 Dec); the decision averaged Rs 277.7 as traded and read "-54.8% since"
   against Rs 151. The site now sets each eligible trade's split factor (and each shareholding quarter's) once on the
   context (`ctx.with_split_factors`); `ideas.decisions` adds shares on today's basis, so the average is Rs 125.2 and
   "Since" is measured against it without a second factor (`price_basis` 'today'); % of the company and the group's
   holding change use the pattern's share count on the same basis. A trade whose basis is unknown (two splits since)
   blanks the decision's shares and average rather than mixing. Marked "adj." on the tables. Checked on fixtures from
   the filings; the real Kapston rows show at the next Site preview.
3. **Pledges, done as far as ours goes.** Stakes said "No pledge filings in the period" for 10-16 Dec. Not our filter (the
   page reads the day filed): NSE's Reg 31 feed (`corporate-pledgedata-sast3132`) returned the same 13 filings on every
   run from 9 to 16 Dec and added none (run logs: fetched 13, added 0, archive 1,012); adds before that came in bursts
   (8 on 24 Nov, 3 on 27 Nov, 6 on 8 Dec, 7 on 9 Dec). Because "fetched" was never 0 the empty note (C4) never showed.
   Now: the nightly names the newest filing (`newest_filed`) and calls the feed quiet when it is 5 days or more old
   (`quiet_since`, a note on Data health); the page says "NSE's Reg 31 feed lists nothing made public after 9 Dec"; and
   BSE's Reg 31 filings, already archived nightly as announcements (146 takeover filings on 15-16 Dec, Reg 29 and 31
   together), are listed under NSE's table from `clean/current/bse_reg31.parquet` with the PDF, marked not read (rule 8).
   Open: why NSE's feed went quiet (not checkable from here: NSE refuses this container); reading the BSE PDFs for
   shares and lender is the announcement reader's job, which is off.
4. **Results, two causes, fixed as far as ours goes** (checked in R2 with Clean peek `RESULTS_CO`, read only).
   - Hatsun filed consolidated and standalone to Dec 2025 and standalone only from Mar 2026 (its subsidiary no longer
     consolidated). The company page took consolidated whenever any existed, so it stopped at Dec 2025; it now takes the
     basis of the newest quarter (`company_glance.growth`), and the cards' "last quarter" compares the year-ago quarter
     on the same basis (`context.last_quarter`; it had set Sep 2026 standalone against Sep 2025 consolidated).
   - Kovai Medical, Kilburn Engineering, M.K. Exim and Vijay Solvex trade on NSE (NSE equity list, NSE market cap) but
     file results with BSE only: 13-22 BSE result announcements each in 2026, none on NSE, no filing in NSE's results
     archive. Their pages now list the latest BSE results filings with the PDF, marked not read
     (`clean/current/bse_results_filed.parquet`, built nightly from BSE's announcements). Open: reading BSE's results
     XBRL for the figures (a new collector; its endpoint is not checked from here), and counting how many companies in the
     universe are in the same position.
5. **Ideas page, built** (owner: "start the Ideas page now, don't wait for merge"). `/ideas`, in the menu beside Today;
   Dashboard stays the default and every other page stays. One card per company in four sections: buy candidates,
   research queue, avoid (or sell if you hold), and big sales that are not signals. Each card says what happened, why it
   matters, the evidence line for that kind with its numbers, the open question (research and avoid), what to check
   first, and what ₹1 lakh buys. The rules are in `insiders_clean/cards.py` (version `CARDS_VERSION` 2026-12-17; the
   docstring is the rule book, `docs/SIGNALS.md` "Ideas cards"), drawn by `screens/ideas_page.py` from the site's own
   tables. Precompute stamps each night's buy and avoid cards into `ledger/ideas/<run time>.parquet` (write-once; a
   company is stamped again only when its verdict changes or 30 days pass), with the close of that night.
   Tested on the week read by hand (`tests/test_cards.py`: Gokaldas and Lincoln buy, Thomas Cook and Xpro research,
   Hero Motors, Steel Exchange, Embassy and Onix avoid, Emcure not a signal). First Site preview on real data (run
   49982409964): drew without errors, 4.2 s cold (2 s of it scanning results per company, fixed by cutting the table
   once), and 51 buy candidates, 41 of them plain promoter buys, whose record is thin (+1.6% at 3 months, 55% beat
   Nifty 500). The buy bar now needs the kind 10 points ahead at 6 months and the stock not already 15% above the
   insider's price; the rest go to research with the reason said. Lincoln moves to research on that rule. Research then
   held 110 companies, most of them only a thin record or routine buying; those now go to a collapsed "Also bought"
   table (owner, 18 Dec 2026: "move thin-edge and routine buys into an also bought list"). Open, in order:
   - The record of the verdicts: read `ledger/ideas/` against Nifty 500 (as `forward_outcomes` does for signals) and
     show it on the Ideas page once there are 30 cases per verdict. Until then the page says the record is being kept.
   - Spotlight and cluster are not netted against sales (item 1), so a card can name a cluster that nets out.
   - Outside context (sector cycle, tariffs, a lawsuit) is not in the data; the check line says to read it.
   - The thresholds (₹1 Cr director sale, 0.5% promoter sale, 50%/20% pledge with 10% of the company, 1% deal buy) are
     the hand reading of one week, not fitted; change them only with a new `CARDS_VERSION`.

## Site sync audit, 8 Dec 2026 (branch `ccr-838795e7-e2gylr`)

The site was a day behind: GitHub started neither Monday 7 Dec's nightly nor its backup, nor the watchdog's morning
slots; it was started by hand at 05:08 UTC and Precompute finished at 05:50. Measured 1 Nov - 8 Dec: the repo's
scheduled runs started a median 4-6 h late (p90 about 10 h), half the watchdog's slots never started, and the
site's data landed 10-23 h after due in the first week of December (6 h in early November). Fixed here:

- Watchdog runs hourly, when NSE events, Announcement collection, Industry or Precompute finishes (`workflow_run`,
  which fires only sometimes here: it restarted the dropped nightly at 02:00 UTC on 9 Dec), and as their last job, so
  it no longer rides only on the cron queue it guards; it also watches Announcement collection and restarts a missed Precompute; at most 4 failed full
  runs (2 for Precompute) per slot before it stops restarting and warns.
- A guard-skipped run (green in seconds) no longer counts as the night's work. Both schedule slots of the nightly and
  NSE events use one guard (`nightly_watchdog.py --guard`), keyed on the slot time, not "a success in the last 12 h".
  Crons moved off :00. Manual runs with a target date are named as backfills and do not count as the nightly.
- The alarm goes red when a continue-on-error step that writes the site's tables failed (the clean step above all).
- Top bar: "Nightly update late: last ran ..." when the clean run is older than the last weekday slot + 14 h.
- Push triggers on 20 workflows for old session/audit branches removed (they ran branch code with the R2 write key).
  `announcement-reader` lost its workflow-wide `actions: write`; missing job timeouts added; `nse-validation` and five
  NSE scripts no longer default to 2026-08-31.

Open, the owner's to decide or do:

| # | Item | Why |
|---|---|---|
| a | **External trigger**: owner, 8 Dec 2026: none. **Parked 11 Dec 2026** (owner: "park B and C, we will come back"), after GitHub started every scheduled run 12-14 h late on 9-10 Dec. Options weighed: a Cloudflare Worker on a timer starting the watchdog (recommended: the only one that covers a dropped night; a fine-grained token for this repo, Actions read and write only, held by Cloudflare, which already holds the data), cron-job.org (a third party holding the token), own machine (declined 8 Dec). Until then a dropped night is restarted by hand | owner's decision |
| b | **Read-only R2 token**: owner, 8 Dec 2026: keep the one key. After the deletions it is held by the nightly writers, by-hand tools and Site preview (PRs from this repo's branches only) | revisit if a PR job ever runs code from outside the owner |
| c | ~~`mf-portfolios-own` on a self-hosted runner~~ **Done 8 Dec 2026 (owner: no self-hosted runner)**: workflow and `docs/OWN_RUNNER.md` deleted. The runner was never set up, so its first scheduled run (11 Dec) would have waited 24 h holding `r2-archive-writes`, every day to 16 Dec | - |
| d | ~~Delete the obsolete probe workflows~~ **Done 8 Dec 2026 (owner: yes)**: 25 deleted (AI, OCR, text and attachment probes, one-off peeks, samples and reports, `nse-validation`, `r2-connectivity-test`). Kept as by-hand data-audit tools: `clean-peek`, `corporate-peek`, `trading-audit`, `chain-stats`, `card-audit`. Their scripts stay in `scripts/` | - |
| e | ~~Announcement reader writes `archive/announcements/` outside the collector's lock~~ **Done 8 Dec 2026 (owner: the reader must not write or collect)**: `collect()` reads the archive only; the integrated-filing fetch and the history collection inside the reader are removed; tests fail if the reader creates an exchange client, raw store or archive merge. Left: the day markers history reading waits on (`archive/announcement_backfill/collection-days/`) were written only by the reader's old history collection; before history reading resumes, Announcement collection must write them for the days it verifies. Separately, storage-trim deletes what `filing-text.yml` writes each Sunday | reader resumed only after Announcement collection writes the day markers |
| f | Site caches stack to about 20-30 min (some views 1 h) after a write; `clean/current/` tables are written one by one, not as a set | acceptable for a nightly site; named so nobody chases a 30-minute lag |

## Foreign investors page, 28 Nov 2026 (merged, #329)

Owner asked for a page on FII buying like Funds. There is no FPI month-end portfolio, so it is built from what exists
(`streamlit_app/screens/foreign_investors.py`, arithmetic in `fpi_logic.py`, tests `tests/test_foreign_investors.py`):
NSDL daily and NSE provisional flows, NSDL sector fortnights, the quarter-end change in each company's FPI % (company
snapshot) by size and industry, named FPIs over 1% that added, cut, crossed 1% or fell off the list (`public_holders`),
and FPI-named bulk and block deals (day by day with the rule that read each client as foreign, and over a period; a toggle adds funds the name does not place; and a coverage table: those deals against NSDL's gross FPI purchases for the same days, measured on the data, not assumed). In the top bar beside Funds. Not built, because no source: FPI holdings by stock
between quarter ends. Open: the "≈ ₹" columns are points times *today's* market cap (not what was paid; a quarter-end
price would need a price lookup per company); the FPI Category I / II split is merged in `fpi` and not shown; named FPIs
are read for NSE companies only (item 12 below); a deal's client is called foreign from its name only.

## Fund-house files: every line archived, 21 Nov 2026 (branch `mf-all-lines`)

Owner: every line of every raw file must reach the database. The raw coverage audit (21 Nov) found the fund-house
parser kept equity only (ICICI 33,232 non-equity lines, nps_lic 66,409 only in raw), skipped sheets and summed
duplicate lines. Now every filled row of every sheet read goes to `archive/mf_lines/` with its kind (equity, debt,
money market, cash, derivative, other, from the workbook's own headings), and every sheet not read to
`archive/mf_sheets_skipped/` with the reason (`docs/DATA_DICTIONARY.md`); the equity tables are byte-identical
(`tests/test_mf_lines.py`). **Next:** after merge, run Mutual fund portfolios (workflow) once with `lines` ticked
(months and houses blank) to fill every month already in raw, then Raw coverage audit with sources `amc`: the
non-equity lines should be found stored; what stays is the rows of skipped sheets (index and notes sheets), named.


## Where things stand (21 Nov 2026)

- **Data.** NSE and BSE insider filings, bulk and block deals, SAST, corporate actions (NSE main board and SME board),
  board meetings, shareholding patterns (promoter group, public holders over 1%, ownership by investor type), further
  issues, results XBRL (broadcasts from 8 Apr 2025), tradability flags, a price layer (NSE + BSE bhavcopy from
  1 Jan 2025), market flows (NSE provisional FII/DII, NSDL FPI daily and fortnightly sectors, SEBI mutual fund trends),
  fund houses' month-end portfolios (44 mutual fund houses and 7 NPS pension fund managers, `collectors/mf_portfolios/
  houses.py`), and the four-level industry classification. Product window: transactions from 8 Oct 2025.
- **Site** (insiders.streamlit.app, from `main`): Dashboard (default), Today, Insiders, Funds, Deals, Stakes,
  Situations in the bar; Results, Calendar, Filings, Companies, Investors, Data health under More; the company page is a
  decision page. Page-to-table map: `docs/DATA_TO_PAGES.md`, "The site on 21 Nov 2026".
- **Storage**: R2 bucket 2.29 GB on 21 Nov 2026 (2.44 GB on 20 Nov before zstd and gzip of `.xls`/`.txt`, #307).
- **Runners**: everything runs on GitHub's hosted runners (no self-hosted runner: owner, 8 Dec 2026).

## Done 19-21 Nov 2026 (merged to main)

- **Fund houses.** One shared browser for Edelweiss and Bandhan (#308); Angel One, WhiteOak, Edelweiss and Bajaj
  refuse GitHub's runners by address and are kept apart (`houses.RUNNER_BLOCKED`, `NOT_COLLECTED` with the reason),
  Union refuses machines outside India (`INDIA_ONLY`); access-request emails drafted in `docs/MF_ACCESS_REQUESTS.md`.
  ICICI Prudential and AlphaGrep collected through their own list services, read on the runner (#304); Mahindra
  Manulife and Helios added (#301); 12 more houses (#288); NPS pension fund managers (#287). Scheme-by-scheme tables
  and the AMFI scheme count check (#302). Own runner workflow and setup (#309).
- **Funds explorer** (#293): month or 3/6/12-month windows, size and industry filters, month-to-date deals, lists by %
  of company and size, house positioning, coverage by value.
- **Price jumps** (#303): IIFL Finance's false 5:4 "bonus" (NSE's block window series `BL` taken as the day's price);
  side-window series never a close, no factor across a session the layer lacks, filed splits on a new ISIN or after a
  gap applied, BSE keeps its own factor where NSE did not print; the audit `clean/reports/price_jumps.json`.
- **Demergers and schemes kept in the action feeds**, NSE actions backfill by month (`run_daily --dataset actions
  --from`) (#311).
- **Demergers adjusted at the ex-date close** (#314, owner directive 20 Nov 2026, which reversed "splits and bonuses
  only" for filed demergers): `KIND_ADJUSTED = ('split_bonus', 'demerger')`; `docs/CLEAN_LAYER.md`, "Price
  adjustment".
- **NSE SME corporate actions** (#319): only `index=equities` was asked, so NSE SME names had no splits or bonuses on
  file; all 12 companies behind the study universe's 13 unexplained price jumps were NSE SME names with no BSE code.
  With the SME board asked, 12 of the 13 are explained. Left: GICL, 15 Oct 2025, with nothing filed on either exchange.
- **Industry classification, four levels** (#292; incremental save and resume #312; BSE four at a time #315):
  4,835 companies have all four levels; 867 NSE-only companies keep the VR export's two levels, because NSE refuses
  GitHub's runners; companies with no class went from 225 to 40. Used by Results, Funds and the Dashboard.
- **Speed** (policy in `docs/PRODUCT.md`, "Speed"), measured:
  - Industry fetch (#315): 26 minutes for 3,250 BSE scrips (was 6-7 hours one at a time).
  - Nightly BSE step (#316, shareholding XBRLs four at a time): 6.6 minutes (was about 25 of the nightly's 37).
  - Filing text (#318: a file filed twice read once, OCR one page per CPU, PPM pages): about 106 filings a minute
    (was 19: the 14 Nov run, 3,034 files in 161 minutes).
  - Mutual fund raw flush (#317: 16 at a time, fund houses side by side): under 30 seconds (was 47 minutes).
- **Results revenue line**: banks and insurers read under their own revenue line, `revenue_basis` (#310); statement
  lines read from same-period sibling contexts (`results.same_period`: 51 Sep 2026 filings, 43 Ind AS and 8 NBFC, had
  put the period end in a metadata context) and Ind AS 117 insurers (`INS_IND_AS`, `InsuranceRevenue`, e.g. GODIGIT)
  (#321). Before #321, 55 companies of the Sep 2026 quarter had no revenue line. FY quarter, size and industry
  filters, KPI cards and sector roll-up on Results (#290); like-for-like basis comparisons (#297).
- **Raw coverage audit** (#320, read-only, `raw-coverage.yml`): of 83 `raw_v2/` datasets, 5 fully captured, 45 with
  gaps, 31 not checked, 2 with no parser found.
- **Site**: Dashboard (#296), company decision page (#299), bought-or-sold charts on Insiders, Deals, Stakes, People
  & funds, Holders and Investor flows (#294, #305), one date control on every dated page (#291, #298), controls
  redesign with radius tokens and no pill shapes (#300), Streamlit 1.67.0 (#295), block deals with the seller counted
  once (#289), Parquet written with zstd (#307).

## In progress (branches, not merged)

Owner, 21 Nov 2026: every raw line must reach the database from now on (`docs/PRODUCT.md`, "Raw retention").
- `mf-all-lines`
- `events-keep-all`
- `bse-shp-archive-all`

Done when: merged, and a Raw coverage audit run after them shows no dataset with gaps that is not named here.

## Open, in order

| # | Item | Done when |
|---|---|---|
| 1 | **Weekly Storage trim, matched to the raw retention decision (28 Nov 2026, owner: option 2).** The scheduled run (`storage-trim.yml`, Sundays 06:23 UTC, `--delete`) now runs `filing_text compress report`. `price_zips` was taken out on 21 Nov (#323) and `results_xbrl` on 28 Nov: neither is deleted by age or by its own guard. `filing_text` still deletes every filing-text day file but today's (derived text in `archive/`, the owner's 15 Nov order; the reader is parked); `compress` is lossless (checked byte for byte). By hand, the steps still run as picked | `price_zips` and `results_xbrl` back in the schedule only for a dataset the Raw coverage audit (item 3) finds fully captured, read whole |
| 2 | **Results rebuild after #321**: `clean/current/results.parquet` is rebuilt by the NSE events run; until then the 55 companies stay without a revenue line on the site | after the next NSE events run, `clean_peek RESULTS_BASIS` shows the Sep 2026 quarter's companies without a revenue line, each named |
| 3 | **Raw coverage: 45 datasets with gaps, 31 not checked, 2 with no parser** (#320). The three branches above cover part of it | every dataset fully captured, or its gap named here with the reason; the 31 checked (whole, not sampled) |
| 4 | **867 NSE-only companies at two industry levels**: NSE's quote API refuses GitHub's runners (`docs/DATA_DICTIONARY.md`, Industry classification). 40 companies have no class at all | they have NSE's four levels (a machine NSE answers, such as the own runner), or each is named with why not |
| 5 | **Angel One not collected** (WhiteOak, Bajaj and Edelweiss are read since 28 Dec 2026, `docs/WORKAROUNDS.md`): it refuses GitHub's runners by address, and there is no self-hosted runner (owner, 8 Dec 2026) | collected from a source GitHub's runners can reach, or named as not collected |
| 6 | **Fund houses not collected**: Union (outside India refused); access requests in `docs/MF_ACCESS_REQUESTS.md` are the owner's to send. NPS: UTI and Kotak (browser checks), Tata (its list never loads); Aditya Birla's October link answered 404 on its own site | each collected or its reason re-checked monthly |
| 7 | ~~HDFC 2025-12 scheme rows~~ **Read 11 Dec 2026 (run 44668289349, 20 Nov, `--schemes`, houses hdfc bandhan)**: the raw copy did not add up (53 files, 39 schemes, 594 ISINs against the archived 704; scheme shares 1.57 bn against the house's 8.01 bn, median ratio 0.30), so the run fetched the house's files again; those added up and were written (`fetched: [2025-12]`, nothing `not_written`). Runs 44798048093 (20 Nov) and 44866964416 (21 Nov) show `not_adding_up` 0 in every month. HDFC Mutual Fund has every month 2025-10..2026-10 (the full run 44514251606 names no HDFC month not found); the HDFC not collected is HDFC Pension (item 6) | - |
| 8 | **Dispatches named in the merged PRs: ran, reports not read.** Confirmed from the Actions run history on 28 Nov 2026 (the runs exist and ended in success; their inputs and reports were not read): Market flows backfill (run 1, 19 Nov 10:14 UTC, 8 min, #283's head); Mutual fund portfolios (runs 7-11, 20-21 Nov, on #304, #306, #308, #318 and #325 heads; two earlier runs on `main` and `mf-icici` were cancelled); Price backfill (run 8, 20 Nov 01:14 UTC, 3 min, after run 7 was cancelled); R2 Storage Write (run 87, 18 Nov 16:08 UTC, 35 min, #274's head, the nseindia.in fix). Not shown by the run list: which months, houses and dates each took, and that Precompute slim assets followed the price backfill | each run's log or report read and its counts noted here |
| 9 | **Price jump left unexplained**: GICL, 15 Oct 2025, nothing filed on NSE or BSE (the `price_jumps.py` docstring now matches `adjust.py` since 28 Nov 2026: a filed demerger is adjusted at the exchange's base price or the ex-date close) | a filing or source explains GICL, or it stays named in the audit |
| 10 | ~~Filing text downloads up to 4 at once per host~~ **Decided 11 Dec 2026 (owner: keep 4, NSE included)**: `docs/PRODUCT.md` speed rule now names it as the one exception. Weighed: downloads are about 2% of that run's time (14 Nov: 3,034 files in 161 minutes, nearly all OCR), and `nsearchives.nseindia.com` also serves the price files, surveillance lists and attachments; NSE's terms bar automated collection and say NSE may monitor access | - |
| 11 | **Cash, TREPS and receivables per fund house**: the collector keeps equity lines only | parsed from raw (the `mf-all-lines` branch may cover it) |
| 12 | **Public holders**: **BSE-only companies built 11 Dec 2026 (owner: build it, reference data only)**: NSE's parser reads each `bse_shareholding` filing's inline XBRL into `clean/current/bse_public_holders.parquet`, read by the site with NSE's (`docs/DATA_DICTIONARY.md`, public_holders); "count first" was dropped because counting needs the same parse. **Next, by hand:** BSE history backfill, dataset `shareholding`, `holders_from_raw` true, dry run (counts: filings read, with raw, holders, companies with a holder), then the same not dry; read the counts here; then remove the "BSE-only companies are not read yet" notes (`screens/method.py`, `glossary.py`, `foreign_investors.py`). **Promoter group `pct_of_company`** was 100 times too big for taxonomy 2025-05-31 filings (MOTILALOFS Jun 2025: 2122 for 21.22%; `parsers.parse_shp_members` multiplied the filed % by 100): fixed in the parser 28 Nov 2026, the % now shares / SEBI's base as the public holders (`tests/test_promoter_group.py`, both taxonomies and the BSE inline path). `--reparse-raw` (dataset shareholding) now also reads the members again from the kept raw XBRL into a new write-once batch, and the clean table takes the latest parse of each filing (`tests/test_shareholding_categories.py`). **Done 28 Nov 2026 (owner approved the run; checked with Clean peek `PROMOTER_PCT`, run 46142785809): the re-read (NSE Corporate Events, dataset `shareholding`, `reparse_raw` = 1, run 46139664132) read 9,265 filings with a raw copy (no missing raw, no hash mismatch; members: 9,263 match, 2 name no member); `promoter_group` now holds 229,728 members in 9,062 filings of 2,378 companies, all parsed on 28 Nov, the largest % of a company 99.93%, no member over 100%, no filing whose members add up to over 100.5%.** 3,072 archive rows have no raw copy (fetched before 12 Oct) and carry no members. The same run shows 3 filings whose investor-type parse failed (`ValueError`) and 195 whose public holders include sections not read (resident individuals up to Rs 2 lakh, foreign nationals, relatives of promoters, ...): named, not yet looked at. **BSE-only public holders (owner, 28 Nov: count first)**: how many BSE-only companies are in the study universe and how many name a holder over 1% (to show on Data health), then decide | the catch-up's counts read here and the three notes removed |
| 13 | **Two directors, same rupees and %** (Vectras Enprocon): read `tables.insider_trades.same_trade_two_names` and the rows' `app_id` (`clean_peek TRADES:<code>`) | removed only if it is one filing |
| 14 | **NSDL's DII pages** (`DIIGenerateReport.aspx`) not read | read, or a reason |
| 15 | **ICDR minimum by VWAP** for issues that do not file it: needs each issue's relevant date, which no source we collect carries | a source with the relevant date |
| 16 | ~~Year-on-year before Apr 2025~~ **Decided 11 Dec 2026 (owner: do nothing)**: no collector for the older `corporates-financial-results` feed and no integrated-filing backfill to Jan 2025. The company page already says when a quarter has no year-ago figure. The gap closes by itself: integrated filing began with the Dec 2024 quarter (SEBI circular of 31 Dec 2024), so each new quarter pushes one affected quarter out of the 8-quarter chart, none left by the Sep 2027 results | - |
| 17 | **Forward record of the Worth-a-look shortlist** (started 12 Nov 2026) | three months of picks measured |
| 18 | **Named-investor aliases** (`insiders_clean/investor_aliases.csv`) grow as names are checked | ongoing |
| 19 | **BSE**: rights terms not collected; BSE's recent SAST feed is thin for an unknown reason | collected; cause found |
| 20 | **Complete website redesign, page by page** (owner, 28 Nov 2026; reference site tipsheet.markets; "change look and kit together", light only, CSV wanted). Spec: `docs/DESIGN_V4.md`; benchmark: `docs/BENCHMARK_TIPSHEET.md` (text pass and a browser pass done 28 Nov). Built: the kit `ui/v4.py`, the one new stylesheet `ui/v4.css` and the editorial type tokens in `ui/theme.py`; **Foreign investors** is the first page on it; batch 2 (28 Nov) moved the **Dashboard** head and reading grid and the **Funds** page onto it. Batch 3 (28 Nov): the old head, tile and question helpers (`ds.head`, `ds.stats`, `kit.head`, `kit.tiles`, `proto._qa`, the Dashboard's question helper) draw with the kit, so about twenty pages take its look; batch 4 (28 Nov) moved the pages that drew their own head (Today, Insiders, Situations, Deals, Stakes, Data health, Calendar, Investors, Results); batch 5 added the **Glossary** page (More and the footer; its numbers come from the code's constants) and moved the Investors directory's tiles onto the kit; batch 6 added the **Method** page (More and the footer; its figures come from the code's constants) and moved the company page's verdict head onto the kit; batch 7 (28 Nov): page foot on the kit (a div: the old stylesheet hides `<footer>`), section descriptions visible, short-first notes with the rest under "More" (`v4.note_html`, `v4.foot`), the company page's "since the latest quarter filing" strip, readable fund house names; the Dashboard's tiles and charts, the page bodies (the company filings table now has Shares, Price, Value and % of mcap as their own columns; the Insiders, Today and Deals story rows still read as sentences and need the same treatment) and the rest of the global header are still to do (owner, 28 Nov: "0 score" on the live bodies, "full pages, not small sections"). To do, in order: the rest of the Dashboard, Today, Insiders, Deals, Stakes, Situations; Results, Calendar, Filings, Companies, Investors, Data health, the company page; the global header; then delete the five old stylesheets. Components still to build when a page needs them: segmented tabs with counts, sortable table with show-all, key-date tile, empty state, heatmap table. **CSV downloads are on** (`v4.CSV_DOWNLOADS = True`, owner's decision of 28 Nov, for every source): the Foreign investors page has them, each other page gets its buttons from an `export_*` function as it moves onto the kit | every page on the kit and the one stylesheet, no page-specific CSS left, a before and after screenshot of each page at desktop and phone width (Site preview) in its PR, the owner signing off page by page |
| 21 | **Held-back filings: solve, do not leave** (owner, 28 Nov 2026, from the live Data quality page: 1,648 not equity shares, 583 company not found, 295 value as one share's price, 198 mode not stated, 141 price far outside, 127 market trade with no value, 79 holding jumped 20x, 74 value over 25% of market cap, 66 holding change differs, 54 value off by a power of ten, 44 mode says buy / type says sell, 27 valued at face value). **Dropping what is not useful (owner, 28 Nov; 4g): 290 ADR/GDR/FCCB, debenture, unit, derivative and government-security filings are dropped from the clean table, counted; warrants (315) and preference shares (3) stay flagged (a promoter's warrants are an investing decision); "any other instrument" (992: 715 ESOP exercises and about 165 REIT/InvIT unit trades, read 28 Nov) has those two groups dropped and the 153 that remain read as shares (mostly equity under a generic type: a Dr. Reddy's KMP's Rs 61.8 Cr sale was being kept out of the rankings; 4h); ESOP exercises filed as equity stay as staff trades, to be sized by the next peek; deleting from R2 itself is not done (raw is write-once, nothing may exist only in raw, deletion is irreversible): the bucket is 102,922 objects, 2,685 MB; what is plausibly not required is about 100 MB (3.7%: the pre-raw_v2 `raw/` and `canonical/` layout 77 MB, `prices/udiff_extra` 18 MB, the parked reader's files 11 MB); the rest is raw (63%) and the permanent archive; the list and the four decisions for the owner are in `docs/SITE_INVENTORY.md` part 6.** **Owner 29 Nov: drop the 1,358 held rows and the ESOP exercises from the clean table (4j; `drop_held`, counted as Removed `held_<flag>` and `esop_exercise`, the archive keeps them); the rest by recommendation: non-market kinds kept, R2 not deleted. Takes effect on the next clean run. To remove with their pages: the Filings "Held back" pill and the company "Staff trade" filter.** **Live after #339 (29 Nov, `docs/SITE_INVENTORY.md` 4i): rows needing review 2,965 to 1,358, "any other instrument" flagged 0, not-equity flagged 318 (warrants, preference shares), company not found 396 (296 are JBCHEPHARM, open), 3,050 ESOP rows remain in the clean table (owner's call whether to drop).** **Stubborn holds read 28 Nov (4f): the not-equity rows are warrants, debentures, ADRs and "any other instrument", so they show as "Kept out by design"; 148 of the 155 "mode not stated" have no mode filed (own flag now), 7 mapped; 308 of the 579 unmatched are one company, JBCHEPHARM, Jan 2026: open, keep a history of symbol-to-ISIN pairs; the 126 no-value trades are open.** **Read on real data 28 Nov (run 46158405315, `docs/SITE_INVENTORY.md` 4e): 349 values put right (295 one share's price, 54 wrong unit), rows needing review 2,965 to 2,625; the unique-name match found only 2 of 581 and the plain-Shares rule recovered none of the 1,600 not-equity rows: a peek now lists their types, the unmatched companies, the unrecognised modes and the no-value trades.** Done in code (28 Nov): value repaired where the day's prices confirm it (unit errors, one share's price, swapped fields; `value_filed`, `value_repair`), company found by its unique exact name, plain "Shares" taken as shares. **Not yet seen on real data** (#337 is open; nothing is live): after it merges run Clean only, read the new counts on Data quality (repaired, unmatched, not equity) and record them here. Still held, with the fix to try: mode not stated (list the unrecognised mode texts the run reports and map the ones that are plain buys or sales), market trade with no value (the twin copy on the other exchange, else the day's volume-weighted price marked as an estimate), value over 25% of market cap (many are the repaired kinds; recount), holding jumped 20x and holding change differs (check against the filing's own before/after lines and the revision markers), valued at face value (no price to put in: leave) | each count read after the run, every remaining hold with a stated reason that cannot be solved from the filing |
| 22 | **Copy and layout audit, line by line** (owner, 28 Nov 2026: "do you need such long sentences?", "check each and everything line by line and find solutions"). Rules now: a note shows at most 28 words and puts the rest under "More"; a Data quality label is at most 6 words (tested); a page subtitle is one sentence of about 25 words. Done: notes and footnotes split automatically, the Foreign investors, Method, Dashboard, Calendar, Raises, Big holders and Data health texts cut, Data quality labels shortened. Measured on the 25 pages with fixture data (a browser pass of every visible note, tile line and subtitle): strings over 24 words went from 37 to 21. Still long: Foreign investors' first note (43 words), the Method answers, the Dashboard's coming-up line, the company page's results and filings notes, Risks, the Today strip ("Not measured on our data yet" three times: say it once), the Calendar meta line, the Funds, Sectors and Dashboard subtitles. **Layout of the bodies, still to do**: tables and filter pills on the kit's look (the filter pills are the old bordered boxes; the table headers and rules differ from the question sections), names no longer cut with an ellipsis (wrap to two lines), the holders table's long right-hand text, and the heavy black section rule against the kit's light one | every visible note at most 28 words, no name cut with an ellipsis, one rule and one pill style across the site, a before and after screenshot per page |
| 23 | **Site inventory, and data held but not shown** (owner, 28 Nov 2026: "make an inventory list of all the pages, section by section ... tell me data we already have and not using ... everything must be documented"). Built: `docs/SITE_INVENTORY.md` with 1) every page, section and table read, generated from the code by `scripts/site_inventory.py` (27 pages), each section a redesign checkbox; 1b) the headings as drawn on a running site (`scripts/site_headings.py`; the test folder lacks sections that need data, so run it on real data); 2) every clean table and the site modules that read it; 3) twelve datasets collected and shown nowhere (F&O open interest, NSE PR-zip lists, index P/E and P/B, announcements, filing text, fund portfolio lines, FPI assets under custody, results beyond revenue and profit, tradability, fund coverage, SME flags, NSDL DII) and six used thinly (dividends, latest holding after a trade, insider measures, shareholding categories, BSE-only companies, deals). A test fails when the inventory is out of date. **To do**: the owner picks rows of 3a and 3b to build; tick each Part 1 box as its section moves onto the kit; re-run `site_headings.py` on a real data folder after each batch; read the columns of `insider_trades`, `deals`, `securities` from the parquet schema (the dictionary does not head them by table name) | every row of 3a and 3b built or declined with a reason, every Part 1 box ticked or struck, inventory current in CI |
| 24 | **Build plan for the unused data and the page-by-page redesign** (owner, 28 Nov 2026: "plan it so work gets done faster ... apply your logical mind"). Decided in `docs/SITE_INVENTORY.md` part 4: step 0 merge #337, run Clean only and the new Data inventory peek (read-only; measures every "check first"; run 46157238582 on 28 Nov found: F&O open interest is not in the data and is declined, the filing text cache is empty, announcements start 14 Oct 2026, index P/E, FPI AUC, audit opinion, tradability and dividends are filled, see `docs/SITE_INVENTORY.md` 4d); then track S slim assets (F&O open interest, announcements, index P/E in the market strip) in parallel with pages P (trade-table component, Insiders, Today, SME filter, insider buying at a 52-week high from our own prices), Q (company page: latest holding, audit opinion, tradability, dividends, derivatives, announcements), R (Results, Foreign investors AUC, Dashboard), T (Announcements page, Calendar dividends, fund coverage, Data quality), U (the rest). Deferred: filing text, fund lines, NSDL DII, BSE-only holders. Declined: three technical columns. One push and one CI run per batch; the owner approves each batch's screenshots | each batch merged with its inventory boxes ticked, the peek's findings recorded against rows 1, 3, 4, 7, 8, 9, 13 |
| 25 | **Section templates ready before the page batches** (owner, 28 Nov 2026: "when it comes to page redesign we have those sections ready as per benchmark"). Built: stat tile with context and honest usual-range status, key-date tile, empty state with reason, band, workings, chart block with its caption pair and table, heatmap, tabs with counts, sort line, the one trade table (`ui/trade_table.py`), all on the hidden `/kit` page with specimen numbers; the template-to-section map is `docs/SITE_INVENTORY.md` part 5, with the company page's fixed section order. **Not built yet** (each when its first page needs it): view toggle and search styling, sticky first column and column control on phones, a ranked top-5 list in the kit's style, a legend that also filters | every inventory section assigned a template, no page drawing its own markup |
| 26 | **BSE insider CSV cut short (12 Dec 2026)**: the watchdog's R2 Storage Write (run 48923816565, 03:13 UTC, for Friday's dropped 18:37 slot) stopped the BSE insider history step: `Corp_Regulation_DownloadCSV_ng/w` answered 200 with a gzip body (Content-Length 364) that unpacks to exactly 1,024 bytes, cut inside the header (no `Reported to Exchange`, no rows). Checked by hand at 06:07 UTC: every window ending on or before 11 Dec gives the same 1,024 bytes (single days too, 20-29 Nov too); 3-12 Dec gives a whole file with 2 rows, both of 12 Dec. Friday's run (48778047539, 11:58 UTC) read 2-11 Dec whole (786 rows, 90 added). The parser refused the cut file, nothing half-written; the nightly BSE insider page feed wrote 95 rows. Same run: BSE shareholding list refused (`JSON without a row list`), NSE bulk and block deals `BLOCKED` (non-JSON for 2 of 3 windows). The guard counts an alarm-only failure as done, so no retry  **14 Dec (R2 Storage Write run 49286708166, started by hand at 12:31 UTC; the 10:37 slot had not started)**: the BSE insider CSV is whole again (5-14 Dec: 105 rows fetched, 104 added). The run's alarm was the BSE shareholding list again: BSE's 15-day period (flag 3), the month (4) and the year (6) answer `{}`, while today (1), a week (2: 88 filings), three months (5: 6,208) and every filing (0: 454,875) answer. The nightly asks for three months now, history mode for every filing. **15 Dec: confirmed and caught up.** Nightly 49459437800 listed 6,202 filings and read 150 XBRL files with no error. History run 49465658237 (900 XBRL) then listed every filing BSE holds (454,872, years back): it archived 430,271 and queued 111,835 as pending, most of them for quarters long before the product window. The clean table was not swollen: it keeps parsed filings only (8,892). Only filings from the quarter ending 30 Jun 2025 are read now (`SHP_FIRST_QUARTER`); older ones become `before_window` on the next run | done |
| 27 | **Mutual fund November 2026 (scheduled run 48872809200, started 20:49 UTC on 11 Dec, 16.5 h late)**: 45 houses read, 40 in coverage; not found: Baroda BNP Paribas, Abakkus, JioBlackRock (no file for the month on the page) and HSBC (links found, the reason lost to the log's 400-character cut; the log now puts the reason and each file's error first); ITI flagged `fewer schemes read`; 0 not adding up. **13 Dec: why the three were not found, all three files were on their pages** (posted 9 Dec): Abakkus (`Final_Monthly_Portfolio_30_Nov`) and Baroda BNP (`Monthly_Portfolio_BOBBNPMF_30th_Nov`) named the file with no year, the date only in a title beside it (Abakkus' page data "November 30, 2026"; Baroda's `<p class="file-name">`): `apis2.abakkus` / `apis2.barodabnp` read the title with the link, on top of the page's links. JioBlackRock's month list changed markup (no `span.ant-select-selection-item`), so no month was picked: the click is on `div.ant-select` now. All three checked live from a cloud machine for Nov 2026 and earlier months **ITI** (13 Dec): every sheet since August 2026 opens with 'ITI MUTUAL FUND (LIVE SCHEMES)', read as the scheme, so its 20 schemes were one (scheme rows, hedges and the flag wrong for Aug-Nov; house totals right); a house title is no longer a scheme name (dry run Nov: 20 schemes, 15 active equity) | next MF run reads them; then Mutual fund portfolios by hand, months `2026-08..2026-11`, houses `iti`, `reread` on (ITI's scheme and hedge rows from raw; August is off its page), and ITI's flag cleared |
| 28 | **Fund holdings net of stock-future hedges, HDFC name, HSBC November (12 Dec 2026)**: the November tweet's Laurus +₹1,624 Cr against our Active −₹475 Cr: index funds bought ~₹1,150 Cr (on 'Every scheme', not Active), houses we cannot read, and arbitrage-style schemes' hedged shares counted as holdings, now netted (`archive/mf_hedges/`, DATA_DICTIONARY). ICICI's −₹20,757 Cr is real selling in its own files. HDFC Multi Asset `MY2005` fixed (long title cell); HSBC November read (embedded workbook). Runs on 12 Dec: 48982691803 (HDFC, HSBC November), 48986419167 (HDFC Feb–Oct 2026 again: raw not stored), 48990199667 (hedges from raw, every house), 48993222638 and 48996142012 (houses with futures whose earlier raw was not stored, fetched again). **31 houses netted in every month, ~6.35bn shares off in November** (Mirae added by run 49073135241 on 13 Dec, all 13 months fetched again after its list moved to pages of 100). A house is netted in every month or none. Not netted: **JM** (July 2026 neither in raw nor on its page now: stays as filed), **Capitalmind** (its page answered HTTP 500 on both runs). No quantity filed: Franklin, ABSL, HSBC. Already net in their equity rows: UTI, Tata. Houses with months unread and no futures in November stay as filed (no difference). **Checked by hand on 13 Dec** against the houses' own October and November files (every row read cell by cell, not through our parser): Laurus for Axis, Nippon, SBI, Motilal, UTI, ABSL and Piramal for Axis, Nippon, ABSL equal the site's shares added or cut to the share; Rossell's 20,58,320 shares are SBI's five schemes. Against thewrap.in's November list: Rossell, Piramal, Neuland, Acutaas, Rategain within ~10%; Laurus differs because their figure counts index funds and arbitrage funds' hedged buying (SBI, UTI, Nippon, Axis, DSP: 17.5 L shares, ~₹451 Cr, each with the same short in futures); Paras (+₹267 Cr theirs, +₹4.8 Cr ours) and Crystal Crop (+₹110 / +₹25.7 Cr) were bought by houses we do not collect | JM and Capitalmind named |
| 29 | **Houses we cannot read (rechecked 13 Dec 2026; WhiteOak, Bajaj and Edelweiss read since 28 Dec)**: Angel One, WhiteOak, Bajaj answer this cloud session but refuse GitHub's runners (IP block, not a CAPTCHA); Edelweiss (Akamai 403), Navi and Union (Cloudflare challenge) refuse here too. AMFI's portfolio page only links to each house's own site: no mirror. What they hide, November: **Crystal Crop** is WhiteOak (3,147,694 shares new across six schemes, ~₹78 Cr; with our ₹25.7 Cr = ₹104 Cr against thewrap.in's ₹110 Cr); **Paras Defence** (thewrap +₹267 Cr, ours +₹4.8 Cr) is in none of Angel One, WhiteOak, Bajaj: Kotak, Edelweiss, Navi or Union. Options for the owner: (1) send the access requests in `docs/MF_ACCESS_REQUESTS.md` (drafted 20 Nov; not known to be sent); (2) a self-hosted runner in India (declined 8 Dec) reads Angel One, WhiteOak, Bajaj and Union; (3) a licensed data vendor for the four behind bot checks (reverses the 19 Nov rule that third-party re-packagers stay out, PRODUCT.md); (4) per-stock "held by houses we do not read": **built 13 Dec 2026** (`funds_logic.unread_by_stock`): at each stock's newest quarter end with both, the company's filed mutual-fund shares (B1a, every house) against our houses' filed shares (hedges in); under 50% seen and the rest 0.5%+ of the company flags "mostly unread" (company page "Which funds can't we see?", Funds page "Is this complete?" table), with any unread house the filing names over 1% (Kotak, Edelweiss, Navi, Union, WhiteOak, Bajaj Finserv, Angel One by name word). It says a quarter late and does not name a buyer under 1%; it does not replace (1)-(3). **14 Dec:** moved into the fund run as `mf_unread`: on the page, JSW Dulux and S. P. Apparels read 0% seen (a split gave each a new ISIN; the filing is kept under the new one, the September month-end under the old, and the site's copy of the fund tables is cut to today's ISINs); in the clean layer the two ISINs are one company (98% and 100% seen at 30 Sep). Shown once the next fund run writes the table | owner decides (1)-(3) |
| 30 | **Fund house months missing (14 Dec 2026)**: Raw peek: of 14 months (2025-10..2026-11) many houses had fewer, and a house absent at a month reads as unseen there (Hi-Tech Pipes 3% and Ecos 0% seen at 30 Sep are Bandhan's missing Feb-Sep 2026; Bandhan holds 1.9 Cr Hi-Tech shares and all 59.5 lakh of Ecos' filed MF shares). **Fixed and backfilled**: Axis 2025-11..2026-06 (names 'DD MM YY', #360), JM Financial (12 list pages reached 4 months, now 60) and ITI (3 links clicked, now 16) all 14 months (#361), Sundaram 2025-11 (a timeout), NPS Axis 2026-04/05, Abakkus 2026-07; Old Bridge March and July 2026 (`March_26_<hash>` missed the month pattern, #362). **Not offered**: Baroda BNP's page holds only the latest month (its archive is the pre-2022 Baroda fund); The Wealth Company lists from Sep 2026, Shriram from Apr 2026, JioBlackRock from May 2026; Old Bridge has no Jan or Jun 2026; Tata's page (about 11 months on a runner) draws no links from a cloud session; AlphaGrep and Choice had no equity scheme on AMFI's list in Mar 2026. **Bandhan**: the reader's dropdowns now wait to open and a stalled download is retried (#361), but Dec 2025 still read 66 of 77 schemes with the same 11 missing on all four passes (Flexi Cap, Contra, Multi Asset Allocation among them: choosing them leaves the previous scheme's file on the page). A month short of equity schemes would read as Bandhan selling them, so its older months are not backfilled; its stored January 2026 is short too (12 of AMFI's 16 equity schemes; Large Cap, Focused, Healthcare, Multi-Factor), not compared with any month as Dec and Feb are absent. Later the same day: an empty scheme list now reloads the page (#364); reloading before every retry pass was tried and dropped (Dec 2025 read 41 of 77; earlier runs 66, and Jun 2026 45): the page answers differently run to run, so no change could be shown to help. **Flag fixed (#364)**: `unread_by_stock` read our holdings from `mf_changes`, which lacks a house-month whose month before is missing, so Bandhan's January was never seen before its gap and a house back after a gap (The Wealth Company, Sep 2026) was left out of 'ours'. It reads `mf_holdings` now: run 49304796022 gave 2,000 companies, 1,850 seen, 98 mostly unread (was 140), 38 house month missing (was 2), 14 over filed; the live company pages for Ecos and Hi-Tech Pipes say 'A gap in our data: we see 0%' and '3%'. **15 Dec: a second place to look** (owner: "back up alternative ... for future also"): Advisorkhoj's Form Download Centre links every month a house filed, to the house's own addresses (a link index, not a mirror: checked 15 Dec). Read for Tata, Shriram and Old Bridge when their page gives no file (`House.index`); from this session Tata Oct-Dec 2025, Shriram Oct 2025-Mar 2026 and Old Bridge Jan and Jun 2026 download from the houses and parse. Not a help for Bandhan or Baroda BNP (the index links only their pages), nor Baroda's `/baroda-archivedownload/` page (2012-2022 only); Bandhan's list call is encrypted both ways. Another house is added to the index only after its months there are checked to be whole | Bandhan's older months read whole (or dropped with the reason); January 2026 re-read or removed |

**Source terms: decided (owner, 28 Nov 2026: use every source's data, the owner takes responsibility; `docs/PRODUCT.md`, Decisions).** NSE, BSE, NSDL's main site and SEBI's terms pages still could not be read from the cloud container: read their footers by hand if wanted. Owner only: object lock or lifecycle protection on `raw_v2/` (R2 setting); the own runner (5); access emails (6); the
older results feed (16); a review of the 8 Oct baseline numbers (archived item C).

Resolved by the code since the last rewrite: `/today` is its own page since the Dashboard became the default (#296;
was D2).

## Parked or not re-checked

- **Parked 15 Nov 2026** (owner: no plan for the announcement reader or AI reading; the code is kept, nothing runs):
  supervised reader batches, headline format, concalls and annual reports, live-by-day reading, the text cache fill,
  the historical AI backfill (archived items Q, R, U, W, V, 29, 30; `docs/ANNOUNCEMENT_READER.md`). Announcement
  collection without AI still runs nightly (`announcement-collect.yml`); filing text runs by hand only.
- Not re-checked on 21 Nov 2026: run-4 reader findings (S), the context engine (T), Investors and Companies pages as
  designed in `docs/DESIGN_V3.md` (X4, X5), the blueprint review (31, `docs/BLUEPRINT_TODO.md`). See `docs/TODO_DONE.md`.

- **Lead, not work (11 Dec 2026, owner chose to keep ESOP exercises dropped)**: a large ESOP exercise followed by a
  market sale by the same person may warn of weak returns (Huddart & Lang 2003; Bartov et al.; Kyriacou & Mase: only
  when the shares are sold). US evidence, nothing measured on Indian filings; the exercise rows are in the archive.
  To test once there is a year of data, never shown as a signal before that.

## Decided, not to do

- Screener.in and Tijori are not scraped. The owner gave permission on
  08 Oct, but Screener's terms forbid copying or mirroring and its
  robots.txt disallows the paginated pages; Tijori's terms couldn't be read
  (rendered by script). Third-party re-packagers stay out (`docs/PRODUCT.md`, Sources).
- No prices token and no Paresh data: our own exchange bhavcopy layer covers NSE and BSE (Paresh's covers about 38% of NSE symbols with 2026 data).
- History: only the last one year (owner, 08 Oct); the site grows daily from there.
- **Group-level round trips (decided 12 Oct: not built).** Nothing in the NSE/BSE rows says two clients trading
  opposite sides the same day are related; a rule that pairs them would flag ordinary trades and break rule 7. It needs
  a source that names the group (a common PAN, or a filing that lists persons acting in concert).
