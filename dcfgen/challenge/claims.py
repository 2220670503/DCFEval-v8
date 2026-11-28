"""DCF equity-claim waterfall with endogenous conversion and option value."""

from itertools import product
from math import prod

from .common import COMMON, Case, draw, columns_for, template, input_row, safe

CONTROLS = (
    "Forecast EBIT multiplier",
    "Parallel discount-rate shift",
    "Existing common share count multiplier",
    "Convertible redemption multiplier",
)
METRICS = COMMON | {
    32: ("Equity budget before convertible and option allocation", "valuation"),
    6: ("Operating EBIT", "operations"),
    7: ("Cash taxes", "cash_flow"),
    8: ("Unlevered FCFF", "cash_flow"),
    9: ("Elapsed years from valuation date", "valuation"),
    10: ("Cumulative discount divisor", "valuation"),
    53: ("Value allocated to existing common shares", "valuation"),
    54: ("Value allocated to convertible holders", "valuation"),
    55: ("Convertible conversion flag", "operations"),
    56: ("First option tranche intrinsic claim", "valuation"),
    57: ("Second option tranche intrinsic claim", "valuation"),
    58: ("Third option tranche intrinsic claim", "valuation"),
    59: ("Unallocated residual budget", "valuation"),
}
DESCRIPTION = """
Value the operating business then allocate its equity budget among common, a convertible class
and three option tranches. This is a contractual, immediate intrinsic-value allocation with no
time value, fees or taxes on security exercise. USD millions and millions of securities except
USD per share, strikes and rates.

The first forecast period may be fractional. Each annual_rate is effective annualized within its own
period. Add the parallel shift to each annual rate and the separate stable_rate, then compound each
period factor (1 plus its shifted rate) to the power period_years. Discount each period's FCFF at its
end. Supplied EBIT, D&A, capital spending and NWC investment already cover that period. Apply the
EBIT control, compute tax only on positive EBIT, and calculate unlevered FCFF. Final period FCFF is a
full year. Apply growth once to obtain first stable-year FCFF and value its perpetuity at the last
explicit period-end using shifted stable rate. B31 equals B51 plus B52. B32 is the nonnegative equity
budget after adding cash and subtracting senior debt, before allocating convertible or option claims.

Existing common shares equal existing_shares times the share-count control. Convertible preferred is
senior to common with no other claims of its own. Its cash redemption equals redemption times its
control, and conversion instead pays convertible_shares times P. It chooses the larger amount, with
ties treated as redemption. If the budget is below redemption, common and all options get zero and
the convertible receives the entire budget. The holder cannot receive both redemption and conversion.

For option tranche j, value the net payoff as option_count_j times max(P minus strike_j, zero).
The common share price P is the nonnegative solution to the budget equalling existing common shares
times P plus the convertible payoff plus all three option claims, with the priority rule above.
Show the value allocated to each class and the residual B59 = B32 minus all values allocated.
Recalculate with changes to the share count and redemption. Use a self-contained formula solution
that avoids circular references and manual Goal Seek. You may solve by enumerating all active claim
sets or with a deterministic formula-based root finder. The reviewer may replace B32 to verify the
allocation re-solves and the operating EV remains unchanged. If the stable rate is at or below
growth, put real Excel #N/A in B31:B33.
"""


def make(slug, name, seed, rng):
    annual = []
    variant = seed % 3
    for i, g in enumerate((10, 16, 25, 33, 48)):
        period = (0.5, 0.75, 1)[variant] if i == 0 else 1
        annual.append(
            dict(
                year=2026 + i,
                period_years=period,
                ebit=round(draw(rng, g * 0.83, g * 1.14) * period, 4),
                da=round(draw(rng, 5, 9) * period, 4),
                capex=round(draw(rng, 6, 10) * period, 4),
                nwc=round(draw(rng, -1, 4) * period, 4),
                annual_rate=draw(rng, 0.099, 0.145),
            )
        )
    p = dict(
        cash=draw(rng, 9, 19),
        senior_debt=draw(rng, 70, 100),
        existing_shares=draw(rng, 13, 21),
        convertible_shares=draw(rng, 3.8, 6.2),
        redemption=draw(rng, 37, 62),
        count_1=draw(rng, 1, 2.6),
        strike_1=draw(rng, 3.3, 5.4),
        count_2=draw(rng, 2.1, 4.8),
        strike_2=draw(rng, 7.1, 9.5),
        count_3=draw(rng, 2.6, 5.5),
        strike_3=draw(rng, 11, 15),
        tax=draw(rng, 0.23, 0.28),
        growth=draw(rng, 0.018, 0.032),
        stable_rate=draw(rng, 0.088, 0.117),
    )
    return Case(
        slug,
        name,
        seed,
        annual,
        p,
        (1, 0, 1, 1),
        (1.23, 0.015, 1.21, 5),
        ((0.23, 0.021, 1.32, 1.24), (1.79, -0.019, 0.67, 0.50)),
    )


def allocate(p, budget, share_mult, redemption_mult):
    shares = p["existing_shares"] * share_mult
    redemption = p["redemption"] * redemption_mult

    def payoff(price):
        conversion = price * p["convertible_shares"]
        option_payoffs = [
            p[f"count_{i}"] * max(0, price - p[f"strike_{i}"]) for i in range(1, 4)
        ]
        return (
            shares * price,
            min(budget, max(redemption, conversion)),
            int(conversion > redemption),
            option_payoffs,
        )

    price = 0
    if budget > redemption:
        low, high = 0, budget / shares
        for _ in range(90):
            mid = (low + high) / 2
            common, conv, _, opts = payoff(mid)
            if common + conv + sum(opts) > budget:
                high = mid
            else:
                low = mid
        price = (low + high) / 2
    common, conv, flag, options = payoff(price)
    return dict(
        B33=price,
        B53=common,
        B54=conv,
        B55=flag,
        B56=options[0],
        B57=options[1],
        B58=options[2],
        B59=budget - common - conv - sum(options),
    )


def calculate(case, controls):
    scale, shift, share_mult, redemption_mult = controls
    p = case.parameters
    elapsed = 0
    factors = []
    cells = {}
    pv = 0
    for col, a in zip(columns_for(), case.annual):
        ebit = a["ebit"] * scale
        taxes = max(0, ebit) * p["tax"]
        cf = ebit - taxes + a["da"] - a["capex"] - a["nwc"]
        elapsed += a["period_years"]
        factors.append((1 + a["annual_rate"] + shift) ** a["period_years"])
        divisor = prod(factors)
        for row, v in enumerate((ebit, taxes, cf, elapsed, divisor), 6):
            cells[f"{col}{row}"] = v
        pv += cf / divisor
    terminal = (
        cf * (1 + p["growth"]) / (p["stable_rate"] + shift - p["growth"]) / divisor
    )
    ev = pv + terminal
    budget = max(0, ev + p["cash"] - p["senior_debt"])
    cells.update(B31=ev, B32=budget, B51=pv, B52=terminal)
    cells.update(allocate(p, budget, share_mult, redemption_mult))
    return cells


def invalid_controls(case):
    return (
        case.base[0],
        case.parameters["growth"] - case.parameters["stable_rate"] - 0.005,
        *case.base[2:],
    )


def peer_audit(case, baseline):
    budget = baseline["B32"] * 0.51 + 17
    checked = allocate(case.parameters, budget, *case.base[2:])
    return {"B32": budget}, {"B31": baseline["B31"], **checked}


def workbook(case):
    sheets, r, p, fields = template(case, CONTROLS, METRICS)
    cols = columns_for()
    shift = "Controls!$B$3"
    for i, col in enumerate(cols):
        prev = cols[i - 1]
        f = {name: input_row(fields, name, col) for name in fields}
        elapsed = "0" if i == 0 else f"{prev}9"
        divisor = "1" if i == 0 else f"{prev}10"
        formulas = (
            f"{f['ebit']}*Controls!$B$2",
            f"MAX(0,{col}6)*{p['tax']}",
            f"{col}6-{col}7+{f['da']}-{f['capex']}-{f['nwc']}",
            f"{elapsed}+{f['period_years']}",
            f"{divisor}*(1+{f['annual_rate']}+{shift})^{f['period_years']}",
        )
        r.update({f"{col}{row}": "=" + s for row, s in enumerate(formulas, 6)})
    debt = f"({p['redemption']}*Controls!$B$5)"
    shares = f"({p['existing_shares']}*Controls!$B$4)"
    r["B51"] = "=" + "+".join(f"{col}8/{col}10" for col in cols)
    stable = f"({p['stable_rate']}+{shift})"
    growth = p["growth"]
    r["B52"] = "=" + safe(
        f"{stable}<={growth}",
        f"{cols[-1]}8*(1+{growth})/({stable}-{growth})/{cols[-1]}10",
    )
    choices = {"A1": "Every affine claim set gives an upper bound on common price"}
    for row, (converted, *options) in enumerate(product((False, True), repeat=4), 2):
        amount = ["Results!B32"]
        if not converted:
            amount.append("-" + debt)
        variable = [shares]
        if converted:
            variable.append(p["convertible_shares"])
        for i, active in enumerate(options, 1):
            if active:
                amount.extend(("+", p[f"count_{i}"], "*", p[f"strike_{i}"]))
                variable.append(p[f"count_{i}"])
        choices[f"A{row}"] = "=" + f"({''.join(amount)})/({'+'.join(variable)})"
    sheets["ClaimSets"] = choices
    r.update(
        B31="=B51+B52",
        B32=f"=MAX(0,B31+{p['cash']}-{p['senior_debt']})",
        B33="=MAX(0,MIN(ClaimSets!A2:A17))",
        B53=f"=B33*{shares}",
        B54=f"=MIN(B32,MAX({debt},B33*{p['convertible_shares']}))",
        B55=f"=IF(B33*{p['convertible_shares']}>{debt},1,0)",
        B59="=B32-B53-B54-SUM(B56:B58)",
    )
    for i in range(1, 4):
        r[f"B{55 + i}"] = f"=MAX(0,B33-{p[f'strike_{i}']})*{p[f'count_{i}']}"
    return sheets
