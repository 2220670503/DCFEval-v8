"""Render complete, human-readable task contracts from original case specifications."""

from .valuation import ANNUAL, COLS, SEGMENT, SPECIAL_PARAMETERS, TOTAL, UPGRADE_CHECKS, case_control, operating_drivers, upgrade

OPERATIONS = {
    "subscription": (
        "Start from 2025 closing active accounts. Each year, lose opening accounts times churn_rate and add "
        "new_accounts to obtain closing accounts. Use the average of opening and closing accounts times "
        "annual_price (USD/account/year), divided by 1,000,000. Carry unrounded account counts."
    ),
    "retail": (
        "Start from 2025 closing stores. A closure happens at the start of the period and earns zero sales that year. "
        "Surviving opening stores earn full annual_sales_per_store (USD millions per store). New openings earn "
        "first_year_factor times that amount. Closing stores equal survivors plus openings. "
        "Treat those openings as mature opening stores in the following period."
    ),
    "capacity": (
        "Start from 2025 closing installed capacity. Add capacity_additions at the start of the listed year. "
        "Annual units sold equal the lesser of demand and closing installed capacity times utilization. Multiply "
        "by unit_price (USD/unit), then divide by 1,000,000. Carry unrounded units. Pay all expansion_capex "
        "in the year listed, on top of maintenance CapEx. Depreciate each expansion vintage straight-line, "
        "zero residual value, for expansion_life years, with a full first year in the CapEx year. "
        "Add active vintage depreciation to base depreciation in each year."
    ),
    "turnaround": (
        "Grow the prior **unscaled** annual run-rate revenue by growth, starting from 2025 revenue_run_rate. "
        "EBITDA is recognized revenue times (1 minus variable_cost_rate), less fixed_opex times period_fraction. "
        "Roll tax losses forward. Use the lesser of opening tax losses and nol_cap times positive EBIT. "
        "Cash tax is the positive part of EBIT less losses used, times tax_rate. A year with negative EBIT "
        "adds its loss to closing carryforward. Losses do not expire or offset another segment."
    ),
    "growth": (
        "Grow the prior **unscaled** annual run-rate revenue by growth, starting from 2025 revenue_run_rate. "
        "Keep the resulting annual run-rate for rolling into the next year's forecast."
    ),
}


def render(case):
    code = upgrade(case)
    controls = []
    for driver in operating_drivers(case):
        index = driver["segment"] + 1
        if driver["table"] == "forecast":
            year = case["segments"][index - 1]["forecast"][driver["period"]]["year"]
            source = f"the {year} row of segment_{index}_forecast.csv"
        else:
            source = f"segment_{index}_valuation.csv"
        controls.append(f"- `Controls!{driver['control']} = {driver['initial']}` for segment {index} "
                        f"`{driver['field']}` from {source}.")
    if code in ("11", "13", "14", "15"):
        field = SPECIAL_PARAMETERS[code][2]
        controls.append(f"- `Controls!B6 = {case_control(case)[1]}` for `{field}` from segment_1_valuation.csv.")
    elif code == "12":
        controls.append("- Enter the qualifying ownership from associate_ownership_note.csv in `Controls!B6` as an editable "
                        "decimal. Divide the qualifying basis-point amount by 10,000. Use the editable input in the bridge.")
    editable_controls = "\n".join(controls)
    opening_nwc = ("Use opening_nwc_at_valuation from each segment's valuation CSV as the actual first-period opening NWC."
                   if case["valuation_date"] != "2025-12-31" else
                   "Use 2025 operating_nwc as first-period opening NWC.")
    segment_blocks = []
    for i, s in enumerate(case["segments"], 1):
        terminal = ("Start from first terminal year normalized FCFF divided by (WACC minus terminal_growth)."
                    if s["method"] == "perpetuity" else
                    "Start from the last explicit forecast year's operating EBITDA times exit_multiple. "
                    "The last forecast period is a full year.")
        operations = OPERATIONS[s["family"]]
        if "associate_income" in s["forecast"][0]:
            operations += (
                " The management ebitda_margin embeds equity-accounted associate income. Subtract associate_income"
                " times period_fraction from EBITDA before computing EBIT, cash taxes, FCFF and the multiple base."
                " Use the approved associate_earnings_note.csv row for each forecast year. Convert the annual run-rate"
                " from USD thousands to USD millions. The resulting amount is unaffected by Controls!B2."
                " The normalized terminal_margin excludes associate income."
            )
        if "terminal_roic" in s["params"]:
            terminal += (
                " terminal_roic is the positive after-tax return on incremental capital in steady state."
                " Compute total ongoing net reinvestment as normalized NOPAT times terminal_growth / terminal_roic."
                " Normalized FCFF equals normalized NOPAT less that total. It includes net investment in fixed"
                " assets and recurring working capital. Apply the one-time NWC transition separately."
            )
        if code == "14":
            terminal += " Apply the two-year transition described below before the stable perpetuity begins."
        if s["family"] == "turnaround":
            terminal += (
                " Value residual tax losses as a separate finite tax asset and add it to terminal value."
                " For each terminal year, use the lesser of remaining losses and nol_cap times positive normalized EBIT."
                " After the first terminal year, EBIT grows at terminal_growth, which is nonnegative in this case."
                " Multiply losses used by tax_rate and discount each tax saving to forecast end at WACC from its"
                " terminal year-end. Continue until exhausted. If normalized EBIT is nonpositive, assign zero value."
                + (" The exit multiple prices normalized operations before the benefit of the residual tax losses."
                   if s["method"] == "multiple" else "")
            )
        segment_blocks.append(
            f"### Segment {i} — {s['name']}\n\n"
            f"Use segment_{i}_historical.csv and segment_{i}_forecast.csv. Separate company-wide assumptions reside in "
            f"bridge.csv and each segment's capital structure and terminal inputs reside in segment_{i}_valuation.csv.\n\n"
            f"{operations}\n\n**Terminal value.** {terminal}"
        )

    forecast_rows = len(case["segments"][0]["forecast"])
    end = COLS[forecast_rows - 1]
    segment_end = COLS[len(case["segments"]) - 1]
    end_year = case["segments"][0]["forecast"][-1]["year"]
    annual = "\n".join(f"| B{row}:{end}{row} | {label} | USD millions |" for row, (_, label, _) in ANNUAL.items())
    segments = "\n".join(f"| B{row}:{segment_end}{row} | {label} | {'Decimal rate' if row == 21 else 'USD millions'} |"
                         for row, (_, label, _) in SEGMENT.items())
    totals = "\n".join(f"| B{row} | {label} | {'USD/share' if row == 33 else 'USD millions'} |"
                       for row, (_, label, _) in TOTAL.items())
    timing = ("Discount forecast FCFF at the **midpoint** of each modeled period, using cumulative elapsed "
              "years through that period end less half that period's fraction."
              if case["discount_timing"] == "mid" else
              "Discount forecast FCFF at each **period end**, using cumulative elapsed years through that period end.")
    blocks = "\n\n".join(segment_blocks)
    segment_labels = ", ".join(f"`{COLS[i]}20 = {s['name']}`" for i, s in enumerate(case["segments"]))
    bridge = ("Add surplus cash, defined as cash less operating_cash_required and customer_cash_held. "
              "Operating cash supports the forecast. Custodial cash has an offsetting obligation excluded from stated "
              "debt and operating balances. Add non_operating_assets and associate_ownership times "
              "associate_equity_value_100pct. The associate's equity value already reflects its financing, "
              "and non_operating_assets excludes the associate stake."
              if "associate_ownership" in case["bridge"] else "Add cash and non-operating assets.")
    additions = additional_requirements(code)
    interface = "grading interfaces" if additions else "two small grading interfaces"
    normal_terminal = ("After the two finite transition years, grow the last transition year's revenue by terminal_growth."
                       if code == "14" else
                       "Calculate the first terminal year's revenue from the last **scaled annual run-rate revenue** grown by terminal_growth.")
    prompt = f"""# {case['company']} standalone DCF

Build a formula-driven discounted cash flow workbook as of **{case['valuation_date']}**, starting from a blank workbook.
The only source is the fictional company data under `/app/data/`. The task container runs offline.
Submit exactly one Excel workbook at `/app/output.xlsx`. The model and its inputs must be self-contained in the workbook.
You choose the sheets, schedules and layout needed to support the {interface} below.

Amounts are in USD millions unless stated. Rates in the CSV inputs are decimals. Use the 2025 historical row as
the run-rate benchmark. Use the valuation-date opening NWC convention below. Carry full precision
throughout and express expense, CapEx and tax outflows as positive values. NWC increases are positive uses of cash.
The forecast covers 2026 through {end_year}. Preserve the calendar year labels and use the supplied period fractions.

## Operating forecast

{blocks}

## Common forecast conventions

- Apply `Controls!B2` once to the calculated **unscaled** annual run-rate revenue in each forecast period.
  Multiply the resulting scaled annual run-rate by period_fraction to obtain recognized revenue. The scale does not change
  historical values, units, demand, fixed operating expenses or expansion spending.
- For segments with an ebitda_margin input, apply it to recognized revenue and make any segment-specific adjustment. Base depreciation and
  maintenance CapEx are their respective forecast rates times recognized revenue.
- Closing operating NWC equals **scaled annual run-rate revenue** times nwc_rate, even for a stub.
  NWC investment is closing less opening. {opening_nwc}
- EBIT is EBITDA less all depreciation. Except where the segment instructions specify tax losses, cash taxes are
  tax_rate times positive EBIT and the tax loss carryforward is zero. FCFF is EBIT less cash taxes, plus all
  depreciation, less total CapEx and the increase in operating NWC.
- Use CAPM for cost of equity. Weight it by one minus debt_weight. Weight the after-tax debt cost by debt_weight.
  Add `Controls!B3` to that segment WACC as an absolute rate adjustment. {timing}
- {normal_terminal}
  Derive normalized EBITDA and D&A using the corresponding terminal ratios. Apply the full tax rate to
  normalized terminal EBIT without tax loss credits. When terminal_capex_rate is supplied, compute CapEx with it
  and compute recurring NWC investment as terminal_nwc_rate times the increase in annual run-rate revenue.
  When terminal_roic is supplied, use its segment-specific reinvestment convention. Report normalized terminal FCFF
  even for a multiple exit. Report zero residual tax shield for segments without tax losses.
- For a perpetuity, compute the one-time transition investment as terminal_nwc_rate times the final scaled run-rate
  revenue, less the actual closing forecast NWC balance. A negative investment is a cash release. Treat this adjustment
  as a separate cash flow at the **end of the first terminal year**. Subtract its value discounted for one year at WACC
  from the perpetuity value at the forecast end. Keep the normalized terminal FCFF free of this one-time adjustment.
  For an exit multiple, report zero transition investment.
- When WACC is at or below −100%, or when WACC is at or below terminal_growth for a perpetuity segment, return
  the Excel `#N/A` error (use `NA()`) for that segment's terminal value, PV of terminal value and enterprise value.
  Propagate that error to consolidated enterprise value, equity value and value per share. Calculate unaffected
  segments normally.
- Value each segment separately. Discount its terminal value over total elapsed years **to the last forecast period end**
  even when its interim FCFF uses midpoint discounting. Enterprise value is the sum of each segment's PV of FCFF and PV
  of terminal value. Apply bridge.csv only once at the consolidated level. {bridge} Subtract
  debt and non-controlling interests. Divide equity value by diluted_shares_m for USD per share.

## Workbook interface

Enter numeric inputs `Controls!B2 = 1.0` and `Controls!B3 = 0.0` in the submitted base case. Enter the following
source inputs as editable numeric cells and link them to their respective roles in the model.

{editable_controls}

Leave other source inputs at their stated values. The evaluator changes controls independently and jointly
in copies, including checking quantities that should stay constant. Use live Excel formulas for all mapped numeric
results, including a zero tax-loss or one-time investment result where applicable. Use formulas supported by Excel and Calc.
No macros, external workbook links, data connections, or add-ins are needed.

On `Results`, forecast columns B through {end} run from 2026 through {end_year}. Use these segment labels on
`Results` and keep the corresponding values in the same columns: {segment_labels}.
Use underlying numeric values without manually rounding to the displayed number format.

Use numeric calendar years in `Results!B5:{end}5`. The model's enterprise, equity and per-share values must all be correct
across the checked scenarios for a score above 0.80.

| Results cells | Consolidated annual checkpoint | Unit |
|---|---|---|
{annual}

| Results cells | Segment checkpoint | Unit |
|---|---|---|
{segments}

| Results cells | Consolidated valuation | Unit |
|---|---|---|
{totals}
"""
    if code == "15":
        prompt = prompt.replace("USD millions", "LCR millions").replace("USD/share", "LCR/share").replace("USD per share", "LCR per share")
        prompt += "\nLCR is the fictional local currency of the company. All ordinary output cells above use that currency.\n"
    return prompt + additions


def additional_requirements(code):
    if code == "09":
        return """
## Two-dimensional valuation sensitivity

On Results, use A53:A55 for Infrastructure Software WACC in ascending order at its current rate minus 100 basis points,
its current rate, and its current rate plus 100 basis points. Rates are decimals. Use B52:D52 for the current Aftermarket
Services exit multiple minus 1.0x, the current multiple, and the current multiple plus 1.0x, in that order.

Fill Results!B53:D55 with live formulas for consolidated USD per share at each combination. For the software segment,
recompute the present value of both forecast FCFF and the terminal value at the row WACC, including the one-time
terminal working-capital investment. Keep the services discount rate at its current value. For the services segment,
use the column multiple and hold the software valuation independent of that multiple. Apply the same consolidated
equity bridge to every cell. C54 should equal B33 under valid current assumptions. Return a real Excel `#N/A` for a cell
with an invalid segment discount rate, applying the ordinary WACC rules separately at each combination.
"""
    if code == "11":
        details = """
## Terminal timing reconciliation

Independently calculate the same enterprise value with one extra explicit year. End the original forecast on the
original date and keep its FCFF unchanged. In the extra year, take normalized first stable-year FCFF less the
one-time NWC transition as a single year-end flow. The normal FCFF grows by terminal_growth in each following year.
Evaluate the remaining perpetuity at the end of that extra year using the second stable year's normalized FCFF,
then add the extra year's cash flow and discount both from that same date. The transition is paid once at its
original date. Have B55 depend on the amounts reported in B53 and B54. Report B55 minus B31 in B56.
The verifier may replace B53 and B54 in an audit copy to check the link. Return real Excel `#N/A` in B54:B56
if the perpetuity WACC is invalid.
"""
    elif code == "12":
        details = """
## Source notes and adjustments

For the treasury and ownership notes, select the **approved** rows as of the valuation date. `as_of` is an integer
in YYYYMMDD format. The same date may have a draft and the prior date may have an approved version. Draft and
prior-date rows are superseded for this valuation. Divide all USD thousands amounts by 1,000.

- From treasury_note.csv, use `reported_cash`, `required_operating_cash`, and `custodial_customer_cash` to calculate
  the surplus cash included in equity value.
- From associate_ownership_note.csv, use the fair value of the associate's full equity and the approved ownership.
  Select the fair-value column. The carrying amount is a historical book value.
- Use the qualifying annual associate income from associate_earnings_note.csv to reconcile management's reported
  EBITDA to operating EBITDA for each forecast year. The management forecast provides the reported margin.
  Show the final forecast year's reported EBITDA and the positive amount of associate income removed.
"""
    elif code == "13":
        return """
## Financing and direct equity valuation

Use full annual periods and year-end cash flows. Assume the target market debt ratio equals debt_weight at the valuation
date and every year-end, including the stable period. All value is attributable to operating assets. Cash, non-operating
assets and NCI are zero. Compute opening debt at the valuation date from the target ratio and operating EV.

Calculate remaining operating EV immediately after each year's cash flow. At the final forecast year-end this is terminal
value. Work backward by adding the next year's FCFF to next year's remaining EV and discounting that sum for one year
at WACC. Closing market debt equals the relevant remaining EV times debt_weight. Net borrowing equals closing less opening
debt. Apply pretax_debt_cost to opening debt. The interest deduction is fully usable at tax_rate.

FCFE equals FCFF minus after-tax interest plus net borrowing. Discount FCFE at cost of equity. For this case only, assign
the entire parallel WACC adjustment to cost of equity by adding Controls!B3 divided by (1 minus debt_weight) to CAPM.
Debt cost is fixed when that adjustment changes. The first stable-year debt balance grows at terminal_growth and its
interest is calculated on final forecast closing debt. Compute equity terminal value using first stable-year FCFE and
cost of equity minus terminal_growth. There is no standalone NWC transition because the terminal and final forecast
NWC rates match. The direct FCFE value should reconcile to operating EV less valuation-date market debt.
Have B54 depend on the forecast FCFE cells in row 53 and first stable-year FCFE in B56. The verifier may replace
some of those reported cash flows in an audit copy to check the valuation link.

Return Excel `#N/A` for B54:B56 and B58 if WACC is invalid. A direct equity perpetuity with cost of equity at or below
terminal_growth is also invalid. Return Excel `#N/A` in B54 and B55 in that case.

| Results cells | Additional checkpoint | Unit |
|---|---|---|
| B52:F52 | Year-end market debt | USD millions |
| B53:F53 | Forecast FCFE | USD millions |
| B54 | Direct FCFE equity value | USD millions |
| B55 | Direct FCFE value less B32 | USD millions |
| B56 | First stable-year FCFE | USD millions |
| B57 | Adjusted cost of equity | Decimal rate |
| B58 | Valuation-date market debt | USD millions |
"""
    elif code == "14":
        details = """
## Two finite transition years and the stable perpetuity

After the last explicit forecast year, model two full transition years. Grow the preceding annual revenue by that year's
fade_growth input. Apply terminal_margin and terminal_da_rate to that year's revenue to determine EBIT. Apply the normal
tax rate. For each transition year, net reinvestment is that year's NOPAT times its fade_growth divided by its fade_roic.
The stable growth year uses terminal_growth and terminal_roic. All these net reinvestment amounts include recurring net
fixed asset and working-capital investment. There is no standalone transition adjustment because the NWC rates match.

Use the same WACC. Only stable growth enters the perpetuity denominator. Discount the first transition-year FCFF by
one year, the second transition-year FCFF by two years and the stable perpetuity from the second transition year-end to
the last explicit forecast year-end. Their sum is Results!B25. B22:B24 show the **first stable year**, after both
transition years. The explicit forecast columns end before the transition begins. Return Excel `#N/A` in B54 if
the stable perpetuity is invalid.
"""
    elif code == "15":
        return """
## Valuation in local currency and USD

Use the supplied constant nominal inflation rates to define the exercise's exchange-rate path. The quoted rate is USD
per LCR. Let q = (1 + inflation_usd) / (1 + inflation_local). At year-end t the exchange rate is the valuation-date
spot USD per LCR times q raised to t. A smaller quote means each LCR buys fewer USD. Full years and year-end timing apply.

Build a second valuation by translating each forecast year's FCFF at that year's exchange rate. Derive the USD nominal
WACC as (1 + adjusted local WACC) times q minus 1. Derive USD stable growth as (1 + local terminal_growth) times q minus 1.
Translate both normalized first stable-year FCFF and the one-time NWC transition at the first stable year-end exchange
rate. Compute the normalized USD perpetuity at forecast end and subtract the translated transition discounted for one
year in USD. Discount all future USD cash flows at USD WACC. B55 equals local operating EV translated at spot, and B56
equals B54 minus B55. For USD per share, bridge USD EV using the valuation-date amounts at spot and divide by diluted shares.
If the USD perpetuity is invalid, return Excel `#N/A` for B54:B57. The corresponding local perpetuity is invalid under
the same assumptions.
Have B54 depend on the translated forecast cash flows in row 59 and USD stable growth in B53. The verifier may replace
some of those reported inputs in an audit copy to check the link.

| Results cells | Additional checkpoint | Unit |
|---|---|---|
| B52 | USD nominal WACC | Decimal rate |
| B53 | USD stable growth | Decimal rate |
| B54 | Operating EV from translated cash flows | USD millions |
| B55 | Operating EV from local valuation at spot | USD millions |
| B56 | B54 less B55 | USD millions |
| B57 | USD per diluted share from the direct USD valuation | USD/share |
| B58:G58 | Exchange rate at each forecast year-end | USD per LCR |
| B59:G59 | Translated forecast FCFF | USD millions |
"""
    else:
        return ""
    return details + "\n| Results cell | Additional checkpoint | Unit |\n|---|---|---|\n" + "\n".join(
        f"| {cell} | {label} | USD millions |" for cell, label in UPGRADE_CHECKS[code].items()
    ) + "\n"
