# Signals: decisions and thresholds

Decided 07 Oct 2026, from the calibration run on real NSE data (13,749 insider
filings May 2025 - Apr 2026; 10,982 bulk/block rows 09 Jul - 07 Oct 2026; see
docs/CLEAN_LAYER.md for the cleaning). Market cap in that run was the
06 Oct 2026 figure, so "% of market cap" for older trades is approximate; the
thresholds are to be re-checked once the signal lab joins prices at trade date.

Only primary rows count: `is_market`, `is_primary`, not `needs_review`.

| Signal | Definition | Why this number |
|---|---|---|
| Spotlight buy | One person's open-market buys in a company summed over a rolling 30 days >= 0.15% of market cap | Single promoter buys: median 0.017% of market cap, top 10% from 0.155% (about 320 a year). Promoters split purchases: median 2 trades per person-year, top 10% 10+ |
| Float absorber | One person's open-market buys summed over 90 days >= 0.5% of market cap | Per person-year sum: median 0.07%, top 10% from 0.95%. A single filing that large is only the top ~3% |
| Token buy | Promoter buy < Rs.25 lakh in a company > Rs.5,000 Cr market cap: labelled "Token", never ranked | 89 of 496 promoter buys in companies above Rs.5,000 Cr |
| Cluster | 2+ distinct **decision-makers** buying within 30 days. Each director or KMP is one; a company's promoter group is one however many of its members buy (12 Oct 2026, below); promoter filers not linked to the group are one per family by surname, as before | 62 companies a year had 3+ distinct buyers, but only 12 included a director/KMP; the rest were one promoter family buying together |
| Market makers | Bulk/block clients with 40+ legs in a quarter and buys/sells within 20%: labelled, kept out of signals | 32 clients made 60% of deal legs (09 Jul - 07 Oct 2026) |
| Price context | Distance from 52-week high and from 200-day average, shown as neutral numbers ("-14% from 52W high") | Whether buying near highs or after falls works better is contested; the signal lab measures both before either becomes a rule |
| Scoring | No star score. Factor badges only (size, cluster, pledge, price distance) | Weights would be arbitrary until measured |

Display: 14px card radius, as on paresh.streamlit.app.

## One decision-maker per promoter group (12 Oct 2026, TODO item 21)

A company's promoter group often files as many people and companies (Asian
Paints names 117 members across the Vakil, Choksi and Dani families; Reliance
50). They act as one, so in clusters and breadth they count once.

| Rule | Value |
|---|---|
| Who is in the group | The members named in Table II of the company's latest shareholding pattern (`clean/current/promoter_group.parquet`) |
| Link | Identity only: the filer's `entity_key` equals a member's, or the name before a bracket does (HUF karta, trustees, former name). Never by similarity; unlinked filings stay as they were (`docs/CLEAN_LAYER.md`, "Promoter-group link") |
| Who counts as one | All linked members of one company's group; promoter-role filers sharing a surname (the 07 Oct rule, kept for filers not in the list); a linked member and an unlinked promoter with the same surname join. A director or KMP named in the list joins the group |
| Never easier | Links only merge, so a cluster under this rule is always one under the 07 Oct rule |
| Shown | Actions, "Several insiders buying together": under the company, e.g. "4 buyers, 2 decision-makers: promoter group (3), director", and a Deciders column; Latest session's cluster tile. Screener "Who bought": "· 2 decision-makers" when fewer than the people. `company_board` carries `decision_makers` next to `insiders` |
| Caveat | The latest list is applied to every filing of the year. Membership rarely changes, but a list published after a filing is later information; a company whose promoters changed (CRESTO, 2026) simply stays unlinked for the older filings |

On the 50-company sample (Jan-Mar 2026 filings, Jun 2026 lists): 20 companies
had two or more open-market buyers among promoters, directors and KMP over the
quarter; 17 had two or more decision-makers under the 07 Oct surname rule, 8
under this one (Gem Aromatics, Hindustan Construction, Orient Bell, Premier
Polyfilm and others: one group buying under different surnames or company
names). The Track record's cluster events change accordingly from the first
precompute after the lists are collected; `insiders_clean/track.py`
`RULES_VERSION` bumped to `2026-10-12.3`.

Data not yet collected that the blueprint needs: free float %, promoter
holding %, promoter pledge % (NSE shareholding pattern, quarterly).

## Price presets on the Screener (exploratory, 09 Oct 2026)

Price context from our own NSE/BSE bhavcopy layer (split and bonus adjusted).
Shown as facts, not ranked as signals, until the signal lab measures them.

| Preset | Rule |
|---|---|
| Breakout buyers | Promoter net open-market buying over 90 days, latest close within 5% of its 52-week high |
| Turnaround accumulation | Promoter net open-market buying over 90 days, latest close 30% or more below its 52-week high |

## Track record (measured nightly, 09 Oct 2026)

`insiders_clean/track.py`, run by the precompute job; the site only reads
`artifacts/track_summary.parquet` and `artifacts/track_events.parquet`.

| Rule | Value |
|---|---|
| Clock | Day the filing was made public (`broadcast_date`) |
| Entry | First close after that day on which the stock traded, within 5 sessions, unless locked at its upper band |
| Horizons | 5, 21, 63, 126 sessions (1W, 1M, 3M, 6M); complete windows only |
| Judged against | Peers: the average of the shares that traded about as much that day (five groups by median 60-session traded value). Nifty 500 is shown beside it (26 Dec 2026) |
| Exit | The last price traded by the end of the window; how many stopped trading is counted |
| Which companies | Worth Rs 100 Cr or more **on the day**, and Rs 10 lakh or more traded a day; the rest counted by reason |
| Costs | 0.5 percentage points off every buy (0.25 until 26 Dec 2026, too little for small companies); none off a sale, which a reader only avoids |
| De-duplication | One event per company per signal per 21 sessions |
| Minimum size | Rs 25 lakh per trade; token buys excluded |
| Net per day | A promoter group (one per company) or a director/KMP who bought and sold on the same day made public counts only on the side the rupees net to (17 Dec 2026, Skipper); a later day does not reach back |
| Verdict | The average, with a 90% range from redrawing whole months: ahead or behind only when the range is on one side of zero, 30 cases or more. The median is shown |
| Ten years first | A signal the ten-year test covers (`docs/LONG_TEST.md`) takes its verdict from there; our own year speaks for the rest |

## Owners and salaried insiders (26 Dec 2026)

The title on a filing does not say whose money it is: Hatsun's founder, about 55% of the company, files as Director. Signals
now split by ownership (`signals.is_owner`), in the track record and on the Ideas cards:

| Counted as | Who |
|---|---|
| Owner (`promoter_buy`, `promoter_sell` and their price cells) | A filer with a promoter role; one the shareholding pattern names in the promoter group; a director or KMP who held 5% or more of the company before the trade (`OWNER_STAKE_PCT`, the SAST disclosure line, not fitted) |
| Salaried insider (`officer_buy`, `officer_sell`) | Every other director or KMP |

The stake is read from the filing itself (holding before x the trade's price over the market cap at the trade date), so
nothing later than the trade is used; where it cannot be worked out, the filed role stands. An owner-director outside the
promoter list is not called a promoter: the card says "Owner-director buy", and they stay their own decision-maker. Their
sale is a warning on the owners' floor (0.5% of the company), not the directors' Rs 1 Cr. The promoter list is matched on
the same words in any order ("Chandramogan R G" is "R G Chandramogan"). `RULES_VERSION` and `CARDS_VERSION` 2026-12-26;
every promoter and director figure moves at the next Precompute, so figures quoted before that day are on the old split.

## Ideas cards (17 Dec 2026, `insiders_clean/cards.py`, version `CARDS_VERSION`)

The Ideas page sorts each company into one card. The rule book is the module's docstring; in short:

| Verdict | When |
|---|---|
| Worth reading ("Buy candidate" until 26 Dec 2026; `buy` in the code and the ledger) | A promoter group or director/KMP put net money in on the market in 30 days, past the decision bar; the best applicable kind (director/KMP buys, promoter buys, near-high and far-below cells, cluster, spotlight) is measured ahead of its peers: by 3 points or more at 6 months where the ten-year test covers it and it held (`BUY_MIN_EDGE_TEN_YEARS`), by 10 where only our own year does (`BUY_MIN_EDGE_6M`; until 26 Dec 2026 the median against Nifty 500); **and it is one of `BUY_KINDS`: a promoter's buy near the 52-week high on the day it was made public, or a cluster** (owner, 26 Dec 2026); the company is worth Rs 500 Cr or more (`BUY_MIN_MCAP`); the stock is not already 15%+ above the insider's price; nothing below applies |
| Research | The same buying with a question open: revenue falling, profit down 25% or more, ASM, a pledge of 20%+ of promoter shares that is 10%+ of the company, a kind not measured ahead, a weaker kind that is, or a company under Rs 500 Cr (plain owner, one person; both to also bought when routine), already 15%+ above the insider's price; or one investor's net bulk/block buying of 1%+ of the company in 14 days. A thin record or routine buying is said after the real question |
| Also bought (18 Dec 2026) | The same buying whose only questions are routine buying (6 of 12 months) or a kind ahead by less than that: one collapsed table at the foot of the page, for reference, never stamped |
| Avoid | A director/KMP net sale of Rs 1 Cr+ past the bar (the one warning that holds in the record); a promoter group's voluntary net sale of 0.5%+ of the company; GSM, ESM or IBC; buying under a pledge of 50%+ of promoter shares that is 10%+ of the company; a buy whose other side is a lender's trustee or the buyer's own HUF |
| Not a signal | A promoter sale placed with 2+ buyers, forced by the 75% cap, or by a government |

Order within a section (owner, 26 Dec 2026: "signal strength is most important"; one strong name is enough, none is fine, nothing is added to fill
a list): a kind that held in the ten years first, then its average lead at six months, then fewer open questions, then the share of the
company bought. Deal cards carry the ten-year result of who dealt (`cards.DEAL_KIND`).

Checks on the card, never a verdict: a smaller pledge, already at the 52-week high, SME lots, the promoters within 2
points of the 75% cap, no results in our data (or filed with BSE only, not read). One card per company: avoid
outranks buy outranks research outranks also bought. Each night's buy and avoid cards go into `ledger/ideas/<run time>.parquet`
(write-once, `cards.ledger_rows`): a company is stamped again only when its verdict changes or 30 days pass. The
thresholds are one week's hand reading, not fitted; a change bumps `CARDS_VERSION`.

## This week (27 Dec 2026, `insiders_clean/week.py`)

The site's first page. Not a measured signal: rules chosen by the invited fund manager and investor, shown with their own words and no past returns.
- In: a market buy by an owner, their group, a director or a senior officer made public in the last 7 days; the size adds up 30 days. Companies of Rs 500 Cr and up.
- Six checks, each Strong (2), Partly (1), Weak (0) or Not known: size of bet, who bought, other buyers, price against theirs, business, easy to sell. The limits are constants at the top of the file and are printed on the page ("How we judge these"). Price against theirs: strong up to 20% above what they paid, partly to 35% (3% and 15% until 28 Dec 2026; the owner: a strong signal may already have had a good run). The points no longer tell a price at theirs from one 20% above, so the row always shows where today's price stands against theirs.
- Stopped, whatever the points: half or more of the owners' shares pledged, a round trip with one holder, a net seller over the 90 days before, a fall of 20% or more within a week, an exchange watch list, shares from a lender or the own family. These go to "Be careful".
- At least 8 of 12 points to be listed, four at most, one of them opened. None is a normal answer.
- "Be careful" also holds: 10% of the company or more coming free within 30 days, 10% newly pledged, a price 20% or more under a recent large deal.

## Window-open buys (exploratory, 12 Oct 2026)

SEBI PIT closes the trading window from the end of each quarter until 48
hours after the results. An open-market buy in the first
`WINDOW_OPEN_SESSIONS` = 5 NSE sessions after it reopens is marked
(`window_open_buy`, `insiders_clean/trading_window.py`). Results day = the
NSE board meeting on results; the window is taken to reopen on that day + 2
calendar days. Shown as a fact and a filter on Insider trades; not measured
yet, so not ranked and no edge claimed. Track record can measure it from the
`window_open_buy` column.

Signals measured: promoter buy; promoter buy within 5% of / 30%+ below the
52-week high; spotlight; cluster; director or KMP buy; promoter sale;
director or KMP sale; real-fund net deal buy in small caps. The size-matched
index (today's size bucket) gave way to the peers of the day on 26 Dec 2026.


## Forward record (12 Oct 2026)

The Track record backtest is re-measured nightly on the whole history, so a rule
change rewrites the past. The forward record does not: after each nightly the
precompute job appends every event made public in the last 5 sessions and not
yet recorded to a new write-once file `ledger/forward/<run time>.parquet`, with
the run time, the rules version (`insiders_clean/track.py` `RULES_VERSION`,
bumped whenever a rule, threshold, spacing or cost changes) and the latest close
known then. Rows are never edited; their returns are derived by the same rules
as the backtest (`artifacts/forward_outcomes.parquet`).

## Model basket (12 Oct 2026)

A paper portfolio on rules fixed in advance (`insiders_clean/basket.py`,
`BASKET_VERSION`), built only from the forward record so nothing in it was
picked with hindsight. Each forward-record row is stamped, the night it fires,
with its signal's evidence verdict (`insiders_clean/evidence.py`) and the
stock's tradability flags. A position opens for a row whose verdict was
"leaning positive" and whose stock had no surveillance, trade-for-trade, SME,
tight-band or circuit flag; entry the next close, equal weight, held 63
sessions, 0.25 points of cost each, one position per company at a time.
Shown on Track record against Nifty 500 over the same sessions.

## Tradable only (12 Oct 2026)

Each Track record event carries `restriction`, judged from the NSE bhavcopy as it
stood on the day made public (no hindsight): trade-for-trade or SME series that
day, or a band lock (one price all day, a move of 1.9% or more) in the 20
sessions up to it. "Tradable only" on Track record re-measures the scorecard on
the events with no restriction. Surveillance stages (ASM/GSM/ESM) are not used
here: our snapshots of those lists start on 12 Oct 2026.
