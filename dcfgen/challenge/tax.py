"""Separate book and tax depreciation with FIFO loss vintages and expiration."""

from .common import COMMON, COLUMNS, Case, draw, columns_for, template, input_row, safe

CONTROLS = (
    "Book EBIT multiplier",
    "Parallel operating discount-rate shift",
    "Maximum fraction of positive taxable income offset by losses",
    "Annual dollar limit after ownership change",
)
METRICS = COMMON | {
    6: ("Book EBIT", "operations"),
    7: ("Taxable income before use of losses", "cash_flow"),
    8: ("Losses expiring before current-year use", "cash_flow"),
    9: ("Oldest-first deduction used", "cash_flow"),
    10: ("Cash taxes paid", "cash_flow"),
    11: ("Closing loss carryforward including new losses", "cash_flow"),
    12: ("Operating FCFF with actual cash taxes", "cash_flow"),
    13: ("Tax without deductions", "cash_flow"),
    53: ("PV of finite post-forecast loss tax savings", "valuation"),
    54: ("Last explicit FCFF with losses excluded from cash tax", "valuation"),
    60: ("Post-forecast cash tax saving by year", "cash_flow"),
    61: ("Post-forecast expired losses by year", "cash_flow"),
}
SERIES = tuple(range(6, 14)) + (60, 61)
DESCRIPTION = """
Build a dated schedule of tax loss vintages and value unlevered operations. USD millions except
per-share value. Five full annual explicit periods, all cash paid at year end. Index the first
explicit year as 1. The valuation date is immediately before it. Apply the EBIT multiplier to book
EBIT. Book D&A, tax depreciation, CapEx and NWC investment are supplied amounts for each year.

Cash taxable income before using losses equals adjusted book EBIT plus book D&A less tax
depreciation. Use two opening losses from opening_losses.csv. Expiry_period is the last period that
may use that loss, so unused amounts disappear before the following period. During an explicit
year with negative pre-loss taxable income create a new vintage for the full loss, with expiry equal
to its origin period plus tax_loss_life. No carryback or tax refund. Losses become available in the
following year. Before use, remove expired amounts. Use eligible losses oldest origin first. At most
a controlled fraction of positive taxable income can be offset, and from ownership_period onward
the controlled dollar limit also applies. The unused annual dollar limit expires immediately.
Tax is tax_rate times the positive part of pre-loss taxable income less allowed deductions.
Book D&A is added back to book EBIT when calculating FCFF. Tax depreciation is used only to
calculate taxable income. Report actual closing unused loss balance, including current additions.

Discount explicit FCFF at rate plus the shift. Calculate B54 using final-period FCFF with
no loss credit, then grow it by growth to the first terminal-year normalized FCFF. Value that
normalized perpetuity separately. For the five years after the explicit period, grow the final
explicit pre-loss taxable income by growth from year to year. Do not generate any new losses in
these five years. Run the same FIFO expiry and deduction rules. All remaining rights expire by the
end of these five years under the supplied terms. Show post-forecast cash tax savings in B60:F60
and expired losses in B61:F61, where B is the first year after the forecast. Discount the reported
B60:F60 at times 6 through 10 into B53. The reviewer may replace an entry of row 60 to verify the
valuation link. B31 equals B51 plus B52 plus B53. Add cash and subtract debt once before dividing
by existing shares. If adjusted rate is at or below growth, return real Excel #N/A in B31:B33.
"""


def make(slug, name, seed, rng):
    variant = seed % 3
    annual = []
    for i, g in enumerate((-5, (-2, 12, 17)[variant], 13, 22, 36)):
        low, high = ((9, 15), (9, 15), (17, 22), (4, 9), (4, 9))[i]
        annual.append(
            dict(
                year=2026 + i,
                ebit=round(g * draw(rng, 0.89, 1.11), 4),
                book_da=draw(rng, 5, 8),
                tax_dep=draw(rng, low, high),
                capex=draw(rng, 6, 10),
                nwc=draw(rng, -1, 4),
            )
        )
    p = dict(
        tax=draw(rng, 0.22, 0.28),
        tax_loss_life=(4, 5, 5)[variant],
        ownership_period=(2, 3, 4)[variant],
        rate=draw(rng, 0.087, 0.116),
        growth=draw(rng, 0.015, 0.031),
        cash=draw(rng, 7, 12),
        debt=draw(rng, 31, 48),
        shares=draw(rng, 11, 18),
    )
    extras = {
        "opening_losses": [
            {"origin_period": -2, "expiry_period": 1, "amount": draw(rng, 15, 24)},
            {
                "origin_period": -1,
                "expiry_period": (2, 3, 4)[variant],
                "amount": draw(rng, 11, 18),
            },
        ]
    }
    return Case(
        slug,
        name,
        seed,
        annual,
        p,
        (1, 0, (0.43, 0.55, 0.68)[variant], (4.5, 6, 8)[variant]),
        (1.15, 0.012, 0.12, 1.1),
        ((0.61, 0.018, 0.27, 1.6), (1.68, -0.009, 0.86, 19)),
        extras,
    )


def calculate(case, controls):
    scale, shift, cap_pct, dollar_limit = controls
    p = case.parameters
    rate = p["rate"] + shift
    balances = [
        (r["expiry_period"], r["amount"]) for r in case.extras["opening_losses"]
    ]
    cells = {}
    explicit = terminal_shield = 0
    for t, col in enumerate(COLUMNS[:10], 1):
        if t <= 5:
            annual = case.annual[t - 1]
            ebit = annual["ebit"] * scale
            taxable = ebit + annual["book_da"] - annual["tax_dep"]
        else:
            taxable *= 1 + p["growth"]
        limit = max(taxable, 0) * cap_pct
        if t >= p["ownership_period"]:
            limit = min(limit, dollar_limit)
        remaining = []
        expired = used = 0
        for expiry, balance in balances:
            if expiry < t:
                expired += balance
            else:
                applied = min(balance, limit - used)
                used += applied
                remaining.append((expiry, balance - applied))
        if taxable < 0 and t <= 5:
            remaining.append((t + p["tax_loss_life"], -taxable))
        balances = remaining
        tax = max(taxable - used, 0) * p["tax"]
        base_tax = max(taxable, 0) * p["tax"]
        if t <= 5:
            fcff = ebit - tax + annual["book_da"] - annual["capex"] - annual["nwc"]
            explicit += fcff / (1 + rate) ** t
            for row, v in enumerate(
                (
                    ebit,
                    taxable,
                    expired,
                    used,
                    tax,
                    sum(v for _, v in balances),
                    fcff,
                    base_tax,
                ),
                6,
            ):
                cells[f"{col}{row}"] = v
            normalized = fcff + tax - base_tax
        else:
            saving = base_tax - tax
            output = columns_for()[t - 6]
            cells[f"{output}60"] = saving
            cells[f"{output}61"] = expired
            terminal_shield += saving / (1 + rate) ** t
    stable = normalized * (1 + p["growth"]) / (rate - p["growth"]) / (1 + rate) ** 5
    ev = explicit + stable + terminal_shield
    eq = ev + p["cash"] - p["debt"]
    cells.update(
        B31=ev,
        B32=eq,
        B33=eq / p["shares"],
        B51=explicit,
        B52=stable,
        B53=terminal_shield,
        B54=normalized,
    )
    return cells


def invalid_controls(case):
    return (
        case.base[0],
        case.parameters["growth"] - case.parameters["rate"] - 0.005,
        *case.base[2:],
    )


def peer_audit(case, baseline):
    extra = 2.1
    effect = extra / (1 + case.parameters["rate"]) ** 8
    return {"D60": baseline["D60"] + extra}, dict(
        B53=baseline["B53"] + effect, B31=baseline["B31"] + effect
    )


def workbook(case):
    sheets, r, p, fields = template(case, CONTROLS, METRICS)
    vintages = {"A1": "Opening loss schedule"}
    ledger = {"A2": "Loss vintages by origin, capacity used in that order"}
    rows = []
    for index, entry in enumerate(case.extras["opening_losses"], 2):
        vintages[f"A{index}"] = entry["origin_period"]
        vintages[f"B{index}"] = entry["expiry_period"]
        vintages[f"C{index}"] = entry["amount"]
        rows.append((f"OpeningLosses!$B${index}", f"OpeningLosses!$C${index}", None))
    rows.extend((f"{year}+{p['tax_loss_life']}", "0", year) for year in range(1, 6))
    sheets.update(OpeningLosses=vintages, TaxLedger=ledger)
    rate = f"({p['rate']}+Controls!$B$3)"
    for i, col in enumerate(COLUMNS[:10], 1):
        prev = COLUMNS[i - 2]
        if i <= 5:
            fields_in_col = {name: input_row(fields, name, col) for name in fields}
            r[f"{col}6"] = f"={fields_in_col['ebit']}*Controls!$B$2"
            ledger[f"{col}4"] = (
                f"=Results!{col}6+{fields_in_col['book_da']}-{fields_in_col['tax_dep']}"
            )
        else:
            ledger[f"{col}4"] = f"={prev}4*(1+{p['growth']})"
        ledger[f"{col}5"] = (
            f"=MIN(MAX(0,{col}4)*Controls!$B$4,IF({i}>={p['ownership_period']},Controls!$B$5,MAX(0,{col}4)))"
        )
        uses = []
        closes = []
        expiry_flow = []
        for j, (last, initial, origin) in enumerate(rows):
            start = 12 + j * 4
            brought = initial if i == 1 else f"{prev}{start + 3}"
            available = f"{col}{start}"
            used = f"{col}{start + 2}"
            addition = f"MAX(0,-{col}4)" if i == origin else "0"
            previously = "+".join(uses) or "0"
            ledger[available] = f"=IF({i}<={last},{brought},0)"
            ledger[f"{col}{start + 1}"] = f"=IF({i}>{last},{brought},0)"
            ledger[used] = f"=MIN({available},MAX(0,{col}5-({previously})))"
            ledger[f"{col}{start + 3}"] = f"={available}-{used}+{addition}"
            uses.append(used)
            closes.append(f"{col}{start + 3}")
            expiry_flow.append(f"{col}{start + 1}")
        ledger[f"{col}6"] = "=" + "+".join(uses)
        ledger[f"{col}7"] = "=" + "+".join(closes)
        ledger[f"{col}8"] = "=" + "+".join(expiry_flow)
        if i <= 5:
            r[f"{col}7"] = f"=TaxLedger!{col}4"
            r[f"{col}8"] = f"=TaxLedger!{col}8"
            r[f"{col}9"] = f"=TaxLedger!{col}6"
            r[f"{col}10"] = f"=MAX(0,{col}7-{col}9)*{p['tax']}"
            r[f"{col}11"] = f"=TaxLedger!{col}7"
            r[f"{col}12"] = (
                f"={col}6-{col}10+{fields_in_col['book_da']}-{fields_in_col['capex']}-{fields_in_col['nwc']}"
            )
            r[f"{col}13"] = f"=MAX(0,{col}7)*{p['tax']}"
        else:
            r[f"{COLUMNS[i - 6]}60"] = f"=TaxLedger!{col}6*{p['tax']}"
            r[f"{COLUMNS[i - 6]}61"] = f"=TaxLedger!{col}8"
    growth = p["growth"]
    cols = columns_for()
    r.update(
        B51="=" + "+".join(f"{c}12/(1+{rate})^{i}" for i, c in enumerate(cols, 1)),
        B52="="
        + safe(f"{rate}<={growth}", f"B54*(1+{growth})/({rate}-{growth})/(1+{rate})^5"),
        B53="=" + "+".join(f"{c}60/(1+{rate})^{i}" for i, c in enumerate(cols, 6)),
        B54="=F12+F10-F13",
        B31="=B51+B52+B53",
        B32=f"=B31+{p['cash']}-{p['debt']}",
        B33=f"=B32/{p['shares']}",
    )
    return sheets
