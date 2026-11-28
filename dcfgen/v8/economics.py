"""Synthetic concession fixtures and a numerical oracle for a finite decision tree."""

from dataclasses import dataclass
from itertools import product
from math import fsum
from random import Random


AS_OF = 20260930
PATHS = tuple(product(range(2), repeat=3))
MODES = ("handover", "merchant", "renewal")
COMMON_TERMS = ("tax_rate", "loss_limit", "expansion_cost", "surrender_rate", "restoration")
MODE_TERMS = {
    "handover": ("terminal_bid_scale",),
    "merchant": ("stable_growth", "stable_roic", "stable_wacc"),
    "renewal": ("terminal_bid_scale", "renewal_fee", "renewal_rate"),
}
CONTROLS = (
    ("B2", "Revenue multiplier", 1),
    ("B3", "Parallel rate shift, decimal", 0),
    ("B4", "Surrender bid multiplier", 1),
    ("B5", "Additive up-probability shift", 0),
    ("B6", "Expansion cost multiplier", 1),
    ("B7", "Information cutoff as YYYYMMDD", AS_OF),
)
BASE = tuple(value for _, _, value in CONTROLS)
NA = "#N/A"


@dataclass(frozen=True)
class Case:
    slug: str
    sector: str
    mode: str
    seed: int
    facts: dict
    states: tuple
    notices: tuple

    @property
    def terms(self):
        return COMMON_TERMS + MODE_TERMS[self.mode]


def select_terms(case, cutoff):
    matches = {}
    for notice in case.notices:
        if notice["status"] != "approved" or notice["published"] > cutoff or notice["effective"] > AS_OF:
            continue
        key = notice["term"]
        rank = (notice["published"], notice["record_id"])
        if key not in matches or rank > matches[key][0]:
            scale = {"USDm": 1, "USDk": 1e-3, "decimal": 1, "pct": .01, "bp": .0001}
            matches[key] = rank, notice["amount"] * scale[notice["units"]]
    return {key: (matches[key][0][1], matches[key][1]) for key in case.terms if key in matches}


def make_case(order, mode, sector, seed, slug):
    """Writers draw signed terms first, then add dated versions without changing economics."""
    rng = Random(seed)
    scale = round(rng.uniform(.82, 1.31), 4)
    money = lambda x: round(x * scale, 6)
    draw = lambda low, high: round(rng.uniform(low, high), 5)
    facts = dict(
        economic_as_of=AS_OF, first_close=(.5, .75, .625)[order % 3],
        initial_up=draw(.39, .57), opening_nwc=money(14),
        opening_loss_1=money(18), opening_loss_2=money(26),
        expansion_revenue_lift=draw(.33, .43), expansion_fixed_opex=money(7),
        expansion_da_2=.31, expansion_da_3=.38, cash=money(14),
        debt=money(44 + order % 7 * 13), shares=money(21),
    )
    if mode == "renewal":
        facts.update(renewal_fcf_4=money(24), renewal_fcf_5=money(27),
                     renewal_end_receipt=money(18))
    terms = dict(
        tax_rate=.27, loss_limit=.59,
        expansion_cost=money({"handover": 31, "merchant": 75, "renewal": 31}[mode]),
        surrender_rate=.92, restoration=money(13), terminal_bid_scale=1.04,
        stable_growth=.026, stable_roic=.143, stable_wacc=.109,
        renewal_fee=money(16), renewal_rate=.112,
    )
    states = []
    for period in (1, 2, 3):
        rate = {1: .086, 2: .092, 3: .101}[period] + draw(-.003, .003)
        for up in (0, 1):
            # Weak tape can generate fresh losses and strong tape can consume two vintages.
            revenue = {1: (58, 96), 2: (95, 186), 3: (102, 208)}[period][up]
            fixed = {1: (37, 27), 2: (66, 38), 3: (62, 44)}[period][up]
            states.append(dict(
                period=period, state=up, spot_rate=round(rate, 7),
                conditional_up=draw(.76, .86) if up else draw(.13, .24),
                revenue=money(revenue * draw(.96, 1.04)), contribution=draw(.64, .69),
                fixed_opex=money(fixed), da=money({1: 13, 2: 21, 3: 23}[period]),
                capex=money({1: 9, 2: 16, 3: 18}[period]),
                nwc_rate=draw(.12, .16),
                surrender_bid=money({
                    "handover": (71, 114), "merchant": (120, 168), "renewal": (74, 119),
                }[mode][up]) if period == 2 else 0,
                tax_basis=money((31, 38)[up]) if period > 1 else 0,
                terminal_bid=money((34, 78)[up]) if period == 3 else 0,
                normalized_ebit=money((9, 41)[up]) if period == 3 else 0,
            ))
    notices = []
    keys = COMMON_TERMS + MODE_TERMS[mode]
    identifiers = iter(rng.sample(range(100, 999), 8 * len(keys)))
    for index, key in enumerate(keys):
        base = terms[key]
        dollars = key in {"expansion_cost", "restoration", "renewal_fee"}
        currencies = ("USDm", "USDk") if dollars else ("decimal", "pct", "bp")
        pub = 20260900 + rng.randint(9, 22)
        earlier = 20260800 + rng.randint(8, 28)
        restated = 20261000 + rng.randint(1, 27)
        ids = [next(identifiers) for _ in range(8)]
        ids[2:4] = sorted(ids[2:4])  # The winning same-day revision uses the greater source ID.
        revisions = (
            ("approved", 20260700 + rng.randint(4, 19), 20260701, draw(.78, .92)),
            ("approved", earlier, 20260801, draw(1.04, 1.16)),
            ("approved", pub, 20260801, draw(.87, .98)),
            ("approved", pub, 20260901, 1),
            ("draft", 20260926, 20260901, draw(1.18, 1.27)),
            ("approved", 20260927, 20270101, draw(1.29, 1.38)),
            ("withdrawn", 20260929, 20260901, draw(.68, .81)),
            ("approved", restated, 20260901, draw(.83, .94) if rng.randrange(2) else draw(1.07, 1.18)),
        )
        for line, (status, published, effective, factor) in enumerate(revisions):
            unit = currencies[(line + index + order) % len(currencies)]
            multiplier = {"USDm": 1, "USDk": 1000, "decimal": 1, "pct": 100, "bp": 10000}[unit]
            notices.append(dict(
                record_id=ids[line], term=key, status=status,
                published=published, effective=effective,
                amount=round(base * factor * multiplier, 9), units=unit,
            ))
    rng.shuffle(notices)
    return Case(slug, sector, mode, seed, facts, tuple(states), tuple(notices))


def tax_period(taxable, opening, date, rate, cap):
    """Carry two acquired lots and three local vintages, applying limits before expiry."""
    affordable = max(0, taxable) * cap
    remaining = list(opening)
    used = [0] * len(opening)
    for i in range(len(opening)):
        used[i] = min(remaining[i], affordable)
        remaining[i] -= used[i]
        affordable -= used[i]
    tax = max(0, taxable - fsum(used)) * rate
    if date <= 2:
        remaining[date - 1] = 0
    remaining[date + 1] += max(0, -taxable)
    return tax, tuple(used), tuple(remaining)


def calculate(case, controls=BASE):
    """Value a common operating history using backward induction and forward cash flows."""
    sales, shift, exit_scale, p_shift, cost_scale, cutoff = controls
    terms_records = select_terms(case, cutoff)
    terms = {name: value for name, (_, value) in terms_records.items()}
    first = case.facts["first_close"]
    state = {(row["period"], row["state"]): row for row in case.states}
    params = case.facts
    rate = terms["tax_rate"]
    cap = terms["loss_limit"]
    investment = terms["expansion_cost"] * cost_scale
    dfs = [(1 + state[date, 0]["spot_rate"] + shift) ** (-time)
           for date, time in enumerate((first, first + 1, first + 2), 1)]
    def probability(raw):
        return min(1, max(0, raw + p_shift))

    def up_after(date, observed):
        return probability(state[date, observed]["conditional_up"])

    def average(pair, p):
        return (1 - p) * pair[0] + p * pair[1]

    def run(date, observed, expanded, prior_nwc, opening, dispose=False):
        row = state[date, observed]
        revenue = row["revenue"] * sales * (1 + expanded * params["expansion_revenue_lift"])
        ebitda = revenue * row["contribution"] - row["fixed_opex"] - expanded * params["expansion_fixed_opex"]
        dep = expanded * investment * params.get(f"expansion_da_{date}", 0)
        nwc = revenue * row["nwc_rate"]
        taxable = ebitda - row["da"] - dep
        settlement = 0
        if dispose:
            gross = (row["surrender_bid"] * terms["surrender_rate"] * exit_scale if date == 2
                     else row["terminal_bid"] * terms["terminal_bid_scale"])
            cleanup = terms["restoration"]
            settlement = gross - cleanup + nwc
            fraction = params["expansion_da_2"] + (params["expansion_da_3"] if date == 3 else 0)
            remaining_basis = investment * expanded * (1 - fraction)
            taxable += gross - cleanup - row["tax_basis"]
            taxable -= remaining_basis
        tax, used, close = tax_period(taxable, opening, date, rate, cap)
        cash_operating = ebitda - row["capex"] - (nwc - prior_nwc)
        return dict(tax=tax, used=used, close=close, nwc=nwc, settlement=settlement,
                    flow=cash_operating - tax + settlement)

    def final_after(observed, expanded, prior):
        if case.mode == "handover":
            closed = run(3, observed, expanded, prior["nwc"], prior["close"], True)
            return closed, 0, 0.0
        opened = run(3, observed, expanded, prior["nwc"], prior["close"])
        if case.mode == "merchant":
            growth, roic, wacc = (terms[key] for key in ("stable_growth", "stable_roic", "stable_wacc"))
            nopat = (state[3, observed]["normalized_ebit"] * sales
                     * (1 + expanded * params["expansion_revenue_lift"]) * (1 - rate))
            terminal = nopat * (1 - growth / roic) / (wacc + shift - growth)
            return opened, 0, terminal
        closed = run(3, observed, expanded, prior["nwc"], prior["close"], True)
        factor = 1 + terms["renewal_rate"] + shift
        terminal = (-terms["renewal_fee"] + params["renewal_fcf_4"] / factor
                    + (params["renewal_fcf_5"] + params["renewal_end_receipt"] + opened["nwc"]) / factor**2)
        if opened["flow"] + terminal > closed["flow"]:
            return opened, 1, terminal
        return closed, 0, 0.0

    results, paths, decisions = {}, {}, {}
    for i, term in enumerate(case.terms, 6):
        results[f"Evidence!B{i}"], results[f"Evidence!C{i}"] = terms_records[term]
    initial = probability(params["initial_up"])
    open_lots = (params["opening_loss_1"], params["opening_loss_2"], 0, 0, 0)
    first_values = {}
    for a in (0, 1):
        y1 = run(1, a, 0, params["opening_nwc"], open_lots)
        for expanded in (0, 1):
            next_values = []
            for b in (0, 1):
                y2 = run(2, b, expanded, y1["nwc"], y1["close"])
                surrender = run(2, b, expanded, y1["nwc"], y1["close"], True)
                y3 = [final_after(c, expanded, y2) for c in (0, 1)]
                continue_pv = y2["flow"] + dfs[2] / dfs[1] * average(
                    [flow["flow"] + terminal for flow, _, terminal in y3], up_after(2, b))
                exit_now = surrender["flow"] > continue_pv
                decisions[a, expanded, b] = (y2, surrender, y3, exit_now, continue_pv)
                next_values.append(surrender["flow"] if exit_now else continue_pv)
            first_values[a, expanded] = (y1["flow"] - investment * expanded
                                         + dfs[1] / dfs[0] * average(next_values, up_after(1, a)))
    first_policy = {a: int(first_values[a, 1] > first_values[a, 0]) for a in (0, 1)}
    for row, (a, b, c) in enumerate(PATHS, 6):
        expanded = first_policy[a]
        y1 = run(1, a, 0, params["opening_nwc"], open_lots)
        y2, closed, y3, surrender, continue_pv = decisions[a, expanded, b]
        p = (initial if a else 1 - initial)
        p *= up_after(1, a) if b else 1 - up_after(1, a)
        p *= up_after(2, b) if c else 1 - up_after(2, b)
        active2 = closed if surrender else y2
        final, renewed, term = y3[c]
        f3 = 0 if surrender else final["flow"] + term
        q3 = 0 if surrender else final["tax"]
        flow1 = y1["flow"] - investment * expanded
        paths[row] = (p, expanded, int(surrender), 0 if surrender else renewed, flow1,
                      active2["flow"], f3, y1["tax"], active2["tax"], q3,
                      active2["used"][1], 0 if surrender else final["used"][2],
                      0 if surrender else term, active2["settlement"])
        results.update({f"Paths!{col}{row}": value for col, value in zip("BCDEFGHIJKLMNO", paths[row])})
        results[f"Paths!P{row}"] = continue_pv
        results[f"Paths!Q{row}"] = closed["flow"]
    expected = [fsum(data[0] * data[i] for data in paths.values()) for i in (4, 5, 6)]
    enterprise = dfs[0] * average([first_values[a, first_policy[a]] for a in (0, 1)], initial)
    committed = dfs[0] * max(average([first_values[a, x] for a in (0, 1)], initial) for x in (0, 1))
    forward = fsum(a * b for a, b in zip(expected, dfs))
    signed = enterprise + params["cash"] - params["debt"]
    headline = (enterprise, committed, enterprise - committed, forward, enterprise - forward,
                signed, max(0, signed), max(0, signed) / params["shares"], *expected,
                fsum(item[0] for item in paths.values()), *dfs,
                first_values[0, 0], first_values[0, 1], first_values[1, 0], first_values[1, 1])
    results.update({f"Results!B{i}": value for i, value in enumerate(headline, 6)})
    return results
