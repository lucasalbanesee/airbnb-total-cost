# Stress test: cheapest vs best total (random inputs, not real users)

- Script: `python -m src.stress_test` · seed 20261209 · 2,000 scenarios · 4 values of time each (one is 0) · run time 6.4 min
- Each scenario: random nights 1-14, guests 1-8, budget (10-300 EUR per guest per night, log-uniform), premium 0-100, random tags or explicit sights, both mobility options, any room type or one of the data's room types, separate bedrooms for 3+ guests.
- Scenarios with no listing that fits the budget/group (app shows a message): 772 / 2,000 (38.6%)
- Scenarios with more sights than the nights allow (6 a day; app now shows a message, before the fix it crashed): 167 / 2,000 (8.3%)
- Checked rows (scenario x value of time, with results): 4,244

## How often the cheapest is also the best total

- Overall: **2,192 / 4,244 (51.6%)**
- Different listings with the same nightly price: 0 / 4,244 (0.0%)

By guests:

| guests | rows | cheapest = best |
|---|---|---|
| 1 | 704 | 73.7% |
| 2 | 788 | 39.0% |
| 3 | 492 | 70.5% |
| 4 | 408 | 22.3% |
| 5 | 492 | 72.2% |
| 6 | 400 | 56.5% |
| 7 | 464 | 46.6% |
| 8 | 496 | 26.4% |

By value of time (EUR/hour per person):

| value of time | rows | cheapest = best |
|---|---|---|
| 0 | 1,064 | 83.9% |
| 0-5 | 350 | 78.9% |
| 5-10 | 297 | 67.7% |
| 10-20 | 655 | 45.2% |
| 20-30 | 603 | 40.0% |
| 30-50 | 1,275 | 22.4% |

Scenarios where a pricier stay never wins up to EUR 50/hour: 157 / 1,061 (14.8%)

## Invariants

- inv1 best total > cheapest total: **0 failures**
- inv2 best price < cheapest price: **0 failures**
- inv3 cash at v=0: **0 failures**
- inv4 recompute: **0 failures**
- inv5 NaN: **0 failures**
- inv6 break-even line: **0 failures**
- crash: **0 failures**
- shortcut != engine: **0 failures**

## Odd cases found

- Cheapest = best (counts above): FIXED 2026-12-09. The page no longer compares a listing with itself; it shows the closest alternative and the break-even line (checked by invariant 6).
- Cheapest = best with NO pricier listing to compare with: 196
- Best is a different listing but the total saving rounds to EUR 0.00: 0
- Best is a different listing with the SAME nightly price (verdict now says 'another listing at the same nightly price'): 0
- A real difference smaller than EUR 0.005 that the table would show as +0.00: 0
- Full-engine runs with a decimal value of time where a pricier stay wins: 580. FIXED 2026-12-09: the value is now shown as typed (22.3, not 22); invariant 4 checks the verdict text.
