"""APV with a cash sweep, an interest deduction limit, and maturity."""

from .common import (
    COMMON,
    Case,
    draw,
    columns_for,
    template,
    input_row,
    safe,
)

CONTROLS = (
    "EBIT multiplier",
    "Parallel operating discount-rate shift",
    "Discretionary cash sweep fraction",
    "Opening disallowed interest",
)
METRICS = COMMON | {
    31: ("Enterprise value including finite financing tax benefit", "valuation"),
    6: ("EBIT", "operations"),
    7: ("Opening debt principal", "cash_flow"),
    8: ("Coupon on opening debt", "cash_flow"),
    9: ("Interest deducted for tax", "cash_flow"),
    10: ("Unlevered cash tax", "cash_flow"),
    11: ("Unlevered FCFF", "cash_flow"),
    12: ("Mandatory principal repayment", "cash_flow"),
    13: ("Discretionary principal sweep", "cash_flow"),
    14: ("Closing debt after all repayments", "cash_flow"),
    15: ("Cash tax shield", "cash_flow"),
    16: ("Closing disallowed interest carryforward", "cash_flow"),
    17: ("Levered cash tax", "cash_flow"),
    53: ("PV of finite cash tax shields", "valuation"),
}
SERIES = tuple(range(6, 18))
DESCRIPTION = """
Use the supplied dated annual operating forecast and fixed-principal financing contract.
Amounts are in USD millions except per-share value. All flows occur at year end. The valuation date
is immediately before the first forecast year. The debt balance given at that date is also its
market value. Ignore transaction fees, distress costs and taxes other than those specified.

Multiply scheduled EBIT by the EBIT control. D&A, CapEx and NWC investment come from the forecast.
positive CapEx and NWC investment use cash. Unlevered cash tax is the tax rate times positive EBIT.
Unlevered FCFF is EBIT less unlevered cash tax, plus D&A, less CapEx and NWC investment.

Compute coupon on opening principal using that year's coupon rate. Current coupon and last year's
disallowed interest are available for deduction. Deduct no more than positive EBIT, the available
interest, and that year's fraction of positive EBITDA (EBIT plus D&A). Levered cash tax is the tax
rate times the positive part of EBIT less allowed interest. Carry unused interest forward in full.
Cash tax shield is unlevered cash tax less levered cash tax. An EBIT loss produces no refund or
ordinary loss carryforward. Disallowed interest has no value beyond the explicit horizon.

In years 1 through 4, repay the lesser of scheduled mandatory principal and opening principal.
In year 5, repay all remaining opening principal at maturity. After mandatory repayment, calculate
pre-sweep equity cash as unlevered FCFF plus cash tax shield less coupon and mandatory repayment.
Sweep the specified fraction of positive pre-sweep equity cash, up to principal still outstanding.
Use opening principal for all current-year coupon even if debt is fully repaid at year end.

Discount unlevered explicit FCFF and the unlevered growing perpetuity at unlevered_rate plus the
rate shift. The first stable-year unstressed unlevered FCFF before growth is the last explicit FCFF.
No leverage or tax shield continues beyond maturity. Discount actual explicit cash tax shields at
shield_rate, a fixed risk-adjusted financing rate defined for this contract. B31 equals B51 + B52 + B53.
B32 adds cash and subtracts valuation-date debt once. B33 divides by existing shares.
If the adjusted operating discount rate is at or below growth, return real Excel #N/A in B31:B33.
"""


def make(slug, name, seed, rng):
    variant = seed % 3
    annual = []
    for i, (ebit, due) in enumerate(zip((5, -4, 16, 28, 40), (4, 7, 10, 11, 0))):
        annual.append(
            dict(
                year=2026 + i,
                ebit=round(ebit * draw(rng, 0.86, 1.18), 4),
                da=draw(rng, 5, 9),
                capex=draw(rng, 7, 10),
                delta_nwc=draw(rng, -1.5, 3),
                mandatory=due,
                coupon=draw(rng, 0.063, 0.117),
                cap=(0.21, 0.19, 0.30, 0.26, 0.38)[i] + 0.03 * variant,
            )
        )
    p = dict(
        opening_debt=draw(rng, 46, 63),
        tax=draw(rng, 0.23, 0.28),
        unlevered_rate=draw(rng, 0.096, 0.122),
        shield_rate=draw(rng, 0.066, 0.089),
        growth=draw(rng, 0.018, 0.031),
        cash=draw(rng, 8, 15),
        shares=draw(rng, 20, 29),
    )
    return Case(
        slug,
        name,
        seed,
        annual,
        p,
        (1, 0, (0.43, 0.61, 0.79)[variant], 6 + 3 * variant),
        (1.17, 0.014, 0.17, 17),
        ((0.65, 0.008, 0, 0), (1.62, -0.007, 1, 23)),
    )


def calculate(case, controls):
    scale, shift, sweep, carry = controls
    p = case.parameters
    debt = p["opening_debt"]
    cells, operating, shields = {}, [], []
    for index, (col, line) in enumerate(zip(columns_for(), case.annual), 1):
        ebit = line["ebit"] * scale
        coupon = debt * line["coupon"]
        allowed = min(
            carry + coupon, max(0, ebit), max(0, ebit + line["da"]) * line["cap"]
        )
        cash_tax = max(0, ebit) * p["tax"]
        levered_tax = max(0, ebit - allowed) * p["tax"]
        shield = cash_tax - levered_tax
        operating_flow = (
            ebit - cash_tax + line["da"] - line["capex"] - line["delta_nwc"]
        )
        mandatory = debt if index == len(case.annual) else min(debt, line["mandatory"])
        swept = min(
            debt - mandatory,
            sweep * max(0, operating_flow + shield - coupon - mandatory),
        )
        close = debt - mandatory - swept
        carry += coupon - allowed
        for row, value in zip(
            SERIES,
            (
                ebit,
                debt,
                coupon,
                allowed,
                cash_tax,
                operating_flow,
                mandatory,
                swept,
                close,
                shield,
                carry,
                levered_tax,
            ),
            strict=True,
        ):
            cells[f"{col}{row}"] = value
        debt = close
        operating.append(operating_flow)
        shields.append(shield)
    rate = p["unlevered_rate"] + shift
    pv = sum(cf / (1 + rate) ** i for i, cf in enumerate(operating, 1))
    remaining = (
        operating[-1]
        * (1 + p["growth"])
        / (rate - p["growth"])
        / (1 + rate) ** len(operating)
    )
    shield_pv = sum(
        shield / (1 + p["shield_rate"]) ** i for i, shield in enumerate(shields, 1)
    )
    ev = pv + remaining + shield_pv
    e = ev + p["cash"] - p["opening_debt"]
    cells.update(
        B51=pv, B52=remaining, B53=shield_pv, B31=ev, B32=e, B33=e / p["shares"]
    )
    return cells


def invalid_controls(case):
    return (
        case.base[0],
        case.parameters["growth"] - case.parameters["unlevered_rate"] - 0.005,
        *case.base[2:],
    )


def workbook(case):
    sheets, r, p, fields = template(case, CONTROLS, METRICS)
    cols = columns_for()
    for i, col in enumerate(cols):
        prev = cols[i - 1]
        f = {name: input_row(fields, name, col) for name in fields}
        carry = "Controls!$B$5" if i == 0 else f"{prev}16"
        debt = p["opening_debt"] if i == 0 else f"{prev}14"
        last_due = f"{col}7" if i == len(cols) - 1 else f"MIN({col}7,{f['mandatory']})"
        formulas = (
            f"{f['ebit']}*Controls!$B$2",
            debt,
            f"{col}7*{f['coupon']}",
            f"MIN({carry}+{col}8,MAX(0,{col}6),MAX(0,{col}6+{f['da']})*{f['cap']})",
            f"MAX(0,{col}6)*{p['tax']}",
            f"{col}6-{col}10+{f['da']}-{f['capex']}-{f['delta_nwc']}",
            last_due,
            f"MIN({col}7-{col}12,Controls!$B$4*MAX(0,{col}11+{col}15-{col}8-{col}12))",
            f"{col}7-{col}12-{col}13",
            f"{col}10-{col}17",
            f"{carry}+{col}8-{col}9",
            f"MAX(0,{col}6-{col}9)*{p['tax']}",
        )
        r.update(
            {
                f"{col}{row}": "=" + formula
                for row, formula in zip(SERIES, formulas, strict=True)
            }
        )
    rate = f"({p['unlevered_rate']}+Controls!$B$3)"
    growth = p["growth"]
    flows = "+".join(f"{col}11/(1+{rate})^{i}" for i, col in enumerate(cols, 1))
    shields = "+".join(
        f"{col}15/(1+{p['shield_rate']})^{i}" for i, col in enumerate(cols, 1)
    )
    r.update(
        B51="=" + flows,
        B52="="
        + safe(
            f"{rate}<={growth}",
            f"{cols[-1]}11*(1+{growth})/({rate}-{growth})/(1+{rate})^{len(cols)}",
        ),
        B53="=" + shields,
        B31="=B51+B52+B53",
        B32=f"=B31+{p['cash']}-{p['opening_debt']}",
        B33=f"=B32/{p['shares']}",
    )
    return sheets
