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
| Fund houses that refuse GitHub's runners | See `houses.RUNNER_BLOCKED`, `NOT_COLLECTED` | Kotak (CAPTCHA) and Navi (challenge page) are not read; the shareholding pattern names their holdings over 1% each quarter |
| WhiteOak's and Bajaj Finserv's pages refuse GitHub's runners (403) | The runners' addresses are refused, not the request; a cloud session is answered | The month's file addresses are taken from the house's page in a cloud session (`python scripts/mf_saved_lists.py 2026-12`, then commit `saved_lists.json`) and the run downloads the files from the house's own file server. To do each month after the 10th |
| SEBI fund trends, one month in doubt | The page's own days are blank | SEBI's monthly bulletin (PDF and tables, from its publications list) prints the month's official total: July 2026 is 11,598 Cr there too |
| Old Bridge, March 2026 | Two of three schemes' monthly files never posted | The half-yearly statement of the same day (31 March, 30 September) holds every scheme in full: `House.stand_in`, read alone |
| A scheme with no file for one month (Invesco Midcap, March 2026; JM Value, July and August) | Read as sold, then bought back | `mf_holdings.carry_missing`: its last filed shares stand in, marked `carried`, only when it filed before and after. The latest month is never filled |
| Futures filed without a quantity (Aditya Birla from April 2026) or not read (HDFC, January 2026) | Arbitrage shares show as owned | An arbitrage scheme is wholly hedged (98 to 100% at the 18 houses that file it): `mf_holdings.arbitrage_hedges` |
| Aditya Birla's futures give a price and a share of net assets, never a quantity (from April 2026) | Its balanced advantage and equity savings funds' hedged shares show as owned | Quantity = share of net assets x net assets / price; net assets from the scheme's equity lines. Check: whole numbers, and equal to the shares held for every company in the arbitrage scheme (176 of 176 May 2026, 203 of 203 November): `mf_holdings._net_assets` |
| A fund holds a share under one name and sells its future under another (Sundaram: 'Zomato Ltd' and 'Eternal Ltd'; NBCC, REC, Ambuja by their old names; Kotak Bank by a ticker whose ISIN changed at its split) | Hedged shares show as owned (8,92,400 Eternal shares in one fund, January 2026) | Official renames in `mf_holdings.RENAMED`, and every ISIN a ticker has had (`tickers` in `scripts/mf_portfolios.py`) |
| A fund house's file address refuses a runner (WhiteOak: 403 for 13 months on 28 Dec 2026, though November came through an hour earlier and every file opens elsewhere) | Months missing | Not a missing file: ask again in a later run, which gets another machine |
| A merger or demerger | New shares read as bought | The houses' own counts give the ratio: `mf_holdings.share_swaps` |

| A deal in a trust or a rights entitlement (NHIT, IRBINVIT, ADANI-RE) | Symbol on no list; the lookup took the company whose symbol opens the same way | The company name printed on the row must agree (`securities.names_agree`); otherwise the row stays with no company and is counted |
| Two market caps for one company, over 15% apart | NSE's can be months old (HMT) | Shares in issue from the shareholding filing x the latest close decides (`SecurityMaster._market_cap`). Where neither exchange agrees with it, it is used itself (HMT 6,038 cr; NSE counts only the listed shares) |
| Results filed with BSE only (every BSE-only company; Abbott India, Kovai Medical) | NSE's list never names them; the PDFs are not data | `Result_Arch_ng` (`scrip_cd`) lists each company's filings with the same integrated-filing XBRL NSE uses, so NSE's reader reads it: `collectors/bse/results.py` |
| BSE finance companies' results files | The list's own link (`NBFCUploadDocument`) answers 404 | The same name under `IFNBFCUploadDocument`, where BSE's page opens it |
| A rights issue only BSE names | Its action list has no ratio or price | The listing-stage XBRL behind Public Issues (`Pubissues_FurtherIssuesummary_RI_isd_ng`): `RightRatio`, `OfferPricePerSecurity`, `RecordDate`: `collectors/bse/rights.py`. Filed after allotment, weeks later |
| Buybacks with no price or route on NSE (31 of 65) | NSE's daily reports and actions carry none | BSE's buyback lists give each offer's XBRL, NSE-listed companies too: `Mkt_Pubissues_FIS_BuybackTenderoffer_isd_ng`, `Pubissues_FIS_Buyback_Openmkt_isd_ng` (`collectors/bse/offers.py`) |
| Pledges filed with BSE alone (63 companies "filed, not read") | The announcement is a PDF | `SastPledge/w?scripcode=` lists the same Reg 31 events as data (`collectors/bse/offers.py`). Its % column is sometimes of the promoter's holding, so the % of the company is worked out from the filing's own holding |
| Public holders missing from some lists (18 of 360 filings) | They are named in four SEBI rows the reader did not know | Every SEBI row is now read (`PUBLIC_HOLDER_SECTIONS`); older filings are read again from the kept copies: NSE `reparse_raw=1`, BSE `holders_from_raw=true`. No call to an exchange |
| Big-shareholder disclosures (Reg 29) missing or weeks late on BSE | BSE keys the filings in by hand: 56 of the 508 crossings of 5 Oct - 20 Nov 2026 were in its list, 9 rows for all of December | The depositories report the same trades themselves, a day or two later, as data: `sddsastPM/w?Flag=0 or 1&FDate=dd/mm/yyyy&TDate=&scripcode=` (0 promoters, 1 others with 5% and more; every listed company; from 2018). `collectors/bse/depository.py`, `insiders_clean/depository.py` |
| Preferential issues of companies listed on BSE alone | NSE's list has none; none were collected | BSE's list links the same XBRL form NSE uses: `Pubissues_FurtherIssuesummary_Pref_isd_ng` (`collectors/bse/issues.py`, 1,029 files since July 2025, 592 of BSE-only companies). One issue a company: the latest |
| Preferential amounts 1,00,000 times too large (a third of BSE's forms) | The form multiplies lakhs into rupees and the company typed rupees | Divided back where the filing's own shares x price says so (`issues.rupees_typed_as_lakhs`); the filed figure stays in `amountAsFiled` |
| Is an insider row right, or missing? | One filing cannot check itself | The depositories' reports are a second source for every promoter trade: peek `DEPOSITORY` (`scripts/depository_peek.py`) compares the two, company by company |
| The same shares counted as a sale and a purchase | A settlement or margin account sends shares out and takes them back (43% of Akzo Nobel India six times in a week, Nov 2025), and one promoter sells to another (Network18, 24 Dec 2026) | The depositories give the holding before and after each trade: same holder, same shares, back to the same holding within 15 days = no change; promoters' buying equal to promoters' selling = a transfer inside the group (`there_and_back`, `within_group` in `insiders_clean/depository.py`) |
| A result is 100 times too small (or large) | The company typed crores as lakhs in the XBRL (Navneet Education, March 2026) | Earnings per share is typed separately and is right: profit / EPS gives a share count, set against the same company's other filings, and the revenue against theirs; both must give the same power of ten (`wrong_unit` in `insiders_clean/results.py`) |
| Finance companies have no results at BSE | BSE's list names their files under `NBFCUploadDocument`, which answers 404 | Its own page opens them from `IFNBFCUploadDocument`: `link_of`, and `readdress` puts rows once marked "no file" back in the queue (`collectors/bse/results.py`) |
| BSE's list of a company's results is an old copy | The same address answered AK Capital's 169 filings up to 2025 and, an hour later, 183 up to 12 Nov 2026; asked once, 11 large companies stayed a year behind | A company whose last due quarter is missing is asked again, up to four times a run, until it is held (`run` in `collectors/bse/results.py`) |
| BSE answers "Access Denied" to one machine for some hours (the cloud session, 28 Dec 2026: even its home page in a real browser) | Nothing can be read from there | The block is on the machine's address, not the kind of request, so another browser changes nothing: stop asking from there and run the ordinary GitHub job, which was answered normally the same minute (58 lists, 24 new files) |
| BSE's shareholding list answers `{}` | Passing: the whole list came half an hour later | Asked once more after 20 seconds (`shareholding_filings` in `collectors/bse/client.py`) |
| No official industry for NSE-only companies (mostly SMEs) | NSE's quote pages refuse our runners (403) on every address | NSE's index company publishes member lists with the sector: `niftyindices.com/IndexConstituent/ind_niftysmelist.csv` (the right file name is on the index's own page; a wrong name answers a web page with 200). `index_lists` in `scripts/industry.py` |
| A catch-up that never ends (same files every round) | NSE's list goes back about 400 days, so older unread filings are never offered | Their links are in our archive: read those (`fetch_xbrl`, `xbrl_from_archive` in the report) |
| A month of funds' buying far from SEBI's figure | SEBI counts trades on the exchanges; a portfolio also grows by placements (QIP), IPOs and shares received in a merger | Peek `MF_GAP` prints the QIPs of the month and shares moved beyond a quarter of the volume (July 2026: 8,509 Cr of placements and 7,216 Cr of new listings in a 21,584 Cr gap on the filed shares) |
| Finding what BSE publishes as data | Pages are drawn by script, so their HTML is empty | The page's script files (`/assets/includenew/js/chunk-*.js`) name every address the site calls; preferential issues and QIPs are there too (`Pubissues_FurtherIssuesummary_Pref_isd_ng`, `..._QIP_isd_ng`) |
| One trade told to both exchanges in different words | Kind or spelling of the name differs, so it read as two buyers | Same company, dates, shares and holding before and after: one trade (`insider._pair_other_wording`) |
| One trade counted twice where both the name and the kind differ, or NSE left the name out (23 rows; Siemens Rs 1,160 cr sale 17 Dec 2025, IndoStar Rs 257 cr) | Each rule asked for the name or the kind to agree | Shares, day, holding before and after, and value to 1 in 10,000 all agree and the names are close or one is blank: one trade (`insider._pair_same_figures`). Two staff selling the same 500 shares stay two |

## Still shut
- **Invesco's list** (`/api/CompleteMonthlyHoldings`): 403 from this container and, on 27 Dec 2026, from GitHub, with a current browser's name too. Not asked
  again that day. It answered on 19 November; if it refuses in January its month is named missing.
- **Baroda BNP Paribas, October 2025 to September 2026**: its page offers the latest month alone; only October and November 2026 are held. On 28 Dec 2026 the site
  timed out for GitHub, reset this container and answered 503 to a reader's fetch, and the public web archive cannot be reached from here. The house stays unseen in those
  months, never counted as a sale. December's file is taken in January's run as usual.
