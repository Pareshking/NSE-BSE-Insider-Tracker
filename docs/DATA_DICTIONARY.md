# Data dictionary

What each clean table holds, where it comes from and how often it changes.
Cleaning rules for insider trades and deals are in `docs/CLEAN_LAYER.md`;
signal thresholds in `docs/SIGNALS.md`.

| Table (R2) | Grain | Source | Updated |
|---|---|---|---|
| `clean/current/insider_trades.parquet` | One SEBI PIT filing | NSE + BSE insider filings | Nightly (R2 Storage Write) |
| `clean/current/deals.parquet` | Client x security x day x side | NSE + BSE bulk and block deals | Nightly (R2 Storage Write) |
| `clean/current/securities.parquet` | One security | NSE/BSE equity lists + VR export | Nightly (R2 Storage Write) |
| `clean/current/universe.parquet` | One ISIN we know | Security master: latest NSE market cap, else BSE's (`insiders_clean/universe.py`) | Nightly (clean step). Columns: isin, company, nse_symbol, bse_code, market_cap, in_universe (Rs 100 Cr and up), why |
| `clean/current/sast.parquet` | One SAST Reg 29 disclosure line | NSE `/api/corporate-sast-reg29` | Daily (NSE Corporate Events) |
| `clean/current/actions.parquet` | One corporate action | NSE `/api/corporates-corporateActions` | Daily |
| `clean/current/bse_sast.parquet`, `bse_actions.parquet` | One BSE SAST disclosure line / corporate action, linked to NSE's | BSE `Corporatesast`, `DefaultData` | Nightly (R2 Storage Write) |
| `clean/current/bse_meetings.parquet` | One BSE board meeting, linked to NSE's | BSE `boardmeeting_fno` | Nightly (R2 Storage Write) |
| `clean/current/bse_results.parquet` | One results filing (company x period x basis), in `results`' columns plus `bse_code`, `listed_on` = `bse`; no period and basis NSE's table holds. Companies of Rs 100 Cr and up whose last due quarter NSE lacks | BSE `Result_Arch_ng` + each filing's XBRL, filings from Apr 2025 (`collectors/bse/results.py`) | Daily, 19:53 and 10:11 IST |
| `archive/bse_events/issues/all.parquet` | One preferential-issue filing on BSE (columns of `issues.FILING_COLUMNS`); those NSE has not got are stacked into `preferential`, `preferential_allottees` and `preferential_lockins` (`app_id` starts with `bse`) | BSE's further-issues list and its XBRL (`collectors/bse/issues.py`) | Nightly (BSE results) |
| `clean/current/depository_trades.parquet` | One trade by a promoter, or by a holder of 5% and more, as the depositories reported it: `holder_name`, `is_promoter`, `trade_date`, `made_public`, `side`, `route` (market, off_market, pledge, preferential, ...), `shares`, `pct_of_company`, before and after, `group_pct_after`, `is_promoter` (as reported, or a holder the company's own filings name as promoter; `promoter_as_filed` keeps what was reported; the same in `sast` and `bse_sast`), `regulation` (Reg29(1)/(2) when it crossed a threshold, else empty) | BSE `sddsastPM` (`collectors/bse/depository.py`); the crossings no filing covers are also in `bse_sast`, less shares that left an account and came back within 15 days (counted `there_and_back`); shares passed between promoters of one company carry the mode `Inter-se transfer` there with `source` = `depository` | Nightly (R2 Storage Write) |
| `clean/current/bse_encumbrances.parquet` | One Reg 31 event filed with BSE and not on NSE, in `encumbrances`' columns | BSE `SastPledge`, for companies whose BSE filing no pledge row matches (`collectors/bse/offers.py`) | Nightly (R2 Storage Write) |
| `clean/current/bse_shareholding.parquet` | One BSE-only company x quarter, in NSE's shareholding columns | BSE `Corp_Shareholding_ng` + each filing's inline XBRL | Nightly (R2 Storage Write) |
| `clean/current/bse_promoter_group.parquet` | One BSE-only company x quarter x promoter-group member | The same inline XBRL (Table II) | Nightly (R2 Storage Write) |
| `clean/current/meetings.parquet` | One board meeting | NSE `/api/corporate-board-meetings` | Daily |
| `clean/current/encumbrances.parquet` | One SAST Reg 31(1)/(2) disclosure: a promoter's pledge, non-disposal undertaking or other encumbrance created, released or invoked | NSE `/api/corporate-pledgedata-sast3132` (page *Regulation 31(1) and 31(2)*), raw kept in `raw_v2/nse/encumbrances/` | Daily (NSE Corporate Events, from 22 Oct 2026). Columns (`isin` is looked up from the symbol; NSE's feed carries the symbol only). A % that contradicts the shares beside it at every share count we hold for the company is worked out from the shares, and `pct_from_shares` names the columns so changed (28 Dec 2026; also in `bse_encumbrances`): event_id, symbol, company, promoter_name, promoter_id, lender, event_type (Creation / Release / Invocation), encumbrance_type (Pledge / Non disposal undertaking / Others), event_from, event_to, shares and pct_of_company of the event, encumbered_shares / encumbered_pct (NSE `encumbHolding`/`encumbPerc`: the holder's encumbrance BEFORE the event), pre_event_holding / pre_event_holding_pct (the holder's shares) and post_event_holding / post_event_holding_pct (the encumbrance AFTER the event: before + created, or before − released; checked on NSE's rows 13 Nov 2026, Themis Medicare 4.89 + 2.71 = 7.60%), as filed, reporting_date, broadcast_date, attachment |
| `clean/current/bse_reg31.parquet` | One SAST Reg 31(1)/(2) filing on BSE, listed from BSE's announcements (subcategory *Disclosures under Reg. 31(1) and 31(2) of SEBI (SAST) Regulations, 2011*); the PDF is not read, so no shares, lender or kind | `archive/announcements/bse/` (BSE announcements, nightly) | Nightly with Announcement collection, from 17 Dec 2026 (the first run reads the archive from Oct 2025, later runs the partitions written that night). Columns: event_id, news_id, bse_code, isin and nse_symbol (security master; blank where it does not know the code, and then not on the site), company, subject, headline, file_url, broadcast_at, broadcast_date. Added because NSE's Reg 31 feed listed nothing made public after 9 Dec 2026 on any run from 10 to 16 Dec |
| `clean/current/bse_results_filed.parquet` | One results filing with BSE (subcategory *Financial Results*), listed from BSE's announcements; the PDF is not read, so no figures | `archive/announcements/bse/` | Nightly with Announcement collection, from 17 Dec 2026, built as `bse_reg31` is; same columns. For companies that trade on NSE but file results with BSE only (Kovai Medical, Kilburn Engineering, M.K. Exim, Vijay Solvex: none on NSE in 2026), which NSE's integrated-filing results never list; the company page lists the latest four when NSE has no quarter |
| `clean/current/shareholding.parquet` | One company x quarter | NSE `/api/corporate-share-holdings-master` + each filing's XBRL | Daily |
| `clean/current/promoter_group.parquet` | One company x quarter x promoter-group member | The same shareholding XBRL (Table II) | Daily (NSE Corporate Events) |
| `clean/current/public_holders.parquet` | One company x quarter x public shareholder named over 1% | The same shareholding XBRL (Tables III and IV) | Daily (NSE Corporate Events) |
| `clean/current/bse_public_holders.parquet` | The same, for BSE-only companies (`public_holders`' columns plus `exchange` = `bse`) | BSE's inline XBRL of each `bse_shareholding` filing | Nightly (R2 Storage Write) |
| `clean/current/tradability.parquet` | One ISIN (NSE equity series, or on an NSE surveillance list) | NSE `/api/reportASM`, `/api/reportGSM`, `/api/reportESM`, `sec_list.csv`, NSE bhavcopy | Nightly (R2 Storage Write; also Tradability flags) |
| `clean/current/tenders.parquet` | One tender offer (buyback, takeover, delisting) | NSE `/api/liveTenderPast-issues` + `liveTenderActive-issues` | Daily |
| `clean/current/filed_stakes.parquet`, `filed_pledges.parquet` | One owner's or large holder's trade; one pledge event | the document filed on NSE or BSE that day (`insiders_clean/same_day.py`) | Daily, twice |
| `clean/current/cross_check.parquet` | One place where two of our own tables disagree | The clean tables against each other, every evening (`insiders_clean/cross_check.py`) |
| `clean/current/filed_check.parquet` | One trade or pledge read from a filing, beside the exchanges' own data | `filed_stakes`, `filed_pledges` against `insider_trades`, `sast`, `bse_sast`, `depository_trades`, `encumbrances`, `bse_encumbrances` (`insiders_clean/filed_check.py`) | Daily, twice |
| `clean/current/coming_actions.parquet`, `bse_coming_actions.parquet` | One dividend, split, bonus, rights or buyback whose ex-date is still ahead (60 days), columns as `actions`; tonight's list replaces last night's, nothing archived until the day | NSE and BSE corporate-action lists | Daily |
| `clean/current/coming_offers.parquet` | One announced buyback or open QIP | the company's filing on NSE, or on BSE where it is listed only there (`insiders_clean/coming.py`) | Daily, twice |
| `clean/current/takeover_offers.parquet` | One takeover (open) offer, from its announcement to 90 days after it ends | the offer's documents on BSE (NSE for a company BSE does not list; SEBI's copy as the second) (`insiders_clean/takeovers.py`) | Daily, twice |
| `clean/current/holder_offers.parquet` | One rights issue while it runs, or one offer to leave the exchange (until the exit window ends); finished rights issues NSE's list does not have | the company's filings on BSE (NSE for a company BSE does not list); finished ones from BSE's listing papers (`insiders_clean/holder_offers.py`) | Daily, twice |
| `clean/current/daily_buybacks.parquet` | One daily buyback report | NSE `/api/corporates-daily-buyback` | Daily |
| `clean/current/buybacks.parquet` | One buyback, with price and route | tenders + daily buyback reports + corporate actions (`insiders_clean/buybacks.py`) | Daily |

## insider_trades: data-check columns

Added by the data checks (`docs/CLEAN_LAYER.md`, "Data checks").

| Column | Meaning |
|---|---|
| `holding_check` | Holding after - before against the shares traded: `match`, `differs`, `against_side`, `against_side_and_differs`, `not_filed`, `not_applicable` |
| `value_filed`, `value_repair` | The value as filed, and how `value` was put right where the day's prices confirmed a filing error (`power_of_ten:5`, `value_is_price`, `swapped`, and `day_price`: a sale filed with no value, shares x the middle of the day's range, an estimate; empty when not repaired). `value`, `quantity`, `price`, `pct_of_mcap` and `signed_value` carry the corrected figures |
| `price_check` | Implied price (`price` = value / shares) against the trade's sessions in our price layer: `inside`, `below`, `above`, `far_below`, `far_above`, `power_of_ten`, `swapped`, or why it was not checked |
| `day_low`, `day_high` | Lowest low and highest high printed on NSE or BSE over the trade's sessions, unadjusted; empty when not checked |
| `marks` | Comma list of checks that failed but hold nothing back (`price_outside_day_range`, `promoter_group_transfer`, `government_offer_for_sale`, `value_at_face_value_left_out`); `flags` holds those that do |
| `kind` = `holding_only` | A disclosure of a holding with no shares traded; never a trade (`is_market` false, no side) |
| `security_type_raw` | The security as filed (NSE `secType`, BSE `security_type`): Equity Shares, ADR/GDR/FCCB, Warrants, Derivative ... A filed type that is not shares (warrants, debentures, preference shares, ADR/GDR, FCCB, derivatives, units, "any other") flags the row `not_equity_shares`; plain "Shares", "Ordinary shares" and "Stock" count as shares since 28 Nov 2026 (held back) (audit 22 Oct) |
| `kind` = `offer_for_sale` + mark `government_offer_for_sale` | A sale filed as a market sale by the Government as promoter (President of India, Governor of a state): an offer for sale, never a market decision (SAIL, Dec 2026) |
| `kind` = `inter_se` + mark `promoter_group_transfer` | A filed market buy by a promoter / promoter-group filer paired, on one exchange, with another's market sale of the same company, dates and shares (prices within 2%): shares moved inside the group, never a market decision (audit 22 Oct, T4) |
| `group_transfer_by_deal` (with `kind` = `inter_se`) | A promoter / promoter-group filer's market trade that is one side of a bulk/block deal pair between two promoter-group clients (`deals.matched_pair`, both `client_is_promoter`): same company and shares, the deal day within the trade dates. Needs only the exchange's deal pair, not both filings (13 Nov 2026: Gallantt Ispat) |
| `cross_with` | Where a promoter, director or KMP market trade is one side of a matched bulk/block deal pair (`deals.matched_pair`): the other side's name as the exchange filed it (a sale's buyer, a buy's seller). Blank otherwise. Gallantt Ispat, 03 Nov 2026: Dinesh R Agarwal → Suryalaxmi Infracon |
| `placement_buyers` | Where a promoter's market sale matches the promoter's own deal leg (same company, day and shares) and two or more non-promoter clients bought that company that day at the seller's price (within 0.05%): their names as filed. V2 Retail, 06 Nov 2026 (14 Nov) |
| `person_role` of a relative | "Directors / Employees Immediate Relative" -> `immediate_relative`; "Promoter(s) Immediate Relative" -> `promoter_group` (ICDR 2(1)(pp)(ii)) |
| `kind` from the transaction type | A blank mode with a transaction type of pledge / revoke / invoke takes that pledge kind (counted `kind_from_transaction_type`) |

## insider_trades and deals: market cap and copies (audit batch 2, 21 Oct 2026)

| Column | Table | Meaning |
|---|---|---|
| `market_cap` | both | Latest market cap (NSE's, else BSE's), rupees: the size of the company today (study universe, token rule, size filters) |
| `market_cap_at_trade` | both | Market cap on the trade's last day (insider: `trade_date_to`; deal: `date`), rupees, from NSE's daily mcap file (`marketcap/daily/nse`, issue size x close); the latest when no dated figure exists |
| `market_cap_date` | both | The session whose market cap was used; blank when the latest was used |
| `shares_at_trade` | both | Shares in issue on the trade's day, what the share of the company is measured on |
| `market_cap_basis` | both | `filed_shares` (NSE's close on the company's own count, where NSE's is over 15% behind), `trade_date` (that session), `previous_session` (the last one before it, within 10 calendar days), `shares_x_close` (a company NSE does not list: shares in issue at the latest quarter end on or before the trade day, from the shareholding XBRL, times the BSE close of that day or of the last session before it within 10 days; the quarter's shares, so an issue since then is not in them), `latest` (no dated figure: trades after the layer's last day, or a BSE-only name with no close or no filed shares), `none` |
| `pct_of_mcap` | both | Share of the company: shares over the company's shares where the share count is known, else `value` / `market_cap_at_trade` x 100 (27 Dec 2026: rupees at the deal's price over value at another day's price gave 2.78% for 3.23%) |
| `is_primary`, `primary_id`, `listed_on` | insider_trades | A BSE row is a copy of an NSE row (is_primary false, `primary_id` = the NSE row's `trade_id`, both `listed_on` = `bse,nse`) only when person, ISIN, side, kind, shares and trade dates agree, one BSE row per NSE row; a BSE nightly row (one date filed) agrees when its date lies in the NSE row's span |
| `is_primary`, `listed_on` | deals | Every leg is primary and `listed_on` is its own exchange: NSE and BSE legs are separate executions |
| `same_size_on_other_exchange` | deals | True when the same client has a leg of the same ISIN, day, side and quantity on the other exchange (marked and counted, both kept) |

Cleaning-report counts: `tables.{insider_trades,deals}.market_cap_basis`, `market_cap_layer` (months read, missing,
unreadable), `tables.insider_trades.nse_bse_copies`, `tables.insider_trades.revision_marker`,
`tables.deals.same_size_on_both_exchanges`.

## Deal participants (columns on `deals`, from 12 Oct 2026)

Added by `insiders_clean/participants.py` in the clean step (TODO 23, 16). Read from the client's name only;
NSE and BSE publish nothing else about the client.

| Column | Meaning |
|---|---|
| `client_type` | mutual_fund, insurer, pension, bank, fpi (foreign investor, incl. sovereign funds and global banks), pms_aif, fund_other (a fund not told apart as AIF or foreign by its name), prop_hft (a measured market maker), broker, corporate, trust, individual, unknown |
| `client_type_confidence` | high (the name says it, or the behaviour was measured), medium (a strong marker), low (a weak marker or a person-like name) |
| `client_type_rule` | The rule that matched, e.g. `mutual fund`, `foreign vehicle form`, `looks like a person`, `measured two-way volume` |
| `client_is_promoter`, `client_promoter_basis` | The client is the company's promoter: in its latest promoter-group list (`promoter_group_list`) or filed under PIT as its promoter / promoter group (`pit_filing`). Never a fund, whatever `client_type` says (audit 22 Oct, T5: Fosun Pharma Industrial Pte for Gland Pharma). Counted in `tables.deals.promoter_clients` |
| `investor_group`, `investor_group_id` | One investor across spellings, share classes and series; never merges entity IDs. From `insiders_clean/investor_aliases.csv` (each line with its reason) or a suffix rule |
| `investor_group_rule` | `alias`, `share class`, `series`, or blank (the name itself) |
| `two_way_bought`, `two_way_sold` | (19 Nov 2026) Set when the client bought and sold this security the same day in amounts more than 1% apart: the day's gross shares bought and sold. The leg itself is then the net (larger side, scaled to the difference at its own price); the smaller side's legs are removed, reason `same_day_both_sides_netted` (`docs/CLEAN_LAYER.md`). Empty on one-sided legs and market makers |
| `same_group` | (28 Dec 2026) The leg is half of a matched pair between two arms of one group: the two names open with the same distinctive word, neither is a person, and it is not a fund house's scheme against its sister insurer (`deals.one_group`). Nobody bought and nobody sold, so `is_primary` is false on both legs and no total counts them; both stay in the table and the pages list them as a group transfer. Counted in `tables.deals.same_group_transfers` |
| `matched_pair`, `matched_client` | (13 Nov 2026) One buyer and one seller, different clients, same exchange, security and day, the same quantity at the same price (within 0.05%): one transfer. Both legs carry the shared pair id and the other side's name. Pages call it a group transfer when both legs are `client_is_promoter`, else a negotiated cross. Counted in `tables.deals.matched_pairs` |

The cleaning report counts rows by type and confidence under `tables.deals.participants`.

## insider_trades: pledges netted per day (13 Nov 2026)

| Column | Meaning |
|---|---|
| `pledge_day_net` | On pledge rows: the company's net change in pledged shares on that filing day, primary rows only (created - released - invoked) |
| `pledge_rollover` | Shares were both pledged and released that day and the net is under 5% of the larger side (Embassy, 11 Nov 2026: 9.79 cr released, 6.79 cr + 3.00 cr pledged again). Counted in `tables.insider_trades.pledge_rollover_rows` |

## insider_trades: promoter-group link

Added by the clean step from `clean/current/promoter_group.parquet` (`insiders_clean/promoter_group.py`). Identity only:
the filer's `person_id` equals a member's key in the company's latest list, or the name before a bracket on either
side does. Never by similarity; counts in the cleaning report under `promoter_group_link`.

| Column | Meaning |
|---|---|
| `promoter_group_id` | `group:<ISIN>` when the filer is in that company's latest promoter-group list; blank otherwise (unlinked, or no list yet) |
| `promoter_group_quarter` | Quarter end of the list the filing was linked through |
| `promoter_group_key` | `name` (same key as filed), `name_before_bracket` (HUF karta or trustees in brackets, or a former name) or `name_word_order` (the same words in another order) |

## NSE corporate events (`collectors/nse_events/`)

Every run fetches the last 10 days (board meetings: up to 60 days ahead as
well; the tender-offer list whole), so filings NSE adds late are still caught.
Board meetings, tender offers and daily buyback reports are also kept byte for
byte in `raw_v2/nse/{meetings|tenders|daily_buybacks}/` before parsing. Rows are merged into
`archive/nse_events/{table}/year=YYYY.parquet` by `event_id`, a hash of the
fields that identify the event; fetching an event again never adds it twice.
The year is the event's own date. Each row keeps NSE's payload in
`raw_json`, plus `first_seen` and `last_seen` (run dates). The clean tables
add `isin`, `company_display` and `unmatched_security` from the security
master. A per-run report goes to `clean/reports/nse_events/{date}.json`.

Not collected: concall announcements (no buy/sell information).

### sast — SEBI SAST Regulation 29

Reg 29(1): a holder crossing 5%. Reg 29(2): a 5%+ holder moving 2% or more.
Covers funds and individuals outside the promoter group, which insider (PIT)
filings don't; promoters appear too (`is_promoter`).

| Column | Meaning |
|---|---|
| `symbol`, `company` / `target_company` | Target company as filed |
| `acquirer_name`, `acquirer_id` | Acquirer or seller; `acquirer_id` is the cleaned-name key used for person/fund pages |
| `is_promoter` | NSE's promoter flag (`promoterType` = Y), set to False for a holder that is a mutual fund by name: no fund is a promoter (ICICI Prudential in Maruti Suzuki, 27 Dec 2026) |
| `promoter_as_filed` | The flag as filed, kept beside it |
| `regulation` | `Reg29(1)` or `Reg29(2)` |
| `action_type` | `Acquisition`, `Sale` or `Both` |
| `mode`, `is_market` | Mode as filed (Open Market, Inter-se transfer, Preferential Allotment, Others, Public Issue); `is_market` only for Open Market |
| `trade_date_from`, `trade_date_to` / `transaction_date` | From NSE's "dd-MMM-yyyy to dd-MMM-yyyy" |
| `shares_acquired`, `shares_sold`, `shares_after` | As filed |
| `pct_acquired`, `pct_sold`, `post_stake_pct` | % of share capital, as filed |
| `shares_traded`, `percent_equity_traded` | Acquired minus sold; empty when the filing gives neither (a filed 0 stays 0) |
| `broadcast_ts`, `application_no`, `attachment` | NSE's publication time, filing number, attachment link |
| `holder_kind` | (19 Nov 2026, `insiders_clean/sast.py`) `lender` (a lender's trustee, security agent or bank branch by name: shares held as security; a mutual fund's trustee filing for a scheme is a `holder`), `filing_agent` (a named law firm, or advocates/solicitors, filing for someone), else `holder`. Also on `bse_sast` |
| `held_back_reason` | (19 Nov 2026) Why the row is held back from the signal pages; empty for a holder's move. `lender_or_trustee` and `encumbrance_mode` (mode says pledge, encumbrance, release, invocation, lien): an encumbrance event, shown as "Encumbrance" on Stakes, never "Bought"; `filed_by_law_firm`; `promoter_whole_stake_out_mode_others` (a promoter's 70%+ to 0% with mode Others); `figures_disagree` (27 Dec 2026: shares, % moved and stake after contradict each other by over 2x). A trade dated after its filing takes the filing's day, the typed date in `trade_date_filed`. Rows are kept; counted per reason in the nightly report (`streams.sast.held_back`, BSE `held_back`). Also on `bse_sast` |

### actions — corporate actions

Kept: buyback, bonus, split, demerger, capital reduction, scheme of
arrangement or amalgamation, rights, dividend (demergers and schemes since
20 Nov 2026). Dropped and counted in the report: interest payments, unit
distributions and the like. Same purposes on `bse_actions`.

| Column | Meaning |
|---|---|
| `purpose` | `buyback`, `bonus`, `split`, `demerger` (NSE `Demerger`, BSE `Spin Off`), `capital_reduction` (BSE `Reduction of Capital`), `scheme` (`Scheme of Arrangement`, `Amalgamation`), `rights`, `dividend` |
| `subject` | NSE's text, e.g. `Rights 3:5 @ Premium Rs 45/-` |
| `ex_date`, `record_date`, `broadcast_date` | As filed |
| `ratio` | Bonus and rights ratio, e.g. `3:5` |
| `face_value`, `rights_premium`, `rights_issue_price` | NSE writes the premium over face value; issue price = face value + premium |
| `dividend_per_share` | Rupees; ordinary + special when both are in one action |
| `face_value_from`, `face_value_to` | Split |
| `needs_price_gap` | True for buybacks and rights. Buyback price and route are not in this feed: see `buybacks` |

### meetings — board meetings

Kept when the meeting considers results, dividend, buyback, bonus, fund
raising, split, rights or a preferential issue. NSE files an "intimation"
row whose purpose is only in its description, so purpose and description
are both read, and all notices for one meeting are combined.

| Column | Meaning |
|---|---|
| `meeting_date` | As filed |
| `purposes` | Comma list of the flags below |
| `results`, `dividend`, `buyback`, `bonus`, `fund_raising`, `split`, `rights`, `preferential` | True when the meeting considers it |
| `nse_purpose` | NSE's purpose field (`bm_purpose`) as filed, every notice of the meeting joined with ` \| `. A flag can come from it alone while `description` says other things (from 13 Nov 2026; blank on rows written before) |
| `description`, `intimation_ts` | NSE's text and the latest notice time |

Past meetings: NSE's API answers past date ranges (checked 12 Oct 2026: Oct
2025 and Jan-Feb 2026; Feb 2026 whole = 3,472 rows = its two halves
together, so no cap at that size). `run_daily --dataset meetings --from
2025-07-01` fills the product year one month per call; the nightly window
then keeps it current. A postponed meeting arrives as a separate NSE row
("Board meeting Rescheduled") with the original date; it stays in
`raw_json` and the trading-window join skips that date.

### tenders — NSE tender offers

NSE's tender-offer list (market data, "Tender Offer", past and active):
every buyback, takeover and delisting tender since Aug 2015 (225 on 12 Oct
2026, 131 of them buybacks). No date parameters; the whole list each night.

| Column | Meaning |
|---|---|
| `offer_type` | `buyback`, `takeover`, `delisting` or `other`; `offer_type_raw` keeps NSE's spelling (`Buy back`, `BuyBack`, `Buyback`, ...) |
| `offer_price` | NSE's `band` (past) or `floorPrice` (active): the fixed buyback price, or a reverse book building's floor |
| `shares_sought`, `shares_tendered`, `times_tendered` | `issueSize`, `totQty`, `numberOfTimes` |
| `accepted_price` | `allocatedPrice`, where NSE has it |
| `offer_open`, `offer_close`, `status` | Tender window; `past` or `active` |

### takeover_offers — takeover offers from the day they are announced

`insiders_clean/takeovers.py`, `scripts/takeover_offers.py` (1 Jan 2027), after each announcement collection. `state`: announced (no fixed dates), dates_set, open,
closed, withdrawn, quiet (nothing filed for months). `price`, `shares`, `pct`, `amount`: the newest document that gives them, kept only where shares x price is the amount it names (or both are said twice),
and only for the offer's own 26% (less where the public holds less, from the offer's heading): the documents also multiply the seller's shares by the seller's price.
`opens`, `closes`: two dates ten working days apart whose own words say opening and closing; `dates_firm` False is the plan in a draft, which moves. `buyer` is a
company's name; a person is never named (`buyers`: how many, where they are numbered). `conditional`: too few shares handed in would end it. `approvals`: needed or
not, as the document says. `read` False with `reason`: no document of the offer could be read. Readings: `archive/takeover_offers/reads.parquet`, never the text.
NSE's own list (`tenders`) has an offer only from the day it opens; `cross_check` sets the two side by side.

### holder_offers — rights issues and offers to leave the exchange

`insiders_clean/holder_offers.py`, `scripts/holder_offers.py` (2 Jan 2027), after each announcement collection. `kind`: rights or delisting. `state` of a rights issue: planned (no price or date yet), terms,
open, closed (until the new shares are in, 90 days at most), finished (`source` list: from BSE's listing papers, only where `rights` has none). Of a delisting: planned, dates_set, open, closed, failed,
exit (the buyer pays the exit price for a year). `price` with `price_is`: issue; or floor, indicative, fixed, counter, exit. `pay_now`: partly paid, due on application. `new` for every `held`; `sell_by`: last day
the right trades; `last_day_to_buy`: from `record_date` and the exchange's holidays. `read` False with `reason`: no terms found. A ratio the company's own share count denies is left out (one filing of
November 2026 wrote 1 for 131 for 10 for 131). Left out: delisting from the Calcutta or Metropolitan exchange, by order, or from one exchange while the other stays (regulation 6): no one is offered a price.
Readings: `archive/holder_offers/reads.parquet`, never the text.

### coming_offers — offers announced and not yet run

`insiders_clean/coming.py`, `scripts/coming_offers.py` (29 Dec 2026), after each NSE announcement collection. One row an offer of the last 120
days, read from the company's own filing on NSE. `kind` buyback or qip; `state` coming (before the record date, or none set), hand_in (past the record date: holders hand in
their shares, at most 14 days; the days themselves are in `buybacks`), buying (from the market), open (a QIP, at most 14 days), over, dropped. `price` (tender) or `max_price` (market), `shares`, `amount` (Rs), `pct_of_company`,
`record_date`, `last_day_to_buy` (the trading day before the record date: a trade settles in one), `needs_holders_vote`, `owners_take_part`
(blank when the filing does not say), `floor_price`, `max_discount` (%), `issue_price` (once closed), `read` and `reason` (why a filing or a figure
is not shown), `file_url`. A tender price is kept only when price x shares is the amount the filing names, within 3%. What each filing said is in
`archive/coming_offers/reads.parquet`; its text is not kept. Companies listed on BSE alone are in it from 30 Dec 2026, their `symbol` being BSE's code.

### filed_stakes, filed_pledges — trades and pledges read from the document, the day it is filed

`insiders_clean/same_day.py`, `scripts/same_day_filings.py` (30 Dec 2026), after each announcement collection. The exchanges' own takeover lists
add a filing one to three weeks after it is public; the letters of some owners are on no list. One row a trade (`filed_stakes`, the columns of
`sast`) or a pledge event (`filed_pledges`, the columns of `encumbrances`), with `source` 'filing' and `attachment` the document. Companies of
Rs 100 Cr and up, filings of the last 14 days; what was read stays. Kept only where the document's own figures add up: shares before, plus or
minus the shares moved, are the shares after; for a pledge, pledged before, plus and minus the events, is pledged after. Anything else is
in `archive/same_day/reads.parquet` as not read, with the reason. `percent_equity_traded` and `pct_of_company` are worked out from the shares
and the percentage filed beside the holding. The holder is the one who traded, not the group's total. `lender` is blank: the table's columns do not
survive as text. `from_scan`: true when the document is a scan, where two readings had to give the same figures (`scripts/scan_readers.py`; which ones is
`read_by` in the reads file); blank for a row not checked again since 31 Dec 2026. The document's text is never kept (it holds tax numbers and addresses). The site drops a row once an exchange's list has the same
company, number of shares and day within 4 (`same_day.with_filed`).

### filed_check — readings of documents beside the exchanges' own data

`insiders_clean/filed_check.py`, the last step of `scripts/same_day_filings.py` (1 Jan 2027). Every row ever read is compared again each run: the data fills in
over days. `result`: `same` (company, side and shares within 4 days, or lots that add up to it), `differs` (`what`: shares, side, day, market, owner, or `lost`:
the data lists more equal trades than we kept of those we read), `waiting` (nothing yet, or `part` of a group's filing). `data_*` is what the data says and `source`
who says it. Where the shares or the side differ the data wins: the trade is held back (`filed_stakes.held_back_reason` 'exchange_differs') and a pledge is left out.

### cross_check — two of our own tables that disagree

`insiders_clean/cross_check.py`, written every evening by `scripts/cross_check_run.py`, the last step of Announcement collection (1 Jan 2027). Each
check takes two clean tables that describe one thing. `check` its name, `kind` `differs` (both speak and disagree) or `missing` (one is silent), `isin`,
`symbol`, `day`, `first` and `second` (what each says), `first_seen` the evening it was first found. A row that is settled drops out. Nothing is
mended by it: it says where to look. Never a person's name.

### daily_buybacks — daily buyback reports

Filed each day a company buys back shares on the market (open-market
route). NSE's answer held the last two months whatever dates were asked
(12 Oct 2026: 153 reports from 13 Aug, 6 companies), so the archive builds
the history night by night. The share count is only in NSE's free text, which
does not say whether it is the day's or the running total, so `text` is kept
as filed and no number is read from it.

### buybacks — one row per buyback

`insiders_clean/buybacks.py`, rebuilt each night from the three sources.

| Column | Meaning |
|---|---|
| `route` | `tender offer` (an NSE tender record), `open market` (daily buyback reports filed), or empty: a 'Buy Back' corporate action with no NSE tender record (e.g. TEAMLEASE, record date 03 Jul 2026) |
| `offer_price`, `shares_sought`, `offer_value` | Tender offers only; `offer_value` = price x shares sought. An open-market buyback's maximum price is only in its PDF announcement, so it is empty |
| `shares_tendered`, `times_tendered`, `offer_open`, `offer_close` | From the tender record |
| `record_date`, `ex_date` | From the corporate action, when there is one. A tender is matched to it when it is the same symbol and opens on or after the record date, within 60 days |
| `daily_reports`, `first_report`, `last_report` | Open market: reports in one run (a gap over 90 days starts a new buyback) |
| `source` | Which of the three lists the row comes from |

### shareholding — quarterly shareholding pattern

One row per company and quarter; a revised filing replaces the original.

| Column | Meaning |
|---|---|
| `figures_doubt` | (28 Dec 2026) Why this filing's holdings are held: the filings before and after agree with each other and not with it. Its figures are blank; empty otherwise |
| `promoter_holding_pct_filed`, `total_shares_filed` | The two figures as filed |
| `quarter_end`, `submission_date`, `revised` | As filed |
| `promoter_holding_pct`, `public_holding_pct`, `employee_trust_pct` | % of total shares, from NSE's listing. Public holding is the free-float denominator |
| `promoter_shares`, `total_shares` | From the XBRL |
| `promoter_pledged_shares`, `promoter_pledge_pct` | Pledged shares, and as a **% of the promoter group's own shares** (Zee, Jun 2026: 2,060,000 / 38,316,284 = 5.38%, matching the filing) |
| `promoter_encumbered_shares`, `promoter_encumbered_pct` | Pledge + non-disposal undertakings + other encumbrance |
| `xbrl_status` | `ok`, `pending` (not fetched yet; at most 300 a night), `no_xbrl`, or `failed: ...` |
| `xbrl_error` | Why a file failed, in the parser's words (e.g. `total shares not found`); counted in the run report's coverage |
| `no_promoter_group` | True when the filing has no promoter section at all and public plus non-promoter non-public shares are the whole total (ITC, L&T, ICICI Bank): promoter shares 0 as filed, pledge % blank |
| `members_status`, `promoter_members`, `members_check` | Whether the promoter-group member list was parsed (`ok`, `pending`, `failed: ...`; blank for an older quarter fetched before lists existed), how many members, and whether their shares add up to the promoter total (`match` / `mismatch`) |
| `shareholding_stale` | True when this quarter's XBRL isn't parsed and the pledge figures shown are the company's previous quarter's |
| `{type}_shares`, `{type}_pct` | Ownership by investor type, from the same XBRL (Tables III and IV; `parsers.parse_shp_categories`), for the types below. Shares as filed; % of `pct_base_shares`, SEBI's base, so they add up to 100 and match the filing's own % column and NSE's `promoter_holding_pct` (to 4 decimals instead of 2). Blank until the quarter's own XBRL is read; never carried forward from another quarter. `promoter_shares` is the column above |
| `dr_shares` | Shares a custodian holds against depository receipts (Table IV C1, `CustodianOrDRHolder`): outside the % base, as SEBI's form computes it (HDFC Bank, SBI, Infosys, Reliance, L&T, ITC have some) |
| `pct_base_shares` | `total_shares - dr_shares`, the denominator of every `_pct` (SBI, Sep 2026: 9,230,766,786 - 70,396,990 = 9,160,369,796; promoter 55.45% as filed and listed, 55.03% of all shares) |
| `categories_status` | `ok`, `pending` (not fetched yet), `no_xbrl`, `failed: ...`, or blank (fetched before these columns existed and no raw copy read yet) |
| `categories_check` | `match` when every filed subtotal (domestic institutions, foreign institutions, government, non-institutions, public, non-promoter non-public) equals the sum of its filed sub-categories and the types plus `dr_shares` add up to `total_shares`, within one share; else `mismatch` |
| `categories_unmapped` | What didn't map, as text: a subtotal's shares in none of its filed sub-categories, or a category context the parser doesn't know (named with its shares, never put in a type). Blank when nothing. Nothing is filled by difference |

Investor types (`{type}`), each the sum of the XBRL contexts `<Context>_ContextI` (element `NumberOfShares`) on `CategoryOfShareholdersAxis` listed; SEBI's row in brackets. A category with no holders is left out of the file and counts 0.

| Type | Contexts |
|---|---|
| `promoter` | `ShareholdingOfPromoterAndPromoterGroup` (A); 0 as filed for a company with no promoter group |
| `mf` | `MutualFundsOrUTI` (B1a) |
| `insurance` | `InsuranceCompanies` (B1e) |
| `banks_fi` | `Banks` (B1d), `NBFCsRegisteredWithRBI` (B1i), `OtherFinancialInstitutions` (B1j) |
| `aif` | `AlternativeInvestmentFunds` (B1c) |
| `other_dii` | `VentureCapitalFunds` (B1b), `ProvidentFundsOrPensionFunds` (B1f), `AssetReconstructionCompanies` (B1g), `SovereignWealthFundsDomestic` (B1h), `OtherInstitutionsDomestic` (B1k) |
| `fpi` | `InstitutionsForeignPortfolioInvestorCategoryOne` (B2d), `...CategoryTwo` (B2e) |
| `other_foreign` | `ForeignDirectInvestment` (B2a), `ForeignVentureCapitalInvestors` (B2b), `SovereignWealthFundsForeign` (B2c), `OverseasDepositories` (B2f; ICICI Bank files its ADRs here, 15.8%), `OtherInstitutionsForeign` (B2g) |
| `govt` | `CentralGovernmentOrPresidentOfIndia` (B3a), `StateGovernmentsOrGovernors` (B3b), `ShareholdingByCompaniesOrBodiesCorporateWhereCentralOrStateGovernmentIsPromoter` (B3c) |
| `retail` | `ResidentIndividualShareholdersHoldingNominalShareCapitalUpToRsTwoLakh` (B4g) |
| `hni` | `ResidentIndividualShareholdersHoldingNominalShareCapitalInExcessOfRsTwoLakh` (B4h) |
| `corporate` | `BodiesCorporate` (B4l) |
| `other_public` | `AssociateCompaniesOrSubsidiaries` (B4a), `DirectorsAndDirectorsRelatives` (B4b), `KeyManagerialPersonnel` (B4c), `RelativesOfPromotersOtherThanPromoterGroup` (B4d), `TrustsWhereAnyPersonBelongingToPromoterAndPromoterGroupIsTrusteeOrBeneficiaryOrAuthorOfTrust` (B4e), `InvestorEducationAndProtectionFund` (B4f), `NonResidentIndians` (B4i), `ForeignNationals` (B4j), `ForeignCompanies` (B4k), `OtherNonInstitutions` (B4m: HUF, trusts, LLPs, clearing members; the L&T Employees Trust is here, 14.6% in Sep 2026) |
| `non_public_other` | `EmployeeBenefitsTrusts` (C2), NSE's `employee_trust_pct` to 4 decimals |

Subtotals checked: `InstitutionsDomestic` (B1), `InstitutionsForeign` (B2), `Governments` (B3), `NonInstitutions` (B4), `PublicShareholding` (B), `SharesHeldByNonPromoterNonPublicShareholders` (C), `ShareholdingPattern` (total). Confirmed on 44 real filings, taxonomies 2025-05-31 and 2025-10-31, Jun 2025 to Sep 2026 (HDFCBANK, RELIANCE, SBIN, LT, ITC, INFY, ICICIBANK, ASIANPAINT, COALINDIA, LICI, ZEEL, MOTILALOFS and 21 more companies): all `match`, and every category's filed % equals shares / `pct_base_shares` to the filing's 4 decimals.

### promoter_group — promoter and promoter-group members (TODO item 21)

From Table II of each shareholding XBRL, the same download as the pledge figures. One row per member of one
company's filing for one quarter; a revised filing replaces the original, a later parse of the same filing replaces
the earlier. Parsed rows are first written once to `archive/nse_events/promoter_group/batch=<run time>.parquet`
(never rewritten); this table is rebuilt from all batches. Only the published name is kept: no PAN (NSE masks it
anyway) and no promoter/promoter-group split (NSE masks `TypeOfPromoterShareholding` too).

| Column | Meaning |
|---|---|
| `event_id`, `record_id`, `symbol`, `isin`, `company`, `quarter_end`, `submission_date`, `xbrl_url` | The filing (as in `shareholding`) |
| `member_no` | Order in the filing (individuals first, then bodies corporate, trusts and others, then foreign) |
| `member_name_filed`, `member_name`, `member_id` | Name as filed; display spelling; `entity_key` of the name (the link key) |
| `member_alt_id` | `entity_key` of the name before its first bracket, when different ("VAKIL HUF (VARUN AMAR VAKIL)") |
| `section` | The XBRL section: `IndividualsOrHUF`, `OthersIndianShareholders`, `CentralGovernmentOrStateGovernments`, `NonResidentIndividualsOrForeignIndividuals`, `OtherForeignShareholders` |
| `sub_category` | Plain words: `Individual or HUF`, `Central or state government`, `Non-resident or foreign individual`, or the category the company filed (`Bodies Corporate`, `Trusts`, `Person Acting in Concert`, `Overseas Corporate Bodies`, ...) |
| `shares`, `pct_of_company`, `pledged_shares` | Shares as filed; % of `pct_base_shares` (total less depository-receipt shares: SEBI's base, as the public holders), computed from the shares to 4 decimals, so a company's members add up to its promoter % (MOTILALOFS Jun 2025: 67.8046 both ways). The filed % is not read: taxonomy 2025-05-31 files it as a percentage and 2025-10-31 as a fraction, and rows stored before 28 Nov 2026 from 2025-05-31 filings hold it 100 times too big until `run_daily --dataset shareholding --reparse-raw` reads them again (TODO 12). A filing with no total gives no % (blank). Members with 0 shares are listed by the filing and kept |
| `members_check` | The filing's members add up to its promoter total: `match` or `mismatch` |
| `xbrl_sha256`, `parsed_on` | SHA-256 of the XBRL bytes NSE sent (the raw copy's `sha256_as_sent`); run date of the parse |

### public_holders — public shareholders over 1% (19 Nov 2026)

SEBI's form names every public shareholder holding more than 1% of the company under its sub-category (Table III
institutions, Table IV non-institutions). From the same shareholding XBRL as `promoter_group`
(`parsers.parse_shp_public_holders`, `insiders_clean/public_holders.py`). One row per holder named in one company's
filing for one quarter; a revised filing replaces the original, a later parse of the same filing replaces the earlier.
Parsed rows go first to `archive/nse_events/public_holders/batch=<run time>.parquet` (never rewritten); this table is
rebuilt from all batches. No PAN (NSE masks it).

BSE-only companies (11 Dec 2026, owner: reference data only, never a ranking or a signal): the same parser reads each
`bse_shareholding` filing's inline XBRL (`collectors/bse/events.py`, as the promoter group); batches under
`archive/bse_events/public_holders/`, table `clean/current/bse_public_holders.parquet`, keyed like every BSE table
(`symbol` the NSE symbol where the company has one, else the BSE code). A company NSE's `shareholding` holds is left
out (NSE's filing wins), so no company is in both tables; the site reads the two as one (`streamlit_app/data/store.py`
`WITH`). Filings read before 11 Dec are caught up from the XBRLs kept in raw_v2, with no BSE call: BSE history backfill,
dataset `shareholding`, `holders_from_raw` true (dry run first: it only counts).

In the XBRL each holder is `D_<Section>_Context<n>` (`NameOfTheShareholder`) with `<Section>_Context<n>`
(`NumberOfShares`). Sections read, each seen in real filings (123 of Sep 2026, 5 of Jun 2026): `MutualFundsOrUTI`,
`AlternativeInvestmentFunds`, `InsuranceCompanies`, `ProvidentFundsOrPensionFunds`, `NBFCsRegisteredWithRBI`,
`OverseasDepositories`, `OtherNonInstitutions`, and `DetailsOfSharesHeldBy` + `Banks`, `OtherFinancialInstitutions`,
`OtherInstitutionsDomestic`, `ForeignDirectInvestment`, `InstitutionsForeignPortfolioInvestorOne` / `Two`,
`OtherInstitutionsForeign`, `CentralGovernmentOrPresidentOfIndia`, `StateGovernmentsOrGovernors`,
`ShareholdingByCompaniesOrBodiesCorporateWhereCentralOrStateGovernmentIsPromoter`, `DirectorsAndDirectorsRelatives`,
`KeyManagerialPersonnel`, `TrustsWhere...Trust`, `InvestorEducationAndProtectionFund`,
`ResidentIndividualShareholdersHoldingNominalShareCapitalInExcessOfRsTwoLakh`, `NonResidentIndians`,
`ForeignCompanies`, `BodiesCorporate`. Not seen in any filing, so not read (a name there is counted in the run
report's `public_holders_unmapped` and a note, never typed): venture capital, asset reconstruction, sovereign wealth
funds, foreign venture capital, associate companies, relatives of promoters, foreign nationals, individuals up to
Rs 2 lakh. An "any other" row marked `WhetherACategoryOrMoreThan1PercentageOfShareholding` = `Category` is a
sub-category total typed as a name ("Foreign Institutional Investors", "HUF"), not a holder: left out, counted.
Table IV C (depository-receipt custodian, employee benefit trusts) is not public and not read.

| Column | Meaning |
|---|---|
| `event_id`, `record_id`, `symbol`, `isin`, `company`, `quarter_end`, `submission_date`, `xbrl_url` | The filing (as in `shareholding`) |
| `holder_no` | Order in the filing (domestic institutions, foreign, government, non-institutions) |
| `holder_name_filed`, `holder_name` | Name as filed; display spelling |
| `holder_key` | The name for joining across companies and quarters: lower case, punctuation out, `&` as `and`, Ltd / Limited / Pvt / Private and a leading "The" dropped, Co / Corp / Intl / Funds spelled one way; "A/c ..." kept (written `ac`), so each scheme account stays its own holder. Joined by `-`, so it is also an `/entity` id. Never by similarity |
| `type` | The `{type}` of `shareholding` the section belongs to: `mf`, `insurance`, `banks_fi`, `aif`, `other_dii`, `fpi`, `other_foreign`, `govt`, `hni`, `corporate`, `other_public` |
| `category`, `section`, `sub_category` | SEBI's sub-category context (as `parse_shp_categories` reads it), the XBRL section as filed, and the filed category of an "any other" row (`Clearing Members`, `Trusts`, `LLP`, ...) |
| `shares`, `pct_of_company` | Shares as filed; % of `pct_base_shares` (total less depository-receipt shares), computed from the shares: taxonomy 2025-05-31 files the % as a percentage, 2025-10-31 as a fraction |
| `holders_check` | `ok`; `unmapped` (the filing also names holders in a section not read); `over_category` (a category's named holders add up to more than its filed total; never seen in 128 real filings) |
| `xbrl_sha256`, `parsed_on` | As in `promoter_group` |

Change since the last quarter (`public_holders.changes`, computed on the page, not stored; since 28 Dec 2026 a holder on both
lists under two spellings is one holder, `public_holders.respelled`): per company and
`holder_key`, its latest quarter in the table against the one before: `new` (named now, not before: crossed 1%),
`exited` (named before, not now: under 1% or sold out; the filing does not say which), `added`, `cut`, `same`, or
`no_previous` (only one quarter read: nothing compared); `shares_change` in shares, `pct_change` in points of the
company. Since 28 Dec 2026 the shares are compared after splits and bonuses (the price summary's share steps, or the holders' own
lines where it has none) and the label is by shares, never by points: a holder only diluted is `same`, with its earlier % said; `unknown`
where the share count changed for a reason we cannot tell and shares and % point opposite ways. company. A quarter whose filing names nobody adds no rows, so the page says when the shareholding table has a newer
quarter than the holder list.

### preferential and rights — NSE issue records, one row per stage record

Two sources are stacked, newest copy per record winning: NSE's latest-100 lists kept as daily snapshots (`canonical/nse/{preferential,rights}_issue/`), and, from 12 Oct 2026, every filing NSE posted in a date window with its parsed XBRL (`archive/nse_events/issues/`, below). Records posted before 8 Oct 2025 are kept (counted in the report): their lock-ins run into the product window. An issue has two records, **In-Principle** (board date, amount, consideration; preferential also the allottee category) and **Listing Stage** (offer price, shares allotted, allotment, listing and trading-approval dates; rights also ratio, record date, issue open and close). They have separate `app_id`s and no shared key, so a listing record is linked to its approval by ISIN: the one In-Principle record filed in the 180 days before it, if there is exactly one. Where there is none, warrants or convertibles approved up to 600 days before (they turn into shares within 18 months), if exactly one approval covers the shares and the price.

| Column | Meaning |
|---|---|
| `stage` | `in_principle` or `listing` |
| `posted_on`, `submitted_on` | NSE posting date (`systemDate`/`sysDateTime`; the fields NSE calls `boardResDate` hold this too, not the board meeting) and the date filed |
| `board_date`, `amount_total`, `consideration`, `allottee_category` | In-Principle fields (`PROMOTER`, `NON_PROMOTER`, `MIXED`); on a listing record they are copied from its linked approval |
| `offer_price`, `shares_allotted`, `shares_listed`, `allotment_date`, `listing_date`, `trading_approval_date`, `amount_raised` | Listing-stage fields |
| `ratio`, `record_date`, `issue_open_date`, `issue_close_date` | Rights, listing stage |
| `link_status`, `linked_app_id` | `linked`, `ambiguous` (more than one possible approval; nothing copied), `no_in_principle_in_data` (its approval is not in the filings we hold), `more_shares_than_approved` (the only candidate approval's XBRL proposed fewer securities than were allotted, so it is another issue; nothing copied) |
| `xbrl_status` | Preferential: `ok`, `pending`, `failed: <error>`, `no_xbrl`, or blank when the record is only in the snapshots |
| `instruments`, `securities_proposed` | Preferential In-Principle XBRL: security types filed (`Equity Shares; Warrants`) and the total number proposed; copied to a linked listing record |
| `icdr_min_price`, `relevant_date` | Preferential In-Principle XBRL: the minimum issue price under SEBI ICDR and the relevant date, **as filed**; blank when the issue's instruments state different ones. Copied to a linked listing record |
| `vs_icdr_min` | Offer price vs the filed minimum, % |
| `icdr_min_ours`, `icdr_ours_exchange`, `icdr_ours_note` | **Our estimate** of the minimum: the higher of the 90- and 10-session VWAP (traded value / volume, all series) before the filed relevant date, on the exchange with more volume, from our bhavcopy. Blank with a reason (`no_prices`, `under_90_sessions`, `split_or_bonus_in_window`) |
| `lock_in_filed`, `lock_in_basis` | Listing records: whether the listing XBRL has lock-in lines, and whether the lock-in table uses them (`filed`) or the rule (`rule`) |
| `amount_unreliable` | NSE's amount was zero or above ₹1 lakh crore; the amount is blank |
| `lock_in_promoter_until`, `lock_in_other_until` | Preferential only, linked records with a trading-approval date: +18 months for promoters, +6 for others; a `MIXED` allotment gets both because the split is not filed |

BSE's rights and preferential rows carry only company, scrip code and two stage dates, so they are not used here.

## Tradability flags (`clean/current/tradability.parquet`)

Can the stock be traded the normal way today? `scripts/nse_surveillance.py`, rules in
`insiders_clean/tradability.py` (thresholds in its `Config`). Flags only: no page or signal drops a row for them.
Sources confirmed with real answers on 12 Oct 2026 (fixtures in `tests/fixtures/tradability/`).

| Column | Meaning |
|---|---|
| `isin`, `symbol`, `series`, `last_price_date` | From the latest NSE bhavcopy row (equity series EQ, BE, BZ, SM, ST, SZ); an ISIN on a surveillance list but not in the bhavcopy keeps a row with its listed symbol |
| `as_of` | Day of the surveillance snapshot used |
| `asm_lt_stage`, `asm_st_stage` | Long- and short-term ASM stage (`I`-`IV`), from NSE's `asmSurvIndicator` |
| `gsm_stage` | GSM stage (`0`-`VI`), read from `survCode` (`GSM - 0 (99)`, `GSM III & IBC - Receipt (65)`). NSE's own `gsmStage` field is not the stage: it holds the code number in Roman numerals (`LXII` for code 62) |
| `esm_stage` | ESM stage (`I`, `II`), from `esmSurvIndicator` |
| `ibc_stage` | Insolvency code on NSE's GSM list: `Receipt` (IBC receipt of disclosure) or `I` (ASM IBC stage I) |
| `{list}_since`, `{list}_since_floor` | First snapshot of the unbroken run in today's stage. Snapshots start 12 Oct 2026; when the run reaches our first snapshot, `_since_floor` is true and the date reads "since at least" |
| `surveillance_codes` | NSE's `survCode`s, joined |
| `trade_for_trade`, `t2t_since`, `t2t_since_floor` | Series BE, BZ or ST in the bhavcopy (every trade settled by delivery); since = first day of the unbroken run in the last 3 months of prices loaded |
| `sme` | Series SM, ST or SZ (NSE Emerge) |
| `band_pct`, `band_text`, `sec_list_date` | Price band from NSE's `sec_list.csv` (2, 5, 10, 20, 40; `No Band` = blank, F&O names), matched by symbol and series |
| `circuit_days`, `circuit_last`, `circuit_last_side`, `circuit_window` | Sessions in the last 20 where the stock traded at one price all day (open = high = low = close, volume > 0) at the band: move from the previous close at least the band less 0.1 point and one paisa for the tick. Judged on today's band, so a band change inside the window can add or miss a day; names without a band are not judged |
| `trade_flags`, `trade_flag_notes` | Short labels (`GSM 0`, `ESM I`, `LT-ASM I`, `ST-ASM II`, `IBC`, `T2T`, `SME`, `5% band`, `Circuit 3/20`) and a one-line explanation each; a band is flagged at 5% or tighter |

Snapshots: `archive/tradability/surveillance/year=YYYY.parquet` (date, list, isin, symbol, company, stage, code,
description, listed_at) and `archive/tradability/sec_list/year=YYYY.parquet` (date, symbol, series, band), one per
day (a rerun replaces the day). Raw answers: `raw_v2/nse/{asm|gsm|esm|sec_list}/`. Report:
`clean/reports/tradability/{date}.json`.

Not available: **suspended** securities. NSE's `content/equities/suspension.csv` answers, but its newest entry is
16 Jul 2012, so it is not used; a suspended stock simply has no bhavcopy row. Bands before 12 Oct 2026 and
surveillance stages before that day are not known. BSE's own surveillance lists are not collected; BSE-only names
have no row.

### preferential_allottees — proposed allottees, one row per name in a preferential In-Principle XBRL

| Column | Meaning |
|---|---|
| `app_id`, `isin`, `symbol`, `company`, `posted_on`, `board_date` | The approval |
| `allottee`, `allottee_id` | Name as filed (display form) and its entity key (`insiders_clean/entities.py`) |
| `security_type`, `securities` | Instrument and number proposed for that allottee |
| `issue_category`, `promoter` | The XBRL gives no promoter status per allottee: `promoter` is True for a promoter issue, False for a non-promoter one, blank for `MIXED` |

### preferential_lockins — lock-in lines, one or more per allotment (listing record)

| Column | Meaning |
|---|---|
| `basis` | `filed`: a line of the listing XBRL (period and shares as the company filed them, possibly more shares than this allotment, e.g. an older lock-in); `rule`: none filed, so promoters 18 months and others 6, on linked records only |
| `period_filed`, `months`, `who` | Filed text (`Equity shares for 18 months`), months read from it, and `Promoters`/`Others` for rule lines |
| `shares` | Filed lock-in shares; for a rule line the shares allotted when the issue has one category, blank for `MIXED` |
| `trading_approval_date`, `expires` | Lock-in counts from trading approval; `expires` blank when the period is not in whole months |

### qip — NSE QIP records, one row per stage record (window filings only)

| Column | Meaning |
|---|---|
| `stage`, `posted_on` | `in_principle` or `listing`; NSE's posting date (`boardResolutionDate` in NSE's QIP lists holds the posting date) |
| `board_date`, `shareholder_approval_date`, `amount_total`, `listed_at`, `discount_in_notice_filed` | In-Principle fields; the last is NSE's `prcntagePerSecrtyProDiscNotice` as filed (values seen 0, 0.0005, 0.05; unit not stated, not shown) |
| `bid_open_date`, `bid_close_date`, `relevant_date`, `floor_price`, `issue_price`, `discount_per_share`, `allotment_date`, `shares_allotted`, `allottees`, `amount_raised`, `listing_date`, `trading_approval_date` | Listing fields as filed. `floor_price` is NSE's minimum issue price; some filings give the issue price there `allotment_date` over 30 days before the listing application is a typing error (Cemindia, STL): the application's day is used and the filed one kept in `allotment_date_filed`. |
| `shares_listed` | As filed; some filings give the shares of this issue, others the company's total, so no % of equity is derived from it |
| `issue_vs_floor` | Issue price vs the filed floor, % |
| `amount_unreliable` | Amount zero, above ₹1 lakh crore, or more than 2x away from shares x issue price: blanked |
| `link_status`, `linked_app_id` | As for preferential |

### qip_allottees — allottees named in a QIP listing XBRL

`app_id`, `isin`, `symbol`, `company`, `posted_on`, `allotment_date`, `allottee`, `allottee_id`, `category` (as filed: `Foreign Portfolio Investor`, `Mutual Fund`, `Systemically important NBFC` ...), `shares`, `pct_of_issue` (filed as a fraction, shown as %).

### results — financial results from NSE's integrated filing, read from their XBRL (from 15 Oct 2026)

`collectors/nse_events/run_daily.py` stream `results`, parser `insiders_clean/results.py`. NSE's
`/api/integrated-filing-results` (type `Integrated Filing- Financials`, confirmed 15 Oct 2026) lists each filing; its
XBRL is fetched once (raw in `raw_v2/nse/results_xbrl/`, the lists in `raw_v2/nse/results_list/`) and every fact
kept in the archive (`archive/nse_events/results/year=YYYY.parquet`, `xbrl_json`). No model reads results.
`clean/current/results.parquet` is one row per filing (standalone and consolidated are separate filings; a
revision is its own row, with `revision` `Revision`). Amounts are rupees as filed; the XBRL has no prior-year
quarter, so year-on-year comparisons need our own history.

| Column | Meaning |
|---|---|
| `event_id`, `seq_id` | `nse:result:{seq_Id}`, NSE's id of the filing |
| `symbol`, `company`, `isin`, `company_display`, `unmatched_security` | As listed; ISIN from the XBRL, else the security master |
| `period_end`, `audited`, `consolidated`, `revision`, `revised_at`, `revision_remark` | As NSE lists them |
| `broadcast_at`, `broadcast_date` | NSE's broadcast time (IST), else the filing's creation time |
| `kind` | XBRL layout from its file name: `INDAS`, `NBFC_INDAS`, `NONINDAS`, `BANKING`, `GI`, `LI` (`INTEGRATED_FILING_{kind}_...`), `INS_IND_AS` (insurers under Ind AS 117, `IF_INS_COM_IND_AS_...`, 21 Nov 2026) |
| `xbrl_url`, `ixbrl_url`, `pdf_url` | Links; `pdf_url` blank when NSE shows `.../corporate/null` |
| `xbrl_status` | `ok`, `pending` (refused or over the night's cap of 500; retried), `no_xbrl`, `no_xbrl_at_nse` (NSE lists the file at 0 bytes, or its link answers 404; not fetched), `failed: <error>` |
| `bse_code`, `xbrl_symbol`, `rounding`, `reporting_quarter`, `period_type`, `period_start`, `period_end_xbrl`, `board_meeting`, `audit_opinion`, `segments` | From the XBRL |
| `quarter_*`, `ytd_*` (`revenue`, `other_income`, `total_income`, `total_expenses`, `finance_costs`, `depreciation`, `profit_before_exceptional_and_tax`, `exceptional_items`, `profit_before_tax`, `tax`, `profit`, `profit_owners`, `eps_basic`, `eps_diluted`), `ytd_start` | The quarter and the year to date under the INDAS names; blank where the layout files a line under other names (all facts are in the archive). `revenue`, `profit` and `profit_owners` are read under each layout's own names (20 Nov 2026, `results.TOP_LINE`): see `revenue_basis` |
| `revenue_basis` | Which line `revenue` is: `ind_as_revenue` (INDAS, NBFC_INDAS: `RevenueFromOperations`), `igaap_revenue` (NONINDAS: `RevenueFromOperations`), `bank_total_income` (BANKING: `Income`, interest earned plus other income; profit `ProfitLossForThePeriod`, owners' `ProfitLossAfterTaxesMinorityInterestAndShareOfProfitLossOfAssociates`), `insurer_net_premium` (LI: `NetPremiumIncome`; profit `ProfitLossAfterTaxAndExtraordinaryItems`), `insurer_premium_earned` (GI: `PremiumEarned`; profit `ProfitLossAfterTax`), `insurer_insurance_revenue` (INS_IND_AS: `InsuranceRevenue`; profit `ProfitLossForPeriod`; 21 Nov 2026, GODIGIT). Blank when the filing has no such line. From 21 Nov 2026 a line is read from its own context or any other plain context with the same start and end (`results.same_period`; 51 Sep 2026 filings had put the period end in a metadata context). Comparisons (year ago, derived quarters) are made only within one basis and one of standalone / consolidated |
| `quarter_unit_factor`, `ytd_unit_factor` | (28 Dec 2026) The filing was typed in another unit (crores entered as lakhs) and its rupee figures are multiplied by this; empty otherwise. Set only when the revenue and the shares implied by profit / EPS both point to the same power of ten against the company's other filings |
| `quarter_revenue_typed`, `quarter_profit_typed` (and `ytd_`) | The figures as typed in such a filing |
| `ytd_disagrees` | True where the filing's quarter revenue is above its own year to date (neither is used) |
| `superseded` | Another filing of the same company, period end and basis stands: the latest, unless that one is held back (`replacement_held`) |
| `replacement_held`, `later_not_used` | (28 Dec 2026) Why a later filing does not take over (its quarter is its own year to date, or repeats the other basis or the same quarter a year apart), and the same said on the row that stands |
| `replacement_doubt` | (28 Dec 2026) The latest filing stands, though the one before it fits the year's other filings better, gave the quarter, or did not repeat another quarter's figures |
| `period_end_filed` | (28 Dec 2026) The period end the filing carries, where the next quarter's filing proves it is the same quarter a year later (TAJ GVK, June 2026 filed under June 2025) |
| `ytd_worked_out`, `ytd_*_filed` | (28 Dec 2026) Lines of the year to date replaced by the year to date before plus this quarter, because the next filing says the same and the typed total does not; the typed figures |
| `quarter_derived` | True where the filing gives only its year to date (a half year: no quarter context of about three months) and the `quarter_*` lines are that less the previous filing on the same basis covering the same year to the quarter before (13 Nov 2026); EPS is not derived |

## Archive and raw layer columns (not clean tables)

| Column | Where | Meaning |
|---|---|---|
| `intraday_round_trip` | `archive/canonical/.../bulk_deals`, `block_deals` | True when the row is a leg of a same-day, same-client, equal-size buy+sell. Absent on rows written before 09 Oct 2026; may be boolean or text, read with `as_flag` |
| `canonical_prev_app_id`, `canonical_submission_type`, `canonical_revision_remark` | archive, NSE insider | NSE's own revision markers from the filing list (clean table: `prev_app_id`, `nse_submission_type`, `nse_revision_remark`). Not part of the row id |
| `first_seen`, `last_seen` | archive | Run dates a row was first and last collected |
| `event_id`, `kind`, `stage`, `app_id`, `posted_on`, `xbrl_url`, `xbrl_status`, `xbrl_json`, `raw_json` | `archive/nse_events/issues/year=YYYY.parquet` | One row per further-issue filing (`{kind}:{stage}:{appId}`), NSE's list row as JSON, and the parsed XBRL facts (`{'main': ..., 'groups': ...}`) for preferential filings and QIP listings |
| `kept`, `drop_reason` | `archive/nse_events/{actions,meetings}/`, `archive/bse_events/{sast,actions,meetings}/` | (21 Nov 2026, owner: every raw row reaches the database) Every row the exchange sent is archived; `kept` false marks a row the clean table leaves out and `drop_reason` says why: `purpose not kept (action_purpose)` (an action that is not a buyback, bonus, split, demerger, capital reduction, scheme, rights or dividend: `purpose` is `other`, `subject` the exchange's text), `no kept purpose (_BM_FLAGS)` / `no kept purpose (BM_FLAGS)` (a meeting with none of the flagged purposes: the purpose text in `nse_purpose` / `description`, flags false), `no symbol or meeting date` (NSE) / `no scrip code or meeting date` (BSE) (a row that cannot be keyed to a meeting, stored on its own), `regulation 10(5) not kept (SAST_KEPT)` and the like (BSE SAST of another regulation; `regulation` is `Reg10(5)`), `repeat of a disclosure in the same answer (same event_id, fields outside the id differ)` (BSE SAST: a second row of one disclosure, e.g. Company_Name with BSE's `-$`, under its own id). Empty on rows archived before then (all kept). The clean step takes the kept rows and drops both columns (`insiders_clean/archive.clean_view`), counting the rest by reason (`archive_not_kept` in the run reports); a not-kept meeting has its own `event_id` (`bm_other`, `bse_bm_other`), so it never takes the place of a kept one. Older rows: `scripts/raw_reparse.py` |
| `bids_json` | `archive/nse_events/tenders/` | (21 Nov 2026) NSE's bid book of an open offer (`demand`, `bidDetails`), as sent; `raw_json` leaves it out as before. Archive only: not on `clean/current/tenders.parquet` |
| `raw_json` | `archive/announcements/{nse,bse}/`, `archive/canonical/bse/{bulk,block}_deals/` (history rows) | (21 Nov 2026) The exchange's row as sent, every field: NSE's `difference`, `voiceSummary`, `voiceUrl`; BSE's `AGENDA_ID`, `ANNOUNCEMENT_TYPE`, `ATTACHMENTNAME`, `AUDIO_VIDEO_FILE`, `CRITICALNEWS`, `DataInsDate`, `FILESTATUS`, `Investor_Presentation`, `NSURL`, `OLD`; the deal history's `Security_Name`. Not part of a deal's `canonical_event_id`. A row seen again without it keeps the archived copy (`archive.merge`, `KEEP_IF_MISSING`). Empty on rows archived before then until `scripts/raw_reparse.py` fills it |
| `raw_v2/...` | R2 | Exact response bytes and one fetch record each: see `docs/CLEAN_LAYER.md` ("Raw layer") |
| `raw_v2/nse/shareholding_xbrl/` | R2 | Each shareholding XBRL fetched from 12 Oct 2026, gzip-compressed (`.gz`, no timestamp, so the same file is one blob); the fetch record's `params.sha256_as_sent` is the hash of the uncompressed bytes |
| `event_id` (`nse:{seq_id}`), `seq_id`, `symbol`, `isin`, `company`, `industry`, `subject`, `text`, `file_url`, `file_type`, `file_size`, `file_bytes`, `has_xbrl`, `broadcast_at`, `disseminated_at`, `broadcast_date` | `archive/announcements/nse/year=YYYY/month=MM.parquet` | One row per NSE announcement from 13 Oct 2026 (`collectors/nse_events/announcements.py`), values as filed: `subject` is NSE's subject line, `text` its one-line description, `broadcast_at` NSE's broadcast time in IST. `file_url` is empty where NSE shows `-` (no attachment); `file_type` is `pdf` or `zip` (several PDFs, or a PDF and its XML); `file_bytes` is read from NSE's size text (`0` where NSE shows "0 Bytes"). Concall announcements are archived since 15 Oct. `raw_json` (21 Nov 2026): NSE's row as sent. No clean table yet |

## Insider trades: results dates and the trading window

Added by `scripts/clean_writer.py` from `clean/current/meetings.parquet` plus the BSE meetings NSE has not got
(`bse_meetings.parquet` rows with `on_nse` false, e.g. BSE-only companies; `insiders_clean/trading_window.py`),
joined on ISIN, or on NSE symbol where a meeting has no ISIN; blank when the company has no results meeting in
our data in the 100 days before the trade. The cleaning report's `trading_window.meetings_read` counts both parts.

| Column | Meaning |
|---|---|
| `results_date` | The latest board meeting on results (not postponed) whose window had reopened by the first trade day |
| `window_open_date` | `results_date` + 2 calendar days: SEBI PIT closes the window until 48 hours after the results. NSE gives the meeting date, not the time results were filed; results filed after midnight reopen it a day later than this |
| `sessions_since_window_open` | NSE sessions from `window_open_date` to the first trade day; 0 = the first session the window was open |
| `window_open_buy` | An open-market buy with `sessions_since_window_open` below 5 (`WINDOW_OPEN_SESSIONS`) |

## BSE events (`collectors/bse/`)

SAST Reg 29 and corporate actions from BSE, in NSE's columns (`collectors/nse_events/parsers.py`) plus `exchange` =
`BSE` and `bse_code`. Archive: `archive/bse_events/{sast|actions}/year=YYYY.parquet` by `event_id` (Company_Name left
out of the SAST hash: BSE appends `-$` to it on some days). Raw: `raw_v2/bse/{sast|corporate_actions}/`. Report:
`clean/reports/bse_events/{date}.json` (calls, fetched, added, dropped, windows split, weekdays with no row, linked).
Pages read NSE's table plus the BSE rows with `on_nse` false (`insiders_clean/bse_events.py::with_bse`).

| Column | Meaning |
|---|---|
| `bse_code`, `isin`, `nse_symbol` | BSE scrip code as filed; ISIN and NSE symbol from the security master |
| `symbol` | The NSE symbol when the company has one (pages and the Company page are keyed by it), else the BSE code |
| `on_nse`, `nse_event_id` | The same disclosure or action is in NSE's table: SAST on ISIN, last trade date, direction and shares within 1% or 1 share; actions on ISIN, purpose and ex-date. Shown once, as NSE's row |
| `listed_on` | `bse` or `bse,nse` |
| SAST `regulation` | `Reg29(1)` or `Reg29(2)`; BSE's Reg 10(5)/10(6) and other notes in the same list are dropped and counted |
| SAST `broadcast_ts` | BSE's dissemination day (no time) |
| SAST `is_promoter` | BSE's promoter-group column (Yes/No) |
| SAST `diluted_post_pct` | % after on a diluted basis, as filed |
| actions `ratio`, `dividend_per_share`, `face_value_from/to` | From BSE's purpose text (`Bonus issue 1:2`, `Final Dividend - Rs. - 5.0000`, `Stock Split From Rs.5/- to Rs.1/-`). BSE gives no rights ratio or price |

### bse_meetings — BSE board meetings (from 22 Oct 2026)

NSE's `meetings` columns (`results`, `dividend`, `buyback`, `bonus`, `fund_raising`, `split`, `rights`,
`preferential`, `purposes`, `description`, `intimation_ts`) plus the BSE columns above. Archive:
`archive/bse_events/meetings/year=YYYY.parquet`; raw: `raw_v2/bse/board_meetings/`. Kept when a purpose flag is set;
meetings on other business only (`General`, authorised capital, ...) are dropped and counted
(`dropped_other_purposes`).

| Column | Meaning |
|---|---|
| `meeting_date` | BSE's `MEETING_BOARD_DATE` |
| flags | From BSE's purpose names (`PURPOSE_NAME`, joined by `;`): `Quarterly Results`, `Audited Results` -> results; `Issue Of Warrants` -> preferential; a rights issue of NCDs is not `rights`. BSE's purpose list has no fund-raising name (a QIP meeting is filed as `General`), so `fund_raising` is set only when a purpose says so |
| `description` | BSE's purposes, joined by ` \| ` |
| `intimation_ts` | BSE's `DT_TM`, the time the meeting was intimated |
| `moved` | Archive only: a date BSE lists in `Table1` as moved away from (`CancelFla` `Revised`). The clean step drops these rows and the meeting listed on that date when it was intimated no later than the move (`moved_away`) |
| `on_nse`, `nse_event_id` | NSE's table has a meeting of the same ISIN on the same day |

Each window is read whole and in 15-day pieces, the rows united (`collectors/bse/events.py::meetings_window`): on
22 Oct 2026 October 2026 asked as one month answered 892 meetings (twice), its two halves 916, the 24 missing being
recent listings. The report counts `rows_only_in_whole_window` and `rows_only_in_pieces`.

### bse_shareholding — shareholding patterns of BSE-only companies (from 22 Oct 2026)

NSE's filing wins for a company on both exchanges: BSE's filing is neither read nor shown when the security master
gives the company an NSE symbol, or its ISIN is in NSE's `shareholding` table. So the two tables never hold the same
company and can be stacked (`insiders_clean/bse_events.py::with_bse(nse, bse)`). One row per company and quarter
(the newest submission; older ones are `superseded` and never read). Same columns and meaning as NSE's `shareholding`
above, read from each filing's inline XBRL (SEBI's `in-bse-shp` taxonomy, the contexts NSE's XBRL uses) by NSE's own
parsers through `collectors/bse/parsers.py::ixbrl_facts`, with these differences:

| Column | Meaning |
|---|---|
| `promoter_holding_pct`, `public_holding_pct`, `employee_trust_pct` | BSE's list has no holdings: computed from the XBRL as % of `pct_base_shares` (SEBI's base, as NSE's listing), to 4 decimals. `employee_trust_pct` = `non_public_other_pct` |
| `xbrl_status` | As NSE's, plus `superseded` (a later submission of the quarter exists) and `on_nse` (an archive row whose company NSE's table has since got) |
| `symbol`, `bse_code`, `isin`, `nse_symbol`, `listed_on`, `on_nse` | `symbol` is the BSE code (BSE-only); `listed_on` `bse` |
| `quarter_id`, `revised` | BSE's quarter number (`nqtrid`); a fraction (`129.01`) marks a revised filing |
| `exchange` | `BSE` |

A filing whose XBRL is not read yet holds no figure and is left out (`not_parsed_yet`; it waits in the archive as
`pending`, at most 150 read a night). Run-report counts (`clean/reports/bse_events/{date}.json`, stream
`shareholding`): `listed`, `dual_listed_skipped`, `isin_in_nse_table_skipped`, `xbrl_fetched`, `xbrl_status`,
`categories_status`, and in `clean`: `dual_listed_left_out`, `isin_in_nse_table_left_out`, `not_parsed_yet`,
`unmatched_securities`, `listed_left_to_nse_not_read`; `coverage` is NSE's coverage block. Archive:
`archive/bse_events/shareholding/year=YYYY.parquet`, every filing BSE listed (from 21 Nov 2026; before, a company left to
NSE was dropped before the merge: 10,863 of 24,558 raw rows missing, raw coverage audit). Archive-only column
`left_to_nse`: `isin_in_nse_table` or `nse_symbol` when the company is NSE's (its XBRL not read here, `xbrl_status`
`on_nse`; what was read before NSE had it is kept), blank otherwise; run count `archived_left_to_nse`. The lists kept
in raw are archived again with `--shp-from-raw` (BSE History Backfill input `shp_from_raw`);
raw: `raw_v2/bse/shareholding_filings/` (the lists) and `raw_v2/bse/shareholding_xbrl/` (each file gzip-compressed with
no timestamp, `params.sha256_as_sent` the hash of the bytes BSE sent). Checked live on 22 Oct 2026: Oscar Global
(530173) and BKM Industries (539043), Sep 2026: investor types `match`, members add up to the promoter total.

### bse_promoter_group — promoter-group members of BSE-only companies

NSE's `promoter_group` columns, from the same inline XBRL; write-once batches in
`archive/bse_events/promoter_group/batch=<run time>.parquet`, the table rebuilt from all of them. The clean step adds
these lists to NSE's for the insider filings' promoter-group link (`promoter_group_id` = `group:<ISIN>`).

## BSE insider and deals history (archive columns)

`scripts/bse_history_backfill.py` writes BSE rows into `archive/canonical/bse/{insider_trading|bulk_deals|block_deals}/`
with `source` = `bse_insider_csv` or `bse_deals_history` (not part of the row id). Insider rows carry, beyond the
nightly fields, `transaction_date_to`, `intimation_date`, `pct_before`, `pct_after`, `security_type_prior`,
`security_type_post`, `buy_units`, `sell_units`, `derivative_specification`, `trade_exchange` (where the trade was
executed: `BSE`, `NSE` or blank). Clean insider rows from BSE's CSV therefore get the intimation date and both Reg 7(2)
deadline checks; rows from the nightly page capture still don't.

## BSE day reconciliation (`clean/reports/announcements_bse/reconciliation/`)

BSE states its own count of filings for a day. `{day}.json` is written by every full fetch of the day: `bse_count`,
`fetched_unique`, `rows_without_id` (rows BSE sends without a NEWSID, which the archive cannot key; `without_id` lists
up to 50 of them), `pages`, `retries` (repeat fetches after a short answer), `short`, `checked_at_utc`,
`workflow_run_id`. `check/{day}.json` is written by `scripts/bse_reconcile.py`: `bse_count` against `archived` with a
`status` of `ok`, `one_short` (usually one row without an ID), `short`, `over` or `not_checked`. NSE gives no count: its
windows are fetched twice (whole, then in two halves) and the report names any difference.

## Filing text cache (`archive/filing_text/{nse|bse}/year=YYYY/month=MM/day=DD.parquet`)

One file per exchange and broadcast day, one row per announcement file (`event_id` of `archive/announcements/`; the
NSE XBRL-feed rows `nse:xbrl:*` are left out). Written by `scripts/filing_text_extract.py`, no model. The text is what
the reader receives from `announcement_sample.text_of` (PDF text with `pdftotext -layout`, a ZIP's PDFs under
`=== file: name ===` lines, XBRL facts where the attachment is XBRL) without the model length cut. Raw: cleaning
for a model comes later. We keep no PDFs.

| column | meaning |
|---|---|
| `event_id`, `exchange`, `broadcast_date`, `file_url` | the announcement and its file link |
| `status` | `ok`, `no_text` (no text layer, scanned?) or `failed` |
| `tries`, `reason` | attempts so far (a missing file, HTTP 404 or 410, counts as final); the error of a failure |
| `file_bytes`, `file_sha256` | size and SHA-256 of the downloaded file |
| `extractor`, `extracted_at` | version of the extraction and when it ran (UTC) |
| `pages`, `chars`, `notes` | pages (form feeds) and characters of the text; the extraction's notes |
| `text` | the extracted text |

## Market flows (`clean/current/market_flows.parquet`, from 19 Nov 2026)

What foreign portfolio investors, domestic institutions and mutual funds bought and sold across the market, for a
context line (`streamlit_app/screens/market_flows.py: flows_line`). `scripts/market_flows.py`, parsers in
`insiders_clean/market_flows.py`. Official sources only (the exchange, the depository, the regulator; NSDL and SEBI
asked for by the owner, 19 Nov 2026), each fetched and read on 19 Nov 2026 (fixtures in `tests/fixtures/market_flows/`).

| Source (`source`) | Where | Segments | History | Lag |
|---|---|---|---|---|
| `nse` | `www.nseindia.in/api/fiidiiTradeReact` (NSE, BSE and MSEI) and `/api/fiidiiTradeNse` (NSE alone); the page `/reports/fii-dii` | `cash_nse_bse_msei`, `cash_nse`; categories `fpi` (NSE's "FII/FPI"), `dii` | **None**: the latest day only, date parameters ignored. Rows exist from the first nightly run | Same evening (T) |
| `nsdl` | `fpi.nsdl.co.in/web/Reports/Archive.aspx` (form post, one month to the date asked) | per asset class (`equity`, `debt_general`, `debt_vrr`, `debt_far`, `hybrid`, `mutual_funds`, `aif`, their sub-total) and route (`{asset}_exchange`, `{asset}_primary`, `mutual_funds_{equity,debt,hybrid,solution_oriented,other}_schemes`), `total`; category `fpi` | Years (read from Oct 2025 on 19 Nov 2026: 273 reporting days, 01 Oct 2025 - 18 Nov 2026) | Reporting date T+1 (custodians' reports of the previous trading day(s)) |
| `sebi` | `sebi.gov.in/sebiweb/other/OtherAction.do?doMfdTrendsSearch=yes` (form post `date=DD-MM-YYYY`, one month to the date) | `equity`, `debt`; category `mf` | Read from 01 Oct 2025 (270 dates). A day with no trades reported (a holiday, or not reported) is printed as zeros: the row is kept with its figures **blank** | Varies: on 19 Nov 2026 the newest day was 04 Nov (15 days); on 24 Dec 2026 the newest with figures was 17 Dec (7 days) |

| Column | Meaning |
|---|---|
| `date` | NSE and SEBI: the trading date. NSDL: the **reporting** date (`date_basis`) |
| `source`, `segment`, `category` | As above |
| `buy_cr`, `sell_cr`, `net_cr` | Gross purchases, gross sales and net in Rs crore, as printed (NSDL and SEBI print negatives in brackets). A row whose buy less sell is not its net (more than Rs 0.02 Cr) is dropped and noted. Blank on a SEBI row with under Rs 1 Cr bought plus sold (24 Dec 2026): no trades reported, not a net of zero; named in the report (`no_trades_reported`); the archive keeps the printed zeros |
| `provisional` | True for NSE (the exchanges compile it from trading members' client categories on T day); False for NSDL and SEBI (custodians' reports) |
| `date_basis` | `trade` or `reported` |

Checks: each NSDL month's equity days against NSDL's own "Total for {month}" and each SEBI month against its Total
(within Rs 1 Cr); a month that does not add up is named `short` in the report. Not kept: NSDL's net in USD and RBI
rate, NSDL's and SEBI's derivative tables, NSDL's DII pages (`DIIGenerateReport.aspx`, not read yet).

### fpi_sector_flows — NSDL fortnightly sector-wise FPI investment (`clean/current/fpi_sector_flows.parquet`)

From `fpi.nsdl.co.in/web/StaticReports/Fortnightly_Sector_wise_FII_Investment_Data/FIIInvestSector_*.html` (listed
on `FPI_Fortnightly_Selection.aspx` from 2012; file names are not regular, so the list is read, not guessed). One row
per fortnight (15th and month-end) and BSE sector (24 and `Grand Total`), from 15 Oct 2025. Published a few days
after the fortnight; the nightly reads the newest two not stored.

| Column | Meaning |
|---|---|
| `fortnight_end`, `period_start` | The fortnight the net investment is for |
| `sector` | NSDL's sector (BSE's industry classification; `Sovereign`, `Others`, `Grand Total`) |
| `net_equity_cr`, `net_total_cr`, `net_equity_usd_mn`, `net_total_usd_mn` | Net FPI investment in the fortnight: equity, and all segments (debt, hybrid, mutual funds, AIF); whole crores / USD mn as printed |
| `auc_equity_cr`, `auc_total_cr` | Assets under custody at the fortnight end |
| `prev_net_equity_cr`, `prev_period_start`, `prev_period_end` | The previous fortnight's equity net as restated in this report |

A report whose sectors do not add to its Grand Total (more than Rs 24 Cr, the rounding of 24 rows) is not kept.
Archive: `archive/market_flows/{nse|nsdl|sebi|nsdl_sector}/year=YYYY.parquet` (the columns above and `fetched_at`; a
later fetch of a key replaces it). Raw: `raw_v2/nse/fiidii_{all|nse}/`, `raw_v2/nsdl/{fpi_daily|fpi_sector_list|fpi_sectors}/`,
`raw_v2/sebi/mf_trends/`. Report: `clean/reports/market_flows/{date}.json`.

## Fund month-end portfolios (`archive/mf_holdings/month=YYYY-MM/{house}.parquet` and `clean/current/mf_*.parquet`)

`scripts/mf_portfolios.py` (houses in `collectors/mf_portfolios/houses.py`, parser `insiders_clean/mf_holdings.py`).
Two kinds of house, kept in the same tables and told apart by `kind` (holdings) and `house_kind` (changes, per stock):

- `mf`: mutual fund houses (SEBI; AMFI's Portfolio Disclosure list), the SEBI-format workbook, value in Rs lakh.
- `pension` (from 19 Nov 2026; keys `nps_...`): NPS pension fund managers (PFRDA; NPS Trust's list at
  `npstrust.org.in/scheme-portfolio`), the PFRDA form (a sheet or file per scheme: E, C, G in Tier I and II, central
  and state government, corporate CG, NPS Lite, APY, Vatsalya ...; Particulars, ISIN No., Quantity or No of Units,
  Market Value **in rupees**, converted to lakh on reading). Collected: SBI, LIC, ICICI, Aditya Birla Sun Life, Axis;
  HDFC and DSP from 28 Dec 2026 (every month from October 2025). Not collected (28 Dec 2026, reasons in `houses.py`): UTI and Kotak (browser checks), Tata (its list never loads).
  Max Life is no longer on NPS Trust's list of ten. PFRDA's rules keep NPS equity to large
  listed companies and the schemes largely follow the index, so a pension fund "adding" is pension money flowing in,
  not a stock pick; NPS scheme names match none of the index-fund words, so all their shares count as active.

| Table | Columns |
|---|---|
| `mf_holdings` (one row per house, month, ISIN; equity shares only) | `amc` (house key), `month`, `isin`, `name`, `shares`, `active_shares` (held outside index funds and ETFs), `value_lakh`, `schemes`, `active_schemes`, `kind` (`mf` / `pension`; an archive month written before the column existed reads as `mf`), `shares_gross` / `active_gross` (the shares themselves: no future, long or short, is in them), `hedged` (futures taken off), `hedged_arb` (the part held by arbitrage schemes, wholly hedged), `carried` (shares of a scheme with no file that month, from its last file; 0 elsewhere) |
| `mf_changes` (house, month, ISIN; houses present in both months) | the above plus `shares_before`, `active_before` (after any split or bonus `factor`), `change`, `active_change`, `kind` (`new` / `added` / `cut` / `exit` / `held` / `passive`), `isin_before` (an ISIN change bridged), `price_before` (what the house valued a share at the month before, on this month's share count), `house_kind` (`mf` / `pension`) |
| `mf_stock_month` (month, `house_kind`, ISIN: mutual funds and pension funds never summed together) | `houses_adding`, `houses_cutting`, `houses_new`, `houses_exit`, `active_net`, `all_net`, `active_shares`, `active_before`, `price` (filed value over shares; when no house holds it any more, the month before's, on this month's share count), `price_basis` (`month-end` / `month before` / blank: no price, so the rupees are unknown, not nought), `active_net_cr`, `houses_holding`, `month`, `house_kind`, `total_shares` (the company's shares on the month-end's basis: its last filing at or before the month-end with any split or bonus since applied; what "% of the company" divides by), `total_shares_quarter`, `total_shares_factor`; every scheme, index funds and ETFs too (the site's default since 13 Dec 2026): `all_houses_adding`, `all_houses_cutting`, `all_houses_new`, `all_houses_exit`, `all_houses_holding`, `all_net_cr` (`all_net` at `price`); `filed_net_cr` (change in the shares as filed, at `price`: what was traded, SEBI's basis), `placed_cr` (shares given to mutual funds in QIPs allotted that month, from `qip_allottees`, at `price`: bought from the company, so not in SEBI's exchange trades; 0 for pension funds), `new_issue` (no house held it a month before and it first traded that month: allotted in an offer, not bought in the market) |
| `mf_coverage` (quarter-end months) | `month`, `houses`, `companies`, `median_ratio`, `weighted_ratio`: mutual fund houses only, against the mutual-fund shares companies filed |
| `mf_unread` (one row per company; written by the fund portfolio run, `mf_holdings.unread_by_stock`, 13-14 Dec 2026; worked out on the page on 13 Dec, but the site's copy of `mf_changes` is cut to today's ISINs, so a company split since read 0% seen) | From `mf_changes` (mutual fund houses, `shares_gross`: the register counts hedged shares as held), `shareholding` (`mf_shares`, `total_shares`) and `public_holders` (type `mf`), NSE and BSE-only filings together. At each stock's newest quarter end that is also a month compared: `filed`, `ours`, `seen` (ours / filed), `unread` (filed - ours, not below 0), `unread_pct` (of `total_shares`), `houses` (compared that month), `flag` (`mostly unread`: seen under 50% and unread 0.5%+ of the company; `over filed`: ours over 110% of filed), `named` (an unread house the filing names over 1%, matched by a fixed word per house, `UNREAD_HOUSES`: KOTAK, NAVI, UNION, ANGEL ONE from 28 Dec 2026), `gap_houses` / `gap_shares` (a house we read with no month-end stored at that quarter end, holding the stock at its nearest month-ends on both sides, and the smaller of the two holdings; flag `house month missing` when with it we would see 50% or more: our gap, not an unread house. Ecos Mobility and Rashi Peripherals, 14 Dec 2026: Bandhan's Feb-Sep 2026 not stored). A house we read but did not compare that month also falls in `unread`; `houses` says how many were. A company whose ISIN changed (a split or bonus) is one company on both sides: linked by `mf_changes.isin_before` and by one NSE symbol in `securities` (14 Dec 2026: JSW Dulux and S. P. Apparels had read 0% seen, the filing kept under the new ISIN and the September month-end on the old) |
| `mf_scheme_changes` (house, scheme, month, ISIN; houses read scheme by scheme at both month-ends) | `amc`, `month`, `scheme_key` (the scheme's name without the house's name, plan and option words: one scheme across months and AMFI's list), `scheme` (as filed), `isin`, `isin_before`, `name`, `passive` (`PASSIVE` on the scheme name), `scheme_seen` (`both` / `end_only` / `start_only`: in the house's file at one month-end only), `factor`, `shares_start` (split or bonus applied), `shares_end`, `change`, `value_lakh` (end), `status` (`new` / `added` / `cut` / `exit` / `held`), `house_kind`, `change_cr` (at the `mf_stock_month` price). Summed over schemes it is `mf_changes` (checked each run, `not_adding_up` in the run report) |
| `mf_scheme_month` (month, house, scheme) | `scheme`, `passive`, `scheme_seen`, `net_cr`, `bought_cr`, `sold_cr`, `adding`, `cutting`, `new`, `exits`, `holdings`, `unvalued` |
| `mf_scheme_moves` (the site's cut) | `month`, `amc`, `house_kind`, `scheme_key`, `isin`, `shares_start`, `shares_end`, `change_cr`, `scheme_seen`: active schemes, rows that moved, last 12 months |
| `mf_scheme_coverage` (house-month) | `schemes_read` (every scheme in the file), `equity_schemes_read`, `active_equity_read` (equity, not index funds or ETFs; hybrids in), `amfi_date`, `amfi_equity` (AMFI's open-ended equity schemes for the house on its NAV report for the month-end's last working day; blank when not read or the house is not on it), `amfi_matched` (by `scheme_key`), `amfi_not_matched`, `flag` (`fewer schemes read`: under 80% of AMFI's count; `not read scheme by scheme`: archived before the scheme archive and not yet backfilled) |
| `mf_entries_exits` (month, house, company; mutual fund houses, active schemes, last 6 month-ends; `mf_holdings.entries_exits`, 28 Dec 2026; rules below) | `month`, `amc`, `isin`, `name`, `side` (`in` / `out`), `kind` (`new` / `exit` / `cut`), `left_out` (blank: listed; else why not), `shares_before` (an exit's peak month-end holding, on today's share basis), `shares_prev` (the month before), `shares_now`, `peak_month`, `cut_pct`, `value_cr` (shares taken, or sold in the month itself, at the month's price), `pct_of_company` (the same shares), `schemes` (names, `; ` between), `n_schemes`, `listed_new`, `placed`, `offer` (`buyback` / `open offer` / `delisting offer`), `index_held` (its index funds had it), `new_scheme` (held only by schemes first read this month), `house_from` (the house's first month), `house_gaps` (its months missing since), `data_from`, `houses_compared`, `houses_left` (house keys not compared) |

Scheme archives: `archive/mf_schemes/month=YYYY-MM/{house}.parquet` (scheme x ISIN), `archive/mf_scheme_list/...` (every
scheme read), `archive/amfi_schemes/month=YYYY-MM.parquet` (AMFI's list; raw in `raw_v2/amfi/nav_history/`). House-months
archived before 19 Nov 2026 are added by `--schemes` (workflow input `schemes`): from raw where stored, else fetched again,
written only when they add up to the archived house rows.

### A house's first buy of a company, and its exits (`mf_entries_exits`, from 28 Dec 2026)

Every holding a house ever had is carried forward month by month on the latest share basis (`share_factors`, the ISIN bridge, `share_swaps`), and a
company is its issuer code (characters 4 to 7 of the ISIN), so a split with a new ISIN is one company. Shares are net of hedges.

- `in`, `new`: held now, and at no earlier month-end, filed (hedged) shares included. `out`: fewer than the month before, by net and by filed shares, and
  at most 30% (`EXIT_LEFT`) of the house's highest month-end: `exit` when none is left, else `cut`, listed only in the month it passes the line (`left_out` = `low` after that). A month whose hedges were not read makes no peak.
- A house is compared when this month and the one before are read, with 3 earlier months (`FIRST_MIN_BEFORE`), and its file is worth at least half of the
  last one's (`SHORT_FILE`). The rest are in `houses_left`.
- `left_out`: `low` (30% or less was left a month before already), `small` (this month's part under Rs 1 Cr, `FIRST_MIN_CR`), `index` (index funds, ETFs, funds of funds, arbitrage only), `hedged` (net none or few, filed shares
  still there), `back` (held before, sold, bought again), `given` (a whole-number ratio to a share of the house that stopped trading, or to the parent of
  a demerger filed in the 120 days before; swaps read from the houses are never rows; or a first list, within the carry months, of no more than a demerger gave it), `scheme unread` (every scheme holding it is first read this
  month and AMFI listed them before the last month-end), `scheme gone` (what is missing was in schemes no longer in the house's file), `stopped` (no trade
  on NSE or BSE since the month-end: merged or delisted), `joined` (shares joined together: the price up 1.8 times in a month and fewer shares, see below; until 29 Dec 2026 the price alone, which left out real selling).
- Labels, listed all the same: `listed_new` (first traded that month, or not yet), `placed` (mutual funds named in a placement of the month: `placed_cr`; the
  house is not matched), `offer` (a tender buyback, open offer or delisting offer closed; what the house gave to it is not filed by house).

### Shares hedged with stock futures (`archive/mf_hedges/`, from 12 Dec 2026)

Arbitrage, balanced advantage, equity savings and multi asset schemes hold a share and sell its future at once: the
share is in the equity table but the scheme has no exposure to it. `insiders_clean/mf_holdings.hedges` reads each file's
stock futures and joins them to the scheme's equity line by name (`name_key`: dates, month-years, `$$`, future words and
ltd/limited dropped; failing that, the one equity line of the scheme whose key starts the same and is 85% alike, for
misspellings such as Sundaram's 'Divis Labarotories'). How each house files them (November 2026 files):

| House | Where the futures are | Read |
|---|---|---|
| ICICI, Axis, DSP, Invesco, PPFAS, Bandhan, Motilal, Sundaram, Canara | lines in the scheme sheet with no ISIN, the future named in the line or its section, signed quantity | yes |
| SBI, Nippon | the same, with a `Short` / `Long` cell giving the sign (Nippon's quantity is unsigned) | yes |
| HDFC, Mirae | the derivative disclosure table ('Hedging positions through futures'): HDFC's Long / (Short) column, Mirae's Quantity column signed by Long / Short | yes |
| UTI, Tata | equity lines carrying the underlying ISIN and a negative quantity (Tata marks them `^`): already netted in the equity rows (Tata Arbitrage November: ITC 5,584,075 held, 5,584,075 short, 0) | nothing to do (`futures_in_equity_rows`) |
| ABSL from April 2026 | disclosure table on each scheme's sheet: price and % to Net Assets, no quantity | quantity = % x net assets / price (net assets from the scheme's own equity lines, which must agree to 1 in 10,000); a line that is not a whole number of shares is left out |
| ABSL to March 2026 | future lines named by NSE ticker (`M&M_(27/01/2026)`) | matched by ticker through the securities table |
| Franklin, HSBC | disclosure table with prices and margin, no quantity | not netted unless the table also gives % to Net Assets (read as ABSL's): no quantity is made up |

Index futures, options, currency and commodity futures, swaps and the disclosure's price or margin lines are not stock
futures (`NOT_STOCK_FUTURE`). `archive/mf_hedges/month=YYYY-MM/{house}.parquet`: `amc`, `month`, `scheme`, `scheme_key`,
`passive`, `isin` (blank when the future matched no equity line), `name`, `future`, `futures_qty`, `scheme_shares`,
`hedged_shares` (a short's size, at most the scheme's shares; 0 for a long or no match), `source` (`sheet` / `disclosure`).
Months archived before are added from raw by `--hedges` (workflow input `hedges`); nothing is downloaded.

In `mf_holdings` (and the scheme rows), `shares` and `active_shares` are net of `hedged_shares` (never below 0);
`shares_gross` and `active_gross` keep the shares filed and `hedged` the sum taken off. Price (`value_lakh` over shares)
and coverage use the filed shares.
A house is netted only when every month archived for it has been read for futures (a file in `archive/mf_hedges/`,
empty when it had none): netted in some months and not others, its hedged shares would read as bought or sold between
them. Until then it stays as filed in every month; the rebuild report names the months not read
(`hedges.not_netted_months_unread`).

**Futures filed with the company's own ISIN (29 Dec 2026).** Kotak, UTI and Tata in every month, and Quant from September 2026,
put the company's ISIN on their futures, so a long future read as shares bought (Quant: Rs 6,277 Cr in September). They are told by the
derivatives heading above them, by a quantity below zero, and at Tata by the mark (`^`) that all its lines below zero carry; never by the
mark alone (Invesco, Franklin and DSP put it on shares) or the word "future" (Himachal Futuristic). They are left out of `shares_gross`, a
short one is a hedge, a long one adds nothing. UTI to October 2026 and Tata from January to October 2026 were archived net of futures and
their files are not stored: both houses are compared net in every month, long futures still inside, until those months are fetched again.

**No trade, so neither bought nor sold (29 Dec 2026).** A share that had not traded by the month-end (handed out in a demerger) is held alike
at both ends (`not_yet_traded`; the report counts them), and in `mf_entries_exits` reads `given`. A public issue is still a purchase. A house
that lists such a share months late is carried from its holding of the old one. `joined` needs the company's filed share count to have fallen or,
before that filing, two houses or more to have lost shares by the price's own whole number.

### Every line of every file (`archive/mf_lines/` and `archive/mf_sheets_skipped/`, from 21 Nov 2026)

Owner, 21 Nov 2026: nothing may exist only in raw. The equity tables above keep equity shares only (an INE ISIN with
security code 01 and a quantity) and sum a stock's lines per scheme; these two archives keep the rest. Written by
`scripts/mf_portfolios.py` for every file it reads (nightly and when `--schemes` downloads again), parsed by
`insiders_clean/mf_holdings.parse_workbook_lines` in the same pass as `parse_workbook` (whose rows, and so every
equity table, are unchanged: `tests/test_mf_lines.py` compares them byte for byte with the parser before). Both are
merged by the file's sha256: a file read again replaces its own rows, another file for the same month (a new version
at a new address) keeps its own. Past months: `--lines` (workflow input `lines`) reads every raw file already stored
(`raw_v2/amc/{house}/portfolio_month/`, HTTP 200, each distinct file once) that is in neither archive yet; nothing is
downloaded. The raw coverage audit (`scripts/raw_coverage.py`, source `amc`) looks every line up here.

`archive/mf_lines/month=YYYY-MM/{house}.parquet`, one row per filled row of every sheet read (blank rows are not lines):

| Column | Meaning |
|---|---|
| `amc`, `month` | House key, month-end (the fetch record's `covers.month`) |
| `file` | The file's name in its address; `blob_sha256` the sha256 of its bytes (the raw blob `raw_v2/amc/{house}/portfolio_month/blobs/{sha[:2]}/{sha}.*`) |
| `workbook` | The workbook's name inside a zip; blank for a plain workbook |
| `sheet`, `row` | Sheet name and row number as read (1 = the first row the reader gives). (`blob_sha256`, `workbook`, `sheet`, `row`) is the key |
| `row_type` | `title` (above the header row), `header` (the ISIN / Quantity row, also when a block repeats it), `scheme_title` (a 'SCHEME: name' row opening a scheme's block, UTI), `heading` (text only: a section heading or sub-heading), `holding` (a valid ISIN), `value` (no ISIN but a quantity, value or % filled: TREPS, net receivables, cash, a future), `total` ('Total', 'Sub Total', 'Grand Total'), `note` (text over 120 characters) |
| `scheme` | The scheme the line is under, as `parse_workbook` names it |
| `isin` | As filed when it is a valid ISIN, else blank |
| `name` | The name column's cell (on `title` and `header` rows whatever sits in that column) |
| `line_kind` | `equity`, `debt`, `money market`, `cash`, `derivative` or `other`, from what the workbook says (`mf_holdings.KIND_WORDS`): the section heading above the line ('EQUITY & EQUITY RELATED', 'Debt Instruments', 'Money Market Instruments', 'Derivatives'; 'Others', 'Units of REITs', 'Gold', 'Fixed Deposits' open an `other` section; '(a) Listed / awaiting listing', 'Unlisted' keep the section); for a line with no ISIN its own words first (TREPS: money market; Net Receivables / (Payables): cash); for a holding under no heading the ISIN's equity code, else its own name, industry or rating cell ('GOVERNMENT SECURITIES': debt). Nothing matched: `other`, never guessed. On `title` / `header` rows always `other` |
| `kind_from` | `heading`, `isin`, `name` or `none`: which of those gave `line_kind` |
| `section` | The heading text the line is under, as filed (blank before the first heading) |
| `quantity`, `value_lakh`, `pct_aum` | As `parse_workbook` reads them (`value_lakh` always Rs lakh: the NPS form's rupees divided by 1e5; `pct_aum` as filed, a fraction or a percent) |
| `rating`, `industry` | The cells of the header's 'Rating' and 'Industry' columns, as filed; one column 'Rating / Industry' fills both |
| `in_equity_tables` | True when the line is one the equity tables read (a `holding` with an equity ISIN and a quantity) |
| `cells` | Every cell of the row as text, a JSON list in column order (dates ISO, empty cells null, trailing empties dropped): nothing on the row is lost |

`archive/mf_sheets_skipped/month=YYYY-MM/{house}.parquet`, one row per sheet not read (no row is made up from it):
`amc`, `month`, `file`, `blob_sha256`, `workbook`, `sheet`, `reason` (`no ISIN and Quantity header`: an index sheet,
notes, a disclaimer; with `sheet` blank, `file not read (...)`: an answer that is not a workbook we can read;
`lines not read (...)`: the line reader failed on a sheet or file whose equity rows were still read as before, so a
failure here never changes the equity tables),
`rows` (rows the reader gave), `filled_rows`. The rows of a skipped sheet are only in raw; the audit counts them as
dropped with that reason.

## Industry classification (`clean/current/industry.parquet`, from 19 Nov 2026)

The official four-level classification (macro-economic sector > sector > industry > basic industry), one row per
ISIN, so pages can filter by industry. `scripts/industry.py`, parsers in `insiders_clean/industry.py`, workflow
`.github/workflows/industry.yml` (nightly 08:13 IST, at most 400 symbols per exchange; Run workflow with `full`
ticked for every due symbol; BSE is asked 4 at a time, `INDUSTRY_BSE_WORKERS`, the first refusal stops all). On
21 Nov 2026: 4,835 companies with four levels, 867 NSE-only companies on the VR export's two, 40 with no row. Raw answers in `raw_v2/nse/quote_equity/`, `raw_v2/bse/comheadernew/`,
`raw_v2/bse/scrip_list/`; the latest answer per symbol in `archive/industry/{nse,bse}.parquet` (with `status`:
`ok`, `no_industry`, `not_found`, `error`, and `fetched_at`). An answer is fetched again after 30 days (`ok`) or 7
(anything else); a symbol never fetched comes first. While it runs, the fetch stores its raw answers and a
checkpoint of its answers so far, `staging/industry/{run}/{nse,bse}.parquet`, every 200 answers or 10 minutes (no
lock: raw is write-once, the key is the run's own); the next fetch skips what any checkpoint or the archive holds, and
the build merges every checkpoint into the archive (deleting checkpoints older than two days). With neither an archive
nor a checkpoint, both re-read the answers already in `raw_v2/` (19 and 20 Nov 2026: two full runs were cancelled
during their end-of-run flush and the table fell back to the VR export alone). `build_only` rebuilds without asking
an exchange.

| Source (`source`) | Where | Levels |
|---|---|---|
| `nse` | (28 Dec 2026) The address NSE's quote page asks now, `www.nseindia.in/api/NextApi/apiClient/GetQuoteApi`: `functionName=getMetaData&symbol=SYM` for the share's series, then `functionName=getSymbolData&marketType=N&series=SM&symbol=SYM` (a wrong series is a 404), block `equityResponse[0].secInfo`. The old `/api/quote-equity` answers 403. GitHub's runners are refused at both (probe of 28 Dec), a cloud session is answered: `scripts/nse_industry_list.py` reads the companies with no full industry into `reference_data/nse_industry.csv` (one row each, `read_on`), and the build lays them into `archive/industry/nse.parquet`, where a later answer wins | `macro`, `sector`, `industryInfo`, `basicIndustry` |
| `bse` | `api.bseindia.com/BseIndiaAPI/api/ComHeadernew/w?quotetype=EQ&scripcode=CODE&seriesid=` (the quote page header), for BSE's active equity scrips (`ListofScripData/w`, 4,849 with an INE ISIN), those NSE cannot cover first, then the rest (so every company has BSE's words while NSE refuses). Plain requests answer from GitHub's runners. Fetched 19 Nov 2026 (`tests/fixtures/industry/`) | `Sector`, `IndustryNew`, `IGroup`, `ISubGroup`: the same scheme and words as NSE's (ABB: Industrials / Capital Goods / Electrical Equipment / Heavy Electrical Equipment on both) |
| `paresh` | (28 Dec 2026, owner's decision) `reference_data/paresh_industry.csv`, copied from the owner's Paresh repository (2,438 companies, read there from Screener's company pages 24 Nov to 24 Dec 2026), placed by NSE symbol; only where neither exchange has classified the company yet, and replaced by NSE's answer once there is one (26 of 384 checked against NSE differed) | All four, in NSE's words |
| `nse_index` | (28 Dec 2026) The member lists of NSE's index company, `www.niftyindices.com/IndexConstituent/ind_niftysmelist.csv` (532 SME companies) and `ind_niftytotalmarket_list.csv`: the sector in NSE's words; the macro sector follows from it; industry and basic industry empty. Before the VR export, whose industry stays in `vr_industry`. Kept in `archive/industry/nse_index.parquet`, raw in `raw_v2/nse/index_members/` |
| `vr_master` | The Value Research export (`reference_data/security_master_20260901.csv`), placed by NSE symbol or BSE code as in `securities`; only where neither exchange classifies the ISIN | Its own two levels, in `sector` and `industry`; `macro` and `basic_industry` empty. Its words are not the exchanges' ("Financial", not "Financial Services") |

BSE's scrip master (`ListofScripData/w` and its CSV `LitsOfScripCSVDownload/w`) answered with every industry field
empty for all 5,141 active scrips on 19 Nov 2026, so it gives the list of scrips only.

| Column | Meaning |
|---|---|
| `isin` | The company's ISIN (INE...; fund units and partly paid lines are left out). One row each |
| `nse_symbol`, `bse_code` | From `securities` where it knows the ISIN, else from the answer (or the VR export) |
| `macro`, `sector`, `industry`, `basic_industry` | The four levels as the source printed them; a level left blank is empty, never filled from another level or source |
| `source` | `nse` (wins when both exchanges classify the ISIN), `bse`, `paresh`, `nse_index` or `vr_master` |
| `as_of` | The day the answer was fetched (UTC date); for `paresh` the day that list was read, for `vr_master` the export's date (2026-09-01) |

A company no source classifies has no row; `clean/reports/industry/{date}.json` counts them
(`securities_without_class`). Site: `store.industry_of(isin)` and `store.with_industry(df)` (joins the four levels
and `industry_source` by ISIN; `prefix='ind_'` beside a table that already has `sector`, such as `securities`).

## Not yet collected

BSE-only companies have a Company page by BSE code since 14 Nov 2026 (#261: `/company?symbol=<BSE code>`, rows by ISIN).
Results filed before 15 Oct 2026's first run in the integrated format beyond the nightly window (NSE's
`corporates-financial-results` answers only for the old format; integrated filing is collected from 15 Oct 2026,
`results` above, and can be backfilled by date range). The trading window is still dated from the meeting day.
A buyback's maximum price on the open-market route, and tender buybacks run
only on BSE: neither is in NSE's structured lists.

## Prices (derived, `prices/daily/{nse|bse}/{YYYY-MM}.parquet`)

One row per exchange, date, ISIN, symbol, series, as printed in the exchange's UDiFF bhavcopy. Never adjusted. Raw files: `raw_v2/exchange_files/{nse_udiff_cm|bse_udiff_cm}/`.

| Column | Meaning |
|---|---|
| `date`, `exchange`, `isin`, `symbol`, `series`, `name`, `instrument_id` | Identity as printed that day (symbols and ISINs can change) |
| `open`, `high`, `low`, `close`, `last`, `prev_close`, `settle` | Prices in rupees, unadjusted; `prev_close` is the exchange's own previous close |
| `volume`, `value`, `trades` | Traded quantity, traded value, number of trades |

### UDiFF columns the price layer leaves out (`prices/udiff_extra/{nse|bse}/{YYYY-MM}.parquet`, from 21 Nov 2026)

One row per line of a day's UDiFF file (`insiders_clean/prices.udiff_extra`, written by `scripts/price_backfill.py`
beside the layer; days before then from raw by `scripts/raw_reparse.py udiff_nse,udiff_bse`). Not read by any page or
clean step: a table of its own because the price layer is read whole by the nightly price steps (a synthetic month of
3,000 lines a day: 37 KB on disk with zstd against the layer's 3.1 MB, but 69 MB in memory against 27 MB).

| Column | Meaning |
|---|---|
| `date`, `exchange`, `isin`, `symbol`, `series` | The price layer's key for the line |
| `line` | The line's place in the file, from 0 (with `date` and `exchange` it identifies the row) |
| `BizDt`, `Sgmt`, `FinInstrmTp`, `XpryDt`, `FininstrmActlXpryDt`, `StrkPric`, `OptnTp`, `UndrlygPric`, `OpnIntrst`, `ChngInOpnIntrst`, `SsnId`, `NewBrdLotQty`, `Rmks`, `Rsvd1`-`Rsvd4` | As printed (text), and any column a later file adds |

### PR zip members (`archive/nse_pr/{kind}/{YYYY-MM}.parquet`, from 21 Nov 2026)

Every member of NSE's PR zip, line by line (`insiders_clean/market_cap.pr_members`): the corporate-action file
(`bc_csv`), the announcements text (`an_txt`), the mcap file (`mcap_csv`, with the `Last Trade Date` parse_mcap leaves
out) and the rest (`pd_csv`, `pr_txt`, `gl_csv`, `hl_csv`, `tt_csv`, `etf_csv`, `sme_csv`, `corpbond_csv`, ...: `kind`
is the file name without digits, with its extension). Written by `scripts/price_backfill.py` (NSE_PR); older days from
raw by `scripts/raw_reparse.py nse_pr`, or fetched again with Price backfill `extras_only` where
`scripts/storage_trim.py` had deleted the zip (it now deletes a zip only once its day is here).

| Column | Meaning |
|---|---|
| `date` | The session the zip was fetched for |
| `member`, `line` | File name in the zip and line number from 0 (the header is line 0) |
| `text` | The line exactly as filed (decoded as Latin-1, `\r` kept) |
| (header fields) | For a CSV member, each field under its header name, as text (empty on line 0); `extra_fields` a JSON list of values past the header |

## Indices (derived, `indices/daily/nse/{YYYY-MM}.parquet`)

NSE's daily index closing file (`ind_close_all_DDMMYYYY.csv`), one row per index and session. `date`, `symbol` (index
name), `open`, `high`, `low`, `close`, `volume`, `turnover_cr`; from 21 Nov 2026 also `points_change`, `change_pct`
(NSE's day change), `pe`, `pb`, `div_yield` as printed (empty where NSE prints `-`, and on months written before then
until `scripts/raw_reparse.py index_close` fills them).

## Market cap (derived, `marketcap/daily/nse/{YYYY-MM}.parquet`)

NSE's daily `mcap` file from the PR zip. One row per date, symbol, series. Raw: `raw_v2/exchange_files/nse_pr_zip/`.

| Column | Meaning |
|---|---|
| `date`, `symbol`, `series`, `name`, `category` | Identity that day; category is Listed or Permitted |
| `face_value`, `issue_size` | Face value and shares in issue on that day |
| `close`, `market_cap` | Close in rupees; market cap = issue size x close (31 and 12 rows on the two sample days differ and are kept) |

## Price summary (derived, `artifacts/prices_summary_slim.parquet`)

One row per ISIN, rewritten after each nightly run by `scripts/precompute_slim.py`
(workflow "Precompute slim assets"), so the site never loads the full price table.
Prices adjusted for splits, bonuses, filed demergers and rights issues (a demerger at its ex-date close, owner directive 20 Nov 2026).

| Column | Meaning |
|---|---|
| `isin`, `symbol`, `name`, `exchange` | Latest identity; NSE preferred, BSE fills the gaps |
| `last_date`, `latest_close` | Last session with a print and its adjusted close |
| `high_52w`, `low_52w`, `pct_off_high` | Range over the 365 days to the last stored session; `pct_off_high` = close / high - 1 |
| `ret_90d`, `ret_180d` | Price change over 90 and 180 calendar days |
| `price_steps`, `share_steps` | Every step of the price line as `YYYY-MM-DD=factor;…`: what a price, or a share count, of an earlier day is multiplied by to be today's |
| `last_split_date`, `last_split_factor`, `n_splits` | Splits and bonuses applied (kind `split_bonus`; demergers are applied but not counted here) |
| `adv_20d`, `adv_sessions` | Average traded value (₹) per session over the stock's last 20 sessions with a print, NSE + BSE summed per day (`slim.average_daily_value`), and how many sessions it rests on. A decision's value over it is the "× a day's trade" column (19 Nov 2026) |
| `market_cap`, `mcap_rank`, `mcap_bucket` | NSE market cap on the last stored day; bucket by rank (1-100 Large, 101-250 Mid, 251-500 Small, rest Micro), computed by us, not AMFI's list. BSE-only names have none |

## Ten-year history (derived, `artifacts/past_*.parquet`, `artifacts/long_test.parquet`)

Written by `scripts/research_test.py` from `research/` (`insiders_clean/past.py`, `insiders_clean/longtest.py`). `line` is the first nine
characters of the ISIN, the same across splits. NSE filings and deals only, trades before 8 Oct 2025: the live tables have the rest.

| File | One row per | Columns |
|---|---|---|
| `past_moves` | person or deal client, company, public day and side, Rs 25 lakh or more | `kind` (insider, deal), `who`, `role`, `side`, `value`, `pct` (% of market cap), `price` (adjusted close that day), `after_6M`, `after_12M` (the share's own return, %), `peer_6M`, `peer_12M` (less shares that traded as much) |
| `past_years` | company, trade year, owners or not | `bought`, `sold` (Rs, open market) |
| `past_prices` | company and month | `close`, adjusted to the build's last session; the page rescales it when the share has split since |
| `long_test` | signal, part (all, early, late, each year) and horizon | `cases`, `companies`, `mean`, `low`, `high`, `median`, `beat`, `mean_same_move`, `stopped`, `mean_if_stopped_lost_all`, `verdict` |

## Company snapshot (derived, `artifacts/company_snapshot.parquet`)

One row per company of the study universe (Rs 100 Cr and up), rewritten after each nightly run by `scripts/precompute_slim.py`
(`insiders_clean/snapshot.py`), so a page joins one small table instead of the price summary, the shareholding table and the
insider table on every rerun. Read by `store.snapshot()`. A figure the data lacks is blank, never filled.

| Column | Meaning |
|---|---|
| `isin`, `symbol`, `company` | Identity; `company` is the security master's display name, else the price file's name |
| `price_date`, `latest_close`, `high_52w`, `low_52w`, `pct_off_high`, `ret_90d` | From the price summary (adjusted for splits, bonuses, filed demergers and rights issues) |
| `range_pos` | Where the close sits in the 52-week range: 0 at the low, 100 at the high; blank for a flat range |
| `market_cap`, `mcap_bucket` | NSE's market cap on the last stored day and the size bucket by rank (as the price summary) |
| `promoter`, `pledge`, `mf`, `fpi`, `insurance`, `aif`, `retail` | The latest filed value of each, in % (promoter holding, pledge as % of promoter shares, and the share of the company held by mutual funds, foreign portfolio investors, insurers, AIFs, retail), from NSE's shareholding table plus BSE-only companies |
| `*_quarter` | The quarter end each value is from (a newer filing without that figure leaves the older one, and says so here) |
| `*_change_pts` | The change in points from the quarter before; blank when the two quarters are more than 120 days apart |
| `insider_buy_90d`, `insider_sell_90d`, `insider_net_90d` | Open-market buying and selling by decision-makers (promoter, promoter group, director, KMP; never designated persons) made public in the last 90 days to the data's as-of day, in rupees; token buys are not buying; zero when none |
| `promoter_buy_90d`, `promoter_sell_90d` | The promoter group's part of those |
| `last_insider_buy`, `last_insider_sell` | The latest day such a buy or sale was made public (any time, not only the last 90 days) |

## Adjustment factors (computed, not stored yet)

`insiders_clean/adjust.py` derives `factor = prev_close / previous close` per exchange and ISIN from the price table
(NSE side-window series `BL` and `T0` left out), then classifies each session:

| `kind` | Applied | When |
|---|---|---|
| `split_bonus` | Yes | A filed bonus or split, or (nothing filed) a reset over 5% matching a clean ratio that the close moves with |
| `demerger` | Yes (since 20 Nov 2026, owner directive) | A filed demerger (NSE `Demerger`, BSE `Spin Off`): the exchange's base price where it reset one, else ex-date close / previous close when that move is over 5%. A filed scheme of arrangement or amalgamation only on an exchange base-price reset |
| `other_large` | No | A reset over 5% not classified above (rights, unfiled demergers, relistings, series moves, special dividends) |
| `minor` | No | 0.1% to 5% (mostly cash dividends) |
| `unknown` | No | No usable previous print (none within 10 days, or no base price), or the layer lacks the previous session (`previous_session_missing`) |
| `none` | – | No reset |

`kind_basis`: `action` (filed bonus or split, factor within 1.5% of the filed ratio), `action_price` (filed bonus or
split priced from the close: base price missing, or after a gap of up to 31 days), `ratio` (nothing filed; the
clean-ratio guess), `action_base_price` (demerger on an exchange base-price reset), `action_close` (demerger at the
ex-date close); not applied: `action_mismatch`, `action_not_split_bonus` (only a dividend, rights or buyback filed),
`ratio_price_disagrees`, `previous_session_missing`. `KIND_ADJUSTED = ('split_bonus', 'demerger')`. Adjusted price at T
uses only factors dated up to T. A BSE row takes NSE's factor only on a date NSE printed (`inherit_nse`). Rules:
`docs/CLEAN_LAYER.md`, Price adjustment.

### Investors page (read from `deals`; `insiders_clean/investors.py`, `fund_managers.py`)

Real deals only: primary legs (NSE and BSE legs are separate executions, both counted), market makers out. An investor is one `investor_group` (same investor, different spellings), never a fund family. Net = bought minus sold in rupees over 7, 30 or 90 days, with gross beside it; listed at Rs 25 Cr net or 0.25% of one company. Type comes from the name only; low-confidence types are left out of the default view and counted. `fund_managers.csv` (`pattern`, `manager`, `sub_advised`, `reason`; first match wins) maps a fund name to the manager the name itself names; a name with no line has no manager, and a sponsor's fund that names the manager inside is marked likely sub-advised.
