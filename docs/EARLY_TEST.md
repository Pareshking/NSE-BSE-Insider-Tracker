# The site's signals on 2010 to 2015, years that had no part in choosing them

Asked 27 Dec 2026 (owner: "Have a data from 2010 onwards so we can have proper Backtest"; "run the 2010 backtest once downloads finish"). **Written before
the first run.** Code: `insiders_clean/old_insider.py`, `scripts/early_test.py` (Price backfill, research = `early-check`, which prints counts of the data and no return, then
`early`; reads only). A rule changed after a result is written here with the reason, and the earlier result stays.

**Why it matters**: every signal was found on 2016 to 2025. These years are the first fair check of them.

## The data

- Insider trades: BSE's own table (`docs/CLEAN_LAYER.md`), each trade once. Prices: NSE, so only companies that traded on NSE, delisted ones included.
- **Public day**: BSE's date plus 7 days. BSE's date is when it was told; of 192 trades found in PDFs of 2010 to 2014, 77% were on its site that day or before and 99% within 7 days.
  Buying a week after the date is late for most, never early for more than one in a hundred. The signal and the 52-week high are read on that day, and the buy is at the next close.
- **Role**: 13(4A) is a promoter, 13(4) a director or officer; the company's own notice (13(6)) names no role, so the person's other filings or BSE's SAST table must. About half of
  market buys come only as such a notice. One whose role stays unknown is not used in the answer. "Officer" was wider in 1992 than KMP is now, so two together may be two managers.
- **Value**: shares times the close of the last trade day. Market cap: shares in issue from holdings and their percentages in the filings nearest in time.
- **Splits and bonuses**: NSE's wording of those years ('Bon 1:1/Fv Spl Rs.5tors.2') needed its own reader; found in the count of the data, before any return was worked out
  (State Bank, Asian Paints and some 20 others would have shown a false fall of 50% to 90%).
- **Left out and counted**: no side, quantity or day; a trade dated after it was told, or told over 180 days late; a mode that does not say market.

## The rules

The site's rule, unchanged from `docs/PORTFOLIO_TEST.md`: a promoter's buy of Rs 25 lakh or more within 5% of the 52-week high, and two or more decision-makers buying within 30 days; 25 equal slots;
six months; 0.25% each way; main board; Rs 10 lakh traded a day; waiting money earns nothing. **From 1 July 2010** (a 52-week high needs half a year of prices) **to 31 December 2015.**
That line is **the answer**, and beside it the same with companies of Rs 500 Cr or more, which is what the site does today.

**It passes if** it beats the Nifty 500, and is ahead of 95% of 200 portfolios of random companies of the same size of trading bought on the same days. If it only beats the
index, small companies did it, not insiders. Being ahead of the middle of random companies also within 5% of their high says whether insiders add to strength.

Shown beside it, not to choose from: near-high alone; two together alone; any insider buy; twelve months; waiting money in the Nifty 500; unknown holders of 5% or more read as owners;
each signal's six months against its peers; each year; and the answer without the 7 days, to show what trusting BSE's date would have claimed.

## What it cannot show

- Whether the signals work now. They faded after 2023, and a good result here does not undo that.
- No check on results, pledges or surveillance lists. No dividends, no tax, no effect of the buying on the price.
- The Nifty 500 before Feb 2012 is from the owner's other project (Pareshking/Paresh, `data/benchmarks.csv`), compared with NSE's own where both exist. No Smallcap 250 before then.

## The result (27 Dec 2026, run 52043499798, the first and only run of these rules)

**It passes, on both lines. But insiders added little beyond buying strong stocks, and one year made most of the money.**

| 1 Jul 2010 to 31 Dec 2015 | a year | worst fall | Nifty 500 | ahead of random, same trading size | ahead of random, also within 5% of their high |
|---|---|---|---|---|---|
| All sizes (the answer) | 17.8% | -48% | 8.1% (worst fall -32%) | 99.5% (middle 4.3%) | 68.5% (middle 16.3%) |
| Rs 500 Cr or more (the site today) | 13.3% | -41% | 8.1% | 98.5% (middle 5.2%) | **37%** (middle 14.4%) |

- **Against strength it does not stand out**: for Rs 500 Cr or more, random companies near their high did slightly better than the insider picks.
- **2014 made it**: all sizes +102% that year against +38%. Without 2014 it is about 4.5% a year against 2.4% (2.9% for Rs 500 Cr or more). It lost to the index in 2010, 2011 and 2013.
- 226 trades, 57% made money, middle trade +3.7%. Worst: Gitanjali -91%, Shree Ashtavinayak -88%, both bought near their high. No trade held a day of over 30%, so no missed split is in it.

| Year | 2010 (half) | 2011 | 2012 | 2013 | 2014 | 2015 |
|---|---|---|---|---|---|---|
| All sizes | 4.6 | -33.9 | 37.4 | -6.4 | 102.3 | 37.0 |
| Rs 500 Cr or more | 1.2 | -31.6 | 43.6 | -10.8 | 74.9 | 28.2 |
| Nifty 500 | 12.6 | -27.2 | 31.8 | 3.6 | 37.8 | -0.7 |

Shown beside it, a year (all sizes unless said): near-high alone 15.7% with a worst fall of -25%; two together alone 9.0%; any insider buy 9.8%; twelve months 14.8% (Rs 500 Cr or more: 18.8%); waiting money in the
Nifty 500 20.7%; unknown 5% holders as owners 18.3%; trusting BSE's date 16.5%. The spread between twelve and six months changes sign with size, so it chooses nothing.

Each signal, six months against its peers, after costs (low and high are the 95% range):

| Signal | cases | mean | low | high | beat peers |
|---|---|---|---|---|---|
| Promoter buy within 5% of the 52-week high | 248 | 8.1 | 3.0 | 13.1 | 58% |
| 2+ decision-makers within 30 days | 346 | 5.1 | 2.6 | 7.9 | 55% |
| Director or KMP buy | 242 | 5.1 | 1.9 | 8.3 | 53% |
| One person buys 0.15%+ in 30 days | 1,230 | 2.7 | 0.8 | 5.0 | 45% |
| Promoter or 5%+ owner buy | 1,457 | 1.9 | 0.3 | 3.7 | 47% |
| Promoter buy 30%+ below the high | 559 | -0.8 | -4.1 | 2.3 | 40% |
| Director or KMP **sale** | 642 | 5.4 | 3.3 | 7.2 | 58% |
| Promoter or 5%+ owner sale | 796 | 0.4 | -1.4 | 2.1 | 48% |

**What it says**: the two signals under Worth reading are also the two best buys in years that had no part in choosing them. A promoter's buy far below the high did not work. Director sales are no warning: those
shares beat their peers by as much as the director buys did, so a director's trade by itself says little either way.
