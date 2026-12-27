# Everyone who is not an insider: rules set before the result

Asked 27 Dec 2026 (owner: "So we are giving no value to MF, FII, Private Placement, large deals outside promoter etc at zero face value? Have you checked what data we
already have ? How useful it is ? Their Backtest?"). **Written before the first run**; only row counts had been seen. Code: `scripts/others_test.py` (Price backfill,
research = `others`; reads only). A rule changed after a result is written here with the reason, and the earlier result stays.

## What is held, and how far back it can be tested

| Data | Held from | Test |
|---|---|---|
| Bulk and block deals (NSE) | 2010 | `docs/LONG_TEST.md` and `docs/FRAMEWORKS.md` did 2016 on; **2010 to 2015 is new here** |
| Stake filings by outsiders (SAST Reg 29, BSE) | 2010 (2016 to Sep 2025 saved for this) | Long |
| Preferential issues, QIPs, rights (NSE's lists) | **Jun 2023** (NSE's lists asked from 2016: nothing before Dec 2022) | Six months, 2023-24 and 2025 on; who was allotted and the price at approval only from Apr 2025 |
| Mutual fund month-end portfolios | Oct 2025, 13 months of changes | Short |
| FPI and mutual fund holding, by quarter | Sep 2025, four changes | Short |
| Promoter pledges | Sep 2025 | Short |
| Buybacks | Nov 2025 | Short |
| FPI, DII and mutual fund flows, whole market | Oct 2025 | None: one line for the market, too short for a rule about when to buy |

## The measure

The ten-year test's (`docs/LONG_TEST.md`), unchanged: bought at the first close after the public day; against the shares that traded about as much that day; buyable at Rs 10 lakh a day;
0.5 points off a buy, none off a reason to stay out; one case per company and signal in 21 sessions. Second comparison: peers with the same past six months' move.

- **Long signals: six months decides.** On 2016 to 2025 a signal **holds** when it beats peers in both 2016-21 and 2022 on, 30 cases or more in each, the 90% range above zero in both, and the
  same-past-move average too. On 2010 to 2015 it holds when the same is so of those years as a whole. A reason to stay out holds when the same is below zero.
- **Placements, QIPs and rights** have three and a half years, so the same rule is put to 2023-24 and 2025 on instead (changed 27 Dec 2026 when NSE's lists turned out
  to begin in 2023; no return had been seen). Passing it is weaker than ten years, and the page must say so.
- **Short signals: three months decides**, whole months redrawn. **"Early sign"** when there are 30 cases or more, the average is 3 points or more ahead, the 90% range is above zero, and the
  same-past-move average is too; below zero for a reason to stay out. It is one market, about a year. Nothing short can "hold", and nothing short can put a company on "Worth reading".
- About thirty lines are read, so one or two pass by luck.

## The signals

**Placements** (approval = NSE posts the in-principle approval; done = it posts the listing). Approved: to promoters; to outsiders; to both. Done: price at or above the last close; 20% or more below
it (a warrant turned into shares after a rise is here too, and cannot be told apart in the old list). Short: approved with a mutual fund, insurer, pension fund or AIF among the names; with a foreign fund;
approved at or above the last close; 10% or more below it. **QIPs** done; short: mutual funds took a quarter or more of it. **Rights issues** done.

**Stakes.** An outsider's filing (not promoter, lender or law firm) of a market purchase: by a fund; by anyone else; the first above 5%. A market sale by a fund; by anyone else. BSE's date plus 7 days in
the old table, as in `docs/EARLY_TEST.md`; the filing's own day in the live one.

**Deals, 2010 to 2015**: the five of the ten-year test (Indian funds, foreign funds, individuals, companies, funds selling).

**Mutual funds, month end** (public on the 12th of the next month; index funds out): two or more houses new to the share; the first house in; houses net bought 0.5% or more of the company; net sold 0.5% or more;
five more houses adding than cutting. **Quarter end** (public the day filed): foreign holding up one point or more; down; mutual fund holding up one point or more; down.
**Pledges**: created; released. **Buyback**: from the ex-date. **Insiders and funds**: an insider buy (any kind) where the last published month had funds net buying 0.1% or more of the company, and where it had not.

**Indian funds' deals as a portfolio**, since they led 2024 to 2026 (`docs/FRAMEWORKS.md`): Rs 500 Cr or more, 25 slots, six months, waiting money in cash, from Jul 2010, 2020 and 2024, against 200
portfolios of random companies of the same size of trading, and of random ones also within 5% of their high.
**It earns a place beside insiders** if it beats the Nifty 500 from 2010 and from 2020, and is ahead of 90% of the random strong ones in both.
