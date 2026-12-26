# Which way of following the disclosed buying works best?

Asked 26 Dec 2026 (owner: "Ignore companies below 500 Cr and do one more test with only signal"; "insider plus others like block, bulk, MF, FPI, FII, big
sharks"; "one Backtest isnt enough to find best framework"; "check books, research papers ... rules for entry exit"). **Written before the first run.**
Code: `insiders_clean/frameworks.py`, `scripts/research_test.py` (Price backfill workflow, research = `frameworks`; reads only). A rule changed after a result
is written here with the reason, and the earlier result stays.

## What the research suggests

| Study | What it found | What is tested here |
|---|---|---|
| [Cohen, Malloy, Pomorski, "Decoding Inside Information"](https://www.nber.org/papers/w16454) (US) | Insiders who buy in the same month every year tell nothing; the others earned 0.82% a month | Any insider buy, less the routine ones (same calendar month in each of the three years before; judged by company, not person) |
| [Lakonishok and Lee](https://econpapers.repec.org/RePEc:oup:rfinst:v:14:y:2001:i:1:p:79-111) (US 1975-95) | Buys tell more than sales, and mostly in smaller companies; about 12 months | Twelve-month holding; buys with no insider sale nearby. The Rs 500 Cr floor may cost return for this reason |
| [Alldredge and Blank, summarised here](https://www.interactivebrokers.com/campus/traders-insight/securities/stocks/what-corporate-insider-buying-can-tell-investors-evidence-from-academic-research/) (US) | Insiders buying together do better than one alone | Two or more together |
| [Rangan, IIM Bangalore](https://repository.iimb.ac.in/bitstream/2074/14520/1/Rangan_ICFMCG_2016.pdf) (India) | What foreign institutions buy in a quarter tends to do worse afterwards | Foreign funds' deals alone, and only beside insiders |
| [Lee and Piqueira](https://ideas.repec.org/a/eee/empfin/v52y2019icp56-75.html) (US) | Insiders avoid buying near the 52-week high, and those trades do not predict returns | **Against our near-high rule.** The site's present rule is in the table like any other |
| [Bailey and Lopez de Prado](https://papers.ssrn.com/abstract=2460551) | Try enough versions and the best looks good by luck | Chosen on one stretch, checked on another; the best of as many random ones is shown |

Read from abstracts and summaries, not the full papers.

## The rules

Every framework: from the first session of 2020; main board; **worth Rs 500 Cr or more on the day it is bought** (shares in issue from the filings
nearest in time, times that day's price; a company whose size cannot be worked out is left out); Rs 10 lakh a day traded; bought at the first close after it
was public; 25 equal slots; the larger buy first; 0.25% each way. **Waiting money sits in the Nifty 500** here, so a framework with few names is judged on
its names and not on its cash. (The earlier portfolios kept it in cash.)

**17 entries.** Insiders: any buy; promoter or 5%+ owner; director or KMP; one person 0.15%+; two or more together; not a routine buyer; no insider sale in the 90 days
before; above its 200-day average; the site's present rule. Bulk and block deals of Rs 25 lakh or more: Indian funds; foreign funds; two funds within 30 days;
individuals; companies; big investors with a good record so far (proven only by deals already finished, `docs/LONG_TEST.md`). Both: insiders and a fund
within 90 days, bought when the second is public; insiders and a fund or proven big investor.

**5 exits.** 3 months; 6 months; 12 months; when insiders' selling is made public, 12 months at most; when it falls 25% from its peak, 12 months at most.

## How the winner is picked

- **Chosen on 2020-2023, checked on 2024-2026.** The entry is the best on average over the five exits, the exit the best on average over the entries (60 trades or
  more), so that one lucky cell cannot win.
- It **stands** only if in 2024-2026 it also beats the Nifty 500 and the Smallcap 250, and at six months is ahead of 95% of portfolios of random companies of Rs 500 Cr
  or more, with about the same trading, bought on the same days.
- Shown whatever it says: do the frameworks that led in the first stretch lead in the second? If not, picking the best one is picking luck.

## What it cannot show

- 2024-2026 is not untouched: the site's rules were chosen on 2016-2025.
- **Mutual funds and FPIs are here only through bulk and block deals.** Their month-end portfolios are stored from October 2025 and the quarterly shareholding from mid-2025,
  too short for a portfolio from 2020.
- Deals and filings on NSE only. No dividends, no tax, no effect of the buying on the price.
