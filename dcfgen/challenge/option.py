"""Two-state DCF with a state-contingent abandonment policy."""

from .common import COMMON, Case, draw, columns_for, template, input_row, safe

CONTROLS = (
    "Operating cash flow multiplier",
    "Parallel discount-rate shift",
    "Sale offer multiplier",
    "Additive probability shift toward the high state",
)
METRICS = COMMON | {
    6: ("High-state operating FCFF", "cash_flow"),
    7: ("Low-state operating FCFF", "cash_flow"),
    8: ("High-state continuation value", "valuation"),
    9: ("Low-state continuation value", "valuation"),
    10: ("High-state optimal decision value", "valuation"),
    11: ("Low-state optimal decision value", "valuation"),
    12: ("High-state sell flag", "operations"),
    13: ("Low-state sell flag", "operations"),
    14: ("Unconditional mass entering the high state", "operations"),
    15: ("Unconditional mass entering the low state", "operations"),
    16: ("Forward expected operating FCFF", "cash_flow"),
    17: ("Forward expected sale proceeds", "cash_flow"),
    18: ("Forward expected value entering stable operations", "valuation"),
    51: ("PV of first-year operating FCFF", "valuation"),
    52: ("PV of first-year optimal post-FCFF decision value", "valuation"),
    53: ("Independent enterprise value from forward cash flows", "valuation"),
    54: ("Forward minus backward enterprise value", "valuation"),
}
SERIES = tuple(range(6, 19))
DESCRIPTION = """
Value an operator that can sell its operating assets at any explicit year-end. USD millions except
per-share value. At each explicit year-end, receive the operating FCFF of the state the company entered,
then choose to sell or continue. A sale pays that year's offer immediately and ends all future flows.
Do not net sale proceeds against same-year operating FCFF. State probabilities are supplied.

At year t, p_high_if_high and p_high_if_low are conditional probabilities of entering the high
state in t+1 given the corresponding current state and survival. Apply the probability shift to both,
use one minus each probability for the low state, and leave initial_high unchanged. Use off-diagonal
state transitions as well as the diagonal. Operating cash scale affects explicit FCFF and the first
stable-year FCFF. Sale offer scale affects offers only. The adjusted discount rate is the base rate
plus the parallel shift.

Work backward. The continuation value at a year-end is the discounted conditional average of
next year's state FCFF plus next year's optimal post-FCFF decision value. In the last explicit year,
use a state-specific continuation value equal to the first stable-year FCFF divided by the rate less
growth. There is no further state switching or sale option after entry into stable operations.
Take the higher of the offer and continuation value in each state. On a tie continue. Report sale
flags as 1 on sale and 0 on continuation. B31 equals B51 plus B52, weighting year 1 by initial_high
and its complement and discounting both from year 1. Add cash, subtract debt and divide by shares.

Independently roll forward the state probability mass among survivors. Initialize high mass at
initial_high and low mass at its complement. Each year remove the mass sold in each state before
applying that year's transition matrix to construct next year's entering masses. Use unconditional mass
throughout. Report expected operating FCFF from entering mass and expected
sales from mass sold. In row 18, report zero until the last explicit year, then the value of continuing
mass entering stable operations. Compute B53 from the present values of the three reported forward
flow rows 16 to 18. B54 is B53 less B31. The reviewer may replace an entry in row 16 to test this link.
If adjusted rate is at or below growth, return real Excel #N/A in B31:B33.
"""


def make(slug, name, seed, rng):
    variant = seed % 3
    annual = [
        dict(
            year=2026 + i,
            high_cf=draw(rng, 14 + i, 29 + i),
            low_cf=draw(rng, -6 + i, 6 + i),
            high_offer=draw(rng, 77 + 5 * i, 106 + 7 * i),
            low_offer=draw(rng, 34 + 3 * i, 84 + 4 * i),
            p_high_if_high=draw(rng, 0.57 + 0.035 * variant, 0.82),
            p_high_if_low=draw(rng, 0.16, 0.43 - 0.03 * variant),
        )
        for i in range(5)
    ]
    p = dict(
        initial_high=draw(rng, 0.29, 0.67),
        high_stable_cf=draw(rng, 13, 19),
        low_stable_cf=draw(rng, 5, 9),
        rate=draw(rng, 0.106, 0.138),
        growth=draw(rng, 0.019, 0.033),
        cash=draw(rng, 4, 12),
        debt=draw(rng, 10, 24),
        shares=draw(rng, 11, 18),
    )
    return Case(
        slug,
        name,
        seed,
        annual,
        p,
        (1, 0, 1, 0),
        (1.13, 0.019, 1.94, 0.12),
        ((1.36, -0.005, 0.2, 0.08), (0.69, 0.015, 2.1, -0.08)),
    )


def calculate(case, controls):
    cf_scale, shift, offer_scale, probability_shift = controls
    p = case.parameters
    rate = p["rate"] + shift
    records = []
    for i, raw in reversed(list(enumerate(case.annual))):
        cf = [raw["high_cf"] * cf_scale, raw["low_cf"] * cf_scale]
        offers = [raw["high_offer"] * offer_scale, raw["low_offer"] * offer_scale]
        transition = [
            raw["p_high_if_high"] + probability_shift,
            raw["p_high_if_low"] + probability_shift,
        ]
        if not records:
            cont = [
                p[f"{state}_stable_cf"] * cf_scale / (rate - p["growth"])
                for state in ("high", "low")
            ]
        else:
            upcoming = [
                v + f
                for v, f in zip(records[-1]["decision"], records[-1]["cf"], strict=True)
            ]
            cont = [
                (pr * upcoming[0] + (1 - pr) * upcoming[1]) / (1 + rate)
                for pr in transition
            ]
        flags = [int(offer > v) for offer, v in zip(offers, cont, strict=True)]
        records.append(
            dict(
                cf=cf,
                offers=offers,
                transition=transition,
                cont=cont,
                flags=flags,
                decision=list(map(max, zip(offers, cont, strict=True))),
            )
        )
    records.reverse()
    cells = {}
    mass = [p["initial_high"], 1 - p["initial_high"]]
    forward = 0
    for i, (col, line) in enumerate(zip(columns_for(), records), 1):
        survived = [m * (1 - flag) for m, flag in zip(mass, line["flags"], strict=True)]
        flows = (
            sum(m * v for m, v in zip(mass, line["cf"], strict=True)),
            sum(
                m * flag * v
                for m, flag, v in zip(mass, line["flags"], line["offers"], strict=True)
            ),
            sum(m * v for m, v in zip(survived, line["cont"], strict=True))
            if i == len(records)
            else 0,
        )
        if i == 1:
            cells["B51"] = flows[0] / (1 + rate)
            cells["B52"] = sum(
                m * v for m, v in zip(mass, line["decision"], strict=True)
            ) / (1 + rate)
        for row, value in zip(
            SERIES,
            (
                *line["cf"],
                *line["cont"],
                *line["decision"],
                *line["flags"],
                *mass,
                *flows,
            ),
            strict=True,
        ):
            cells[f"{col}{row}"] = value
        forward += sum(flows) / (1 + rate) ** i
        high = sum(m * pr for m, pr in zip(survived, line["transition"], strict=True))
        mass = [high, sum(survived) - high]
    ev = cells["B51"] + cells["B52"]
    eq = ev + p["cash"] - p["debt"]
    cells.update(B31=ev, B32=eq, B33=eq / p["shares"], B53=forward, B54=forward - ev)
    return cells


def invalid_controls(case):
    return (
        case.base[0],
        case.parameters["growth"] - case.parameters["rate"] - 0.005,
        *case.base[2:],
    )


def peer_audit(case, baseline):
    change = 3.4
    return {"D16": baseline["D16"] + change}, dict(
        B31=baseline["B31"],
        B53=baseline["B53"] + change / (1 + case.parameters["rate"]) ** 3,
        B54=change / (1 + case.parameters["rate"]) ** 3,
    )


def workbook(case):
    sheets, r, p, fields = template(case, CONTROLS, METRICS)
    rate = f"({p['rate']}+Controls!$B$3)"
    scale_cf = "Controls!$B$2"
    scale_offer = "Controls!$B$4"

    def probability(col, state):
        return f"({input_row(fields, 'p_high_if_' + state, col)}+Controls!$B$5)"

    cols = columns_for()
    for i, col in enumerate(cols):
        for index, state in enumerate(("high", "low")):
            cash_row, cont_row, choice_row = (6 + index, 8 + index, 10 + index)
            offered = f"{input_row(fields, state + '_offer', col)}*{scale_offer}"
            r[f"{col}{cash_row}"] = (
                f"={input_row(fields, state + '_cf', col)}*{scale_cf}"
            )
            if i + 1 == len(cols):
                cont = f"{p[state + '_stable_cf']}*{scale_cf}/({rate}-{p['growth']})"
                cont = safe(f"{rate}<={p['growth']}", cont)
            else:
                nxt = cols[i + 1]
                pr = probability(col, state)
                cont = f"({pr}*({nxt}6+{nxt}10)+(1-{pr})*({nxt}7+{nxt}11))/(1+{rate})"
            r[f"{col}{cont_row}"] = "=" + cont
            r[f"{col}{choice_row}"] = f"=MAX({offered},{col}{cont_row})"
            r[f"{col}{12 + index}"] = f"=IF({offered}>{col}{cont_row},1,0)"
        if i == 0:
            r["B14"], r["B15"] = f"={p['initial_high']}", f"=1-{p['initial_high']}"
        else:
            prev = cols[i - 1]
            h = f"{prev}14*(1-{prev}12)"
            l = f"{prev}15*(1-{prev}13)"
            r[f"{col}14"] = (
                f"={h}*{probability(prev, 'high')}+{l}*{probability(prev, 'low')}"
            )
            r[f"{col}15"] = f"={h}+{l}-{col}14"
        high_offer, low_offer = (
            input_row(fields, state + "_offer", col) for state in ("high", "low")
        )
        r[f"{col}16"] = f"={col}14*{col}6+{col}15*{col}7"
        r[f"{col}17"] = (
            f"=({col}14*{col}12*{high_offer}+{col}15*{col}13*{low_offer})*{scale_offer}"
        )
        r[f"{col}18"] = (
            "=0"
            if i + 1 < len(cols)
            else f"={col}14*(1-{col}12)*{col}8+{col}15*(1-{col}13)*{col}9"
        )
    forward = "+".join(
        f"SUM({col}16:{col}18)/(1+{rate})^{i}" for i, col in enumerate(cols, 1)
    )
    r.update(
        B51=f"=(B14*B6+B15*B7)/(1+{rate})",
        B52=f"=(B14*B10+B15*B11)/(1+{rate})",
        B31="=B51+B52",
        B32=f"=B31+{p['cash']}-{p['debt']}",
        B33=f"=B32/{p['shares']}",
        B53="=" + forward,
        B54="=B53-B31",
    )
    return sheets
