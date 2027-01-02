# Workarounds that worked

Owner, 27 Dec 2026: clean data comes first; everything on the site is from the exchanges and regulators and can be checked again case by
case or day by day; when stuck, find a way round and keep going, and write the way down here. Read this before calling anything blocked,
and add a line the same day a new one works. A workaround finds the real figure by another road. It never fills a gap with a guess
(CLAUDE.md rule 7), and a gap that stays is named.

## When stuck, in this order
1. **Is the comparison fair?** Read what the source says it counts before calling ours wrong (SEBI's fund figure is shares traded, so it is set
   against the shares as filed, not with futures hedges taken off: February 2026 is 11,558 against 11,422 that way, 22,085 the other).
2. **Is the source's own figure in our copy complete?** Add up another publication's total for the same months (January to June 2026: 2,94,444 Cr
   both ways, so those six were right and July alone was short).
3. **Split the gap** by day, by company, by fund house: a real fault sits in a few rows (`scripts/mf_gap_peek.py`).
4. **The raw files** (`raw_v2/`) hold what was received: read them again with a better reader before downloading.
5. **Another official road to the same fact:** the other exchange, the depository, the regulator, the company's own filing, the fund house's
   own site, a file in place of the page's API.
6. **Another machine:** GitHub's runner where this container is refused, or the other way round.

## By source
| Source | What stops us | What works |
|---|---|---|
| BSE data service (`api.bseindia.com`) | 403 to a request naming an old browser (Chrome 139, 140, 145) | Name a current one (150, 153): `collectors/bse/client.py`. Its plain files do not mind |
| SEBI fund trends | 530 "BLOCKED" to the cloud container | GitHub's runner: Market flows backfill, `sources=sebi`. Past months answer too (read from Oct 2025), one form post a month |
| SEBI fund trends | Prints 0.00 for a day not reported yet and fills it in weeks later | Blank until filled; the nightly reads older months again while a day the exchange was open is missing (`late_sebi_months`) |
| NSE | Moved to `nseindia.in`; one session, never in parallel | `collectors` clients as they are |
| AMFI notes, brokers' PDFs | The web reader returns raw bytes | Download the file and run `pdftotext -layout` |
| R2 (no keys in the container) | Real data cannot be read locally | A read-only check through Clean peek (`scripts/clean_peek.py`), run on the branch; `MF_REBUILD` and `MF_GAP` rebuild in memory and write nothing |
| Fund houses that refuse GitHub's runners | See `houses.RUNNER_BLOCKED`, `NOT_COLLECTED` | Union and Angel One are not read; the shareholding pattern names their holdings over 1% each quarter |
| WhiteOak's and Bajaj Finserv's pages refuse GitHub's runners (403) | The runners' addresses are refused, not the request; a cloud session is answered | The month's file addresses are taken from the house's page in a cloud session (`python scripts/mf_saved_lists.py 2026-12`, then commit `saved_lists.json`) and the run downloads the files from the house's own file server. To do each month after the 10th |
| Edelweiss's portfolio page answers 403 everywhere | The page is shut; the files on the same site open to a plain request | The files' own addresses come from a public link index (Advisorkhoj's Form Download Centre, which links to the houses, not to copies): `houses._edelweiss`. 13 of 14 months, 77,100 Cr of shares in November 2026 (May 2026 is not in the index). GitHub's runners are refused the files too, a cloud session is not: the files are downloaded there and handed to one run on a branch (`scripts/mf_saved_lists.py` says how). To do each month after the 10th |
| Kotak's pages ask a CAPTCHA | The page is shut; the files are on the house's own open server (`vatseelabs-s3.kotakmf.com`), a plain download with no check. A CAPTCHA itself is never solved or gone round | Addresses from the public link index (`houses._kotak`): all 14 months, 115 schemes in November 2026. The index has only page links for Navi (next row), Union and Angel One; a Cloudflare Worker would not help (it cannot answer a challenge, and an Indian address is not promised) |
| Navi's page answers a challenge | Same as Kotak: the files are on an open server (`public-assets.prod.navi-tech.in`), but their names end in the second of upload, so an address cannot be worked out | The owner copies one link a month from the page in an ordinary browser; the file under the Total Stock Market US FoF's name holds every scheme (19 sheets, 1,676 lines in November 2026). Kept in `saved_lists.json` under `navi` |
| Angel One's files answer 403 too | Its file names follow a pattern (`cms.angelonemf.com/.../Monthly-Portfolio-November-2026-Angel-One-Nifty-50-ETF.xlsx`, links from the owner, 28 Dec 2026), but the file server refuses this container and GitHub alike | The owner downloads a month's files in a browser and attaches them; not read until then |
| BSE's depository trades lost rows between two nights (28 Dec 2026) | BSE's row number (`RTAReg29Id`) is given out afresh when it rebuilds its list, so new trades took the place of about 4,700 older ones in the archive | The id is made from the trade itself (`depository.event_ids`), and the whole period is asked for again: BSE History Backfill, `dataset=sast`, `from=2025-10-08`. **Check for any table: a row count that falls between two nights is a fault until explained** |
| Union's site drops every connection from outside India | Its files too, not only its page (tried on a direct link, 28 Dec 2026), so a link does not help. Its factsheets are not the monthly portfolio | The owner downloads the monthly portfolio workbook in India and attaches it; not read until then |
| Bandhan's older months came short or empty for weeks | Its page asks the server on every pick; the answer takes 1 to 40 seconds, and the reader waited 2.5 and then read the old rows | Wait for the answer itself (`expect_response` in `apis2.bandhan`). One visitor at a time: alone each pick took 1 second, four at once 21 seconds each. A month short of a scheme that can hold shares is refused, never stored |
| A fund the page offers but gives no file for, month after month | Bandhan October 2025: 45 of 46 funds after five tries, Healthcare never answered | Ask AMFI whether the fund existed: its NAV report of the month-end (`portal.amfiindia.com/DownloadNAVHistoryReport_Po.aspx?frmdt=31-Oct-2025&todt=31-Oct-2025`) had no such fund, so the 45 are all of them. December 2025's two (Innovation, Multi Asset Allocation) did exist: the other 44 are read, and the two stand on their November holdings (`carry_missing`), marked `carried` |
| One fund file posted at two addresses | Bandhan's September 2026 page lists its Innovation Fund twice (same bytes), and a fixed term plan three times; read as listed, the fund's shares would double | A house-month counts each file's bytes (sha256) once, on download, on a re-read from raw and for futures; the run's report says `same_file_twice`. Check any day: Clean peek `MF_TWICE` |
| Index funds that read as a manager's choice, and the reverse | The name read was the sheet's code (Edelweiss, Zerodha, HSBC June to October, Samco: ZNFTY is Zerodha's Nifty 50 index fund), or a word in the description counted ("investing in equity, arbitrage and debt" made HDFC's and Invesco's equity savings funds passive, and their shares wholly hedged) | The name is taken from the statement's own title, also inside one cell of several lines (`_scheme`), and only the name decides, or a description that names the kind itself (`is_passive`, `is_arbitrage`). List them all: peek `ROWS\|archive/mf_schemes/\|q=passive == False\|list=amc;scheme` |
| A fund house's month is missing though it filed (28 Dec 2026) | The name does not say what the reader looks for: Samco's "Apirl", Helios's and Capitalmind's February without "monthly", Abakkus's bare dates; The Wealth Company's list runs over five pages; 360 ONE also posts a "Notice" PDF that was picked in place of the workbook | Count schemes by house and month (peek `ROWS\|archive/mf_schemes/\|\|xtab=amc;month;scheme_key`): a hole or a dip stands out, then read the house's list for that month. Misspelt months match by `find.misspelt`; a workbook always beats a PDF |
| SEBI fund trends, one month in doubt | The page's own days are blank | SEBI's monthly bulletin (PDF and tables, from its publications list) prints the month's official total: July 2026 is 11,598 Cr there too |
| Old Bridge, March 2026 | Two of three schemes' monthly files never posted | The half-yearly statement of the same day (31 March, 30 September) holds every scheme in full: `House.stand_in`, read alone |
| A scheme with no file for one month (Invesco Midcap, March 2026; JM Value, July and August) | Read as sold, then bought back | `mf_holdings.carry_missing`: its last filed shares stand in, marked `carried`, only when it filed before and after. The latest month is never filled |
| Futures filed without a quantity (Aditya Birla from April 2026) or not read (HDFC, January 2026) | Arbitrage shares show as owned | An arbitrage scheme is wholly hedged (98 to 100% at the 18 houses that file it): `mf_holdings.arbitrage_hedges` |
| Aditya Birla's futures give a price and a share of net assets, never a quantity (from April 2026) | Its balanced advantage and equity savings funds' hedged shares show as owned | Quantity = share of net assets x net assets / price; net assets from the scheme's equity lines. Check: whole numbers, and equal to the shares held for every company in the arbitrage scheme (176 of 176 May 2026, 203 of 203 November): `mf_holdings._net_assets` |
| A fund holds a share under one name and sells its future under another (Sundaram: 'Zomato Ltd' and 'Eternal Ltd'; NBCC, REC, Ambuja by their old names; Kotak Bank by a ticker whose ISIN changed at its split) | Hedged shares show as owned (8,92,400 Eternal shares in one fund, January 2026) | Official renames in `mf_holdings.RENAMED`, and every ISIN a ticker has had (`tickers` in `scripts/mf_portfolios.py`) |
| A fund house's file address refuses a runner (WhiteOak: 403 for 13 months on 28 Dec 2026, though November came through an hour earlier and every file opens elsewhere) | Months missing | Not a missing file: ask again in a later run, which gets another machine |
| A merger or demerger | New shares read as bought, the old ones as sold | The houses' own counts give the ratio: `mf_holdings.share_swaps`. When most houses also traded that month their totals hide it (J.B. Chemicals into Torrent Pharma: 4 of 27); the single schemes show it: 46 of 134 at 51 for 100, and 28 of 80 at 10 for 13 (GSPL into Gujarat Gas, May 2026, Rs 3,819 Cr that read as buying) |
| A BSE shareholding filing whose promoter row has no share count (132, 28 Dec 2026) | Filing marked not read | When the other holders make up every share, the promoter's count is nil, as filed; any other blank still fails |

| A deal in a trust or a rights entitlement (NHIT, IRBINVIT, ADANI-RE) | Symbol on no list; the lookup took the company whose symbol opens the same way | The company name printed on the row must agree (`securities.names_agree`); otherwise the row stays with no company and is counted |
| Two market caps for one company, over 15% apart | NSE's can be months old (HMT) | Shares in issue from the shareholding filing x the latest close decides (`SecurityMaster._market_cap`). Where neither exchange agrees with it, it is used itself (HMT 6,038 cr; NSE counts only the listed shares) |
| Results filed with BSE only (every BSE-only company; Abbott India, Kovai Medical) | NSE's list never names them; the PDFs are not data | `Result_Arch_ng` (`scrip_cd`) lists each company's filings with the same integrated-filing XBRL NSE uses, so NSE's reader reads it: `collectors/bse/results.py` |
| BSE finance companies' results files | The list's own link (`NBFCUploadDocument`) answers 404 | The same name under `IFNBFCUploadDocument`, where BSE's page opens it |
| A rights issue only BSE names | Its action list has no ratio or price | The listing-stage XBRL behind Public Issues (`Pubissues_FurtherIssuesummary_RI_isd_ng`): `RightRatio`, `OfferPricePerSecurity`, `RecordDate`: `collectors/bse/rights.py`. Filed after allotment, weeks later |
| Buybacks with no price or route on NSE (31 of 65) | NSE's daily reports and actions carry none | BSE's buyback lists give each offer's XBRL, NSE-listed companies too: `Mkt_Pubissues_FIS_BuybackTenderoffer_isd_ng`, `Pubissues_FIS_Buyback_Openmkt_isd_ng` (`collectors/bse/offers.py`) |
| Pledges filed with BSE alone (63 companies "filed, not read") | The announcement is a PDF | `SastPledge/w?scripcode=` lists the same Reg 31 events as data (`collectors/bse/offers.py`). Its % column is sometimes of the promoter's holding, so the % of the company is worked out from the filing's own holding |
| Public holders missing from some lists (18 of 360 filings) | They are named in four SEBI rows the reader did not know | Every SEBI row is now read (`PUBLIC_HOLDER_SECTIONS`); older filings are read again from the kept copies: NSE `reparse_raw=1`, BSE `holders_from_raw=true`. No call to an exchange |
| Big-shareholder disclosures (Reg 29) missing or weeks late on BSE | BSE keys the filings in by hand: 56 of the 508 crossings of 5 Oct - 20 Nov 2026 were in its list, 9 rows for all of December | The depositories report the same trades themselves, a day or two later, as data: `sddsastPM/w?Flag=0 or 1&FDate=dd/mm/yyyy&TDate=&scripcode=` (0 promoters, 1 others with 5% and more; every listed company; from 2018). `collectors/bse/depository.py`, `insiders_clean/depository.py` |
| A table looks full but begins late, or has a hole in the middle | Counts by table hide it: NSE stake filings began in September 2026, NSE insider filings of 3 May to 9 June 2026 were never fetched, BSE large deals began on 31 August | `CHECKLIST` in Clean peek prints every table by month and names the tables the audit has no check for. NSE still lists every insider filing since 3 May 2026 (`corporates-pit-gg`): `insider-new` in the NSE history job. Reg 29: ask month by month. Daily buyback reports: ask by date range |
| Insider filings made more than 90 days late vanish | The nightly kept rows dated in its 90 days, not filings made public in them | Kept by the day made public (`scripts/nse_insider.py`, 28 Dec 2026) |
| BSE Ltd's shareholding "total shares not found" | Its files name the same facts under `in-capmkt`, not `in-bse-shp` | Both prefixes are read; the files kept in raw are read again with `reparse_raw` (no call to NSE) |
| Splits and bonuses missing from the ten-year prices (some 450 one-day falls of 40% and more) | NSE's action list has nothing for the years a company was on BSE alone | BSE's own list goes back to 2016 a month a call (`DefaultData`): `save-bse-actions` in the price backfill job, joined where NSE has no action of the kind within 15 days |
| Preferential issues of companies listed on BSE alone | NSE's list has none; none were collected | BSE's list links the same XBRL form NSE uses: `Pubissues_FurtherIssuesummary_Pref_isd_ng` (`collectors/bse/issues.py`, 1,029 files since July 2025, 592 of BSE-only companies). One issue a company: the latest |
| Preferential amounts 1,00,000 times too large (a third of BSE's forms) | The form multiplies lakhs into rupees and the company typed rupees | Divided back where the filing's own shares x price says so (`issues.rupees_typed_as_lakhs`); the filed figure stays in `amountAsFiled` |
| Is an insider row right, or missing? | One filing cannot check itself | The depositories' reports are a second source for every promoter trade: peek `DEPOSITORY` (`scripts/depository_peek.py`) compares the two, company by company |
| The same shares counted as a sale and a purchase | A settlement or margin account sends shares out and takes them back (43% of Akzo Nobel India six times in a week, Nov 2025), and one promoter sells to another (Network18, 24 Dec 2026) | The depositories give the holding before and after each trade: same holder, same shares, back to the same holding within 15 days = no change; promoters' buying equal to promoters' selling = a transfer inside the group (`there_and_back`, `within_group` in `insiders_clean/depository.py`) |
| A result is 100 times too small (or large) | The company typed crores as lakhs in the XBRL (Navneet Education, March 2026) | Earnings per share is typed separately and is right: profit / EPS gives a share count, set against the same company's other filings, and the revenue against theirs; both must give the same power of ten (`wrong_unit` in `insiders_clean/results.py`) |
| The same, but the earnings per share is off too (Navneet's own case: 4.3 Cr of sales) | The two witnesses disagree, so it was left | The year's own sum: 1,291 Cr to December + 100 x 4.30 = 100 x 17.21 (to 0.5%), and the quarter then in line with the company's others: `_unit_by_year_sum` in `insiders_clean/results.py` |
| A result ten times out, or a 1:10 split in a year of growth? (Tata Investment March 2025, E2E Networks Sep 2026, Alpine Texworld June 2026 were 'corrected' for some hours on 28 Dec and were right as filed) | Revenue and shares both move ten times | Ten times needs a proof with no share count in it: the year's own sum, or another filing of the same quarter (`_tenfold_proved`). Every row a rule changes is read by eye before it is called done: peek `ROWS\|clean/current/results.parquet\|quarter_unit_factor=0.1;10.0;100.0` |
| Finance companies have no results at BSE | BSE's list names their files under `NBFCUploadDocument`, which answers 404 | Its own page opens them from `IFNBFCUploadDocument`: `link_of`, and `readdress` puts rows once marked "no file" back in the queue (`collectors/bse/results.py`) |
| BSE's list of a company's results is an old copy | The same address answered AK Capital's 169 filings up to 2025 and, an hour later, 183 up to 12 Nov 2026; asked once, 11 large companies stayed a year behind | A company whose last due quarter is missing is asked again, up to four times a run, until it is held (`run` in `collectors/bse/results.py`) |
| BSE answers "Access Denied" to one machine for some hours (the cloud session, 28 Dec 2026: even its home page in a real browser) | Nothing can be read from there | The block is on the machine's address, not the kind of request, so another browser changes nothing: stop asking from there and run the ordinary GitHub job, which was answered normally the same minute (58 lists, 24 new files) |
| BSE's shareholding list answers `{}` | Passing: the whole list came half an hour later | Asked once more after 20 seconds (`shareholding_filings` in `collectors/bse/client.py`) |
| No official industry for NSE-only companies (mostly SMEs) | NSE's quote pages refuse our runners (403) on every address | NSE's index company publishes member lists with the sector: `niftyindices.com/IndexConstituent/ind_niftysmelist.csv` (the right file name is on the index's own page; a wrong name answers a web page with 200). `index_lists` in `scripts/industry.py` |
| All four industry levels for those companies | We asked an address NSE's quote page no longer uses (`/api/quote-equity`, 403 everywhere). When an address is refused, open the page itself and see what it asks today | `/api/NextApi/apiClient/GetQuoteApi` gives all four levels. GitHub's runners are refused there too, a cloud session is not: `python scripts/nse_industry_list.py SYMBOLS` writes `reference_data/nse_industry.csv`, **new listings to be added in a cloud session once a month** (28 Dec 2026) |
| A catch-up that never ends (same files every round) | NSE's list goes back about 400 days, so older unread filings are never offered | Their links are in our archive: read those (`fetch_xbrl`, `xbrl_from_archive` in the report) |
| A month of funds' buying far from SEBI's figure | SEBI counts trades on the exchanges; a portfolio also grows by placements (QIP), IPOs and shares received in a merger | Peek `MF_GAP` prints the QIPs of the month and shares moved beyond a quarter of the volume (July 2026: 8,509 Cr of placements and 7,216 Cr of new listings in a 21,584 Cr gap on the filed shares) |
| Funds' "selling" that never reached the exchange | Shares tendered into a buyback leave the portfolios; SEBI counts trades on the exchanges | Set the month beside the tender offers in `clean/current/buybacks.parquet`: Infosys (offer 20 to 26 Nov 2025 at Rs 1,800, Rs 18,000 Cr) shows as Rs 8,435 Cr of selling in December 2025, most of that month's Rs 11,648 Cr gap |
| A whole scheme sold out in one month | Three causes besides a real merger: the sheet's lines sit a column beside its header (Groww IB20, Nov 2026); the house rewords its names (Groww, the Wealth Company); a long-short fund moves to a file of its own (Edelweiss Altiva Rs 1,187 Cr, Birla Apex, Franklin Sapphire) | List them with peek `ROWS\|clean/current/mf_scheme_month.parquet\|q=holdings==0 and exits>=10\|month,amc,scheme,net_cr,exits`, then look for the same rupees under a new name that month (UTI Children's Hybrid merged into Balanced Hybrid: real) |
| Kotak and UTI show no hedges read | They file a short future as a line with the company's own ISIN, a negative quantity and its full value | Nothing to do: their shares and value are already net of futures (`futures_in_equity_rows` in the run's log). Their arbitrage buying is therefore missing from the "counted as SEBI does" figure |
| Finding what BSE publishes as data | Pages are drawn by script, so their HTML is empty | The page's script files (`/assets/includenew/js/chunk-*.js`) name every address the site calls; preferential issues and QIPs are there too (`Pubissues_FurtherIssuesummary_Pref_isd_ng`, `..._QIP_isd_ng`) |
| One trade told to both exchanges in different words | Kind or spelling of the name differs, so it read as two buyers | Same company, dates, shares and holding before and after: one trade (`insider._pair_other_wording`) |
| One trade counted twice where both the name and the kind differ, or NSE left the name out (23 rows; Siemens Rs 1,160 cr sale 17 Dec 2025, IndoStar Rs 257 cr) | Each rule asked for the name or the kind to agree | Shares, day, holding before and after, and value to 1 in 10,000 all agree and the names are close or one is blank: one trade (`insider._pair_same_figures`). Two staff selling the same 500 shares stay two |
| SME splits and bonuses NSE never lists (Remus, KSOLVES, Cellecor), and rights issues listed without terms (Sandur Manganese, 26 Jul 2022) | No list has the ratio | A close more than 25% down in one session is past any band on the SME board, so the fall is the share count's (`longtest.history_factors`, `past_band`, `rights_no_terms`). That day's own move goes with it. The main board is left alone: Yes Bank's fall was real |
| Whether the ten-year adjustment is right | No second adjusted source of our own | The owner's Paresh file (`nse_long_close`), NSE only: Price backfill, `research=against`. 28 Dec: 95 of 2,851,368 daily moves differ by over 5%, 87 of them Hatsun's partly paid line. It holds nothing before a company joined NSE (Avantel from Jul 2024), so it checks the prices and cannot fill those years |
| A quarter's shareholding with no figures file at NSE (12: Canara Bank Dec 2025, Tube Investments Jun 2026 ...) | NSE has the filing, its file is missing or refused | BSE's filing of the same quarter: `bse-history-backfill dataset=shareholding` reads those quarters only (`events.nse_gaps`), and the pages show the one with figures |
| JioBlackRock before April 2026 | The page's month list shows one financial year; file names are random | Its "View by fiscal year" list, set to 2025-2026, gives the six files (`houses.JIO_2025_26`) |
| Abakkus January 2026, SBI Pension February 2026 | The month's file has another name: inside the scheme dashboard; "Website_Report_Feb26" | Named one by one as `House.stand_in` after opening each (ISIN, quantity, date) |
| ICICI Pension July 2026 | The site's own word for that month is "july", not "jul" | Both words are asked (`apis.nps_icici`) |
| A rights issue whose filing gives no ratio or price (64 of BSE's rows) | BSE's list has the date only | A public list of rights issues (chittorgarh.com), marked `public_list`; prices move on it only when the exchange's own fall that day agrees, and the company's filing replaces it (`rights.fill_all`) |
| The site went over its host's memory (28 Dec 2026) | Tables grew and each was read again every ten minutes beside its old copy | Read again only when the file's tag changes, one copy held, freed memory handed back (`store._keep`, `give_back`). Each site change's check prints the memory (`site_profile.py`) |

## Still shut
- **Invesco's list** (`/api/CompleteMonthlyHoldings`): 403 from this container and, on 27 Dec 2026, from GitHub, with a current browser's name too. Not asked
  again that day. It answered on 19 November; if it refuses in January its month is named missing.
- **Baroda BNP Paribas, October 2025 to September 2026**: its page offers the latest month alone; only October and November 2026 are held. On 28 Dec 2026 the site
  timed out for GitHub, reset this container and answered 503 to a reader's fetch, and the public web archive cannot be reached from here. Its archive page (`/archivedownload/monthly-portfolio-scheme`) does not help: opened on the owner's phone on 28 Dec 2026, its years are 2012 to 2022, the old BNP Paribas files.
  The file names carry a running number (October 2026: 20825, November: 21254), so an address cannot be worked out, and no search engine lists one. Left to try, from a phone or a computer in India: the year list of `/downloads/monthly-portfolio-scheme`,
  and the half-yearly statements for March and September 2026 (`/downloads/scheme-financials`). Its monthly "Portfolio Holdings and Exposure" Excel files (August, September, October 2026, sent by the owner on 28 Dec) are not used: they give a percentage of
  the fund only, no share count and no ISIN, and put every holding under 1% in one line (October, Large Cap Fund: 7 of the 49 shares in the full file are not named), so neither a purchase nor an exit can be read from them. The factsheets were not opened (the site refuses us). The house stays unseen in those
  months, never counted as a sale. December's file is taken in January's run as usual.
- **Aditya Birla's futures of April 2026**: that one file gives a price and the margin, no quantity and no share of net assets, so its balanced advantage and equity savings funds
  are shown as filed for the month (its arbitrage fund is wholly hedged as always). Not estimated.

## Is a rights ratio typed wrong by the exchange?
Compare it with the company's own share counts before and after (`SITE_AUDIT:actions`): 11:5 would have added 220% to Sical, its count rose 22.3%, which is 2:9 as in its notice. Correct only where the terms and the
counts both say so (`reference_data/rights_ratio_corrected.csv`). A lower count alone is no fault: late allotment, partly taken up, or promoters who stay out.

## Are quiet days of the depositories' trade list quiet, or short?
The holder's stake after one trade must be the stake before the next. Over the thin days 18.5% of 168 pairs did not join, against 20.7% over ordinary days (28 Dec 2026, Clean peek
`DEPOSITORY_DAYS`): the days were quiet, nothing is missing. A small sample, so a check and not a proof.

## No daily buyback reports before August 2026
Not a gap. SEBI closed the open-market route on the exchange in April 2025 and opened it again from 1 August 2026, so there was nothing to report in between (`daily_buybacks` begins 13 Aug 2026).

## A result filed again with no data file (L&T, March 2025)
NSE lists a July 2025 re-filing without a file. The May filing's figures stay live and `revision_unread` marks that a later filing exists.

## Fund buying above SEBI's figure in June and July 2026
SEBI counts trades on the exchange. Shares a company gives to funds in a placement (QIP) are in the funds' portfolios but never in SEBI's count, and the QIP listing filings name each
fund and its shares (`qip_allottees`), so they are taken off by name (`mf_stock_month.placed_cr`). Measured 28 Dec 2026 (Clean peek `MF_SEBI`): June ours 62,750 Cr, SEBI 50,643, placements
4,462, left 7,645; July 31,250, 11,598, 11,952, left 7,701. SEBI's own list also has days too small to be a full day's trades: 15 May (93 Cr), 27 May (2,163), 31 July (84), 5 August (451),
29 September (1,513), 19 October (166), and none for 24 July and 6 November; the page says so. What is left cannot be named from any filing: units of ETFs made from shares handed over are one
possible cause, not proved. Not adjusted, said on the page.

## HDFC Pension refused us, DSP Pension was never on our list (28 Dec 2026)
- **HDFC Pension** (hdfcpension.com, robots.txt allows everything) answers 403 to a script that says it is a browser and 200 to one under its own name. `House.own_name` asks as python-requests.
  14 of 14 months read (67,958 Cr of shares in October 2025, 95,571 Cr in November 2026). Its sheets sometimes carry another sheet's title, so the scheme is the tab's name.
- **DSP Pension** is on NPS Trust's list (npstrust.org.in/pfs-under-nps) and lists every month at dsppension.com/public-disclosures: 14 of 14 (3,059 Cr to 3,528 Cr).
- **Max Life Pension** is not on that list any more, so nothing is missing there. **Kotak and UTI** show a browser check: stopped. **Tata**: the Portfolio tab stays on "Loading documents".
Lesson: read the regulator's list again before calling a house missing.

## What did an owner do that no insider filing says? (28 Dec 2026)
- **A sale:** the exchange's own bulk and block deals name the owner (APL Apollo, 9.99% on 23 Nov 2026), and the depositories' record names them where no deal does
  (Bajaj Housing Finance). `insiders_clean/owners_now.py`. The three sources date one trade differently, so they are never added up.
- **A pledge since the quarter end:** the Reg 31 filings after it, added to the quarter's own figure; each event once, though filed for two lenders, by several owners or at both exchanges.
- **BSE's pledge list calls undertakings pledges.** It is a pledge only where NSE's list, the depositories or the shareholding filing also says so.

## The sceptic (28 Dec 2026)
Five experts each audited one part of the data; a sixth was told to disprove them and the fixes already written. It found five faults in the fixes (large family transfers
would have been dropped, preference bonuses read as splits, equal lots merged). A rule that mends many rows is tried first on rows it must leave alone.

## Futures counted as shares, and shares no one could trade (29 Dec 2026)
- **A fund file can put the company's own ISIN on a future.** The heading above the line tells it, not the ISIN and not the word. Quant's Reliance in September 2026 read 19,197,252 shares and is 9,744,252.
  Checked against what companies file for the house at quarter-ends: Quant's median miss fell from 3.5% to 0.06%, Kotak's from 10.4% to 0.7%, on the rows that changed. SEBI's monthly total neither
  confirms nor refutes it (average gap about Rs 7,100 Cr a month before, 7,400 after).
- **The archive is put right from the files stored**: workflow "Mutual fund portfolios", months `2025-10..2026-11`, houses `kotak quant tata uti`, `reread`. Nothing is downloaded. UTI
  (October 2025 to October 2026) and Tata had no stored file; all 26 were fetched, read and stored on 29 December (`refetch`).
- **The first print in our price files says when a share could first be traded.** Before it, a change in a holding is no trade (HEG Graphite, September 2026: Rs 612 Cr read as bought, first traded 27 November).
- **A price that doubled is not a consolidation.** 26 sales in six companies (Rs 766 Cr) were left out as "joined"; the companies' own share counts had not fallen.
- **When the last house sells out there is no month-end price**, and a blank read as no change. The month before's is used and `price_basis` says so (118 stock-months).

## Are two identical lines one trade or two? (29 Dec 2026)
In the block window every purchase has its sale, so bought and sold must be equal for a company and day. BSE's saved files hold 87 lines alike to the last digit, on 20 company-days: with
them bought equals sold on all 20, without them on none. They are trades, and were put back (`scripts/raw_reparse.py`). A repeat across two files is still a copy.
The re-read can only mend a day whose file was saved. BSE's lists of 11 September to 1 October 2026 came from the web page before every answer was kept, so those days stayed short (found by the
monthly check, 2 January 2027). `BLIND_REPEATS` in Clean peek names such days; BSE History Backfill with `redo` asks for them again, and a repeat added later takes the seen dates of its first line.
`BLIND_SAVED` sets every deal day beside the newest saved lists in under a minute, when NSE or BSE refuses. NSE's deals address shows "not accessible in your region" between about 03:30 and 05:30 IST
(2 January 2027) and answered at 09:45. Never run two checks that ask BSE at once: it refused both (403).

## After a rebuild, look for what went missing (29 Dec 2026)
Fixes are checked by what they mend; what they lose shows only when every company is set beside the picture taken before (`panel` question kept outside the repo: sums, sizes and ranked names per
company). That found one size lost (Roadstar InvIT, now kept) and that MAL and RAJPUTANA are each two companies under one ticker, which the site had given one size.

## How many shares does a company really have? (29 Dec 2026)
A shareholding filing can be wrong every quarter: HMT files 120.4 crore shares. Its own results say 35.6 crore (owners' loss / loss per share, the same in three quarters), and so does its equity
capital of Rs 356 Cr. The panel had moved HMT from Rs 2,379 Cr to 6,140 on the filing; right is about 1,797 (found by the owner). Two sources that both come from one filing are one source.
The test names companies to look at; it does not prove them wrong. B&B Triplewall, Birla Cotsyn and Vellora fail it and their sizes are right (376, 418 and 120 Cr, compared by the owner with a second site).
`market_cap.counted_by_results`; `SITE_AUDIT:panel` lists every company whose size and results disagree. Of 2,142 companies tested 95% agree within 10%; a split, listing or issue explains nearly all the rest.

## A fix is live only when its own job has run (29 Dec 2026)
"Clean only" does not build every table. `results`, `actions`, `public_holders`, `encumbrances` and `sast` come from "NSE Corporate Events", `bse_results` from "BSE results". A run that ends in
under a minute found the night's work done and built nothing. Before a table is marked checked: was its job run after the fix merged?

## An offer's terms before it opens (29 Dec 2026)
NSE's tender list names a buyback only when its window opens, after the record date, and its corporate actions give no price. The board's outcome letter (1 to 5 pages, on nsearchives, one file at a time)
has price, shares, amount and record date; price x shares must be the amount, which catches a misread figure. The public announcement is a newspaper page of a million characters: not needed.
"shall not withdraw the buyback" is standard wording in every filing; only "no further action" or "terms be revisited" means dropped (Patanjali, 18 Dec).
NSE's announcement list names a company by the ISIN it had before a split: rows joined on it vanish from the pages (PC Jeweller, Sudarshan, Panama, Emami on the first run). Match by today's symbol.
Checked on 29 Dec against NSE's tender and QIP lists: 9 of 9 tender prices and 7 of 7 QIP prices agree; Jyothy Labs, raised from 215 to 240 by an addendum, was the one miss and is read now.

## A company with an NSE symbol that files only on BSE (30 Dec 2026)

NSE trades some 423 companies it does not list (Abbott India, Bayer CropScience, Kama Holdings): they are on its list of symbols and file
everything on BSE. "Has an NSE symbol" is therefore no sign that its filings are on NSE. `scripts/coming_offers.py` asks whether the symbol
has any filing on NSE in the window, and reads BSE where it has none.

## A trade before the exchanges list it (30 Dec 2026)

NSE's and BSE's takeover lists run one to three weeks behind, and the depositories' record did not have these trades either. The document is
public within hours: the announcement archive has its link the same evening. `scripts/same_day_filings.py` opens it and reads three layouts (the
Reg 29 form, the Reg 31 table, a letter with "from A shares to B shares"). What makes it safe is the form's own arithmetic: before, moved
and after must add up, so a misread number drops the filing instead of showing a wrong one. Traps met: the form prints "open market / off-market /
inter-se" itself, so one mention is not an answer; a scan writes 3.43.638 for 3,43,638; columns come out before their labels; the first filer is
the company, the second the buyer, and both exchanges get both, so one trade is four documents.

## A form scanned sideways (31 Dec 2026)

Chambal, Tembo, Shilpa Medicare, Star Cement and others file a wide form scanned on its side. Tesseract reads it as it lies and gives a page
of single letters, which looked like a bad scan and was written off as one. Since 31 Dec 2026 `scripts/scan_readers.py` reads
scans instead: Indra and OpenOCRv2, then OCRia-nano, all on the CPU, all free for personal use. A page that gives few ordinary words is turned and
read again, and a figure is kept only when two readings agree. What was learnt choosing them: one reader's table can look perfect with a row
missing (PP-OCRv6 on Varmora, DT-OCR on BlackBuck), so no reader is trusted alone; the readers are other people's programs and a filing holds tax
numbers, so each runs with no network and none of the job's passwords (`unshare -n`, `env -i`).
"On the market" needs two readings as well (543860, 29 Dec 2026: shares passed inside a family, "open market" to one reader).
A reader may print a value above its label: a stock's code line is never a name (RPEL). Compare a re-read with the exchange's own list first: it has most trades within days.
A pledge row whose event word is lost or stands elsewhere is told by its day: pledged before, plus or less the event, must be the total after.

### A trade day that lost its first digit (31 Dec 2026)
A scan printed 23/12/2026 as 3/12/2026. The law gives two working days, so a day more than ten days before the filing, printed with one
digit, is read as the form's own signing day, only where that is the single day in the form ending in the same digit and in time.
`insiders_clean/same_day.py::_lost_digit`. A filing read by a rule since corrected is opened once more by naming its time in `AGAIN`,
so one correction does not re-read every filing.

## Takeover offers before they open (1 Jan 2027)

NSE's list starts on the day an offer opens, and BSE has no list of it at all. The documents are in the announcement archive from the first day (BSE: "Public
Announcement - Open Offer", "Detailed Public Statement", "Draft Letter of Offer", "Letter of Offer"; the offer's manager files them under plain headings). SEBI keeps the
same documents on one page an offer, often with a text layer where BSE's copy is a scan: https://www.sebi.gov.in/sebiweb/home/HomeAction.do?doListing=yes&sid=3&ssid=20&smid=0
(the newest 25; its next pages answer 404 to everyone on 1 Jan 2027, its own button included). What makes a reading safe is the document's own sums:
shares x price = the amount, to the rupee, and ten working days between the first and last day. Traps met: the seller's shares are multiplied by a price too (take the
26%); the payment day is also ten working days after the close; a newspaper page in columns reads rightly only in the file's own order (APL Apollo), other files only row
by row, so both are tried; the buyer files the offer under its own name as well (Tata Steel).

## Rights issues while they run, and offers to leave the exchange (2 Jan 2027)
NSE's rights list fills in when the new shares are listed, weeks after the last day to apply; BSE's corporate-action list has a date and no terms. The terms are in the letter of offer, the committee's
paper, the newspaper box and any extension, all in the announcements we already collect (`insiders_clean/holder_offers.py`). Traps met: an older rights issue quoted in the same letter; "two working days
prior to the Issue Closing Date, i.e. ..." is not the closing day; the newspaper box prints three headings in a row and then three dates; a draft's signing day stands beside "Issue Closing Date"; a call
for the rest of the money months later reads like a new issue; one ratio mistyped (1 for 131, letter says 10 for 131), caught by new shares against the company's own share count. For a delisting the board's paper
has the floor and the buyer's first price weeks before the letter of offer. SEBI's delisting rules as amended are openly served on sebi.gov.in (regulations 21 and 26: 90 of every 100 shares; a year at the same price).
