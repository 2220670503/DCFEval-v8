"""Financial contract on two reference equities, with two settlements and shared caps."""

from math import fsum

from dcfgen.challenge.common import draw

STATES = ((1, 1), (1, 0), (0, 1), (0, 0))
QUAD = "BCDE"
ROWS = {
    27: ("Alpha equity interest in USD", "valuation"),
    28: ("Beta equity interest in USD", "valuation"),
    30: ("Signed parent net asset value", "valuation"),
    31: ("Parent common equity value", "valuation"),
    32: ("Net contract present value from joint paths", "valuation"),
    33: ("Parent common value per share", "valuation"),
    34: ("Sum of the two equity interests", "valuation"),
    37: ("Independent PV using conditional expected cash", "valuation"),
    38: ("Path PV less independent PV", "valuation"),
    39: ("Mass of all two-date paths", "operations"),
    40: ("First-date expected net settlement", "cash_flow"),
    41: ("Second-date expected net settlement", "cash_flow"),
    51: ("Present value of total receipts", "valuation"),
    52: ("Present value of total payouts", "valuation"),
    81: ("First-date state probability", "operations"),
    82: ("First-date receipt", "cash_flow"),
    83: ("First-date payout", "cash_flow"),
    84: ("First-date portfolio reference mark", "operations"),
    85: ("Second-date expected net settlement conditional on first state", "cash_flow"),
    86: ("Second-date portfolio reference mark", "operations"),
}
for start, label, category in (
    (60, "Two-date path probability", "operations"),
    (65, "Second-date receipt after first-date use of cumulative cap", "cash_flow"),
    (70, "Second-date payout after first-date use of cumulative cap", "cash_flow"),
):
    ROWS.update({start + i: (label, category) for i in range(4)})


def fixture(rng, alpha, beta):
    parent = dict(stake_alpha=draw(rng, 0.38, 0.67), stake_beta=draw(rng, 0.34, 0.71))
    center = parent["stake_alpha"] * max(alpha, 0) + parent["stake_beta"] * max(beta, 0)
    anchor = max(25, round(center / 25) * 25)
    parent.update(
        cash=draw(rng, 8, 30),
        debt=draw(rng, 19, 45),
        shares=draw(rng, 32, 58),
        first_rate=draw(rng, 0.031, 0.051),
        second_rate=draw(rng, 0.042, 0.065),
        receipt_cap=round(anchor * draw(rng, 0.11, 0.17), 3),
        payout_cap=round(anchor * draw(rng, 0.14, 0.22), 3),
        participation=draw(rng, 0.5, 0.78),
        strike_1=round(anchor * draw(rng, 0.94, 1.06), 3),
        strike_2=round(anchor * draw(rng, 1.01, 1.15), 3),
        floor_1=round(anchor * draw(rng, 0.90, 1.02), 3),
        floor_2=round(anchor * draw(rng, 0.98, 1.10), 3),
    )
    first = [draw(rng, 0.38, 0.61), draw(rng, 0.41, 0.66)]
    probs = [dict(after_state="initial", p_alpha_up=first[0], p_beta_up=first[1])]
    for i, (h_a, h_b) in enumerate(STATES, 1):
        probs.append(
            dict(
                after_state=i,
                p_alpha_up=draw(rng, 0.55, 0.73) if h_a else draw(rng, 0.23, 0.42),
                p_beta_up=draw(rng, 0.59, 0.77) if h_b else draw(rng, 0.24, 0.41),
            )
        )
    marks = [
        dict(
            year=1,
            alpha_up=draw(rng, 1.38, 1.61),
            alpha_down=draw(rng, 0.54, 0.72),
            beta_up=draw(rng, 1.36, 1.58),
            beta_down=draw(rng, 0.53, 0.75),
        ),
        dict(
            year=2,
            alpha_up=draw(rng, 1.51, 1.80),
            alpha_down=draw(rng, 0.41, 0.64),
            beta_up=draw(rng, 1.51, 1.79),
            beta_down=draw(rng, 0.42, 0.64),
        ),
    ]
    return parent, probs, marks


def probabilities(pa, pb, coupling):
    lo, hi = max(0, pa + pb - 1), min(pa, pb)
    uu = (1 - coupling) * lo + coupling * hi
    return (uu, pa - uu, pb - uu, 1 - pa - pb + uu)


def calculate(parent, probs, marks, alpha, beta, coupling, cap_scale):
    """Forward enumeration over all paired states and both discounted settlement dates."""
    a = parent["stake_alpha"] * max(alpha, 0)
    b = parent["stake_beta"] * max(beta, 0)
    receipt_cap = parent["receipt_cap"] * cap_scale
    payout_cap = parent["payout_cap"] * cap_scale
    factors = [1 + parent["first_rate"], 1 + parent["second_rate"]]
    probs_by_row = [
        probabilities(row["p_alpha_up"], row["p_beta_up"], coupling) for row in probs
    ]

    def mark(year, state):
        m = marks[year - 1]
        return (
            a * m["alpha_up" if state[0] else "alpha_down"]
            + b * m["beta_up" if state[1] else "beta_down"]
        )

    def gross(year, index):
        return (
            max(0, index - parent[f"strike_{year}"]) * parent["participation"],
            max(0, parent[f"floor_{year}"] - index),
        )

    values = {"B27": a, "B28": b}
    values.update(
        {f"{col}86": mark(2, state) for col, state in zip(QUAD, STATES, strict=True)}
    )
    pv_in = []
    pv_out = []
    net_one = []
    net_two = []
    mass = []
    for i, (weight, state) in enumerate(zip(probs_by_row[0], STATES, strict=True)):
        mark1 = mark(1, state)
        raw1_in, raw1_out = gross(1, mark1)
        in1 = min(receipt_cap, raw1_in)
        out1 = min(payout_cap, raw1_out)
        col = QUAD[i]
        values.update(
            {f"{col}81": weight, f"{col}82": in1, f"{col}83": out1, f"{col}84": mark1}
        )
        row_net = []
        for j, (conditional, end) in enumerate(
            zip(probs_by_row[i + 1], STATES, strict=True)
        ):
            raw2_in, raw2_out = gross(2, mark(2, end))
            # The receipt is a high-water top-up. The protection payout uses remaining cap.
            in2 = min(receipt_cap, max(raw2_in, in1)) - in1
            out2 = min(payout_cap, out1 + raw2_out) - out1
            path = weight * conditional
            col2 = QUAD[j]
            values.update(
                {
                    f"{col2}{60 + i}": path,
                    f"{col2}{65 + i}": in2,
                    f"{col2}{70 + i}": out2,
                }
            )
            mass.append(path)
            pv_in.append(path * (in1 + in2 / factors[1]) / factors[0])
            pv_out.append(path * (out1 + out2 / factors[1]) / factors[0])
            row_net.append(conditional * (in2 - out2))
        v = fsum(row_net)
        values[f"{col}85"] = v
        net_one.append(weight * (in1 - out1))
        net_two.append(weight * v)
    receipts, payouts = fsum(pv_in), fsum(pv_out)
    net = receipts - payouts
    expected_one, expected_two = fsum(net_one), fsum(net_two)
    check = (expected_one + expected_two / factors[1]) / factors[0]
    nav = a + b + parent["cash"] - parent["debt"] + net
    eq = max(0, nav)
    values.update(
        B30=nav,
        B31=eq,
        B32=net,
        B33=eq / parent["shares"],
        B34=a + b,
        B37=check,
        B38=net - check,
        B39=fsum(mass),
        B40=expected_one,
        B41=expected_two,
        B51=receipts,
        B52=payouts,
    )
    return values


def workbook(parent, probs, marks, alpha_address, beta_address):
    inputs = {"A2": "Parent and two-date contract"}
    p = {}
    for row, (name, value) in enumerate(parent.items(), 4):
        inputs[f"A{row}"], inputs[f"B{row}"] = name, value
        p[name] = f"ParentData!$B${row}"
    inputs.update(
        A22="Marginal probabilities by incoming state",
        A29="Contract reference multipliers",
    )
    for row, source in enumerate(probs, 23):
        inputs[f"B{row}"], inputs[f"C{row}"] = source["p_alpha_up"], source["p_beta_up"]
    for row, m in enumerate(marks, 30):
        for col, name in zip(
            QUAD, ("alpha_up", "alpha_down", "beta_up", "beta_down"), strict=True
        ):
            inputs[f"{col}{row}"] = m[name]
    r = {"A2": "Parent NAV and contract valuation"}
    for row, (label, _) in ROWS.items():
        r[f"A{row}"] = label
    d1 = f"(1+{p['first_rate']})"
    d2 = f"(1+{p['second_rate']})"
    k = "Controls!$B$10"
    scale = "Controls!$B$11"
    receipt = f"({p['receipt_cap']}*{scale})"
    payout = f"({p['payout_cap']}*{scale})"
    grid = {"A1": "Conditional transition rows and independent settlement expectations"}
    inputs_notes = {"A1": "All values in USD millions unless stated"}
    inputs.update(inputs_notes)
    for i, row in enumerate(range(4, 9), 23):
        a = f"ParentData!$B${i}"
        b = f"ParentData!$C${i}"
        first = f"B{row}"
        grid[first] = (
            f"=IF(OR({k}<0,{k}>1),NA(),MAX(0,{a}+{b}-1)"
            f"+{k}*(MIN({a},{b})-MAX(0,{a}+{b}-1)))"
        )
        grid[f"C{row}"] = f"={a}-{first}"
        grid[f"D{row}"] = f"={b}-{first}"
        grid[f"E{row}"] = f"=1-{a}-{b}+{first}"
    r.update(
        B27=f"=MAX(0,{alpha_address})*{p['stake_alpha']}",
        B28=f"=MAX(0,{beta_address})*{p['stake_beta']}",
    )
    primary_in = []
    primary_out = []
    for i, (column, state) in enumerate(zip(QUAD, STATES, strict=True)):
        for y in (1, 2):
            a = "B" if state[0] else "C"
            b = "D" if state[1] else "E"
            r[f"{column}{84 if y == 1 else 86}"] = (
                f"=$B$27*ParentData!{a}{29 + y}+$B$28*ParentData!{b}{29 + y}"
            )
        grid[f"{column}10"] = (
            f"=MAX(0,Results!{column}84-{p['strike_1']})*{p['participation']}"
        )
        grid[f"{column}11"] = f"=MAX(0,{p['floor_1']}-Results!{column}84)"
        r[f"{column}81"] = f"=JointState!{column}4"
        r[f"{column}82"] = f"=MIN({receipt},JointState!{column}10)"
        r[f"{column}83"] = f"=MIN({payout},JointState!{column}11)"
        conditional_net = []
        for j, last in enumerate(QUAD):
            probability = f"JointState!{last}{5 + i}"
            weight = f"{last}{60 + i}"
            in2 = f"{last}{65 + i}"
            out2 = f"{last}{70 + i}"
            r[weight] = f"={column}81*{probability}"
            upper = f"MAX(0,{last}86-{p['strike_2']})*{p['participation']}"
            lower = f"MAX(0,{p['floor_2']}-{last}86)"
            r[in2] = f"=MIN({receipt}-{column}82,MAX(0,{upper}-{column}82))"
            r[out2] = f"=MIN({payout}-{column}83,{lower})"
            conditional_net.append(f"{probability}*({in2}-{out2})")
            primary_in.append(f"{weight}*({column}82+{in2}/{d2})")
            primary_out.append(f"{weight}*({column}83+{out2}/{d2})")
        r[f"{column}85"] = "=" + "+".join(conditional_net)
    r.update(
        B51="=(" + "+".join(primary_in) + f")/{d1}",
        B52="=(" + "+".join(primary_out) + f")/{d1}",
        B34="=B27+B28",
        B32="=B51-B52",
        B30=f"=B34+B32+{p['cash']}-{p['debt']}",
        B31="=MAX(0,B30)",
        B33=f"=B31/{p['shares']}",
        B39="=SUM(B60:E63)",
        B40="=SUMPRODUCT(B81:E81,B82:E82)-SUMPRODUCT(B81:E81,B83:E83)",
        B41="=SUMPRODUCT(B81:E81,B85:E85)",
        B37=f"=(B40+B41/{d2})/{d1}",
        B38="=B32-B37",
    )
    return {"Results": r, "ParentData": inputs, "JointState": grid}
