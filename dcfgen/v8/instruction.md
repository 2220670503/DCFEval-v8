# {sector} concession valuation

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

{terminal}

## Output and recalculation

Use numeric base inputs in Controls. A literal formula such as `=1` is equivalent to a numeric
constant for this input interface. The evaluator will replace controls in disposable test copies.
Every reported result below requires a live formula. The three policy flag columns accept 0/1
or equivalent Excel booleans. Limited output coordinates are fixed. Other cells and sheets are
at your discretion. Retain full computational precision. A failure in a key valuation,
policy, independent reconciliation or evidence output caps the score at 0.70.

{controls}

For the independent forward EV, use the chosen policy's realized cash flows in Paths, then compute
unconditional expected cash flows at the three dates in Results!B14:B16. Discount those reported
values using B18:B20 and report the sum in B9. B6 must be computed using the backward decision
values, with no reference to that forward aggregation. The verifier may replace B14:B16 to check
these two dependencies. If the rates make the DCF unavailable, report actual Excel `#N/A` as
adaptive EV, independent forward EV and equity per share. Source evidence remains available.

### Evidence

Place the selected record ID in column B and its converted numeric amount in column C.

{evidence}

### Results

{results}

### Paths

Rows 6–13 follow binary chronological paths 000, 001, 010, 011, 100, 101, 110, 111. Even if
surrender stops the financial path, retain the complete probability weighting of both third-state
leaves. Show zero for third-close cash and decisions on a surrendered path. The third-close
cash column includes any continuation value carried at the third close. The separate continuation
column excludes any same-date trading and disposal. In columns P and Q, report both second-close
candidate values using the expansion choice made at close 1, even if the displayed third state was
never reached economically.

{paths}
