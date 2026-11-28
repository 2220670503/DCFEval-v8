# Pine Junction Airfreight concession valuation

Build a new, self-contained formula-driven Excel workbook using the three CSVs in `/app/data`.
Submit `/app/output.xlsx`. Choose all supporting sheets and layout. Use the public coordinates
below for grading. Work offline. The workbook must not require a template, macro, or external link.
Amounts are USD millions except per-share amounts. Shares are in millions. These are fictional
contract and tax rules.

## Authority and valuation date

`case.csv` gives fixed case facts. Select the authoritative record for each required term from
`notices.csv`. Use records with status `approved`, published by the information cutoff (inclusive)
and effective by `economic_as_of` (inclusive). Among eligible records for a term, use the most recent
publication date. Prefer the greater numeric record ID on a tie. The ledger contains drafts,
withdrawn records, future effective provisions, and retrospective revisions. Changing the information
cutoff reconstructs assumptions known at that cutoff for the same economic valuation date.
Convert USDk to USDm, pct to decimal (divide by 100), and bp to decimal (divide by 10,000).
USDm and decimal values need no conversion. Show both the chosen record ID and the converted value.
If a term has no eligible record, return actual Excel `#N/A` for its ID and amount and for dependent
valuations. Continue to report terms that can be supported at that cutoff.

The period-1 close is `first_close` years from the valuation date. Closes 2 and 3 are one and two
years later. `tape.csv` contains amounts for each entire period, already shortened for the stub.
The spot quote for a period is an annual-effective rate from valuation date to that close. Apply
the parallel decimal rate shift to each spot rate. Between closes, use the ratio of the discount
factors implied by those time-0 spot rates. Every ordinary operating and settlement cash flow
occurs at a close. Nonpositive shifted spot compounding bases make the DCF unavailable.

Down is state 0 and Up is state 1. The period-1 up probability is `initial_up`. A tape row's
`conditional_up` is the probability of being Up at the next close, conditional on the current
row's period and state. Period-3 transition fields are unused. Add the probability shift to each
used probability separately, with a floor of zero and a ceiling of one. These pricing probabilities
are supplied for use with the stated discount factors. The tape does not imply that tax or working
capital histories converge when two paths reach the same observed state.

## Operating and tax schedule

Apply the revenue multiplier in every period. Multiply revenue by the state's contribution rate
and subtract fixed operating costs for EBITDA. Baseline D&A and maintenance capex are the given
amounts. Closing operating NWC is revenue times the state's NWC rate. Deduct changes in NWC, starting
from `opening_nwc`. Include taxes on the cash basis specified below. No debt cash flow is in FCFF.

The expansion right is exercised immediately after ordinary period-1 operations and tax at that
close. Exercise pays the approved expansion cost times its control. An expanded asset increases
revenue by the `expansion_revenue_lift` proportion and incurs `expansion_fixed_opex` in each
subsequent operating period. The base contribution rate still applies to all of its revenue, and
NWC follows expanded revenue. There is no incremental maintenance capex. Apply the stated
incremental tax D&A fractions to the actual expansion outlay in periods 2 and 3. No immediate
deduction applies to the expansion outlay. On disposal, unrecovered expansion basis is cost
less expansion D&A through the sale period.

The two acquired opening loss lots may last through periods 1 and 2 respectively, expiring at
the end of the specified period after potential use. A trading or disposal loss becomes an
available local vintage the next period. Local vintages have no expiry within the explicit horizon.
Trading taxable income is EBITDA less baseline and incremental tax D&A. When selling, add the
disposal gain or loss to trading taxable income **before** calculating loss offsets and tax. Each
period offset at most the approved proportion of positive taxable income. Apply the limit across
all available lots combined. Consume acquired lots in expiry order and then local vintages from
oldest to newest. Cash tax applies to positive taxable income after offsets, with no carryback
or cash benefit from negative taxable income. Preserve vintages independently for each history.

## Decision rights and exit accounting

At the second close, after observing only the first two states, the operator may surrender its
license. Gross proceeds equal the state's `surrender_bid` times the approved `surrender_rate`
and the surrender bid multiplier. On any disposal, subtract the approved restoration cash cost.
Taxable disposal gain is gross proceeds less restoration, the tape's base `tax_basis` (already
after that period's base depreciation), and remaining expansion basis when applicable. Separately
receive full closing NWC at book value, with no taxable gain on it. Count the period's trading
cash flows, change in NWC and full NWC release once. With surrender, all later cash flows stop.

At that second close, compare total cash if surrendered with current trading cash on the hold
branch plus its conditionally expected third-close value, discounted back to close 2. Hold on a
tie. At close 1, after observing its state, select Keep or Expand from the expected value of
optimal later decisions. Keep on a tie. Neither decision can use a future realized state.
The best precommitted expansion policy instead selects a single Keep/Expand choice before the
first state is observed, while preserving the same optional later decisions and exercise timing.
Calculate both policies' time-0 EV. Include valuation-date excess cash and debt in the signed
equity bridge once. Apply the floor only when reporting common equity and per-share values.

## Third-close contract

At close 3 a surviving operator chooses handover or a two-year run-off renewal after observing the third state. Handover disposes for terminal_bid times approved terminal_bid_scale under ordinary disposal rules. Renewal uses ordinary close-3 operating cash and tax with no disposal. Pay the approved renewal_fee at close 3. The fee is non-deductible. The fixed supplied run-off FCFF at closes 4 and 5 is already after tax and reinvestment. The old tax basis and losses entirely lapse at the handoff. The close-3 NWC remains committed and is recovered once together with renewal_end_receipt at close 5. There is no additional activity or tax at that settlement. Discount from closes 4 and 5 to close 3 using the approved annual renewal rate plus the parallel shift. A nonpositive compounding base makes the DCF unavailable. Choose the greater total close-3 value, including trading cash and tax. Handover on a tie.

## Output and recalculation

Use numeric base inputs in Controls. A literal formula such as `=1` is equivalent to a numeric
constant for this input interface. The evaluator will replace controls in disposable test copies.
Every reported result below requires a live formula. The three policy flag columns accept 0/1
or equivalent Excel booleans. Limited output coordinates are fixed. Other cells and sheets are
at your discretion. Retain full computational precision. A failure in a key valuation,
policy, independent reconciliation or evidence output caps the score at 0.70.

| Control | Description |
|---|---|
| `Controls!B2 = 1` | Revenue multiplier |
| `Controls!B3 = 0` | Parallel rate shift, decimal |
| `Controls!B4 = 1` | Surrender bid multiplier |
| `Controls!B5 = 0` | Additive up-probability shift |
| `Controls!B6 = 1` | Expansion cost multiplier |
| `Controls!B7 = 20260930` | Information cutoff as YYYYMMDD |

For the independent forward EV, use the chosen policy's realized cash flows in Paths, then compute
unconditional expected cash flows at the three dates in Results!B14:B16. Discount those reported
values using B18:B20 and report the sum in B9. B6 must be computed using the backward decision
values, with no reference to that forward aggregation. The verifier may replace B14:B16 to check
these two dependencies. If the rates make the DCF unavailable, report actual Excel `#N/A` as
adaptive EV, independent forward EV and equity per share. Source evidence remains available.

### Evidence

Place the selected record ID in column B and its converted numeric amount in column C.

| Row | Term |
|---|---|
| 6 | tax_rate |
| 7 | loss_limit |
| 8 | expansion_cost |
| 9 | surrender_rate |
| 10 | restoration |
| 11 | terminal_bid_scale |
| 12 | renewal_fee |
| 13 | renewal_rate |

### Results

| Cell | Measure |
|---|---|
| B6 | Adaptive enterprise value |
| B7 | Best enterprise value precommitting expansion policy |
| B8 | Value of observing period 1 before expansion |
| B9 | Independent forward enterprise value |
| B10 | Backward less forward enterprise value |
| B11 | Signed common equity bridge |
| B12 | Common equity floored at zero |
| B13 | Common value per share |
| B14 | Expected period 1 cash flow |
| B15 | Expected period 2 cash flow |
| B16 | Expected period 3 cash flow plus terminal continuation |
| B17 | Total path probability |
| B18 | Discount factor to first close |
| B19 | Discount factor to second close |
| B20 | Discount factor to third close |
| B21 | At period 1: Down, Keep |
| B22 | At period 1: Down, Expand |
| B23 | At period 1: Up, Keep |
| B24 | At period 1: Up, Expand |

### Paths

Rows 6–13 follow binary chronological paths 000, 001, 010, 011, 100, 101, 110, 111. Even if
surrender stops the financial path, retain the complete probability weighting of both third-state
leaves. Show zero for third-close cash and decisions on a surrendered path. The third-close
cash column includes any continuation value carried at the third close. The separate continuation
column excludes any same-date trading and disposal. In columns P and Q, report both second-close
candidate values using the expansion choice made at close 1, even if the displayed third state was
never reached economically.

| Column | Measure |
|---|---|
| B | Path probability |
| C | Expanded at first close |
| D | Surrendered at second close |
| E | Renewed at third close |
| F | Period 1 cash flow net of expansion outlay |
| G | Period 2 cash flow including surrender |
| H | Period 3 cash flow plus terminal continuation |
| I | Period 1 cash tax |
| J | Period 2 cash tax |
| K | Period 3 cash tax |
| L | Second acquired loss lot used in period 2 |
| M | Period 1 local loss lot used in period 3 |
| N | Additional continuation PV at period 3 |
| O | Period 2 settlement before cash tax |
| P | Hold candidate value at period 2 |
| Q | Surrender candidate value at period 2 |
