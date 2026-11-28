"""Nominal cross-currency curves and a separately valued hedge portfolio."""

from .common import COMMON, Case, draw, columns_for, template, input_row, safe

CONTROLS = (
    "Operating EBIT multiplier",
    "Parallel shift to local operating discount rates",
    "Spot USD per LCU multiplier",
    "Hedge notional multiplier",
)
METRICS = COMMON | {
    6: ("Local EBIT", "operations"),
    7: ("Local unlevered FCFF", "cash_flow"),
    8: ("One-year FX forward conversion ratio", "operations"),
    9: ("Year-end USD per LCU", "valuation"),
    10: ("Cumulative local discount divisor", "valuation"),
    11: ("Cumulative USD discount divisor", "valuation"),
    12: ("Translated operating FCFF in USD", "cash_flow"),
    13: ("After-tax contracted hedge settlement in USD", "cash_flow"),
    14: ("Cumulative USD hedge discount divisor", "valuation"),
    53: ("Independent local operating EV converted at spot", "valuation"),
    54: ("Direct USD operating EV less local EV at spot", "valuation"),
    55: ("PV of after-tax currency hedges in USD", "valuation"),
    56: ("USD stable growth", "valuation"),
    57: ("USD stable operating discount rate", "valuation"),
    58: ("Transition-year USD per LCU", "valuation"),
}
SERIES = tuple(range(6, 15))
DESCRIPTION = """
Value an exporter in its local currency (LCU) and in USD. LCU and USD figures in the input tables are
in millions, and FX is USD per LCU. The valuation date is just before the first annual forecast year.
Operating EBIT is scaled as directed. Cash taxes are positive EBIT times operating tax. Operating
FCFF equals EBIT less these taxes plus D&A less CapEx and working capital investment.

In explicit year t, define q_t=(1+usd_inflation_t)/(1+local_inflation_t). The FX quote compounds
spot times all q factors through year t. The effective one-year USD operating discount rate satisfies
(1+USD rate_t)=(1+local_rate_t+shift)*q_t. Each discount divisor compounds the matching one-year
factors from valuation date through the cash date. The parallel shift applies to both explicit and
stable local operating rates. The spot multiplier affects the starting exchange rate alone.

The first stable-year local normalized FCFF is the last explicit FCFF grown by local_growth.
A separate fixed local working capital outflow terminal_nwc_cash is paid once at the end of that
first stable year. Use stable_usd_inflation and stable_local_inflation to derive the stable FX ratio,
USD stable growth, and USD stable operating discount rate. The terminal-year FX quote equals the
last explicit FX times this stable ratio. Value the normalized perpetuity at the last explicit
year-end, then subtract the one-time outflow discounted for one additional year in the valuation
currency. B31 equals B51 (discounted translated explicit cash flows in row 12) plus B52 (discounted USD
terminal amount). Independently compute local operating EV using local operating flows and discount
divisors. Convert that result at spot for B53 and report B31 less B53 in B54. The reviewer may replace
an entry of row 12 in a copy to test the direct USD path, leaving the local path unchanged.

A separate portfolio of forward contracts is already signed at fixed USD/LCU strikes. Year-end
settlement is LCU notional times (fixed strike less that year's USD/LCU quote). Apply the notional
control only to forward contracts. Both positive and negative hedge settlements receive the same
explicit tax treatment, multiplying by one minus hedge_tax. Discount these USD settlements with the
cumulative factors from hedge_rate, which are given USD one-year financing discount rates. Hedges
expire after the explicit forecast and do not enter operating EV or normalized FCFF. USD common
equity equals operating EV plus the hedge PV in B55, plus local cash less local debt converted at
spot, less USD debt already denominated in USD. Divide by shares. Return actual Excel #N/A in B31:B33
if the stable adjusted local discount rate is at or below local_growth.
"""


def make(slug, name, seed, rng):
    annual = []
    p = dict(
        initial_spot=draw(rng, 0.23, 0.43),
        operating_tax=draw(rng, 0.23, 0.29),
        stable_local_rate=draw(rng, 0.109, 0.141),
        local_growth=draw(rng, 0.035, 0.051),
        stable_local_inflation=draw(rng, 0.039, 0.065),
        stable_usd_inflation=draw(rng, 0.021, 0.030),
        terminal_nwc_cash=draw(rng, 3, 10),
        hedge_tax=draw(rng, 0.18, 0.31),
        local_cash=draw(rng, 14, 23),
        local_debt=draw(rng, 24, 43),
        usd_debt=draw(rng, 5, 11),
        shares=draw(rng, 13, 19),
    )
    quote = p["initial_spot"]
    for i in range(5):
        inf_local = draw(rng, 0.055, 0.104)
        inf_usd = draw(rng, 0.019, 0.039)
        quote *= (1 + inf_usd) / (1 + inf_local)
        annual.append(
            dict(
                year=2026 + i,
                ebit=draw(rng, 22 + i * 3, 32 + i * 5),
                da=draw(rng, 8, 12),
                capex=draw(rng, 10, 15),
                nwc=draw(rng, -1, 4),
                local_rate=draw(rng, 0.118, 0.166),
                local_inflation=inf_local,
                usd_inflation=inf_usd,
                lcu_notional=draw(rng, 25, 54),
                strike=round(quote * (0.95 if i % 2 == 0 else 1.06), 6),
                hedge_rate=draw(rng, 0.035, 0.068),
            )
        )
    return Case(
        slug,
        name,
        seed,
        annual,
        p,
        (1, 0, 1, 1),
        (1.17, 0.016, 1.09, 0.55),
        ((0.73, -0.01, 0.81, 1.6), (1.32, 0.022, 1.2, 0)),
    )


def calculate(case, controls):
    scale, shift, spot_mult, hedge_mult = controls
    p = case.parameters
    spot = p["initial_spot"] * spot_mult
    quote = spot
    local_d = usd_d = hedge_d = 1
    local_pv = usd_pv = hedge_pv = 0
    cells = {}
    for col, a in zip(columns_for(), case.annual):
        ebit = a["ebit"] * scale
        cf = ebit - max(0, ebit) * p["operating_tax"] + a["da"] - a["capex"] - a["nwc"]
        q = (1 + a["usd_inflation"]) / (1 + a["local_inflation"])
        quote *= q
        local_d *= 1 + a["local_rate"] + shift
        usd_d *= (1 + a["local_rate"] + shift) * q
        hedge_d *= 1 + a["hedge_rate"]
        settlement = (
            a["lcu_notional"]
            * hedge_mult
            * (a["strike"] - quote)
            * (1 - p["hedge_tax"])
        )
        for row, v in zip(
            SERIES,
            (ebit, cf, q, quote, local_d, usd_d, cf * quote, settlement, hedge_d),
            strict=True,
        ):
            cells[f"{col}{row}"] = v
        local_pv += cf / local_d
        usd_pv += cf * quote / usd_d
        hedge_pv += settlement / hedge_d
    q = (1 + p["stable_usd_inflation"]) / (1 + p["stable_local_inflation"])
    local_rate = p["stable_local_rate"] + shift
    r = (1 + local_rate) * q - 1
    g = (1 + p["local_growth"]) * q - 1
    stable_lcu = cf * (1 + p["local_growth"])
    quote *= q
    local_tv = (
        stable_lcu / (local_rate - p["local_growth"])
        - p["terminal_nwc_cash"] / (1 + local_rate)
    ) / local_d
    usd_tv = (
        stable_lcu * quote / (r - g) - p["terminal_nwc_cash"] * quote / (1 + r)
    ) / usd_d
    ev = usd_pv + usd_tv
    alternate = (local_pv + local_tv) * spot
    equity = ev + hedge_pv + (p["local_cash"] - p["local_debt"]) * spot - p["usd_debt"]
    cells.update(
        B31=ev,
        B32=equity,
        B33=equity / p["shares"],
        B51=usd_pv,
        B52=usd_tv,
        B53=alternate,
        B54=ev - alternate,
        B55=hedge_pv,
        B56=g,
        B57=r,
        B58=quote,
    )
    return cells


def invalid_controls(case):
    return (
        case.base[0],
        case.parameters["local_growth"] - case.parameters["stable_local_rate"] - 0.005,
        *case.base[2:],
    )


def peer_audit(case, baseline):
    change = 2.7
    pv = change / baseline["D11"]
    return {"D12": baseline["D12"] + change}, dict(
        B31=baseline["B31"] + pv, B53=baseline["B53"], B54=pv
    )


def workbook(case):
    sheets, r, p, fields = template(case, CONTROLS, METRICS)
    shift = "Controls!$B$3"
    spot = f"({p['initial_spot']}*Controls!$B$4)"
    cols = columns_for()
    for i, col in enumerate(cols):
        prev = cols[i - 1]
        f = {name: input_row(fields, name, col) for name in fields}
        previous_fx = spot if i == 0 else f"{prev}9"
        prior = lambda row: "1" if i == 0 else f"{prev}{row}"
        local_factor = f"(1+{f['local_rate']}+{shift})"
        formulas = (
            f"{f['ebit']}*Controls!$B$2",
            f"{col}6-MAX(0,{col}6)*{p['operating_tax']}+{f['da']}-{f['capex']}-{f['nwc']}",
            f"(1+{f['usd_inflation']})/(1+{f['local_inflation']})",
            f"{previous_fx}*{col}8",
            f"{prior(10)}*{local_factor}",
            f"{prior(11)}*{local_factor}*{col}8",
            f"{col}7*{col}9",
            f"{f['lcu_notional']}*Controls!$B$5*({f['strike']}-{col}9)*(1-{p['hedge_tax']})",
            f"{prior(14)}*(1+{f['hedge_rate']})",
        )
        r.update(
            {
                f"{col}{row}": "=" + formula
                for row, formula in zip(SERIES, formulas, strict=True)
            }
        )
    last = cols[-1]
    q = f"((1+{p['stable_usd_inflation']})/(1+{p['stable_local_inflation']}))"
    local_rate = f"({p['stable_local_rate']}+{shift})"
    g = p["local_growth"]
    local_cf = f"{last}7*(1+{g})"
    denom = f"{local_rate}<={g}"
    local_explicit = "+".join(f"{col}7/{col}10" for col in cols)
    local_terminal = f"({local_cf}/({local_rate}-{g})-{p['terminal_nwc_cash']}/(1+{local_rate}))/{last}10"
    usd_terminal = (
        f"({local_cf}*B58/(B57-B56)-{p['terminal_nwc_cash']}*B58/(1+B57))/{last}11"
    )
    r.update(
        B51="=" + "+".join(f"{col}12/{col}11" for col in cols),
        B52="=" + safe(denom, usd_terminal),
        B53="=" + safe(denom, f"({local_explicit}+{local_terminal})*{spot}"),
        B54="=B31-B53",
        B55="=" + "+".join(f"{col}13/{col}14" for col in cols),
        B56=f"=(1+{g})*{q}-1",
        B57=f"=(1+{local_rate})*{q}-1",
        B58=f"={last}9*{q}",
        B31="=B51+B52",
        B32=f"=B31+B55+({p['local_cash']}-{p['local_debt']})*{spot}-{p['usd_debt']}",
        B33=f"=B32/{p['shares']}",
    )
    return sheets
