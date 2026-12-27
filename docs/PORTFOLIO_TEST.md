# A portfolio of the site's signals from 2020, against the Nifty 500

Asked 26 Dec 2026 (owner: "can we run portfolio from 2020 using 20-30 stocks, equal weight and see if it beats the nifty 500?"). **Written before the
first run.** Code: `insiders_clean/portfolio_test.py`; run by the Price backfill workflow, research = `test` (it runs with the ten-year test, on the same prices and events). A rule changed after a result is
written here with the reason, and the earlier result stays.

## The rules

- **What it buys**: what "Worth reading" lists: a promoter's buy near the 52-week high on the day it was made public, and two or more
  decision-makers buying. Events, entry and "buyable" as in `docs/LONG_TEST.md` (first close after the public day).
- **25 slots, equal weight**: each buy is 1/25 of the portfolio that day. Not rebalanced. More names than slots: the near-high buy first, then
  the larger. Fewer names: the slot stays empty; money waiting earns nothing. Nothing weaker is bought to fill it.
- **Six months** (126 sessions), then sold, whatever happened. That is the horizon the ten-year test decides on.
- 0.25% cost each way. From the first session of 2020 to the last we hold. A share that stops trading is sold at its last price.
- Compared with the Nifty 500 **price** index; ordinary dividends are left out of both.

This first line is **the answer**. The rest is shown to see how fragile it is, not to pick the best: 20 and 30 slots; twelve months; waiting money in the
Nifty 500; after tax; near-high buys alone; all four kinds that held; without its five best trades.

## Is it the insiders?

Beating an index of large companies with small ones proves nothing about insiders. So 200 portfolios buy on the same days, in the same number, random
companies that traded about as much; and 200 more do so with companies that were also within 5% of their high. The insider portfolio must be ahead of
most of the second kind for the insiders to have added anything.

## What it cannot show

- **The signals were chosen on 2016 to 2025, and most of those years are in this test.** It is a picture of what the choice would have done, not a
  fresh check of it. Only what the site records from now on is.
- The site's other checks (falling revenue, pledges, surveillance lists) have no history before 2025 and are not applied.
- Every buy is made at the close with no effect on the price. NSE companies only.

## First run, 26 Dec 2026 (run 51936989391)

37.6% a year against 13.3% for the Nifty 500 and 20.4% for the Smallcap 250. **Not usable as it stands**: the stored filings end in December 2025, so it bought
nothing in 2026 and ended in cash; and it held SME shares, whose lots Rs 1 lakh often cannot buy and whose splits NSE's main list leaves out. Added after
seeing it, for those reasons: this year's filings from the site's own table; the same portfolio without the SME board, which is what the owner could have
bought and becomes the line to read; the names in a random order when slots are short; a start in each year; a look at every trade with a day of over 30%.
The rules of what is bought, how much, for how long and at what cost are untouched.

## Result, 26 Dec 2026 (run 51938523690)

From 1 Jan 2020 to 24 Dec 2026, percent a year before tax. **The line to read is the main board: 39.1**, worst fall -29.7, about 21 names held, 66% of 279
trades won.

| | A year | Worst fall | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---|---|---|---|---|---|---|---|---|
| **Main board only** | **39.1** | -29.7 | 62.5 | 70.0 | 27.9 | 59.8 | 48.3 | 11.1 | 7.7 |
| With SME shares (the rule as first written) | 41.1 | -29.7 | 62.5 | 70.0 | 27.9 | 62.4 | 52.2 | 14.5 | 10.4 |
| 20 slots / 30 slots | 40.0 / 40.8 | -34.4 / -26.1 | | | | | | | |
| Twelve months | 42.2 | -29.7 | 92.7 | 103.0 | 31.5 | 58.5 | 30.8 | 5.2 | 4.2 |
| Near-high alone | 33.8 | -17.8 | 38.1 | 103.1 | 20.0 | 52.4 | 46.0 | 2.8 | -0.9 |
| All four kinds that held | 29.5 | -48.1 | 25.6 | 111.6 | 10.5 | 62.4 | 34.8 | -7.8 | 2.6 |
| After tax (with SME) | 36.9 | -29.7 | 62.5 | 62.6 | 23.4 | 58.3 | 49.7 | 9.1 | 6.4 |
| Without its five best trades (with SME) | 36.5 | -29.7 | | | | | | | |
| Nifty 500 | 13.3 | -38.3 | 16.5 | 30.2 | 3.0 | 25.8 | 15.2 | 6.7 | -0.9 |
| Nifty Smallcap 250 | 20.4 | -43.8 | 24.2 | 61.9 | -3.6 | 48.1 | 26.4 | -6.0 | 7.1 |

- **Is it the insiders?** In part. Random companies of the same size of trading: 24.7 a year (middle of 200). Also within 5% of their high: 29.8, 5th to 95th
  22.6 to 36.7; the insider portfolio is ahead of 98% of them. So about 9 points a year from the insiders, the rest from small companies in a rising
  market and from strength.
- **It has faded.** Begun in 2020: 39.1 against 13.3. Begun in 2024: 16.2 against 6.8. In 2026 it made 7.7 against 7.1 for the Smallcap 250. 2026 is the only year that
  took no part in choosing the signals.
- Remus (-73%, June 2024) is an SME split NSE's list lacks, a false loss; no other trade has a day of over 30%.
- Names in a random order on days with more names than slots: 37.7 to 41.4.

# Insider buying alone, no rule about the price

Asked 26 Dec 2026 (owner: "Need a different Backtest, ignore near high etc rules, follow only signal"). **Written before the run.** Workflow: research =
`signal-only`; reads only.

- **What it buys**: any insider buy the site records, whatever the price has done: a promoter or 5%+ owner (Rs 25 lakh or more), a director or KMP (the same),
  one person buying 0.15%+ of the company, two or more decision-makers. No near-high rule and no kind preferred: with more names than slots the larger buy goes first.
- As before: 25 equal slots, bought at the first close after it was public, sold after six months, 0.25% each way, main board only, liquid enough to buy
  (Rs 10 lakh a day), from the first session of 2020.
- That line is **the answer**. Beside it: every buy held with no slots (spread equally on the first session of each month over all companies with a buy in the
  last six months), since 25 slots take only a part of the buys and which part is luck; sold when insiders' selling is made public instead of after six months;
  20, 30 and 50 slots; twelve months; after tax; each kind alone.
- **Is it the insiders?** 100 portfolios that buy random companies of the same size of trading on the same days.

## Result, 26 Dec 2026 (runs 51957105067, and 51957738478 for Rs 500 Cr and up)

Percent a year, 1 Jan 2020 to 24 Dec 2026, waiting money in cash.

| | All sizes | Worst fall | Rs 500 Cr or more on the day | Worst fall |
|---|---|---|---|---|
| **Any insider buy, 25 slots, six months (the answer)** | **21.4** | -47.4 | **23.2** | -47.7 |
| Every insider buy, no slots | 27.5 | -47.7 | 25.7 | -48.9 |
| Two or more together, 25 slots | 25.1 | -26.2 | 20.0 | -17.3 |
| Near-high and together (the earlier test) | 39.1 | -29.7 | 37.8 | -21.7 |
| Nifty 500 / Smallcap 250 | 13.3 / 20.4 | -38.3 / -43.8 | | |

- **The signal with no rule about the price did not clearly work in 25 slots**: ahead of 74% of random portfolios (80% from Rs 500 Cr). Buying all of them was ahead of
  100% (97%), by 4 to 6 points a year, so there is information, spread thin.
- **It has not worked lately**: begun in 2024, 1.1 a year (-0.4 from Rs 500 Cr) against 6.8 for the Nifty 500 and 8.2 for the Smallcap 250.
- **The largest buy first is not a good rule**: names in a random order made 27.9 (24.5 from Rs 500 Cr). A cluster or a 0.15% build-up carries no single
  value, so it went last on a crowded day.

# Rs 500 Cr and up against random strong shares

Asked 27 Dec 2026 (owner: "Yes", to running the missing Rs 500 Cr test). **Written before the run.** Workflow: research = `strength`; reads only. In 2010 to 2015 the site's rule from Rs 500 Cr
was ahead of only 37% of random companies also near their high (`docs/EARLY_TEST.md`); for 2020 to 2026 that was measured for all sizes only.

- **The rule is unchanged**: near-high and cluster buys, 25 slots, six months, 0.25% each way, main board, waiting money earns nothing, companies worth Rs 500 Cr or more on the day.
- **The answer**: from the first session of 2020, against 200 portfolios that buy, on the same days, random companies of the same size of trading, worth Rs 500 Cr or more and within 5% of their high.
  **The insiders add something if they are ahead of 95% of them.** The middle of the 200 says how much.
- Beside it: the same begun in 2024; all sizes; and random companies with no rule about their high.
- Known beforehand: about 37.8 a year from 2020, and that the signals were chosen on 2016 to 2025, so passing proves less than failing would.

## Result, 27 Dec 2026 (run 52048804501, the first run)

**It passes from 2020, and the lead is gone since 2024.** Percent a year; "strong" is within 5% of the high; 200 random portfolios each.

| | Insiders | Worst fall | Random strong, middle | 5th to 95th | Ahead of strong | Random, same size | Ahead of those |
|---|---|---|---|---|---|---|---|
| **Rs 500 Cr or more, from 2020 (the answer)** | **37.8** | -21.7 | 30.3 | 25.2 to 36.5 | **98%** | 27.0 | 99.5% |
| Rs 500 Cr or more, begun 2024 | 10.3 | -17.5 | 9.5 | 3.2 to 18.0 | **57.5%** | 6.1 | 82% |
| All sizes, from 2020 | 39.1 | -29.7 | 29.3 | 22.1 to 37.6 | 97% | 25.2 | 100% |
| All sizes, begun 2024 | 16.2 | -20.3 | 9.3 | 0.6 to 21.8 | 84.5% | 4.6 | 99.5% |

Nifty 500 and Smallcap 250: 13.3 and 20.4 from 2020; 6.8 and 8.2 begun in 2024. Rs 500 Cr or more by year, 2020 to 2026: 81.1, 73.4, 29.8, 53.4, 38.5, 7.1, 1.4.

- **With 2010 to 2015 (ahead of 37%) that is one good stretch of three** for the companies the site lists: 7.5 points a year ahead from 2020, 0.8 begun in 2024, 1.1 behind in 2010 to 2015. The good one is the stretch the
  signals were chosen on.
- Begun in 2024 is short: 86 trades. It cannot show that the lead is gone for good, only that it is not visible.
- Below Rs 500 Cr the insiders seem to add more (all sizes are further ahead in 2010 to 2015 and since 2024). That is a thing seen afterwards, not a test of its own.
- The random lines for all sizes are a new draw: 29.3 and 97% here, 29.8 and 98% in the run of 26 Dec. About 5% of the strong look-alikes had no match that day and stayed the insiders' own buy.
