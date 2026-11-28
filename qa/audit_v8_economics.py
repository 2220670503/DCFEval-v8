"""Independently audit v8 CSV inputs by enumerating feasible deterministic policies."""

import argparse
import csv
import itertools
import json
import math
from pathlib import Path


STATES = (0, 1)


def csv_records(path):
    def parse(value):
        try:
            return float(value) if "." in value else int(value)
        except ValueError:
            return value

    with path.open(newline="") as stream:
        return [{name: parse(value) for name, value in row.items()} for row in csv.DictReader(stream)]


def source_values(directory, economic_day, cutoff):
    sources = sorted(csv_records(directory / "notices.csv"),
                     key=lambda r: (r["published"], r["record_id"]), reverse=True)
    result = {}
    scales = {"decimal": 1, "pct": 100, "bp": 10_000, "USDm": 1, "USDk": 1000}
    for record in sources:
        if (record["published"] <= cutoff and record["effective"] <= economic_day
                and record["status"] == "approved"):
            result.setdefault(record["term"], (record["record_id"], record["amount"] / scales[record["units"]]))
    return result


def cash_flow(row, facts, terms, revenue_factor, initial, investment, start, sell):
    period = row["period"]
    previous_nwc, outstanding = initial
    revenue = row["revenue"] * revenue_factor
    operating = revenue * row["contribution"] - row["fixed_opex"] - start * facts["expansion_fixed_opex"]
    deductible_depreciation = investment * start * facts.get(f"expansion_da_{period}", 0)
    now_nwc = revenue * row["nwc_rate"]
    preloss = operating - row["da"] - deductible_depreciation
    remaining_capital = investment * start
    for year in range(2, period + 1):
        remaining_capital -= investment * start * facts[f"expansion_da_{year}"]
    residual_cash = 0
    if sell is not None:
        proceeds = sell - terms["restoration"]
        residual_cash = proceeds + now_nwc
        preloss += proceeds - row["tax_basis"] - remaining_capital
    allowance = terms["loss_limit"] * max(0, preloss)
    tax_base = max(0, preloss)
    upcoming = []
    for end_period, lot in outstanding:
        spent = min(allowance, lot)
        tax_base -= spent
        allowance -= spent
        if end_period > period and lot > spent:
            upcoming.append((end_period, lot - spent))
    if preloss < 0:
        upcoming.append((100, -preloss))
    fcf = operating - row["capex"] - now_nwc + previous_nwc - terms["tax_rate"] * tax_base
    return fcf + residual_cash, (now_nwc, upcoming)


def ex_ante(directory, mode, controls):
    scale, shift, offer_factor, move, invest_scale, cutoff = controls
    facts, = csv_records(directory / "case.csv")
    tape = {(row["period"], row["state"]): row for row in csv_records(directory / "tape.csv")}
    source = source_values(directory, facts["economic_as_of"], cutoff)
    terms = {key: val for key, (_, val) in source.items()}
    spot = {i: 1 / ((1 + shift + tape[i, 0]["spot_rate"]) ** (facts["first_close"] + i - 1)) for i in (1, 2, 3)}
    p = {(i, state): sorted((0, tape[i, state]["conditional_up"] + move, 1))[1]
         for i in (1, 2) for state in STATES}
    p0 = sorted((0, facts["initial_up"] + move, 1))[1]
    investment = terms["expansion_cost"] * invest_scale
    initial = (facts["opening_nwc"], [(1, facts["opening_loss_1"]), (2, facts["opening_loss_2"])])
    values_by_first_state = {}
    viable_plans = 0
    for first in STATES:
        first_cash, first_stock = cash_flow(tape[1, first], facts, terms, scale, initial, investment, 0, None)
        for expand in STATES:
            driven = scale * (1 + expand * facts["expansion_revenue_lift"])
            stops, holds, finals = {}, {}, {}
            for second in STATES:
                row = tape[2, second]
                stops[second], _ = cash_flow(row, facts, terms, driven, first_stock, investment, expand,
                                             row["surrender_bid"] * terms["surrender_rate"] * offer_factor)
                holds[second], stock = cash_flow(row, facts, terms, driven, first_stock, investment, expand, None)
                for third in STATES:
                    last = tape[3, third]
                    if mode != "merchant":
                        sold, _ = cash_flow(last, facts, terms, driven, stock, investment, expand,
                                            last["terminal_bid"] * terms["terminal_bid_scale"])
                    if mode != "handover":
                        operated, (nwc, _) = cash_flow(last, facts, terms, driven, stock, investment, expand, None)
                    if mode == "handover":
                        finals[second, third] = (sold,)
                    elif mode == "merchant":
                        nopat = last["normalized_ebit"] * driven * (1 - terms["tax_rate"])
                        reinvested = nopat * terms["stable_growth"] / terms["stable_roic"]
                        continuation = (nopat - reinvested) / (terms["stable_wacc"] + shift - terms["stable_growth"])
                        finals[second, third] = (operated + continuation,)
                    else:
                        rate = 1 + shift + terms["renewal_rate"]
                        future = ((facts["renewal_fcf_4"] * rate + facts["renewal_fcf_5"]
                                   + facts["renewal_end_receipt"] + nwc) / rate**2 - terms["renewal_fee"])
                        finals[second, third] = (sold, operated + future)
            trials = []
            for exit_policy in itertools.product(STATES, repeat=2):
                for choices in itertools.product(range(2 if mode == "renewal" else 1), repeat=4):
                    value = 0
                    for b, c in itertools.product(STATES, repeat=2):
                        prob2 = p[1, first] if b else 1 - p[1, first]
                        prob3 = p[2, b] if c else 1 - p[2, b]
                        if exit_policy[b]:
                            pv = spot[2] * stops[b]
                        else:
                            pv = spot[2] * holds[b] + spot[3] * finals[b, c][choices[2 * b + c]]
                        value += prob2 * prob3 * pv
                    trials.append(value)
                    viable_plans += 1
            values_by_first_state[first, expand] = spot[1] * (first_cash - expand * investment) + max(trials)
    base = sum(prob * max(values_by_first_state[a, x] for x in STATES) for a, prob in enumerate((1 - p0, p0)))
    forced = max(sum(prob * values_by_first_state[a, x] for a, prob in enumerate((1 - p0, p0))) for x in STATES)
    equity = max(0, base + facts["cash"] - facts["debt"]) / facts["shares"]
    want = {
        "Results!B6": base, "Results!B7": forced, "Results!B8": base - forced,
        "Results!B9": base, "Results!B13": equity,
    }
    want.update({f"Results!B{21 + 2 * a + x}": value / spot[1] for (a, x), value in values_by_first_state.items()})
    return want, source, viable_plans


def audit(tasks):
    cases = judgments = plans = compared = unavailable = 0
    for task in sorted(path for path in tasks.iterdir() if path.is_dir()):
        cases += 1
        mode = task.name.split("-")[1]
        tests = json.loads((task / "tests/expected.json").read_text())
        data = task / "environment/data" / task.name
        for name, scene in tests["scenarios"].items():
            if name == "independent_forward":
                continue
            if name in ("invalid_discount", "missing_authority"):
                facts, = csv_records(data / "case.csv")
                sources = source_values(data, facts["economic_as_of"], scene["inputs"][-1])
                want = dict.fromkeys(("Results!B6", "Results!B9", "Results!B13"), "#N/A")
                count = 0
                unavailable += 1
                if name == "missing_authority":
                    assert "tax_rate" not in sources
            else:
                want, sources, count = ex_ante(data, mode, scene["inputs"])
                judgments += 1
            want.update({key: sources.get(descriptor["label"].split()[0], ("#N/A", "#N/A"))[int(key.startswith("Evidence!C"))]
                         for key, descriptor in tests["cells"].items() if key.startswith("Evidence!")})
            for key, expected in want.items():
                actual = scene["values"][key]
                assert (actual == expected if isinstance(expected, str) else
                        math.isclose(actual, expected, abs_tol=1e-8, rel_tol=1e-10)), (task.name, name, key, actual, expected)
                compared += 1
            plans += count
    assert cases
    return dict(cases=cases, valid_scenarios=judgments, unavailable_scenarios=unavailable,
                feasible_policies_enumerated=plans, independent_checks=compared)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tasks", type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(args.tasks), indent=2))


if __name__ == "__main__":
    main()
