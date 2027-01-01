# Clean layer

The site reads clean tables, not the exchange data as collected. This page
says where they live, what each rule does, and how storage is kept small.

## Nightly order (R2 Storage Write workflow)

1. Collect and validate NSE + BSE (unchanged).
1a. `scripts/nse_surveillance.py` fetches NSE's ASM, GSM and ESM lists and `sec_list.csv` (price bands), keeps one
   snapshot a day in `archive/tradability/`, and rebuilds `clean/current/tradability.parquet` with the last three
   months of NSE bhavcopy (`continue-on-error`; also its own workflow, Tradability flags). Flags only, never a
   filter (`docs/DATA_DICTIONARY.md`).
1b. Every collector saves each response's exact bytes locally at fetch time
   (`scripts/raw_capture.py`); `scripts/raw_flush.py` then stores them in the
   write-once `raw_v2/` layer (see "Raw layer").
2. `scripts/r2_writer.py` writes `raw/` and `canonical/` for today. Intraday
   round-trip deal legs are flagged (`intraday_round_trip`), no longer dropped.
3. `scripts/update_calendar.py` extends the NSE trading calendar.
4. `scripts/clean_writer.py` merges today's canonical files into the archive
   and rebuilds the clean tables from the whole archive. It also reads (never
   writes) the price layer `prices/daily/` for the insider price check, and
   NSE's daily market cap `marketcap/daily/nse/` for % of market cap at the
   trade date.

   and rebuilds the clean tables from the whole archive. Insider trades then
   get the results date and trading-window columns from the NSE events
   collector's `clean/current/meetings.parquet` plus the BSE meetings NSE has not
   got (`clean/current/bse_meetings.parquet`, written earlier in the same run;
   `insiders_clean/trading_window.py`; a failure there is a note in the report,
   never a missing table).

Steps 3 and 4 are `continue-on-error`: they can never fail the collection.

## R2 layout

| Key | What | Kept |
|---|---|---|
| `archive/canonical/{exchange}/{category}/year=YYYY/quarter=Q.parquet` | Every collected record once, with `first_seen` / `last_seen`, partitioned by the record's own date; past quarters are written once, then only read | Forever |
| `archive/canonical/{exchange}/{category}/_state.json` | Last run merged, record count, partitions written that night | Rewritten nightly |
| `clean/current/insider_trades.parquet` | One row per filing, cleaned, full history | Rewritten nightly |
| `clean/current/deals.parquet` | One row per client, security, day, side | Rewritten nightly |
| `clean/current/securities.parquet` | One row per security used | Rewritten nightly |
| `clean/current/tradability.parquet` | One row per ISIN: surveillance stage, T2T, SME, band, circuit days | Rewritten nightly |
| `archive/tradability/{surveillance,sec_list}/year=YYYY.parquet` | One parsed snapshot a day of NSE's surveillance lists and price bands | Forever |

| `clean/current/{preferential,rights,qip}.parquet`, `preferential_allottees`, `preferential_lockins`, `qip_allottees` | Further issues (`insiders_clean/issues.py`), rebuilt by `clean_writer.py` from the snapshots and the issues archive | Rewritten nightly |
| `archive/nse_events/issues/year=YYYY.parquet` | Every further-issue filing NSE posted in a date window (NSE events job), with NSE's row and the parsed XBRL | Forever |
| `archive/nse_events/promoter_group/batch={run time}.parquet` | Promoter-group members parsed in one NSE events run; a new file per run, never rewritten | Forever |
| `clean/current/promoter_group.parquet` | One row per company, quarter and promoter-group member, rebuilt from the batches | Rewritten daily |
| `archive/nse_events/public_holders/batch={run time}.parquet` | Public shareholders over 1% parsed in one NSE events run (every XBRL downloaded, or every kept raw XBRL on `--reparse-raw`); a new file per run, never rewritten | Forever |
| `clean/current/public_holders.parquet` | One row per company, quarter and public shareholder named over 1%, rebuilt from the batches | Rewritten daily |
| `clean/reports/{date}.json` | What each rule removed, flagged or couldn't place | Forever (small) |
| `clean/latest.json` | Pointer to the last complete run, written last | Rewritten nightly |
| `archive/_backfill/nse_{dataset}.json` | Backfill progress: chunks done, with row counts | Forever (small) |
| `clean/reports/backfill/{date}_{dataset}.json` | One backfill run: chunks, rows fetched / added, where it stopped | Forever (small) |
| `reference/nse_calendar.json` | Trading sessions, special sessions, holiday lists by year | Forever |
| `reference/security_lists/{date}/` | NSE equity lists as fetched | 30 days |
| `raw/…/{date}/`, `canonical/…/{date}/` | Dated 90-day snapshots from the writer | 14 days once archived |

## Storage

Each nightly snapshot repeats the full 90-day window, so one filing is
stored up to ~60 times. The archive stores it once. `R2 Retention (weekly)`
deletes dated snapshots older than 14 days that the archive has absorbed.
It is a **dry run** until the repository variable `R2_RETENTION_DELETE` is
set to `1`. It never touches a dataset that has no archive (the rights and
preferential snapshots in `canonical/` are not archived; the window filings
in `archive/nse_events/issues/` are), and it keeps market-cap history,
manifests, the calendar and everything under `archive/` and `clean/`.

`Storage trim` (`storage-trim.yml`, `scripts/storage_trim.py`; owner, 15 Nov 2026: "bring it to 1 GB or less") runs
every Sunday with `--delete` and the steps `filing_text` (every filing-text day file but today's: derived text in `archive/`),
`compress` (gzip of plain raw text, checked byte for byte) and `report` (fails above 5 GB). Matched to the raw retention
decision of 21 Nov 2026 (nothing in `raw_v2/` deleted by age): `price_zips` (NSE PR zip blobs older than 30 days) left the
schedule on 21 Nov (#323) and `results_xbrl` (raw results XBRL whose facts are in the archive) on 28 Nov; both still run by hand
and return to the schedule only for a dataset the Raw coverage audit finds fully captured (`docs/TODO.md`, item 1). Bucket
2.29 GB on 21 Nov 2026.

Parquet is written with zstd everywhere (#307, 20 Nov 2026); older snappy files are read as they are and rewritten as
zstd on their next write. Raw `.xls` workbooks and `.txt` lists are gzipped on write too.

Nightly bulk and block deals are read from NSE's uncapped CSV export
(`scripts/nse_deals_csv.py`), not the JSON form (70 rows per call).

## Raw layer (`raw_v2/`, write-once)

`insiders_clean/raw_store.py`. The exact bytes an exchange sent, never
filtered: round trips, duplicates, amendments and unreadable dates all stay.

| Key | What |
|---|---|
| `raw_v2/{source}/{dataset}/blobs/{sha256[:2]}/{sha256}.{ext}` | Response body, byte for byte, named by its own SHA-256 (same bytes = one object) |
| `raw_v2/{source}/{dataset}/fetches/{YYYY-MM-DD}/{utc timestamp}_{sha12}.json` | One record per fetch: URL, parameters, HTTP status, content type, UTC time, size, hash, collector, git commit, covered date range |

BSE's board meetings, shareholding lists and shareholding XBRLs go to
`raw_v2/bse/{board_meetings|shareholding_filings|shareholding_xbrl}/` (the XBRLs
gzip-compressed, as NSE's), through the BSE client before parsing.

The NSE events collector stores board meetings, tender offers and daily
buyback reports here too (`raw_v2/nse/{meetings|tenders|daily_buybacks}/`; SAST Reg 29, corporate actions and the shareholding list from 13 Nov 2026: `raw_v2/nse/{sast|actions|shareholding_list}/`),
through the client's `on_response` hook before parsing; a failed raw write
fails that stream for the night.

Written with `If-None-Match: *` (never overwrites); no retention job touches
it. The NSE events job stores the further-issue lists and XBRL files there
directly (`raw_v2/nse/further_issues/`, `raw_v2/nse/further_issue_xbrl/`);
a failed raw write is counted in its report (`raw_not_stored`). Delete protection in the bucket (R2 object lock / lifecycle) is the
owner's to set; code cannot prove it. Wired into the NSE history backfill and
the nightly collectors. A failed raw write fails the backfill chunk; in the
nightly the flush step goes red.

Shareholding XBRLs (`raw_v2/nse/shareholding_xbrl/`, from the first run after
12 Oct 2026) are the one dataset stored compressed: gzip of the bytes NSE sent,
with no timestamp so the same file is one blob; `params.sha256_as_sent` in the
fetch record is the hash of the uncompressed file. Kept, no longer discarded,
because the member lists are a second parse of the same file and a parser fix
should re-read it without asking NSE again. Size: 70 KB to 1.2 MB as sent
(ASIANPAINT 1.16 MB), about 30 times smaller compressed (ASIANPAINT 35 KB), so
roughly 100 MB a quarter for ~2,400 companies. A raw write that fails never
stops the parse.

Ownership by investor type (`clean/current/shareholding.parquet`, columns
`mf_pct`, `fpi_pct`, `retail_pct`, ... in `docs/DATA_DICTIONARY.md`) is a third
parse of the same file (`collectors/nse_events/parsers.parse_shp_categories`).
Each type is the sum of the SEBI sub-categories mapped to it; nothing is filled
by difference. `categories_check` says whether every filed subtotal equals its
sub-categories and the types add up to the total; `categories_unmapped` names
any shares or category that did not map. The run report's shareholding
coverage counts `categories_status`, `categories_check`, rows with something
unmapped, latest filings with the types, and `pending_categories`. Filled two
ways: `run_daily --dataset shareholding --reparse-raw` (workflow input
`reparse_raw=1`) re-reads every XBRL kept here, checks its SHA-256, and writes
the columns on that filing's archive row, with no NSE call and `last_seen`
untouched; a filing with no raw copy (fetched before 12 Oct 2026) is fetched
again by the normal path whenever it is in the listing window (`days=400`,
`chain=1` for four quarters), and the download is kept raw like any other.

**Raw coverage audit (read-only).** Actions -> **Raw coverage audit** (`scripts/raw_coverage.py`; inputs `sources`,
`sample`, `max_blobs`) lists every `raw_v2/` source and dataset in R2 and, where the code names a parser and a table
(`SPECS` in the script), re-parses the raw answers with the collector's own parser and looks the rows up in the
archive: counts (fetch records, blobs, bytes, fetch days; raw rows, parsed rows, rows in the table, rows the parser
drops with its reasons), raw fields no table keeps, `sample` records compared raw -> parsed -> stored, and what the code
or docs say about the source still serving old data. Verdict per dataset: fully captured, gaps (with the specifics),
not checked (with the reason: bounded sample, time, no adapter) or no parser found. GET and LIST only; the report is
the job summary and the `raw-coverage` artifact. What may be deleted is decided from it (owner, 21 Nov 2026): a dataset re-parsed
from a sample is never called fully captured. Rows a parser drops count as a gap. First run, 21 Nov 2026: 83 datasets; 5 fully
captured, 45 with gaps, 31 not checked, 2 with no parser found. The owner's decision the same day: no time-based
deletion of raw, and every raw line must also reach the database (`docs/PRODUCT.md`); the work is in progress on three
branches (`docs/TODO.md`).

**Every raw line reaches the database (owner, 21 Nov 2026; branch `events-keep-all`).** The audit of 21 Nov found
exchange-event rows and fields that existed only in raw. Since then:

- *Rows the clean tables leave out are archived, flagged.* NSE actions and board meetings (`run_daily`), BSE SAST,
  actions and board meetings (`collectors/bse/events.py`) parse with `keep_all=True`: every row goes to the archive,
  the ones the clean table does not use with `kept` = false and a `drop_reason` (`docs/DATA_DICTIONARY.md`, archive
  columns). The clean step reads `archive.clean_view` (kept rows, without the archive-only columns), so the clean
  tables are what they were (tests/test_events_keep_all.py runs each collector as it is and as it was on the same
  answers and compares the clean tables whole). Reports: `fetched` still counts kept rows; `archived_not_kept` and
  `clean.archive_not_kept` count the rest by reason.
- *The 119 BSE SAST rows neither parsed nor dropped* were repeats of a disclosure inside one answer that differ in a
  field the event id leaves out (Company_Name with BSE's `-$`, the mode, a %): `parse_sast` kept the first by
  `drop_duplicates('event_id')` and lost the others without a count, and `sast_window` kept one row per event id
  across its tilings. Now each distinct repeat is stored under its own id (kept = false, `SAST_REPEAT`); a copy equal
  in every field is the same line, stored once (counted `identical_repeats`). Board-meeting rows NSE sends with no
  symbol or date (lost in the grouping) and BSE rows with no code or date are stored on their own the same way.
- *Raw fields with no column:* announcements (both exchanges) and BSE's deal history carry the row as sent
  (`raw_json`); NSE tenders the bid book (`bids_json`, archive only); NSE index closes gained five columns; the UDiFF
  columns the price layer leaves out go to `prices/udiff_extra/` and every PR zip member to `archive/nse_pr/{kind}/`
  (written by `scripts/price_backfill.py`, nightly and by hand). `archive.merge` keeps a `raw_json` / `bids_json`
  when the same row comes back without one (the nightly copy of a BSE deal). `scripts/storage_trim.py price_zips`
  deletes a PR zip only once its day is in `archive/nse_pr/`.
- *Older rows* (archived before) are read again from raw_v2 by Actions -> **Raw re-read into the archive**
  (`scripts/raw_reparse.py`; dry run by default): rows not kept are added, lossless copies filled where empty, own
  tables completed; an archived row keeps its values and dates, and a kept row found only in raw is counted
  (`kept_not_archived`), never added, so no clean table changes. PR zips older than 30 days are no longer in raw
  (`storage_trim`): Price backfill with `exchange` NSE_PR and `extras_only` fetches them again (NSE keeps the file).
  The raw coverage audit's adapters parse the same way, so a re-read dataset reads as stored.

## Product window

The product holds transactions dated on or after 8 Oct 2025: the last one
year as of 08 Oct 2026, growing daily from there
(`insiders_clean.pipeline.PRODUCT_START`; owner, 08 Oct, confirmed 09 Oct).
Anything older stays in the archive and never reaches a clean table. The clean
step removes them with counted reasons `before_product_start` and
`no_readable_transaction_date` (insider ranges use their last day). Reversible:
change the constant and rerun the clean step.

Further issues are not cut at the window: an allotment posted before it still
has lock-ins expiring inside it. The cleaning report counts them
(`posted_before_product_start`).

## Further issues (preferential, rights, QIP)

`insiders_clean/issues.py`. Stage records are linked by ISIN (one approval in
the 180 days before, else no link). From the XBRL: the filed ICDR minimum and
relevant date, every proposed allottee, the filed lock-in lines, and QIP
allottees. A link is dropped when the approval proposed fewer securities than
were allotted (`more_shares_than_approved`; seen on real filings, e.g. Kanpur
Plastipack and Lloyds Metals). Lock-in dates use the filed lines where present
and the rule (promoters 18 months, others 6, from trading approval) otherwise.
Our own ICDR estimate (90/10-session VWAP before the filed relevant date) is
computed only beside the filed figure, from `prices/daily/` for the months it
needs, and left blank across a split or bonus.

## Promoter-group link (insider filings)

The clean step reads `clean/current/promoter_group.parquet` (plus
`bse_promoter_group.parquet`, the lists of BSE-only companies) and adds
`promoter_group_id` to every insider filing whose filer is in the company's
latest promoter-group list (`insiders_clean/promoter_group.py`). Identity only:
the filer's `person_id` (`entity_key` of the name) equals a member's key, or the
name before a bracket does on either side (a HUF with its karta, a trust with
its trustees, a filer's former name). Never by similarity: "JSL Overseas Holding
LTF" stays unlinked from "JSL Overseas Holding LTD". The cleaning report's
`promoter_group_link` counts, for promoter-role and for director/KMP filings:
all, in a company with a list, linked, linked through the bracket rule, and up
to 20 unlinked promoter filers by name. Nothing is removed or held back.

Checked on real data, 12 Oct 2026: NSE PIT filings of Jan-Mar 2026 for 50
companies with promoter trades, against their Jun 2026 lists: 557 of 665
promoter-role filings link (83.8%; 22 through the bracket rule). The unlinked
are spellings that differ ("Kakatiya Industries (P) Ltd", "M/s Kewal Kiran
Finance Private Limited", initials for a middle name) and one company whose
promoters changed between the filings and the list (CRESTO: the seven Q1
buyers are not in the Jun list). None of 44 director/KMP filings there named a
group member.

## Intraday round trips (deals)

Same client, security and day with equal buy and sell size (within 1%) are
real trades without a change of ownership. Raw and archive keep them with
`intraday_round_trip` = true; the clean step excludes them (reason
`intraday_round_trip`). The archive stores that column as boolean, or as text
when old rows lack it, so read it with `insiders_clean.missing.as_flag`, never
`astype(bool)` (`'False'` is truthy). Rows dropped before 09 Oct 2026 in the
nightly-collected window are lost; the backfilled window was recovered with
`--redo` (+6,460 bulk rows).

The writer flags a round trip only inside one exchange and one feed (bulk or block) of one run. The clean layer
(`insiders_clean/deals.py`) therefore judges each client's whole day in a security again: bought and sold quantities within 1%
across both exchanges and both feeds exclude every leg of that client-security-day, counted as
`intraday_round_trip_across_exchanges`, and the legs are not named as anyone's counterparty. Added 23 Oct 2026 after a
Rs 3.96 Cr same-day buy and sell by one client (23 Jun 2026) showed on a company page. It runs after market-maker
labelling, so labelling is unchanged. An NSE leg and a BSE leg in the same direction are still two executions (audit W8).

**Unequal two-way days are netted (19 Nov 2026).** A client that bought and sold the same security on the same day in
amounts more than 1% apart is not a round trip, so both legs used to stay: the larger led Today with the client named as
its own other side (Millworks Technologies 544826, LRSD Capital Private Limited, "Sell 3.19% · other side: LRSD Capital
Private Limited", BSE bulk; SC Agrotech 526081, Pravinbhai Bharatbhai Gohil; GRP, Bellwether Capital). The holding moved
only by the difference, so `_net_two_way_days` keeps the larger side's legs at their price, scaled to the net quantity, and
removes the smaller side's legs, counted as `same_day_both_sides_netted` (`tables.deals.two_way_days_netted` client-days);
the kept leg lists the removed rows in `source_ids` and keeps the day's gross shares in `two_way_bought` / `two_way_sold`.
Same client means the same `client_id` (spelling and company-suffix variants only, `entities.py`): two names that only
look alike are never netted. Market makers keep their gross legs. Across exchanges and feeds, as the round-trip rule.

## Market cap of a company NSE does not list (23 Oct 2026)

NSE's daily market-cap file covers NSE-listed names only, so a BSE-only company's % of market cap used today's market cap.
`market_cap.from_shares` now gives a trade's BSE-only company a dated figure: shares in issue (`total_shares` of the latest
shareholding XBRL with a quarter end on or before the trade day, from `bse_shareholding` and `shareholding` of the last run)
times the BSE close of the trade day (or of the last session before it within 10 days; `prices/daily/bse/`). `market_cap_basis`
is then `shares_x_close`; with no close or no filed shares the row keeps `latest`. Only rows with no NSE symbol take this
route. Counts are in `tables.*.market_cap_basis`; the layer's read is `bse_market_cap_layer` in the cleaning report.

## Whole-site audit, 27 Dec 2026
`SITE_AUDIT` in Clean peek (`scripts/site_data_audit.py`) checks every table and writes nothing. What it found and the rule since:
- **Wrong company by symbol prefix.** NHIT, IRBINVIT, CUBEINVIT and BIRET (trusts) were read as Narayana Hrudayalaya, IRB Infrastructure,
  City Union Bank and Bilcare: about Rs 10,600 Cr of deals. A prefix match now needs the printed company name to agree, and the writer's own
  ISIN is refused under the same test. A trust we have no list for stays `unmatched`.
- **Rights entitlements** (`-RE`, `-RE1`) are not the share: `security_match = rights_entitlement`, no ISIN, flag of the same name, counted
  in `rights_entitlement_rows`. The rows stay in the table.
- **One trade on two exchanges in other words** (kind, or the spelling of the person's name): one row; report key `nse_bse_other_wording` (`same_move`: same person, day and odd share count, price within 10%). `same_figures`: name and kind both differ, or NSE gave no name, and every figure agrees (value to 1 in 10,000).
- **Pledges and stake filings sent twice**: `refiled_removed`. A stake whose percentage differs only in its rounding is the same filing.
- **Pledges whose BSE copy has another number of shares** (28 Dec 2026): `pledges_copied_with_another_quantity`. Company, person, kind, dates, value and both holdings agree; NSE's row stands.
- **A market trade over more than 31 days** is price-checked against its last month only, and held only at three times outside it (`day_range.long_spans`).
- **Promoter % on NSE's list left over from the filing before**: the filing's own shares are used when the list repeats the last figure and the shares moved over a point (`ownership.fresh_promoter_pct`, counted `promoter_pct_from_filing`).
- **Market cap**: NSE's, unless it is over 15% from BSE's and only BSE's agrees with shares x close (`market_cap_from_bse` counts them). Where neither agrees with it and the gap is not a split ratio, shares x close itself (`market_cap_from_shares`).
  An exchange counts only the shares listed on it, so a company with shares not yet listed (HMT, SEPC, CALSOFT) reads lower there than shares x close.
- **Shareholding**: a filing out of line with the ones before and after it, which agree with each other, is held (`figures_doubt`; as filed in
  `promoter_holding_pct_filed`, `total_shares_filed`; report key `passing_jumps_held`).
- **Rights issues** below the market are price-adjusted from the filed ratio and issue price (kind `rights`, basis `rights_terms`) when the
  day's move agrees. BSE's list prints no terms: a rights issue only BSE names stays as printed.
- **Actions NSE's list leaves out** come from the company's own filing (`reference_data/filed_actions.json`, each row names its document).
- **A trust's distribution** is the total it opens with, not the total plus its parts.
- **Results**: a profit whose sign the earnings per share contradict, or above the whole income without the profit before tax to explain it,
  is blanked; `quarter_profit_filed` and `figures_doubt` keep the figure and the reason. One result under two symbols counts once.
- **Stakes**: `figures_disagree` and `no_shares_moved` hold a row back; one move filed again with another start date is one row; a trade dated after its own filing takes the filing's day (`trade_date_filed`).
- **Issues**: an allotment filed twice counts once (`same_allotment_twice`); a price of 0 is worked from amount / shares or blank; a QIP floor
  under half the issue price is a face value and is blanked.

## Rules

Insider trades (`insiders_clean/insider.py`):

- **Trade type** from the mode of acquisition. Only `market` is a decision to
  buy or sell; ESOP, gift, inter-se, off-market, preferential, pledge,
  scheme, conversion, offer for sale, bonus, rights and allotment are kept
  but never counted as market trades. Unknown modes are reported.
- **Side** from the transaction type; the mode is a fallback only.
- **Revisions**, in this order: (1) a filing whose `prevAppId` names a
  filing we hold replaces it (`superseded_by_revision`); (2) a filing NSE
  lists as `Revision` (`typeOfSubmission`) without `prevAppId` replaces the
  one earlier NSE filing (other appId, broadcast before it) with rows of the
  same person, security, trade dates and kind, preferring one of the same
  side (`superseded_by_revision_marker`); two or more candidates: nothing is
  removed, counted as `revision_marker.ambiguous`; none: `no_original`. This
  catches the correction of a quantity or value, which changes the very
  fields the content match compares (audit W10). (3) The BSE copy of a
  replaced NSE row goes too (`bse_copy_of_replaced_filing`), unless it is
  also a copy of a row still kept. (4) Content: same person, security, side,
  quantity, value, dates, holdings before and after; the latest broadcast
  wins. NSE's markers (`prevAppId`, `typeOfSubmission`, `revisionRemark`)
  are captured by `nse_insider.py` since 09 Oct 2026; most re-filings are
  marked `Original`, so (4) stays.
- **Truncated names** (NSE cuts at ~30 characters) are merged within one
  security on a unique prefix match: a name cut mid-word, or cut at a word
  boundary when its raw spelling is 26-32 characters. Never when the added
  words make another legal person: an HUF, a trust, a family, a foundation,
  or a company when the shorter name is no company ("Ramesh Kumar Agarwal"
  and "Ramesh Kumar Agarwal HUF" stay two; audit W5).
- **% of market cap** = value / market cap on the trade's last day
  (`market_cap_at_trade`), from NSE's daily mcap file
  (`marketcap/daily/nse/YYYY-MM.parquet`, issue size x close, read only by
  `clean_writer.py`), matched on the NSE symbol (the filed NSE symbol where
  today's has no figure, e.g. after a rename), as of the session itself or
  the last one before it within 10 calendar days. No dated figure (BSE-only
  names without a close or filed shares; trades after the layer's last day, as the layer is extended by the
  Price backfill workflow): the latest market cap, `market_cap_basis` =
  `latest`. `market_cap` stays the latest (the size of the company today:
  study universe, token rule). Counts in `tables.*.market_cap_basis` and
  `market_cap_layer` (audit W1).
- **Deadlines**: SEBI PIT Reg 7(2)(a) insider -> company and 7(2)(b)
  company -> exchange, each within 2 trading sessions. BSE rows from the
  nightly page capture don't (rows from BSE's insider CSV do); those rows don't
  carry the intimation date, so only NSE rows get both checks.
- **Held filings and ESOP exercises are dropped from `insider_trades`** (29 Nov 2026, owner; `clean_insider(drop_held=True)`, on in the pipeline, off in the tests of the flags): each is counted by its first flag as `held_<flag>` or as `esop_exercise` under Removed. The flags below still name the reasons; the archive keeps the rows.
- **Held back for a look** (`needs_review`): (a filing about something that is not the company's shares, `not_equity_shares`, is flagged the same way but shown on Data quality as out by design; a blank mode is `mode_not_filed`, an unreadable one `unrecognised_mode`) unmatched security (a company the symbol cannot find is now tried by its unique exact name, `security_match = name`, never a guess between several), unknown
  mode, value over 25% of market cap, a market trade that multiplies the
  holding more than 20x, zero value or no shares on a market trade, mode
  contradicting side, and the data checks below.
- **NSE/BSE copies of one filing** are linked; NSE is primary. A BSE row is
  a copy only when person, ISIN, side, kind, shares and trade dates agree,
  and each NSE row takes at most one BSE row (in date order); an NSE row is
  never demoted, so a buy and a sale of the same size on one day stay two
  trades (audit W3). Dates agree on the last day of the trade, except for a
  BSE nightly row (the capture files the from-date as the to-date), which
  agrees when its date lies inside the NSE row's span (audit W4). Counted
  in `nse_bse_copies`.
- **One BSE filing in both BSE feeds** (the nightly page capture and BSE's
  insider CSV) is one row: BSE rows are matched on the from-date (the capture
  files only that), the CSV's row is kept (it adds the to-date and the
  intimation date) and the other is removed as `bse_same_filing_two_feeds`.
  The report counts BSE input rows by feed (`bse_rows_by_feed`).
- **Audit of 22 Oct (trading data, `docs/DATA_CHAIN_AUDIT.md` T2-T4)**: the content match compares the value
  to the nearest Rs 10 (NSE's two files of one filing round a rupee apart) and keeps, on a tie, the copy with a
  filed mode; a trade filed again with other holdings (same person, security, side, shares, value and dates, not
  a chain of tranches) keeps the latest broadcast, removed as `refiled_with_other_holdings`; an NSE 'Revision'
  whose prevAppId is no appId we hold goes through the revision-marker match. A blank BSE pledge row (no mode, no
  type, holding unchanged) is the copy of the NSE pledge of the same person and dates and takes its kind
  (`pledge_quantity_from_bse`). A block or bulk deal is a market trade. Promoter-group buys and sales of one size
  on one day are an inter-se transfer (`promoter_group_transfers_on_market`).
- **Audit of 1 Jan 2027**: where the holdings before and after differ by exactly the shares filed, the trade is right and one odd word or
  size does not hold it back: `mode_contradicts_side` and `value_over_25pct_of_mcap` are set only where the holdings do not confirm (35 trades,
  about Rs 3,000 Cr, came back: LEAP India, Shankara, JSW Steel, 15 of HCL Technologies' owner). Two rows of ONE filing are two trades, never a
  filing and its repeat (SRD, 16 Dec 2026). BSE's copy of a filing NSE has replaced goes too when BSE words it another way (SS Retail, 22 Dec 2026).
  A prevAppId of another company's filing replaces nothing. A family's own trust is an owner, not a lender's trustee: one rule,
  `sast.lender_name`, for the tables and every page. The depositories' record of an owner's sale is believed before the last quarter end only as
  far as the owners' quarterly holding fell (`owners_now.depository_sales`), and a filing by a like name covers it only if it names at least
  three quarters of the shares (`depository.covered`).
- **The Government's stake sales** (24 Dec 2026): a market sale by a promoter named President of India, Government of ... or
  Governor of ... is read as an offer for sale, whatever mode the filing names: the way the Government sells listed stakes. Marked
  `government_offer_for_sale`, counted with company and value as `government_offers_for_sale`. Out of every insider total; the
  Ideas page still shows it as "Supply, not a view" (`signals.government_sales`). A government buy keeps its kind. The data checks run on it as on
  a market trade; one valued at face value stays with its shares and without its rupees (`value_at_face_value_left_out`,
  `value_filed` keeps the filed figure). The company page names these sales wherever it would say nobody sold.

## Data checks (insider filings, from the 09 Oct brief)

Each check is a counted outcome in the cleaning report
(`tables.insider_trades.data_checks`) and on the Data page. A failing row is
either **held back** (a flag in `flags`, so `needs_review` keeps it out of
signals, rankings and totals) or **marked** (a name in `marks`, counted in
`marked`, nothing held back). Nothing is corrected: a row keeps the numbers
it was filed with. Counts are before the product window, like every flag
count.

| Check | Column | Held back or marked, and why |
|---|---|---|
| Holding after - holding before = shares traded, up for a buy, down for a sale (within 1% or 1 share) | `holding_check`: `match`, `differs`, `against_side`, `against_side_and_differs`, `not_filed`, `not_applicable` (no side, or a pledge) | Held back: `holding_change_differs_from_quantity` (size) and `holding_moves_against_side` (a buy that lowers the holding). When the holdings contradict the side or size, the direction or the size of the trade is in doubt, and every signal rests on both |
| Implied price (value / shares) inside the low-high of the trade's sessions in our own price layer (`insiders_clean/day_range.py`; both exchanges, traded series only, 2% tolerance for charges and rounding; a print under an ISIN the share has since left counts, `on_todays_isin`) | `price_check`, `day_low`, `day_high`; market trades only are acted on | **Put right (28 Nov 2026, owner: held data is to be solved; this replaces "held back, nothing corrected")**: where the corrected price lands inside the day's range, a market trade's `value` (and `quantity` for a swap) is corrected by `day_range.repair`: price x 10^2, 10^3, 10^5, 10^6 or 10^7 either way lands inside (value filed in lakh, crore, thousand, million or paise: value x 10^k), the value field holds one share's price (`value_is_price`: value x shares), shares and value typed into each other's fields (`swapped`: put back). The filed figure stays in `value_filed`, the repair is named in `value_repair` and the row is marked `value_repaired`; `price`, `pct_of_mcap` and `signed_value` follow the corrected value, and the row is no longer held. Still held back: `valued_at_face_value` (no price to put in), `price_far_outside_day_range` (more than 20% beyond the band: 20% is the widest fixed daily price band on NSE and BSE, so charges or rounding never explain it and a trade date one session off rarely does; F&O stocks have no fixed band). These make `value` and `% of market cap` wrong by a factor, or show a price no exchange trade those days could have had. Marked only: `price_outside_day_range` (2% to 20% outside), because the tolerance is not yet measured on real filings; the diagnostic below measures it. ESOP, preferential, gift and other non-market rows are priced off the market by design: their outcomes are counted by kind, never flagged |
| Disclosure dated before the trade, or in the future | flags | Held back: `disclosed_before_trade` (told the company or published before the trade's last day), `disclosure_dated_in_future` (intimation or broadcast after the run date), `trade_date_in_future`, `dates_out_of_order` (from after to, intimation after broadcast). The broadcast time starts every return's clock (`docs/PRODUCT.md`), so a filing whose dates cannot be in that order cannot be timed |
| Holding-only disclosures (on appointment, on becoming a promoter) | `kind` = `holding_only` | Not a flag: the row is kept as filed, but becomes kind `holding_only`, `is_market` false and no side, so it is never counted as a trade. Recognised from the numbers, not the wording: no shares and no value filed, a holding filed and unchanged (pledges keep their kind). Needed because NSE's nightly parser files an empty transaction type as `Acquisition`. Counted with the kind it was filed as (`data_checks.holding_only`) |

Price check outcomes that mean "not checked" are counted with their reason:
`no_price` (no shares or value), `no_isin`, `no_dates`, `span_too_long`
(over 31 days), `before_price_layer` / `after_price_layer` (the price layer
is extended by the Price backfill workflow, not nightly, so recent filings
can be after its last day), `no_print` (no trade printed for the ISIN in the
span) and `no_price_layer`. The months read, missing or unreadable are in the
report under `price_layer`.

**Diagnostic** (read-only): Actions -> **Data checks diagnostic** runs the
clean step on R2 data through a client that refuses writes, and leaves
aggregate counts, how far outside the range market trades fall, and the rows
each check touched (filing number and link, no names) as a run artifact
(`scripts/data_checks_diagnose.py`). Use it to set the 2% tolerance and to
decide whether a price a little outside should be held back.

Not checked for deals: a bulk or block deal's price against the range. Whether
NSE's and BSE's bhavcopy high and low include the block-deal window has not
been verified, so a block price outside them might be normal.

Deals (`insiders_clean/deals.py`): same execution in the bulk and block feed
counted once; a client's bulk row that is the day's total of its block legs
counted once (the larger of the two feeds' totals stands for that
client-day-side on that exchange, the other's rows removed as
`block_legs_inside_bulk_total`; IIFL Finance on BSE, 18 Nov 2026, showed a
5.65 cr-share sale as 10.98 cr); same client, security, day and side rolled up with a
volume-weighted price; counterparties listed; % of market cap on the deal's
day, as for insider trades.

**NSE and BSE deals are never copies of each other** (audit W8). Each
exchange publishes the bulk and block deals executed on its own platform:
SEBI's bulk-deal circular (Jan 2004) has brokers report to the exchange
every transaction in a scrip above 0.5% of its listed shares and the
exchange disseminate them the same day; SEBI's block-deal guidelines
(Sep 2005, `sebi.gov.in` circular 8382) put block trades in a separate
window on each exchange, which disseminates its own. Our fixtures agree:
BSE's lists carry BSE scrip codes and no exchange field, NSE's carry NSE
symbols. So a client's NSE leg and BSE leg on one day are two executions,
even of the same size (a split order): both are primary and both count.
Equal legs are only marked (`same_size_on_other_exchange`) and counted
(`same_size_on_both_exchanges`: legs, and legs at the same price within
0.05%). A BSE leg would be demoted only as a duplicate of the same record,
which the feeds never produce across exchanges (one record is in one
exchange's file).

Securities (`insiders_clean/securities.py`): NSE's equity lists (main + SME)
and BSE's list win on identity; the 01 Sep Value Research export only
supplies sector and industry.

## Price adjustment (`insiders_clean/adjust.py`)

Used by `precompute_slim.py` for the price lines, the price summary and the Track record, and by the ICDR estimate.
Applied kinds: `KIND_ADJUSTED = ('split_bonus', 'demerger')`. Every other kind is counted, never applied:
`other_large` (rights, unfiled demergers, relistings, series moves, special dividends), `minor` (mostly cash
dividends), `unknown` (no usable previous print, or `previous_session_missing`). Schemes of arrangement and
amalgamations (kept in the action tables since #311) are applied, as kind `demerger`, only where the exchange reset the
base price (`action_base_price`); capital reductions are never applied. Bases (`kind_basis`, counted by `adjust.coverage(...)['by_basis']`,
printed by Precompute slim assets): `action`, `action_price` (split_bonus: a filed bonus or split), `ratio` (split_bonus:
nothing filed, a clean ratio that the close moves with), `action_base_price` and `action_close` (demerger), and the
reasons a large reset is not applied: `action_mismatch`, `action_not_split_bonus`, `ratio_price_disagrees`,
`previous_session_missing`. An adjusted price at T uses only factors dated up to T (`adjust_as_of`).

Splits and bonuses: where NSE or BSE filed a corporate action (`actions`,
`bse_actions`) between the previous print and the session, the action
decides: a bonus n:h (factor h/(h+n)) or split (new / old face value)
within 1.5% of the price's factor is applied, even under the 5% line
(`kind_basis` = `action`); a factor that differs from the filed ratio is
not (`action_mismatch`); a large reset on a date with only a dividend,
rights or buyback filed is never a bonus (`action_not_split_bonus`: a 20%
special dividend is 0.8, the factor of a 1:4 bonus). Where nothing is
filed (BSE-only names, dates before the action history) the reset is
guessed from clean ratios within 1.5%: 1/k and k for k up to 20, a/(a+b)
for a and b up to 5, and h/(h+n) for h of 6 or 10 and n up to h + 1 (1:6,
1:10, 3:10, 7:10, 11:10; audit W7). The guess covers about half of all
factors between 0.05 and 0.95 (35% before), so it can still take a rights
issue or demerger for a bonus; bonus ratios with 7, 8 or 9 held are left to
the filed actions, since with them almost any reset matches. Counts:
`adjust.coverage(...)['by_basis']`, printed by Precompute slim assets.

**Price jumps audit (19 Nov 2026).** IIFL Finance's line on the site fell from about ₹600 to about ₹330 before
30 Jul 2026 ("Up 131.7% in a year"). Not a corporate action: that day NSE printed IIFL in its block deal window
(series `BL`, close 590.00, base price 334.25, Rs 374 Cr) beside EQ (close 607.85, base 595.10, Rs 235 Cr). The
session took the most traded series, so BL won; 334.25 / 595.10 = 0.5617 is within 1.1% of a 5:4 bonus (5/9) and
was applied to every earlier close. Fixes, in `adjust.py` and `slim.py`:

- NSE's side windows (`BL` block window, `T0` T+0 segment; `adjust.SIDE_SERIES`) are never a session or a close
  (reason `side_window_series`, counted by `adjust.side_series_rows`: 982 rows to 18 Nov 2026, 303 of them the
  day's most traded).
- A guessed ratio (nothing filed) applies only when the close moves with it (`ratio_price_disagrees` otherwise).
- No factor across a session the layer lacks: an exchange-date where at least half of 100 or more base prices
  differ from our previous close (`previous_session_missing`). The price backfill fetched weekdays only, so the
  Saturday and Sunday sessions of 1 Feb 2025, 1 Feb 2026 (Budget) and 8 Nov 2026 (Muhurat) are not in
  `prices/daily/`; their next sessions looked like resets (IIFL 2 Feb 2026: 0.8998, a 10:11 'bonus', applied).
  `price_backfill.py` now also fetches the weekend days `reference/nse_calendar.json` lists as traded, and keeps a
  file only when its trade date is that day.
- A filed bonus or split is priced from the close when the base price is missing (a split's new ISIN on its first
  day) or after a gap of up to 31 days, and a split filed under the ISIN it replaces follows the bridge.
- `inherit_nse` gives a BSE row NSE's factor only on a date NSE printed: KSE's split (28 Oct 2025) and PANORAMA's
  5:2 bonus (05 Dec 2025), BSE-only then and on NSE from Aug 2026, had taken NSE's missing factor.

`insiders_clean/price_jumps.py` (written by Precompute slim assets to `clean/reports/price_jumps.json`, counted on
the Data page) lists every one-day close move of 40% or more since 8 Oct 2025 on the line the site draws, as printed
and as adjusted, each `adjusted`, `made_by_adjustment` (an applied factor that is wrong; should be zero),
`action_not_adjusted` (a filed action by ISIN or NSE symbol: rights, dividend, or a bonus or split not applied),
`missing_session`, `exchange_reset_not_adjusted`, `after_gap` (over 10 days without a print) or `unexplained`.
Nothing is corrected by it. The unexplained in the study universe are mostly splits or bonuses with no action in
our tables and no reset of the base price (BHAGYANGR 8 Oct 2026, -91%, the day it moved from EQ to BE) and
demergers (NSE's action feed as parsed drops schemes: VEDL 30 Apr 2026, SKFINDIA 15 Oct 2025, TMPV 14 Oct 2025);
they were left unadjusted then (owner directive at the time: splits and bonuses only) and named in the report.

**Demergers and missing splits (20 Nov 2026, #311).** Read-only peeks of raw_v2 (clean-peek
`RAW_ACTIONS`, `ACTIONS_COVERAGE`, `PRICE_JUMPS_BSE_RAW`):

- *Demergers were fetched and dropped.* BSE's raw action feed (raw_v2/bse/corporate_actions, ex-dates 9 Oct 2025 -
  20 Nov 2026) holds 30 `Spin Off` / `Scheme of Arrangement` / `Amalgamation` / `Reduction of Capital` rows, every one
  dropped by `action_purpose`; NSE's writes `Demerger` (tests/fixtures/nse_events/corporate_actions.json: GUJENERGY,
  TRIVENI, INOXGREEN). Ten of the study universe's 33 unexplained moves are on one of them: BHAGYANGR 08 Oct 2026,
  VERANDA 06 Oct 2026, INDIAGLYCO 02 Sep 2026 (taken for splits before: they are BSE `Spin Off`), DCMSRIND 26 Dec
  2025, ALLCARGO 12 Nov 2025, VEDL 30 Apr 2026, HEGAM 07 Sep 2026, SKFINDIA 15 Oct 2025, TRIVENI 22 Jul 2026, TMPV
  14 Oct 2025. The parsers now keep them (`demerger`, `scheme`, `capital_reduction`).
- *No exchange-published factor exists for them in our data.* The UDiFF base price was not reset on any of these
  ex-dates (VEDL 30 Apr 2026: PrvsClsgPric 773.60 on NSE and 773.25 on BSE, the closes of 29 Apr; it closed 271.55),
  and no cost-of-acquisition ratio is in any table. At first (#311) a filed demerger was applied only where the
  exchange reset the base price (basis `action_base_price`: 0 in the product window) and the audit named the rest
  `scheme_not_adjusted`; since #314 a filed demerger is applied at the ex-date close (below).
- *Splits with no filing: NSE's action history starts on 28 Sep 2026.* `archive/nse_events/actions` holds 232 rows,
  ex-dates 28 Sep - 20 Nov 2026 (the nightly, 10 days back, never backfilled); everything earlier came from BSE's
  history, so a company not on BSE at its ex-date has no split on file: E2E (split 05 Jun 2026, new ISIN
  INE255Z01027, on BSE from 12 Jun), TEMBO (05 Aug 2026, BSE from 15 Oct), SIKKO (27 Nov 2025 and 08 Dec 2025, no
  BSE code), VMARCIND (07 Jul 2026, NSE SME, no BSE code). Board meetings on file say split for SIKKO (18 Oct 2025,
  split and bonus), TEMBO (16 Jun 2026) and E2E (20 Apr 2026). Not an ISIN or purpose-text miss: the ISIN bridge and
  the symbol match already cover a split filed under the old ISIN. `run_daily --dataset actions --from` now backfills
  NSE's actions a month per call. NSE's `corporates-corporateActions?index=equities` does not return SME companies
  (VMARCIND): see "NSE SME corporate actions" below.
- With BSE's raw reparsed by this branch (peek `PRICE_JUMPS_BSE_RAW`): study universe unexplained 33 -> 23 moves (31
  -> 21 companies), `scheme_not_adjusted` 10, adjusted 117; all securities unexplained 155 -> 144.

**Demergers adjusted at the ex-date close (owner directive, 20 Nov 2026).** The owner reversed "splits and bonuses
only" for demergers: a filed demerger (NSE `Demerger`, BSE `Spin Off`) is now applied. Where the exchange reset the
base price the factor is that base over our previous close (basis `action_base_price`, none in the product window);
otherwise it is the ex-date close over the previous close (basis `action_close`), when that move is more than 5%
(`STRUCTURAL`). `KIND_ADJUSTED = ('split_bonus', 'demerger')`. Known cost: the factor includes that day's trading move,
not only the value spun off; the ex-date open (the exchanges' special pre-open price discovery, held in `open`) would
exclude it. A scheme of arrangement or amalgamation is applied only on an exchange base-price reset, a capital reduction never;
where the line still moves 40% the audit names it `scheme_not_adjusted`.

**NSE SME corporate actions (21 Nov 2026, #319).** Only `index=equities` was asked, so NSE's SME board had no actions
at all: all 12 companies behind the study universe's 13 unexplained price jumps then were NSE SME names with no BSE
code and no action row (VMARCIND -81% 07 Jul 2026; ORIANA and DHARIWAL with a new ISIN, the mark of a split).
`collectors/nse_events/run_daily.ACTION_INDEXES = ('equities', 'sme')`: both boards are asked, nightly and in the
`--from` backfill; SME rows carry series SM/ST, so their event ids never collide with the main board's. With them, 12
of the 13 are explained; GICL (15 Oct 2025) remains, with nothing filed on either exchange.


## Results (`insiders_clean/results.py`)

NSE's integrated-filing XBRL, read without a model; `clean/current/results.parquet` is rebuilt by the NSE events run
from `archive/nse_events/results` (columns in `docs/DATA_DICTIONARY.md`, results).

- **Layout** from the XBRL file name (`kind_of`): `INTEGRATED_FILING_{INDAS|NBFC_INDAS|NONINDAS|BANKING|LI|GI}_...`,
  and `INS_IND_AS` for `IF_INS_COM_IND_AS_{id}_WebXMLFile_...` (insurers under Ind AS 117, 21 Nov 2026, #321). A row
  with no `kind` takes the layout from its XBRL link.
- **Revenue and profit under each layout's own names** (`TOP_LINE`, `PROFIT`, `PROFIT_OWNERS`; 20 Nov 2026, #310):
  INDAS and NBFC_INDAS `RevenueFromOperations`; NONINDAS `RevenueFromOperations`, profit `ProfitLossForThePeriod`;
  BANKING `Income` (interest earned plus other income), profit `ProfitLossForThePeriod`; LI `NetPremiumIncome`, profit
  `ProfitLossAfterTaxAndExtraordinaryItems`; GI `PremiumEarned`, profit `ProfitLossAfterTax`; INS_IND_AS
  `InsuranceRevenue`, profit `ProfitLossForPeriod`. `revenue_basis` names the line; blank when the filing has none.
- **Same-period contexts** (`same_period`, 21 Nov 2026, #321): the quarter's and the year to date's lines are read from
  their context and from every other plain context (no dimension, not an instant) with the same start and end; a value
  in the context itself wins. 43 Ind AS and 8 NBFC Sep 2026 filings (AAREYDRUGS, AFIL, AMANTA, HDBFS, KALAMANDIR ...)
  put the period end in a metadata context and the statement lines in another, so revenue and profit read blank.
- **Periods**: a filing that reports only a half year or a full year has a blank quarter; `derive_quarters` sets it as
  the year to date less the previous filing on the same basis (standalone or consolidated) and the same
  `revenue_basis`, marked `quarter_derived` (EPS not derived). `ytd_disagrees` marks a quarter above its own year to
  date (shown with a note, never fixed); `superseded` marks a filing replaced by a revision.
- **Comparisons** (year ago, quarter before) are made only within one basis and one `revenue_basis` (#297, #310).
- Not read: a filing NSE lists at 0 bytes or whose link answers 404 (`no_xbrl_at_nse`).

## Industry classification (`scripts/industry.py`, `insiders_clean/industry.py`)

Workflow Industry classification (`industry.yml`, nightly 08:13 IST, at most `limit` symbols per exchange, default
400; `full` for every due symbol; `build_only` rebuilds from what R2 holds). Two jobs: `fetch` asks NSE's quote API and
BSE's quote header and holds no lock (raw is write-once; a checkpoint of its answers goes to
`staging/industry/{run}/` every 200 answers or 10 minutes, #312); `build` merges archive and checkpoints (or, with
neither, the answers in `raw_v2/`) into `archive/industry/{nse,bse}.parquet` and rebuilds
`clean/current/industry.parquet` inside `r2-archive-writes`. BSE is asked by 4 clients side by side (`BSE_WORKERS`,
`INDUSTRY_BSE_WORKERS`; 1-2 s pause each; the first refusal stops all), NSE one at a time. A source's levels are never
filled from another level or source: NSE wins, else BSE, else the VR export's two levels. 21 Nov 2026: 4,835 companies
with four levels, 867 NSE-only companies on the VR export's two (NSE refuses GitHub's runners), 40 with no class (225
before). Columns: `docs/DATA_DICTIONARY.md`, Industry classification.

## Backfill

`scripts/nse_history_backfill.py` loads NSE's history into the same
archive, so the nightly clean step rebuilds the clean tables over all of it.

| Dataset | Endpoint | Default range | One call |
|---|---|---|---|
| `insider` | `/api/corporates-pit` (JSON) | one year back - 02 May 2026 by default (NSE serves from 19 Nov 2015; NSE's new system from 03 May is the nightly's) | a calendar quarter |
| `bulk` | `/api/historicalOR/bulk-block-short-deals`, `csv=true` | one year back by default (NSE serves from Jan 2004) - the day before the earliest nightly record | a calendar year |
| `block` | same | one year back by default (NSE serves from Nov 2005) - the day before the earliest nightly record | a calendar year |

Run it from Actions -> **NSE History Backfill** (dataset, from, to,
dry run; dry run is the default and writes nothing), or locally:

    python scripts/nse_history_backfill.py --dataset insider --dry-run
    python scripts/nse_history_backfill.py --dataset all

- **Pacing**: one warm-up of nseindia.com, one browser User-Agent for the
  whole run, 4-6 s between calls; network errors and 5xx are retried 3
  times, then the chunk is reported and left for the next run.
- **Stops** at once on HTTP 401/403/429 or a body that is not JSON/CSV; the
  report's `stopped_at` names the chunk. Everything before it is kept.
- **Resume**: rerun the same command. Chunks listed in
  `archive/_backfill/nse_{dataset}.json` are skipped.
- **Fallback** when NSE blocks the GitHub runner: run on a home connection
  with `--local-out DIR` (writes each chunk's canonical Parquet to DIR, no R2
  needed for insider; deals need `--to`), then
  `--upload-from DIR` with R2 credentials to merge those files into R2.
- **Broken lines in BSE's own files** (7 Feb, 15 and 22 Jul 2022): five lines run into each other as published; left out and named in the log, never read (`prices.parse_old_bhav`).
- **Long history for testing signals** (26 Dec 2026): research = `true` (`--research`, with from and to) writes one file per chunk
  to `research/nse/{category}/`, with its own `_progress.json`, and the raw answers to `raw_v2/nse/research_{dataset}/`. No nightly
  step or page reads it; the archive, the clean tables and the product window are untouched.
- **2010 to 2015** (owner, 26 Dec 2026: "save the 2010 prices and deals once counted"): the same, under `research/early/nse/` (`prices`, `indices`, `actions`: Price
  backfill, research = `save-nse-early`; `bulk_deals`, `block_deals`: this backfill). Apart, because the tests from 2016 read every file of `research/nse/`. What NSE has (26 Dec, three
  days a year tried, run 51961497377): prices every year, but **no ISIN in the file until some time between Feb and Jul 2011** (stored blank, with exchange-traded funds in among the companies); index closes
  from some time between Feb and Jul 2012; corporate actions every year; pledges from 2014 (Feb 2013 empty). It had no SAST Reg 29 filing, no shareholding pattern and no market cap file in the months tried.
  BSE's price files are not at the address used from 2016. BSE's insider feed answers 2,814 rows for Feb 2016 and none for Feb 2010 or Feb 2012.
- **BSE's own tables of old disclosures** (found 27 Dec 2026 on the owner's hint that BSE may hold the data in another form than PDF). `scripts/bse_old_tables.py`, one file a month under `research/early/bse/`:
  - **`insider92/`** (Price backfill, research = `bse-old-insider92`): **every insider trade under the 1992 rules as a row**, from the service behind BSE's page "Insider Trading 1992"
    (`GetCorpAction_InsiderTrading_ng/w`): company, name, buy or sale, quantity, holding after, mode, clause, trade dates and the day BSE published it. About 1,400 to 3,900 rows a month from mid-2009; next to nothing in Jan-Mar 2009.
    A month must equal its two halves. **Checked against the PDFs of 1-10 Aug 2011: of 265 trades read from them 251 are in the table with the same quantity and holding after, all 251 on the same side**; several
    of the other 14 are plainly misread scans. So the reading of PDFs below was stopped on 27 Dec, part done; what it wrote is not to be used.
  - Known faults: the same trade is there again under another clause (4,215 of 15,926 rows in seven months; count once); 4% of rows have no side or quantity; some trade dates are typing errors (after the
    day of publication, or years before), so a backtest goes by the day the exchange was told. **That day (`BroadcastDTtm`) is not the day it was public**: of 192 trades found in PDFs, a quarter appeared on BSE's site 3 to 7 days after it
    (`docs/EARLY_TEST.md` waits 7 days); no value or price; no role, only the clause (13(4A) a promoter, 13(4) a director or officer, 13(6) the company's own notice of any of them);
    `Modified_date` changes with the window asked and is not to be relied on.
  - **`insider15/`** (`bse-old-insider15`): the 2015 rules from May 2015, to meet NSE's feed of 19 Nov 2015. BSE cannot give some days (5 and 8 Oct 2015: nothing, or a file cut inside its header that looks like a day
    without filings): such a month is read day by day and its rows name the days in `days_missing`. **`sast/`** (`bse-old-sast`): takeover-code disclosures by trade date, large holders and promoters;
    the same trade is often there more than once (2,578 of 8,783 rows in seven months).
  - BSE's data service refuses requests that name an old browser (tried 27 Dec 2026: Chrome 139, 140 and 145 answer 403; 150 and 153 answer). Its plain files do not mind. `collectors/bse/client.py` names 153: when BSE starts to answer 403, look there first.
- **Insider filings of 2010 to 2015 as PDFs: stopped 27 Dec 2026, replaced by the table above**; the scripts were removed the same day (they are in git history before that). What they wrote, `research/early/bse/insider_list/`
  and `insider_read/`, is part done and not to be used; nothing reads it. NSE's insider feed holds none before 19 Nov 2015 (every quarter from 2010 asked, run 51963221222).
  - **The forms carry PANs and home addresses: neither is ever stored, logged or shown.** The PDFs stay on BSE's site.
- **What it writes**: rows go through `r2_writer.rows_to_parquet_bytes`
  (intraday round trips FLAGGED in `intraday_round_trip`, never dropped) and `archive.merge_partitioned`
  with first_seen = last_seen = the run date. `_state.json` gets `records`
  and a `backfill` entry; `last_merged` is never moved (retention reads it),
  and no state file is created where the nightly has not built one.
  Backfilled rows carry `source` = `nse_corporates_pit_history` or
  `nse_historical_deals_csv`, are never counted as possibly withdrawn, and
  never set `last_merged`.
- Rows with impossible dates (a 2024 filing with a trade date in 3034) are
  stored as they came and counted in the report; the cleaner flags them.
- **`--redo`** (workflow input `redo`) refetches chunks already marked done.
  The merge is idempotent (same row id: only `last_seen` moves).
- Raw responses are stored in `raw_v2/` before parsing when writing to R2.
- Don't run it during the nightly R2 Storage Write run (18:00 UTC): both
  write archive partitions.

The clean step was measured on a synthetic full history (154k insider
filings, 510k bulk/block rows): 19 s and 1.9 GB peak for the whole
process (136 s and 2.7 GB before the per-group Python calls were removed).

### Board meetings (results dates)

Actions -> **NSE Corporate Events (daily)** with dataset `meetings` and
`from` = `2025-07-01`: one call per calendar month from that day to 60 days
ahead (18 months from a mid-October run, about 2 minutes), each response into `raw_v2/` first, then
merged by `event_id`. Starting in July 2025 covers the results season before
the product window (08 Oct 2025), so October 2025 trades have their window.
Then run **Clean only** so insider trades get the trading-window columns.

## BSE history

`scripts/bse_history_backfill.py` (insider, bulk, block) and `collectors/bse/events.py`
(SAST, corporate actions, board meetings, shareholding patterns) read BSE's own history endpoints
(`collectors/bse/client.py`; parameters and caps confirmed 12 Oct 2026, the meetings and shareholding ones
again on 22 Oct 2026). Run from Actions -> **BSE History Backfill**
(dataset, from, to, redo, dry run; dry run is the default), or locally:

    python scripts/bse_history_backfill.py --dataset all --dry-run
    python -m collectors.bse.events --from 2025-10-08 --dataset sast --dry-run
    python -m collectors.bse.events --from 2025-07-01 --dataset meetings
    python -m collectors.bse.events --from 2025-10-08 --dataset shareholding --max-xbrl 900

| Dataset | Endpoint | One call | Cap |
|---|---|---|---|
| `insider` | `Corp_Regulation_DownloadCSV_ng` (the insider page's CSV download), filtered on the date reported to BSE | 10 days | none seen; the JSON form `getCorp_Regulation_ng` stops at 25 rows, so it is not used |
| `bulk` / `block` | `BulkDealData_ng?DealType=1/2`, filtered on the deal date | 10 / 31 days | none seen |
| `sast` | `Corporatesast?ddlregul=ALL`, filtered on the first acquisition date | a month, read three ways (below) | none seen, but some windows answer `[]` |
| `actions` | `DefaultData?strSearch=S`, filtered on the ex-date | a month | none seen (a year = its months) |
| `meetings` | `boardmeeting_fno?ddlsegment=C`, filtered on the meeting date, past and ahead | a month (nightly: 30 days back to 60 ahead), read whole and in 15-day pieces | none by size (Feb 2026 = 3,603 in one call), but a call can leave rows out: Oct 2026 as one month 892, its halves 916 (22 Oct) |
| `shareholding` | `Corp_Shareholding_ng?flag=`, a period back from today (5 = three months nightly, 0 = every filing in history mode; 14 Dec 2026: 3 = 15 days, 4 = a month and 6 = a year answer `{}` since 12 Dec), then each filing's inline XBRL, from the quarter ending 30 Jun 2025 (`SHP_FIRST_QUARTER`; an older filing is archived as `before_window`, not read) | the list once; at most `--max-xbrl` files (150) | none seen (22 Oct: flag 6 = 23,672 filings of 5,106 companies) |

- **Nightly** (R2 Storage Write, before the clean step): insider and deals for the
  last 10 days (`--recent 10`), SAST, actions and board meetings for the last 30
  (meetings also 60 days ahead), the shareholding list of the last three months with at
  most 150 XBRLs (the rest wait as `pending`). The page capture
  (`bse_raw_capture_v2.py`) reads BSE's defaults only (today's deals; the day's
  insider filings plus a fixed older block), so a missed day was never filled.
- **Deals** map to exactly the nightly row, so a deal both stored has one id; a
  row already in the archive is not written again (`already_in_archive`).
- **SAST** answers `[]` for some windows that hold rows (08-14 Mar 2026 `[]`; 01-31
  Mar 2026 has 315 rows in those days). Every window is read whole, in 7-day
  pieces (a piece answering `[]` is split down to one day) and in 7-day pieces
  shifted by 3 days, united by `event_id`; weekdays with no row in any are listed
  in the report.
- **In-page fetch**: requests with BSE's own Origin and Referer answer (the `bse`
  package does the same for market cap from GitHub's runners). On a 401/403/429 the
  client moves to an XHR from inside a bseindia.com page in headless Chrome for the
  rest of the run (`via: in_page_xhr` in the raw fetch record); tried 12 Oct, same
  answers as requests.
- **Shareholding** of BSE-only companies only: NSE's filing wins for a company on both
  exchanges (an NSE symbol in the security master, or the ISIN in NSE's
  `shareholding` table; both counted), so `bse_shareholding` and NSE's `shareholding`
  never hold the same company. Every listed filing is still archived (from 21 Nov 2026; the raw coverage audit
  found 10,863 of 24,558 listed filings missing, all dropped here before the merge): a company left to NSE gets
  `left_to_nse` (`isin_in_nse_table` or `nse_symbol`) and `xbrl_status` `on_nse`, its XBRL is not read, and the
  clean step leaves it out before anything else (`bse_events.shareholding_input`, counted as
  `listed_left_to_nse_not_read`), so the clean table is as before. Backfill of the filings left out before:
  BSE History Backfill with dataset `shareholding`, `shp_from_raw` true (`--shp-from-raw`): every list kept in
  `raw_v2/bse/shareholding_filings/` parsed again, no list call, raw only read; filings already archived are left
  as they are; `max_xbrl` 0 makes no BSE call (the new BSE-only ones, if any, wait as `pending`); a dry run counts
  what it would add. Columns and parsers are NSE's (`docs/DATA_DICTIONARY.md`).
  A filing's XBRL that answers 404 fails that file only.
- Pacing 4-6 s, 3 retries, stop on 401/403/429; resumable through
  `archive/_backfill/bse_{dataset}.json`; reports in `clean/reports/backfill/` and
  `clean/reports/bse_events/`. Shares the `r2-archive-writes` concurrency group.

## Trading calendar

Seeded from the days NSE traded per the Paresh project's close history
(30 Sep 2024 to 01 Oct 2026). Each night a bhavcopy check on two NSE
archives confirms the days since; NSE's holiday list for the year marks
special sessions (Muhurat, Budget weekends), which don't count as trading
days. An answer that needs a day not yet confirmed is left empty. No
hand-edited file is needed in any year.

## Tests

`python -m pytest tests -q`. Real NSE filings fetched 07 Oct 2026 are in
`tests/fixtures/nse_pit_real.json` and go through the production writer's
own `canonicalize()`.

**Calibration, 12 Oct 2026** (read-only diagnostic, 8,609 market trades with a price layer): 8,003 inside the
traded range, 106 between 2% and 20% outside (marked only: about 1.2%, mostly multi-day trades priced at an
average), 215 more than 20% outside. Most of those 215 were two filing errors, now named and held back with their
own reasons: the value field holding one share's price (`value_filed_as_price_per_share`) and shares valued at
face value, Rs 1-10 (`valued_at_face_value`). The 2% and 20% tolerances stay.

## One share code and one time form (28 Dec 2026)
- A split gives a company a new ISIN with the same first nine characters. A row on the old one goes to the new one when the old one has no market cap and exactly one other of the line has (`SecurityMaster.now`). Partly paid lines (IN9...) in the depository trades go to the company's ordinary share. A fund's holding keeps the ISIN of its month-end; the month-on-month change bridges the split. Partly paid shares in the fund files are added to the ordinary ones, valued at the ordinary share's price (`mf_holdings.add_partly_paid`, 1 Jan 2027).
- `broadcast_ts` and `intimation_ts` of BSE's tables, `broadcast_at` and `revised_at` of results are written in one form each, so no reader has to guess.

## What the page readers found (28 Dec 2026, second round)
- **A held profit its own filing proves is kept** (`results.hold_doubtful`): the slip is in the owners' share (blanked) when the profit has the sign of
  the earnings per share; in the earnings per share when income less expenses, one-offs and tax gives the profit; and a profit above the income stands when
  profit over earnings per share gives the company's usual number of shares. `figures_doubt` still says what was wrong.
- **Old Ind AS names** (`results.old_names`): filings to about mid 2025 give the profit as `ProfitLossForPeriodBeforeMinorityInterest` plus the associates' share, and the
  owners' share as `ProfitLossForThePeriod` (L&T, March 2025).
- **One fund house, or LIC, under another name** (`public_holders._one_house`): one gone and one new of the same house with close shares (0.8 to 1.25 times; LIC 0.5 to 2) is one holder.
  NPS Trust is left out: it files for ten managers.
- **`passed_to_owner`** (`sast.passed_to_owner`): a holder's off-exchange sale whose exact number of shares a promoter of the company took within three days (Niraj Cement).
- **One name for one class** (`industry.one_spelling`): the spelling most companies carry ("Oil, Gas & Consumable Fuels").
- **A demerger and sales down over 15%** (`facts.split_off`): no comparison with last year's larger company, and no four-quarter profit across the split; the page says why.
- **After an independent audit of these fixes**: a filing nothing was read from does not replace one that was read (`revision_unread`); a nil quarter is blanked only when its income and expenses are
  nil too; a demerged share is carried only for a house whose first list shows at least half of what it was given; a trade reported over a long span is judged by the prices of the whole span.
- **One filing under an old and a new symbol** (`insider.renamed_twice`): NSE's history answers for a renamed company under both symbols (Sanginita, now Agastya); the filing number, person and
  figures being the same, one stays. Counted under `same_filing_under_old_symbol`.
- **Price in years of profit uses the owners' share** (`results.owners_profit`): a group's profit includes what outsiders own of its subsidiaries (Hindustan Zinc in Vedanta); the market value does not.
- **Nothing is carried into a month a house has no file for** (`mf_holdings.carry_demerged`): the first rebuild put Vedanta's new companies into Edelweiss' missing May, which read as Rs 66,902 Cr sold
  and bought back in June. `SITE_AUDIT:mf_reading` now names a house that all but vanishes for one month.

## What the data panel found (28 Dec 2026)
- **Price paid on the chart's basis** (`slim.line_steps`): each split, bonus, rights issue and demerger is read off the price line itself, for prices (`price_steps`) and for share counts (`share_steps`).
- **One company size**: the price summary takes the company list's; BSE-only companies use shares in issue x close where BSE counts listed shares alone, up to five times.
- **Share of the company by shares** (`insider._passed`, `market_cap.share_of_company`): wherever the holdings before and after confirm the shares, new issues excepted; the count is put on the trade day's
  basis (`market_cap.grown`, `counted_after`), and the company's own count is used where NSE's is over 15% behind (`filed_ahead`, basis `filed_shares`). A family transfer above 25% is no longer held back.
- **Large first purchases** are kept when the price is inside the day's range and the holdings add up (mark `holding_multiplied`).
- **Market sales filed with no value** get shares x the middle of a narrow day's range (`value_repair` = `day_price`): an estimate, within 10%, marked. Purchases with no value stay held.
- **One move of a holding counted once** (`insider.same_move_again`): see the docstring for the signs it needs; equal lots of a day and holdings restored by an ESOP stay separate.
- **Routes from a second source** (`second_source.correct_routes`): off-market moves, pledges taken by lenders, shares tendered in an open offer (kind `open_offer`); an exchange bulk deal of the same shares outranks the depository.
- **Group transfers, several to one** (`insider._promoter_group_transfers`), and pledges NSE and BSE date up to 75 days apart.
- **Bonus preference shares are no share bonus** (`adjust.expected_factors`): TVS Holdings, Siyaram Silk.
- **Two dividends on one line** are added even when the second is typed short (Linde India 12, D-Link 27.50). Andhra Sugars is left at NSE's 1.40; BSE says 1.20.
- Known and left: partly paid shares are priced as full ones in a company's size (Evonile, about 5% high); the 52-week high uses closes, not the day's highest trade.
- `SITE_AUDIT:panel` asks all of it again.

## Later filings, year totals, equal deal lines (28 Dec 2026, forensic audit)

- **A later filing whose quarter is another figure is held back** (`results._held`): its quarter is its own year to date (not June), or repeats the other basis or the same quarter of another year. 30
  filings, kept and marked. Otherwise the latest stands; where the year's sums favour the one before it, `replacement_doubt` says so and nothing is swapped. A quarter worked out from two totals is
  left blank when its sales would be below nil.
- **A later filing with no figures for the quarter is held back too** (owner, 29 Dec 2026; mostly half years filed again under the same date: MWL, Titagarh). The earlier filing stands whole and the
  company page names the later one. Where the later total gives the quarter, it takes over as before.
- **A year to date both neighbours contradict is worked out** (`results.year_to_date_worked_out`): the total before plus this quarter, the typed figure kept (Tech Mahindra, December 2025: 14,393 to 41,739 Cr).
- **No price in years of profit** where the filed earnings per share spread the profit over twice the shares counted or more (`results.shares_apart`; NDL Ventures, 41 times); the page says why.
- **Equal deal lines** (`deals.clean_deals`, step 1): lines alike in one file are that many trades; across files (bulk and block, nightly and history, another day's capture) the most any one gives, never the sum.
  In the archive the second and later identical lines of one file take their number into their id (`r2_writer.canonical_event_ids`); the first keeps the id it had. Older days need "Raw re-read into the
  archive" with `nse_bulk_deals,nse_block_deals,bse_bulk_deals,bse_block_deals`, then "Clean only".
