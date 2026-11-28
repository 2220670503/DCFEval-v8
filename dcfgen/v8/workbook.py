"""Formula-only reference model, built independently of the numerical oracle."""

from dcfgen.v8.economics import BASE, CONTROLS, PATHS


HEADLINE = (
    "Adaptive enterprise value",
    "Best enterprise value precommitting expansion policy",
    "Value of observing period 1 before expansion",
    "Independent forward enterprise value",
    "Backward less forward enterprise value",
    "Signed common equity bridge",
    "Common equity floored at zero",
    "Common value per share",
    "Expected period 1 cash flow",
    "Expected period 2 cash flow",
    "Expected period 3 cash flow plus terminal continuation",
    "Total path probability",
    "Discount factor to first close",
    "Discount factor to second close",
    "Discount factor to third close",
    "At period 1: Down, Keep",
    "At period 1: Down, Expand",
    "At period 1: Up, Keep",
    "At period 1: Up, Expand",
)
PATH_LABELS = (
    "Path probability", "Expanded at first close", "Surrendered at second close",
    "Renewed at third close", "Period 1 cash flow net of expansion outlay",
    "Period 2 cash flow including surrender", "Period 3 cash flow plus terminal continuation",
    "Period 1 cash tax", "Period 2 cash tax", "Period 3 cash tax",
    "Second acquired loss lot used in period 2", "Period 1 local loss lot used in period 3",
    "Additional continuation PV at period 3", "Period 2 settlement before cash tax",
    "Hold candidate value at period 2", "Surrender candidate value at period 2",
)


def line(page, row, values, columns="ABCDEFGHIJKLMNOPQRSTUVWXYZ"):
    page.update({f"{col}{row}": value for col, value in zip(columns, values)})


def workbook(case):
    pages = {name: {} for name in
             ("Results", "Controls", "Evidence", "Paths", "Decisions", "Terminal", "Ledger", "Inputs", "Tape", "Notices")}
    results, controls, evidence, paths, decisions, terminal, ledger, inputs, tape, notices = pages.values()
    results["A2"] = f"{case.sector} concession DCF"
    results["A4"] = "USD millions except per share, probabilities and discount factors"
    line(results, 5, ("Measure", "Base"))
    controls["A1"] = "Scenario controls"
    for cell, label, value in CONTROLS:
        controls["A" + cell[1:]], controls[cell] = label, value
    label_rows = {}
    inputs["A2"] = "case.csv · approved fixed inputs"
    line(inputs, 4, ("Fixed input", "Value"))
    for row, (name, value) in enumerate(case.facts.items(), 5):
        line(inputs, row, (name, value))
        label_rows[name] = f"Inputs!B{row}"
    tape["A2"] = "tape.csv · state-contingent forecasts"
    tape_columns = {name: col for name, col in zip(case.states[0], "ABCDEFGHIJKLMN")}
    line(tape, 4, case.states[0])
    tape_rows = {}
    for row, data in enumerate(case.states, 5):
        line(tape, row, data.values())
        tape_rows[data["period"], data["state"]] = row

    def state(date, up, name):
        return f"Tape!{tape_columns[name]}{tape_rows[date, up]}"

    notices["A2"] = "notices.csv · amendments and approval history"
    line(notices, 4, (*case.notices[0], "Eligible rank", "Normalized amount"))
    evidence["A2"] = "Authoritative terms at the selected information cutoff"
    line(evidence, 5, ("Term", "Record ID", "Amount", "Rank"))
    for row, notice in enumerate(case.notices, 5):
        line(notices, row, (*notice.values(),
             f'=IF(AND(C{row}="approved",D{row}<=Controls!B7,E{row}<={label_rows["economic_as_of"]}),D{row}*1000+A{row},0)',
             f'=F{row}*IF(G{row}="USDk",0.001,IF(G{row}="bp",0.0001,IF(G{row}="pct",0.01,1)))'))
    last = len(case.notices) + 4
    term_rows = {}
    for row, term in enumerate(case.terms, 6):
        allowed = ",".join(f"Notices!H{i}" for i, record in enumerate(case.notices, 5) if record["term"] == term)
        line(evidence, row, (term, f"=IF(D{row}>0,MOD(D{row},1000),NA())",
             f"=INDEX(Notices!I5:I{last},MATCH(B{row},Notices!A5:A{last},0))", f"=MAX({allowed})"))
        term_rows[term] = f"Evidence!C{row}"

    def p(date, up=None):
        raw = label_rows["initial_up"] if up is None else state(date, up, "conditional_up")
        return f"MIN(1,MAX(0,{raw}+Controls!B5))"

    investment = f'{term_rows["expansion_cost"]}*Controls!B6'
    first = label_rows["first_close"]
    for row, metric in enumerate(HEADLINE, 6):
        results[f"A{row}"] = metric
    for date in (1, 2, 3):
        rate = f'{state(date, 0, "spot_rate")}+Controls!B3'
        results[f"B{17 + date}"] = f"=IF(1+{rate}>0,(1+{rate})^(-({first}+{date - 1})),NA())"
    paths["A2"] = "Forward cash flows under the selected policy"
    line(paths, 5, ("Path", *PATH_LABELS))
    decisions["A2"] = "Second-close policy by known operating history"
    line(decisions, 5, ("Observed history", "Hold cash", "Surrender cash", "Conditional up probability",
                        "Hold node PV", "Surrender flag", "Optimal node PV"))
    terminal["A2"] = "Third-close cash flow and terminal decision"
    line(terminal, 5, ("Observed history", "Hold cash", "Exit cash", "Renew flag",
                       "Continuation if retained", "Selected continuation", "Selected total", "Selected tax", "Year 1 local loss used"))
    ledger["A2"] = "Operating model and dated tax loss vintages"
    line(ledger, 5, ("History / date", "Revenue", "EBITDA", "NWC", "Trading EBIT", "Taxable disposal gain",
                     "Settlement including NWC", "Taxable income",
                     *[f"Open lot {i}" for i in range(1, 6)], *[f"Used lot {i}" for i in range(1, 6)],
                     *[f"Close lot {i}" for i in range(1, 6)], "Cash tax", "Cash flow", "Incremental tax D&A"))
    ledger_row = 5

    def operation(date, observed, expanded, history, previous=None, dispose=False):
        nonlocal ledger_row
        ledger_row += 1
        r = ledger_row
        previous_nwc = f"D{previous}" if previous else label_rows["opening_nwc"]
        if expanded:
            elapsed_da = label_rows["expansion_da_2"]
            if date == 3:
                elapsed_da += "+" + label_rows["expansion_da_3"]
            depreciation = f'{investment}*{label_rows[f"expansion_da_{date}"]}'
            residual = f"{investment}*(1-({elapsed_da}))"
        else:
            depreciation = residual = "0"
        gross = "0"
        if dispose and date == 2:
            gross = f'{state(date, observed, "surrender_bid")}*{term_rows["surrender_rate"]}*Controls!B4'
        elif dispose:
            gross = f'{state(date, observed, "terminal_bid")}*{term_rows["terminal_bid_scale"]}'
        net = f'{gross}-{term_rows["restoration"]}' if dispose else "0"
        openings = [f"={col}{previous}" for col in "STUVW"] if previous else [
            f'={label_rows["opening_loss_1"]}', f'={label_rows["opening_loss_2"]}', "=0", "=0", "=0"]
        used = []
        closed = []
        for i, (o, u) in enumerate(zip("IJKLM", "NOPQR")):
            earlier = "" if i == 0 else f"-SUM(N{r}:{chr(ord(u) - 1)}{r})"
            used.append(f'=MIN({o}{r},MAX(0,MAX(0,H{r})*{term_rows["loss_limit"]}{earlier}))')
            closing = "0" if i == date - 1 and date <= 2 else f"{o}{r}-{u}{r}"
            if i == date + 1:
                closing += f"+MAX(0,-H{r})"
            closed.append("=" + closing)
        line(ledger, r, (
            f"{history} · t{date}" + (" exit" if dispose else ""),
            f'={state(date, observed, "revenue")}*Controls!B2*(1+{expanded}*{label_rows["expansion_revenue_lift"]})',
            f'=B{r}*{state(date, observed, "contribution")}-{state(date, observed, "fixed_opex")}-{expanded}*{label_rows["expansion_fixed_opex"]}',
            f'=B{r}*{state(date, observed, "nwc_rate")}',
            f'=C{r}-{state(date, observed, "da")}-Z{r}',
            f'={net}-{state(date, observed, "tax_basis")}-{residual}' if dispose else "=0",
            f"={net}+D{r}" if dispose else "=0",
            f"=E{r}+F{r}", *openings, *used, *closed,
            f'=MAX(0,H{r}-SUM(N{r}:R{r}))*{term_rows["tax_rate"]}',
            f'=C{r}-{state(date, observed, "capex")}-D{r}+{previous_nwc}-X{r}+G{r}',
            "=" + depreciation,
        ))
        return r

    first_rows = {a: operation(1, a, 0, f"{a}") for a in (0, 1)}
    second_rows, last_rows = {}, {}
    first_choices = {}
    for a in (0, 1):
        for x in (0, 1):
            for b in (0, 1):
                name = f"{a}{b} · {'expand' if x else 'keep'}"
                op2 = operation(2, b, x, name, first_rows[a])
                exit2 = operation(2, b, x, name, first_rows[a], True)
                child = []
                for c in (0, 1):
                    r = len(last_rows) + 6
                    last_rows[a, x, b, c] = r
                    child.append(r)
                    active = (operation(3, c, x, f"{name}/{c}", op2)
                              if case.mode != "handover" else None)
                    sold = (operation(3, c, x, f"{name}/{c}", op2, True)
                            if case.mode != "merchant" else None)
                    if case.mode == "handover":
                        selected = sold
                        types = (f"=Ledger!Y{selected}", "=0", "=0", "=0",
                                 f"=C{r}", f"=Ledger!X{selected}", f"=Ledger!P{selected}")
                    elif case.mode == "merchant":
                        growth, roic, wacc = (term_rows[name] for name in ("stable_growth", "stable_roic", "stable_wacc"))
                        rate = f"{wacc}+Controls!B3"
                        continuation = (
                            f'=IF(AND({rate}>{growth},{roic}>{growth},{roic}>0),'
                            f'{state(3,c,"normalized_ebit")}*Controls!B2*(1+{x}*{label_rows["expansion_revenue_lift"]})'
                            f'*(1-{term_rows["tax_rate"]})*(1-{growth}/{roic})/({rate}-{growth}),NA())'
                        )
                        types = ("=0", "=0", continuation, f"=E{r}", f"=B{r}+F{r}",
                                 f"=Ledger!X{active}", f"=Ledger!P{active}")
                    else:
                        factor = f'(1+{term_rows["renewal_rate"]}+Controls!B3)'
                        continuation = (
                            f'=IF({factor}>0,-{term_rows["renewal_fee"]}+{label_rows["renewal_fcf_4"]}/{factor}'
                            f'+({label_rows["renewal_fcf_5"]}+{label_rows["renewal_end_receipt"]}+Ledger!D{active})/{factor}^2,NA())'
                        )
                        types = (f"=Ledger!Y{sold}", f"=IF(B{r}+E{r}>C{r},1,0)", continuation,
                                 f"=IF(D{r}=1,E{r},0)", f"=IF(D{r}=1,B{r}+F{r},C{r})",
                                 f"=IF(D{r}=1,Ledger!X{active},Ledger!X{sold})",
                                 f"=IF(D{r}=1,Ledger!P{active},Ledger!P{sold})")
                    line(terminal, r, (f"{name}/{c}", f"=Ledger!Y{active}" if active else "=0", *types))
                r = len(second_rows) + 6
                second_rows[a, x, b] = (r, op2, exit2)
                line(decisions, r, (name, f"=Ledger!Y{op2}", f"=Ledger!Y{exit2}", "=" + p(2, b),
                                     f"=B{r}+Results!B20/Results!B19*((1-D{r})*Terminal!G{child[0]}+D{r}*Terminal!G{child[1]})",
                                     f"=IF(C{r}>E{r},1,0)", f"=MAX(C{r},E{r})"))
            row = 21 + 2 * a + x
            low, high = [second_rows[a, x, b][0] for b in (0, 1)]
            results[f"B{row}"] = (
                f"=Ledger!Y{first_rows[a]}-{x}*{investment}+B19/B18"
                f"*((1-{p(1,a)})*Decisions!G{low}+{p(1,a)}*Decisions!G{high})"
            )
        first_choices[a] = f"IF(Results!B{22+2*a}>Results!B{21+2*a},1,0)"

    for r, (a, b, c) in enumerate(PATHS, 6):
        (k, q, s), (j, z, t) = [second_rows[a, x, b] for x in (0, 1)]
        end_keep, end_expand = [last_rows[a, x, b, c] for x in (0, 1)]
        probs = (p(0), p(1, a), p(2, b))
        weight = "*".join(f"({part if up else '1-' + part})" for part, up in zip(probs, (a,b,c)))

        def chosen(sheet, col, keep, expand):
            return f"IF(C{r}=1,{sheet}!{col}{expand},{sheet}!{col}{keep})"

        def yr2(col):
            return f"IF(D{r}=1,{chosen('Ledger', col, s, t)},{chosen('Ledger', col, q, z)})"

        def yr3(col):
            return f"IF(D{r}=1,0,{chosen('Terminal', col, end_keep, end_expand)})"

        line(paths, r, (f"{a}-{b}-{c}", "=" + weight, "=" + first_choices[a],
                        "=" + chosen("Decisions", "F", k, j), "=" + yr3("D"),
                        f"=Ledger!Y{first_rows[a]}-C{r}*{investment}", "=" + yr2("Y"), "=" + yr3("G"),
                        f"=Ledger!X{first_rows[a]}", "=" + yr2("X"), "=" + yr3("H"), "=" + yr2("O"),
                        "=" + yr3("I"), "=" + yr3("F"), "=" + yr2("G"),
                        "=" + chosen("Decisions", "E", k, j), "=" + chosen("Decisions", "C", k, j)))
    p1 = p(0)
    for row, formula in {
        6: f"B18*((1-{p1})*MAX(B21,B22)+{p1}*MAX(B23,B24))",
        7: f"B18*MAX((1-{p1})*B21+{p1}*B23,(1-{p1})*B22+{p1}*B24)",
        8: "B6-B7", 9: "SUMPRODUCT(B14:B16,B18:B20)", 10: "B6-B9",
        11: f'B6+{label_rows["cash"]}-{label_rows["debt"]}', 12: "MAX(0,B11)",
        13: f'B12/{label_rows["shares"]}', 14: "SUMPRODUCT(Paths!B6:B13,Paths!F6:F13)",
        15: "SUMPRODUCT(Paths!B6:B13,Paths!G6:G13)", 16: "SUMPRODUCT(Paths!B6:B13,Paths!H6:H13)",
        17: "SUM(Paths!B6:B13)",
    }.items():
        results[f"B{row}"] = "=" + formula
    assert len(BASE) == len(controls) // 2
    return pages
