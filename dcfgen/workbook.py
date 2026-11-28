"""Construct a reference workbook specification independently of the numerical evaluator."""

from .valuation import (ANNUAL, COLS, SEGMENT, SPECIAL_PARAMETERS, TOTAL, UPGRADE_CHECKS,
                        case_control, operating_drivers, upgrade)


def spec_for(case):
    years = len(case["segments"][0]["forecast"])
    end = COLS[years - 1]
    formulas = {}
    drivers = operating_drivers(case)
    code = upgrade(case)
    optional = case_control(case)
    sheets = {"Results": formulas, "Controls": {
        "A2": "Price / revenue scale", "B2": 1.0,
        "A3": "Parallel WACC adjustment", "B3": 0.0,
    }}
    controls = sheets["Controls"]
    if optional:
        controls.update(A6=optional[0], B6=optional[1], A16="Valuation date (YYYYMMDD)",
                        B16=int(case["valuation_date"].replace("-", "")))
    else:
        controls.update(A6="Valuation date", B6=case["valuation_date"])
    for driver in drivers:
        segment = case["segments"][driver["segment"]]
        suffix = f" ({segment['forecast'][driver['period']]['year']})" if driver["table"] == "forecast" else ""
        address = driver["control"]
        sheets["Controls"]["A" + address[1:]] = segment["name"] + " " + driver["field"].replace("_", " ") + suffix
        sheets["Controls"][address] = driver["initial"]
    formulas["A2"] = case["company"] + " | DCF valuation"
    currency = "LCR" if code == "15" else "USD"
    formulas["A4"] = f"{currency} millions, except rates and per-share data"
    formulas["A5"] = "Consolidated forecast"
    formulas["A20"] = "Segment valuation"
    formulas["A30"] = "Enterprise to equity bridge"
    formulas["A41"] = "Terminal tax shield by segment"
    for row, (_, label, _) in (ANNUAL | SEGMENT | TOTAL).items():
        formulas[f"A{row}"] = label
    for i, label in enumerate(("Cash", "Non-operating assets", "Debt", "Non-controlling interest", "Diluted shares (millions)"), 35):
        formulas[f"A{i}"] = label
    extra_bridge = "associate_ownership" in case["bridge"]
    if extra_bridge:
        formulas.update(A35="Gross reported cash", A44="Required operating cash", A45="Custodial customer cash",
                        A46="Associate total equity value", A47="Associate ownership")
    bridge_rows = {"cash": 35, "debt": 37, "non_operating_assets": 36, "nci": 38, "diluted_shares_m": 39,
                   "operating_cash_required": 44, "customer_cash_held": 45,
                   "associate_equity_value_100pct": 46, "associate_ownership": 47}
    note_source = add_footnotes(sheets, case["notes"]) if code == "12" else {}
    for i, (key, value) in enumerate(case["bridge"].items(), 7):
        control_row = bridge_rows[key]
        if code == "13" and key == "debt":
            formulas["B37"] = "=Financing!B18"
            continue
        if key in note_source:
            formulas[f"B{control_row}"] = note_source[key]
            continue
        sheets["Controls"][f"A{i}"] = formulas[f"A{control_row}"]
        sheets["Controls"][f"B{i}"] = value
        formulas[f"B{control_row}"] = f"=Controls!B{i}"
    last_seg = COLS[len(case["segments"]) - 1]
    formulas.update(B31=f"=SUM(B28:{last_seg}28)",
                    B32="=B31+B35+B36-B37-B38" + ("-B44-B45+B46*B47" if extra_bridge else ""),
                    B33="=B32/B39")
    annual_rows = dict(revenue=12, ebitda=13, da=15, ebit=16, cash_tax=19, nwc=21,
                       delta_nwc=22, capex=23, fcff=24, pv_fcff=25, nol=20)

    for n, s in enumerate(case["segments"], 1):
        inp, title = f"Inputs{n}", f"Segment{n}"
        source = {"A2": s["name"] + " | source data", "A5": "Annual operating inputs", "A27": "Capital structure and terminal inputs"}
        build = {"A2": s["name"] + " | forecast",
                 "A3": f"{currency} millions, except operational units and rates"}
        sheets[title] = build
        sheets[inp] = source
        inputs = {}
        for i, key in enumerate(s["forecast"][0], 6):
            inputs[key] = i
            source[f"A{i}"] = key.replace("_", " ")
        params = {}
        for i, (key, value) in enumerate(s["params"].items(), 28):
            params[key] = f"{inp}!$B${i}"
            source[f"A{i}"] = key.replace("_", " ")
            control = next((d["control"] for d in drivers if d["segment"] == n - 1
                            and d["table"] == "params" and d["field"] == key), None)
            special = SPECIAL_PARAMETERS.get(code)
            if special and special[1:3] == ("params", key) and n == 1:
                control = "B6"
            source[f"B{i}"] = f"=Controls!{control}" if control else value
        if n == 1:
            first_params = params
        source["A46"] = "Historical observations"
        for i, key in enumerate(s["history"][0], 47):
            source[f"A{i}"] = key.replace("_", " ")
            for j, hist in enumerate(s["history"]):
                source[f"{COLS[j]}{i}"] = hist[key]
        last_sales = f"{inp}!$C$48"
        last_nwc = params.get("opening_nwc_at_valuation", f"{inp}!$C$49")
        last_units = f"{inp}!$C$50"
        build_labels = {
            5: "Forecast year", 6: "Period fraction", 7: "Cumulative year fraction", 8: "FCFF discount exponent",
            9: {"subscription": "Closing active accounts", "retail": "Closing active stores",
                "capacity": "Closing capacity (units)"}.get(s["family"], "Volume rollforward (unused)"),
            10: "Unscaled annual run-rate revenue", 11: "Scaled annual run-rate revenue", 12: "Recognized revenue",
            13: "EBITDA", 14: "Expansion depreciation", 15: "Total depreciation and amortization", 16: "EBIT",
            17: "Opening tax loss carryforward", 18: "Tax loss used", 19: "Cash taxes", 20: "Closing tax loss carryforward",
            21: "Closing operating NWC", 22: "Increase in operating NWC", 23: "Total CapEx",
            24: "FCFF", 25: "Present value of FCFF", 28: "WACC",
            30: "First terminal year revenue", 31: "First terminal year EBITDA", 32: "Terminal depreciation",
            33: "Terminal EBIT", 34: "Terminal operating NWC investment", 35: "First terminal year FCFF",
            36: "Terminal value", 37: "Present value of terminal value",
            38: "Present value of forecast FCFF", 39: "Segment enterprise value",
            40: "One-time terminal NWC investment",
            41: "PV of residual tax losses at forecast end",
        }
        build.update((f"A{r}", label) for r, label in build_labels.items())
        if code == "12":
            build["A26"] = "Reported EBITDA before associate adjustment"
        for i, x in enumerate(s["forecast"]):
            col = COLS[i]
            prev = COLS[i - 1] if i else None
            for key, value in x.items():
                control = next((d["control"] for d in drivers if d["segment"] == n - 1 and d["period"] == i
                                and d["table"] == "forecast" and d["field"] == key), None)
                if code == "12" and key == "associate_income":
                    source[f"{col}{inputs[key]}"] = (
                        f'=SUMIFS({note_source["earnings_amount"]},{note_source["earnings_year"]},{col}{inputs["year"]},'
                        f'{note_source["earnings_status"]},"approved")/1000')
                else:
                    source[f"{col}{inputs[key]}"] = f"=Controls!{control}" if control else value

            def at(key, c=col):
                return f"{inp}!{c}{inputs[key]}"

            def put(row, expression):
                build[f"{col}{row}"] = "=" + expression

            put(5, at("year"))
            put(6, at("period_fraction"))
            put(7, f"SUM($B6:{col}6)")
            put(8, f"{col}7-{col}6/2" if case["discount_timing"] == "mid" else f"{col}7")
            opening = f"{prev}9" if prev else last_units
            family = s["family"]
            if family == "subscription":
                put(9, f"{opening}*(1-{at('churn_rate')})+{at('new_accounts')}")
                put(10, f"AVERAGE({opening},{col}9)*{at('annual_price')}/1000000")
            elif family == "retail":
                put(9, f"{opening}-{at('closures')}+{at('openings')}")
                put(10, f"({opening}-{at('closures')}+{at('openings')}*{at('first_year_factor')})*{at('annual_sales_per_store')}")
            elif family == "capacity":
                put(9, f"{opening}+{at('capacity_additions')}")
                put(10, f"MIN({col}9*{at('utilization')},{at('demand')})*{at('unit_price')}/1000000")
                life = params["expansion_life"]
                vintages = [f"IF({col}5-{c}5<{life},{at('expansion_capex', c)},0)" for c in COLS[: i + 1]]
                put(14, f"SUM({','.join(vintages)})/{life}")
            else:
                put(10, f"{prev + '10' if prev else last_sales}*(1+{at('growth')})")
            put(11, f"{col}10*Controls!$B$2")
            put(12, f"{col}11*{col}6")
            if family == "turnaround":
                put(13, f"{col}12*(1-{at('variable_cost_rate')})-{at('fixed_opex')}*{col}6")
                put(17, f"{prev}20" if prev else params["opening_nol"])
                put(18, f"MIN({col}17,MAX(0,{col}16)*{params['nol_cap']})")
                put(20, f"{col}17+MAX(0,-{col}16)-{col}18")
            else:
                associate = f"-{at('associate_income')}*{col}6" if "associate_income" in inputs else ""
                if code == "12":
                    put(26, f"{col}12*{at('ebitda_margin')}")
                    put(13, f"{col}26{associate}")
                else:
                    put(13, f"{col}12*{at('ebitda_margin')}{associate}")
                build[f"{col}20"] = 0
            put(15, f"{col}12*{at('da_rate')}" + (f"+{col}14" if family == "capacity" else ""))
            put(16, f"{col}13-{col}15")
            tax_base = f"{col}16-{col}18" if family == "turnaround" else f"{col}16"
            put(19, f"MAX(0,{tax_base})*{params['tax_rate']}")
            put(21, f"{col}11*{at('nwc_rate')}")
            put(22, f"{col}21-{prev + '21' if prev else last_nwc}")
            capex = f"{col}12*{at('maintenance_capex_rate')}"
            if family == "capacity":
                capex += "+" + at("expansion_capex")
            put(23, capex)
            put(24, f"{col}16-{col}19+{col}15-{col}23-{col}22")
            put(25, f"IF($B$28<=-1,NA(),{col}24/(1+$B$28)^{col}8)")

        p = params
        weight = p["debt_weight"]
        growth = p["terminal_growth"]
        tax = p["tax_rate"]
        if "terminal_roic" in p:
            build.update(A48="Total ongoing net reinvestment", B48=f"=B33*(1-{tax})*{growth}/{p['terminal_roic']}")
            terminal_fcff = f"=B33*(1-{tax})-B48"
        else:
            terminal_fcff = f"=B33*(1-{tax})+B32-B30*{p['terminal_capex_rate']}-B34"
        if family == "turnaround":
            ratio = f"((1+{growth})/(1+B28))"
            # Equal annual growth and discount rates have a finite geometric-sum limit.
            build.update(
                A42="First terminal year use limit", B42=f"=MAX(0,B33)*{p['nol_cap']}",
                A43="Years to use remaining losses",
                B43=(f"=IF(OR(B42<=0,{end}20<=0),0,IF({growth}=0,ROUNDUP({end}20/B42,0),"
                     f"ROUNDUP(LN(1+{end}20*{growth}/B42)/LN(1+{growth}),0)))"),
                A44="Years using full limit", B44="=MAX(0,B43-1)",
                A45="Losses used before final year",
                B45=f"=IF({growth}=0,B42*B44,B42*((1+{growth})^B44-1)/{growth})",
                A46="Final year losses used", B46=f"=IF(B43=0,0,MAX(0,MIN(B42*(1+{growth})^B44,{end}20-B45)))",
                A47="PV of years using full limit",
                B47=f"=IF(B44=0,0,B42/(1+B28)*IF(ABS({ratio}-1)<1E-10,B44,(1-{ratio}^B44)/(1-{ratio})))",
                B41=f"=IF(B28<=-1,NA(),IF(B43=0,0,{tax}*(B47+B46/(1+B28)^B43)))",
            )
        else:
            build["B41"] = "=0"
        if code == "09" and n == 2:
            build.update(A49="Services exit multiple", B49=f"={p['exit_multiple']}")
        if code in ("09", "11") and n == 1:
            build.update(A50="Terminal growth", B50=f"={growth}")
        build.update(
            B28=f"=(1-{weight})*({p['risk_free']}+{p['beta']}*{p['erp']})+{weight}*{p['pretax_debt_cost']}*(1-{p['tax_rate']})+Controls!$B$3",
            B30=f"={end}11*(1+{p['terminal_growth']})",
            B31=f"=B30*{p['terminal_margin']}",
            B32=f"=B30*{p['terminal_da_rate']}",
            B33="=B31-B32",
            B34=f"=(B30-{end}11)*{p['terminal_nwc_rate']}",
            B35=terminal_fcff,
            B36=(f"=IF(OR(B28<=-1,B28<={growth}),NA(),B35/(B28-{growth})-B40/(1+B28)+B41)"
                 if s["method"] == "perpetuity" else f"=IF(B28<=-1,NA(),{end}13*{p['exit_multiple']}+B41)"),
            B37=f"=B36/(1+B28)^{end}7",
            B38=f"=SUM(B25:{end}25)",
            B39="=B37+B38",
            B40=(f"={end}11*{p['terminal_nwc_rate']}-{end}21" if s["method"] == "perpetuity" else "=0"),
        )
        if code == "14":
            add_fade_schedule(build, p, end)
        sc = COLS[n - 1]
        formulas[f"{sc}20"] = s["name"]
        for row, calc in zip(SEGMENT, (28, 30, 31, 35, 36, 37, 38, 39, 40, 41), strict=True):
            formulas[f"{sc}{row}"] = f"={title}!B{calc}"

    for i in range(years):
        col = COLS[i]
        formulas[f"{col}5"] = f"=Segment1!{col}5"
        for row, (key, _, _) in ANNUAL.items():
            refs = [f"Segment{n}!{col}{annual_rows[key]}" for n in range(1, len(case["segments"]) + 1)]
            formulas[f"{col}{row}"] = f"=SUM({','.join(refs)})" if len(refs) > 1 else f"={refs[0]}"
    add_upgrade_formulas(sheets, code, end, years, first_params)
    return sheets


def add_footnotes(sheets, notes):
    raw = {"A2": "Willow Precision | source note extracts"}
    sheets["Footnotes"] = raw
    tables = {}
    headers = {
        "as_of": "As of (YYYYMMDD)", "usd_thousands": "Amount (USD thousands)",
        "total_equity_fair_value_usd_thousands": "Full equity fair value (USD thousands)",
        "carrying_value_usd_thousands": "Carrying value (USD thousands)",
        "ownership_basis_points": "Ownership (basis points)",
        "equity_income_usd_thousands": "Equity income (USD thousands)",
    }
    for name, row in (("treasury_note", 5), ("associate_ownership_note", 19), ("associate_earnings_note", 27)):
        columns = list(notes[name][0])
        tables[name] = {}
        for col, key in zip("ABCDE", columns):
            raw[f"{col}{row}"] = headers.get(key, key.capitalize())
            tables[name][key] = f"Footnotes!${col}${row + 1}:${col}${row + len(notes[name])}"
            for index, entry in enumerate(notes[name], row + 1):
                raw[f"{col}{index}"] = entry[key]
    treasury = tables["treasury_note"]
    ownership = tables["associate_ownership_note"]
    earnings = tables["associate_earnings_note"]
    filter_date = '"approved"'
    sources = {
        field: f'=SUMIFS({treasury["usd_thousands"]},{treasury["as_of"]},Controls!$B$16,'
               f'{treasury["status"]},{filter_date},{treasury["item"]},"{item}")/1000'
        for field, item in (("cash", "reported_cash"), ("operating_cash_required", "required_operating_cash"),
                            ("customer_cash_held", "custodial_customer_cash"))
    }
    sources.update(
        associate_equity_value_100pct=f'=SUMIFS({ownership["total_equity_fair_value_usd_thousands"]},'
                                     f'{ownership["as_of"]},Controls!$B$16,{ownership["status"]},{filter_date})/1000',
        associate_ownership="=Controls!B6", earnings_amount=earnings["equity_income_usd_thousands"],
        earnings_year=earnings["year"], earnings_status=earnings["status"],
    )
    return sources


def add_fade_schedule(build, params, end):
    margin = f"({params['terminal_margin']}-{params['terminal_da_rate']})"
    tax_factor = f"(1-{params['tax_rate']})"
    growth = params["terminal_growth"]
    grow1, grow2 = (params[f"fade_growth_year_{year}"] for year in (1, 2))
    roic1, roic2 = (params[f"fade_roic_year_{year}"] for year in (1, 2))
    build.update(
        A52="Finite transition period",
        A53="First transition-year revenue", B53=f"={end}11*(1+{grow1})",
        A54="Second transition-year revenue", B54=f"=B53*(1+{grow2})",
        A55="First transition-year FCFF", B55=f"=B53*{margin}*{tax_factor}*(1-{grow1}/{roic1})",
        A56="Second transition-year FCFF", B56=f"=B54*{margin}*{tax_factor}*(1-{grow2}/{roic2})",
        A57="Stable perpetuity after the transition", B57=f"=IF(OR(B28<=-1,B28<={growth}),NA(),B35/(B28-{growth}))",
        A30="First stable-year revenue", B30=f"=B54*(1+{growth})",
        A31="First stable-year EBITDA", A34="Stable NWC increase (included in net investment)",
        B34=f"=(B30-B54)*{params['terminal_nwc_rate']}", A35="First stable-year FCFF",
        B36="=IF(B28<=-1,NA(),(B55-B40)/(1+B28)+(B56+B57)/(1+B28)^2)",
    )


def add_upgrade_formulas(sheets, code, end, years, params):
    results = sheets["Results"]
    if code not in UPGRADE_CHECKS:
        return
    results["A51"] = {"09": "Implied value per share sensitivity", "11": "Terminal timing reconciliation",
                      "12": "Adjustments from source notes", "13": "Debt schedule and FCFE valuation",
                      "14": "Transition and stable terminal value", "15": "Currency valuation reconciliation"}[code]
    if code == "09":
        results["A52"] = "Software WACC / Services exit multiple"
        results.update(B52="=Segment2!B49-1", C52="=Segment2!B49", D52="=Segment2!B49+1")
        calc = {"A2": "Sensitivity | software enterprise value"}
        sheets["Sensitivity"] = calc
        for row, step in enumerate(("-0.01", "", "+0.01"), 53):
            wacc = f"Results!A{row}"
            growth = "Segment1!B50"
            discount = f"(1+{wacc})"
            forecast = ",".join(f"Segment1!{col}24/{discount}^Segment1!{col}8" for col in COLS[:years])
            results[f"A{row}"] = f"=B21{step}"
            calc[f"A{row}"] = f"Software EV at Results row {row}"
            calc[f"B{row}"] = (f"=IF(OR({wacc}<=-1,{wacc}<={growth}),NA(),SUM({forecast})+"
                               f"(Segment1!B35/({wacc}-{growth})-Segment1!B40/{discount})/{discount}^Segment1!{end}7)")
            for col in "BCD":
                services = f"($C$27+Segment2!${end}$13*{col}$52/(1+$C$21)^Segment2!${end}$7)"
                results[f"{col}{row}"] = f"=(Sensitivity!$B{row}+{services}+$B$35+$B$36-$B$37-$B$38)/$B$39"
        return
    for cell, text in UPGRADE_CHECKS[code].items():
        if cell.startswith("B"):
            results["A" + cell[1:]] = text
    if code == "11":
        results.update(B52="=Segment1!B48", B53="=B24-B29",
                       B54="=IF(OR(B21<=-1,B21<=Segment1!B50),NA(),B24*(1+Segment1!B50)/(B21-Segment1!B50))",
                       B55=f"=B27+(B53+B54)/(1+B21)^(Segment1!{end}7+1)", B56="=B55-B31")
    elif code == "12":
        results.update(B52=f"=Segment1!{end}26", B53=f"=B52-Segment1!{end}13",
                       B54="=B35-B44-B45", B55="=B46*B47")
    elif code == "13":
        add_equity_cash_flow_formulas(sheets, params, COLS[:years])
    elif code == "14":
        results.update(B52="=Segment1!B55", B53="=Segment1!B56", B54="=Segment1!B57",
                       B55="=Segment1!B54", B56="=Segment1!B48")
    elif code == "15":
        add_currency_formulas(sheets, params, COLS[:years])


def add_equity_cash_flow_formulas(sheets, params, columns):
    results = sheets["Results"]
    finance = {"A2": "Target debt schedule and cash flow to equity", "A9": "Forecast year",
               "A10": "Remaining operating EV at year-end", "A11": "Closing market debt",
               "A12": "Opening market debt", "A13": "After-tax interest", "A14": "Net borrowing",
               "A15": "FCFE", "A16": "PV of FCFE", "A18": "Market debt at valuation date",
               "A19": "After-tax cost of debt", "A20": "Cost of equity"}
    sheets["Financing"] = finance
    weight = params["debt_weight"]
    growth = params["terminal_growth"]
    finance.update(B18=f"=Results!B31*{weight}", B19=f"={params['pretax_debt_cost']}*(1-{params['tax_rate']})",
                   B20=f"={params['risk_free']}+{params['beta']}*{params['erp']}+Controls!B3/(1-{weight})")
    for i, col in enumerate(columns):
        next_col = columns[i + 1] if i + 1 < len(columns) else None
        opening = f"{columns[i - 1]}11" if i else "$B$18"
        finance[f"{col}9"] = f"=Results!{col}5"
        finance[f"{col}10"] = (f"=({next_col}10+Results!{next_col}14)/(1+Results!$B$21)"
                               if next_col else "=Results!B25")
        finance[f"{col}11"] = f"={col}10*{weight}"
        finance[f"{col}12"] = f"={opening}"
        finance[f"{col}13"] = f"={col}12*$B$19"
        finance[f"{col}14"] = f"={col}11-{col}12"
        finance[f"{col}15"] = f"=Results!{col}14-{col}13+{col}14"
        finance[f"{col}16"] = f"=Results!{col}53/(1+$B$20)^Segment1!{col}7"
        results[f"{col}52"], results[f"{col}53"] = f"=Financing!{col}11", f"=Financing!{col}15"
    end = columns[-1]
    results.update(
        B54=f"=IF(OR(B57<=-1,B57<={growth}),NA(),SUM(Financing!B16:{end}16)+B56/(B57-{growth})/(1+B57)^Segment1!{end}7)",
        B55="=B54-B32",
        B56=f"=B24+Financing!{end}11*({growth}-Financing!B19)",
        B57="=Financing!B20", B58="=Financing!B18",
    )


def add_currency_formulas(sheets, params, columns):
    results = sheets["Results"]
    fx = {"A2": "USD valuation from translated cash flows", "A8": "Forecast year",
          "A9": "USD per LCR at year-end", "A10": "USD FCFF", "A11": "PV of USD FCFF",
          "A14": "Annual exchange-rate factor", "A15": "First stable year-end exchange rate",
          "A16": "USD terminal value at forecast end"}
    sheets["Currency"] = fx
    fx["B14"] = f"=(1+{params['inflation_usd']})/(1+{params['inflation_local']})"
    spot = params["spot_usd_per_lcr"]
    growth = params["terminal_growth"]
    for col in columns:
        time = f"Segment1!{col}7"
        fx[f"{col}8"] = f"=Results!{col}5"
        fx[f"{col}9"] = f"={spot}*$B$14^{time}"
        fx[f"{col}10"] = f"=Results!{col}14*{col}9"
        fx[f"{col}11"] = f"=IF(Results!$B$52<=-1,NA(),Results!{col}59/(1+Results!$B$52)^{time})"
        results[f"{col}58"], results[f"{col}59"] = f"=Currency!{col}9", f"=Currency!{col}10"
    end = columns[-1]
    fx.update(B15=f"={end}9*B14",
              B16="=IF(OR(Results!B52<=-1,Results!B52<=Results!B53),NA(),"
                  "B15*(Results!B24/(Results!B52-Results!B53)-Results!B29/(1+Results!B52)))")
    results.update(
        B52="=(1+B21)*Currency!B14-1", B53=f"=(1+{growth})*Currency!B14-1",
        B54=f"=SUM(Currency!B11:{end}11)+Currency!B16/(1+B52)^Segment1!{end}7",
        B55=f"=B31*{spot}", B56="=B54-B55",
        B57=f"=(B54+(B35+B36-B37-B38)*{spot})/B39",
    )
