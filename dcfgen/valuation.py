"""Numerical evaluator. No workbook formulas are used to compute expected values."""

from copy import deepcopy

ANNUAL = {
    6: ("revenue", "Revenue", "operations"),
    7: ("ebitda", "EBITDA", "operations"),
    8: ("da", "Depreciation and amortization", "cash_flow"),
    9: ("ebit", "EBIT", "operations"),
    10: ("cash_tax", "Cash taxes", "cash_flow"),
    11: ("nwc", "Closing operating NWC", "cash_flow"),
    12: ("delta_nwc", "Increase in operating NWC", "cash_flow"),
    13: ("capex", "Total CapEx", "cash_flow"),
    14: ("fcff", "FCFF", "cash_flow"),
    15: ("pv_fcff", "PV of FCFF", "valuation"),
    16: ("nol", "Closing tax losses carried forward", "cash_flow"),
}
SEGMENT = {
    21: ("wacc", "WACC", "valuation"),
    22: ("terminal_revenue", "First terminal year revenue", "valuation"),
    23: ("terminal_ebitda", "First terminal year EBITDA", "valuation"),
    24: ("terminal_fcff", "First terminal year normalized FCFF", "valuation"),
    25: ("tv", "Terminal value at forecast end", "valuation"),
    26: ("pv_tv", "PV of terminal value", "valuation"),
    27: ("pv_forecasts", "PV of forecast FCFF", "valuation"),
    28: ("ev", "Segment enterprise value", "valuation"),
    29: ("terminal_nwc_transition", "One-time terminal NWC investment", "valuation"),
    42: ("terminal_tax_shield", "PV of residual tax losses at forecast end", "valuation"),
}
TOTAL = {
    31: ("ev", "Consolidated enterprise value", "valuation"),
    32: ("equity", "Equity value", "valuation"),
    33: ("price", "Value per diluted share", "valuation"),
}
COLS = "BCDEFGHIJKLMNOP"
SENSITIVITY_STEPS = (-1, 0, 1)
UPGRADE_CHECKS = {
    "09": {**{f"{col}52": "Services exit multiple" for col in "BCD"},
           **{f"A{row}": "Software WACC" for row in range(53, 56)},
           **{f"{col}{row}": "Sensitivity value per share" for row in range(53, 56) for col in "BCD"}},
    "11": {"B52": "First stable year normalized net reinvestment",
           "B53": "First stable year FCFF after the NWC transition",
           "B54": "Remaining perpetuity at the first stable year-end",
           "B55": "Enterprise value with one extra explicit year",
           "B56": "Enterprise value reconciliation difference"},
    "12": {"B52": "Final forecast year reported EBITDA",
           "B53": "Final forecast year associate income removed",
           "B54": "Surplus distributable cash",
           "B55": "Fair value of owned associate stake"},
    "13": {**{f"{col}52": "Year-end market debt" for col in "BCDEF"},
           **{f"{col}53": "Forecast FCFE" for col in "BCDEF"},
           "B54": "Equity value from FCFE", "B55": "Equity value reconciliation difference",
           "B56": "First stable-year FCFE", "B57": "Cost of equity", "B58": "Valuation-date market debt"},
    "14": {"B52": "First transition-year FCFF", "B53": "Second transition-year FCFF",
           "B54": "Stable perpetuity at the second transition year-end", "B55": "Second transition-year revenue",
           "B56": "First stable-year net reinvestment"},
    "15": {"B52": "USD WACC", "B53": "USD stable growth", "B54": "EV from translated USD cash flows",
           "B55": "USD EV from LCR valuation at spot", "B56": "USD EV reconciliation difference",
           "B57": "Implied USD per diluted share",
           **{f"{col}58": "Year-end USD per LCR" for col in "BCDEFG"},
           **{f"{col}59": "Forecast USD FCFF" for col in "BCDEFG"}},
}
SPECIAL_PARAMETERS = {
    "11": ("Terminal incremental ROIC", "params", "terminal_roic", .03),
    "12": ("Associate ownership", "bridge", "associate_ownership", .05),
    "13": ("Target debt weight", "params", "debt_weight", .07),
    "14": ("Year-one transition ROIC", "params", "fade_roic_year_1", .04),
    "15": ("Spot USD per LCR", "params", "spot_usd_per_lcr", .04),
}
DRIVER_FIELDS = {
    "subscription": ("forecast", "annual_price", 1.08, 0),
    "retail": ("forecast", "first_year_factor", 1, .13),
    "capacity": ("params", "expansion_life", 1, 1),
    "turnaround": ("params", "nol_cap", 1, -.20),
    "growth": ("forecast", "growth", 1, .04),
}
LATER_DRIVER_FIELDS = {
    "subscription": ("annual_price", 1.10, 0),
    "retail": ("annual_sales_per_store", 1.10, 0),
    "capacity": ("unit_price", 1.08, 0),
    "turnaround": ("fixed_opex", 1.10, 0),
    "growth": ("growth", 1, .03),
}


def operating_drivers(case):
    """Select two independent source inputs, including one in a later forecast year."""
    segments = case["segments"]
    first = segments[0]
    table, field, scale, addition = DRIVER_FIELDS[first["family"]]
    initial = (first[table][0] if table == "forecast" else first[table])[field]
    first_driver = {"control": "B4", "segment": 0, "table": table, "period": 0,
                    "field": field, "initial": initial, "perturbed": round(initial * scale + addition, 6)}

    index = len(segments) - 1
    later = segments[index]
    field, scale, addition = LATER_DRIVER_FIELDS[later["family"]]
    initial = later["forecast"][2][field]
    later_driver = {"control": "B5", "segment": index, "table": "forecast", "period": 2,
                    "field": field, "initial": initial, "perturbed": round(initial * scale + addition, 6)}
    return first_driver, later_driver


def upgrade(case):
    return case.get("id", "")[:2]


def case_control(case):
    definition = SPECIAL_PARAMETERS.get(upgrade(case))
    if definition is None:
        return None
    label, table, field, _ = definition
    data = case["bridge"] if table == "bridge" else case["segments"][0]["params"]
    return label, data[field]


def scenario_inputs(case):
    first, later = operating_drivers(case)
    a, b = first["initial"], later["initial"]
    a_changed, b_changed = first["perturbed"], later["perturbed"]
    rows = (
        ("base", 1.0, 0.0, a, b),
        ("price_up", 1.073, 0.0, a, b),
        ("discount_up", 1.0, 0.0125, a, b),
        ("driver_change", 1.0, 0.0, a_changed, b),
        ("later_driver_change", 1.0, 0.0, a, b_changed),
        ("combined", .91, -.0125, a_changed, b_changed),
    )
    control = case_control(case)
    if control is None:
        return rows
    initial = control[1]
    changed = round(initial + SPECIAL_PARAMETERS[upgrade(case)][3], 6)
    return (*[(*row, initial) for row in rows], ("case_driver_change", 1.0, 0.0, a, b, changed))


def base_wacc(params):
    debt = params["debt_weight"]
    return ((1 - debt) * (params["risk_free"] + params["beta"] * params["erp"])
            + debt * params["pretax_debt_cost"] * (1 - params["tax_rate"]))


def invalid_wacc_scenario(case):
    perpetual = [(i, s["params"]) for i, s in enumerate(case["segments"]) if s["method"] == "perpetuity"]
    indices = [i for i, _ in perpetual] or list(range(len(case["segments"])))
    if perpetual:
        spread = round(min(p["terminal_growth"] - base_wacc(p) for _, p in perpetual) - .005, 6)
    else:
        spread = -1.25
    values = {}
    for i, segment in enumerate(case["segments"]):
        if i in indices:
            actual = dict.fromkeys(("tv", "pv_tv", "ev"), "#N/A")
        else:
            _, actual = segment_value(segment, case["discount_timing"], 1, spread)
        for row in (25, 26, 28):
            values[f"{COLS[i]}{row}"] = actual[SEGMENT[row][0]]
    values.update(dict.fromkeys(("B31", "B32", "B33"), "#N/A"))
    if upgrade(case) == "09":
        services = segment_value(case["segments"][1], case["discount_timing"], 1, spread)
        values.update(sensitivity_checks(case, services, 1, spread))
    if upgrade(case) == "11":
        values.update(dict.fromkeys(("B54", "B55", "B56"), "#N/A"))
    if upgrade(case) == "13":
        values.update(dict.fromkeys(("B54", "B55", "B56", "B58"), "#N/A"))
    if upgrade(case) == "14":
        values["B54"] = "#N/A"
    if upgrade(case) == "15":
        values.update(dict.fromkeys(("B54", "B55", "B56", "B57"), "#N/A"))
    inputs = [1.0, spread, *(driver["initial"] for driver in operating_drivers(case))]
    control = case_control(case)
    if control is not None:
        inputs.append(control[1])
    return {"inputs": inputs, "values": values, "check": list(values)}


def residual_tax_shield(losses, terminal_ebit, params, wacc):
    """Discount only the cash tax saved in years that consume residual losses."""
    capacity = max(0.0, terminal_ebit) * params.get("nol_cap", 0)
    if capacity <= 0:
        return 0.0
    if params["terminal_growth"] < 0:
        raise ValueError("Residual tax-loss cases require nonnegative terminal EBIT growth")
    growth_factor = 1 + params["terminal_growth"]
    discount = 1 + wacc
    discounted_losses = 0.0
    remaining = max(0.0, losses)
    while remaining > 0:
        used = min(remaining, capacity)
        discounted_losses += used / discount
        remaining -= used
        capacity *= growth_factor
        discount *= 1 + wacc
    return discounted_losses * params["tax_rate"]


def segment_value(segment, timing, price_scale, wacc_delta):
    p = segment["params"]
    family = segment["family"]
    prior = segment["history"][-1]
    units = prior.get("closing_units", 0)
    unscaled_revenue = prior["revenue_run_rate"]
    nwc = p.get("opening_nwc_at_valuation", prior["operating_nwc"])
    nol = p.get("opening_nol", 0)
    time = 0.0
    expansion_depreciation = []
    wacc = base_wacc(p) + wacc_delta
    if wacc <= -1 or (segment["method"] == "perpetuity" and wacc <= p["terminal_growth"]):
        raise ValueError("WACC is outside the valid range for the terminal method")
    periods = []
    for x in segment["forecast"]:
        fraction = x["period_fraction"]
        if family == "subscription":
            closing = units * (1 - x["churn_rate"]) + x["new_accounts"]
            unscaled_revenue = (units + closing) / 2 * x["annual_price"] / 1_000_000
            units = closing
        elif family == "retail":
            surviving = units - x["closures"]
            assert surviving > 0
            unscaled_revenue = (surviving + x["openings"] * x["first_year_factor"]) * x["annual_sales_per_store"]
            units = surviving + x["openings"]
        elif family == "capacity":
            units += x["capacity_additions"]
            sales = min(x["demand"], units * x["utilization"])
            unscaled_revenue = sales * x["unit_price"] / 1_000_000
            expansion_depreciation.append(x["expansion_capex"] / p["expansion_life"])
        else:
            unscaled_revenue *= 1 + x["growth"]

        annualized = unscaled_revenue * price_scale
        revenue = annualized * fraction
        if family == "turnaround":
            ebitda = revenue * (1 - x["variable_cost_rate"]) - x["fixed_opex"] * fraction
        else:
            ebitda = revenue * x["ebitda_margin"]
        ebitda -= x.get("associate_income", 0) * fraction
        da = revenue * x["da_rate"]
        if family == "capacity":
            da += sum(expansion_depreciation[-p["expansion_life"]:])
        ebit = ebitda - da
        used = min(nol, max(ebit, 0) * p.get("nol_cap", 0))
        cash_tax = max(0, ebit - used) * p["tax_rate"]
        if family == "turnaround":
            nol += max(0, -ebit) - used
        closing_nwc = annualized * x["nwc_rate"]
        delta_nwc = closing_nwc - nwc
        nwc = closing_nwc
        capex = revenue * x["maintenance_capex_rate"] + x.get("expansion_capex", 0)
        fcff = ebit - cash_tax + da - capex - delta_nwc
        time += fraction
        exponent = time - fraction / 2 if timing == "mid" else time
        pv_fcff = fcff / (1 + wacc)**exponent
        periods.append(dict(revenue=revenue, ebitda=ebitda, da=da, ebit=ebit, cash_tax=cash_tax,
                            nwc=nwc, delta_nwc=delta_nwc, capex=capex, fcff=fcff, pv_fcff=pv_fcff, nol=nol))

    fade = []
    stable_opening_revenue = annualized
    if "fade_growth_year_1" in p:
        normalized_nopat_margin = (p["terminal_margin"] - p["terminal_da_rate"]) * (1 - p["tax_rate"])
        for year in (1, 2):
            growth = p[f"fade_growth_year_{year}"]
            stable_opening_revenue *= 1 + growth
            fcff = stable_opening_revenue * normalized_nopat_margin * (1 - growth / p[f"fade_roic_year_{year}"])
            fade.append((stable_opening_revenue, fcff))
    terminal_revenue = stable_opening_revenue * (1 + p["terminal_growth"])
    terminal_ebitda = terminal_revenue * p["terminal_margin"]
    terminal_da = terminal_revenue * p["terminal_da_rate"]
    terminal_ebit = terminal_ebitda - terminal_da
    normalized_nwc_increase = (terminal_revenue - stable_opening_revenue) * p["terminal_nwc_rate"]
    nopat = terminal_ebit * (1 - p["tax_rate"])
    net_reinvestment = 0.0
    if "terminal_roic" in p:
        net_reinvestment = nopat * p["terminal_growth"] / p["terminal_roic"]
        terminal_fcff = nopat - net_reinvestment
    else:
        terminal_fcff = nopat + terminal_da - terminal_revenue * p["terminal_capex_rate"] - normalized_nwc_increase
    if segment["method"] == "perpetuity":
        transition = annualized * p["terminal_nwc_rate"] - nwc
        perpetuity = terminal_fcff / (wacc - p["terminal_growth"])
        tv = (perpetuity / (1 + wacc)**len(fade)
              + sum(fcff / (1 + wacc)**year for year, (_, fcff) in enumerate(fade, 1))
              - transition / (1 + wacc))
    else:
        transition = 0.0
        tv = periods[-1]["ebitda"] * p["exit_multiple"]
    tax_shield = residual_tax_shield(nol, terminal_ebit, p, wacc)
    tv += tax_shield
    pv_tv = tv / (1 + wacc)**time
    pv_forecasts = sum(y["pv_fcff"] for y in periods)
    return periods, dict(wacc=wacc, terminal_revenue=terminal_revenue,
                         terminal_ebitda=terminal_ebitda, terminal_fcff=terminal_fcff,
                         tv=tv, pv_tv=pv_tv, pv_forecasts=pv_forecasts, ev=pv_tv + pv_forecasts,
                         terminal_nwc_transition=transition, terminal_tax_shield=tax_shield,
                         net_reinvestment=net_reinvestment, fade=fade)


def expected(case, price_scale=1.0, wacc_delta=0.0, driver_value=None, later_driver_value=None, other_input=None):
    if any(value is not None for value in (driver_value, later_driver_value, other_input)):
        drivers = operating_drivers(case)
        case = deepcopy(case)
        for driver, value in zip(drivers, (driver_value, later_driver_value), strict=True):
            if value is None:
                continue
            source = case["segments"][driver["segment"]][driver["table"]]
            if driver["table"] == "forecast":
                source = source[driver["period"]]
            source[driver["field"]] = int(value) if driver["field"] == "expansion_life" else value
        if other_input is not None:
            _, table, field, _ = SPECIAL_PARAMETERS[upgrade(case)]
            data = case["bridge"] if table == "bridge" else case["segments"][0]["params"]
            data[field] = other_input
    segments = [segment_value(s, case["discount_timing"], price_scale, wacc_delta)
                for s in case["segments"]]
    cells = {}
    for i, periods in enumerate(zip(*(s[0] for s in segments), strict=True)):
        for row, (key, _, _) in ANNUAL.items():
            cells[f"{COLS[i]}{row}"] = sum(p[key] for p in periods)
    for i, (_, valuation) in enumerate(segments):
        for row, (key, _, _) in SEGMENT.items():
            cells[f"{COLS[i]}{row}"] = valuation[key]
    bridge = case["bridge"]
    ev = sum(s[1]["ev"] for s in segments)
    debt = ev * case["segments"][0]["params"]["debt_weight"] if upgrade(case) == "13" else bridge["debt"]
    equity = ev + bridge["cash"] + bridge["non_operating_assets"] - debt - bridge["nci"]
    if "associate_ownership" in bridge:
        equity += (bridge["associate_equity_value_100pct"] * bridge["associate_ownership"]
                   - bridge["operating_cash_required"] - bridge["customer_cash_held"])
    cells.update(B31=ev, B32=equity, B33=equity / bridge["diluted_shares_m"])
    add_upgrade_checks(cells, case, segments, price_scale, wacc_delta)
    return cells


def add_upgrade_checks(cells, case, segments, price_scale, wacc_delta):
    code = upgrade(case)
    bridge = case["bridge"]
    source = case["segments"][0]
    periods, estimate = segments[0]
    if code == "09":
        cells.update(sensitivity_checks(case, segments[1], price_scale, wacc_delta))
    elif code == "11":
        growth = source["params"]["terminal_growth"]
        wacc = estimate["wacc"]
        first = estimate["terminal_fcff"] - estimate["terminal_nwc_transition"]
        remaining = estimate["terminal_fcff"] * (1 + growth) / (wacc - growth)
        time = sum(row["period_fraction"] for row in source["forecast"]) + 1
        alternate = estimate["pv_forecasts"] + (first + remaining) / (1 + wacc)**time
        cells.update(B52=estimate["net_reinvestment"], B53=first, B54=remaining,
                     B55=alternate, B56=alternate - cells["B31"])
    elif code == "12":
        forecast = source["forecast"][-1]
        income = forecast["associate_income"] * forecast["period_fraction"]
        cells.update(B52=periods[-1]["revenue"] * forecast["ebitda_margin"], B53=income,
                     B54=bridge["cash"] - bridge["operating_cash_required"] - bridge["customer_cash_held"],
                     B55=bridge["associate_ownership"] * bridge["associate_equity_value_100pct"])
    elif code == "13":
        cells.update(equity_cash_flow_checks(periods, estimate, source["params"], wacc_delta, cells["B32"]))
    elif code == "14":
        first, second = estimate["fade"]
        cells.update(B52=first[1], B53=second[1],
                     B54=estimate["terminal_fcff"] / (estimate["wacc"] - source["params"]["terminal_growth"]),
                     B55=second[0], B56=estimate["net_reinvestment"])
    elif code == "15":
        cells.update(currency_checks(periods, estimate, source["params"], cells["B32"], bridge))


def equity_cash_flow_checks(periods, value, params, spread, bridge_equity):
    weight = params["debt_weight"]
    cost_equity = params["risk_free"] + params["beta"] * params["erp"] + spread / (1 - weight)
    after_tax_debt = params["pretax_debt_cost"] * (1 - params["tax_rate"])
    wacc = value["wacc"]
    growth = params["terminal_growth"]
    remaining_ev = value["tv"]
    debts = [remaining_ev * weight]
    for period in reversed(periods):
        remaining_ev = (remaining_ev + period["fcff"]) / (1 + wacc)
        debts.append(remaining_ev * weight)
    debts.reverse()
    cells = {}
    pv_equity = 0.0
    for i, period in enumerate(periods):
        col = COLS[i]
        opening, closing = debts[i:i + 2]
        fcfe = period["fcff"] - opening * after_tax_debt + closing - opening
        cells.update({f"{col}52": closing, f"{col}53": fcfe})
        pv_equity += fcfe / (1 + cost_equity)**(i + 1)
    terminal_fcfe = value["terminal_fcff"] + debts[-1] * (growth - after_tax_debt)
    pv_equity += terminal_fcfe / (cost_equity - growth) / (1 + cost_equity)**len(periods)
    cells.update(B54=pv_equity, B55=pv_equity - bridge_equity, B56=terminal_fcfe, B57=cost_equity, B58=debts[0])
    return cells


def currency_checks(periods, value, params, local_equity, bridge):
    ratio = (1 + params["inflation_usd"]) / (1 + params["inflation_local"])
    spot = params["spot_usd_per_lcr"]
    wacc = (1 + value["wacc"]) * ratio - 1
    growth = (1 + params["terminal_growth"]) * ratio - 1
    direct_ev = 0
    cells = {}
    for i, period in enumerate(periods, 1):
        fx = spot * ratio**i
        cash_flow = period["fcff"] * fx
        cells[f"{COLS[i - 1]}58"], cells[f"{COLS[i - 1]}59"] = fx, cash_flow
        direct_ev += cash_flow / (1 + wacc)**i
    terminal_fx = spot * ratio**(len(periods) + 1)
    terminal_usd = terminal_fx * (value["terminal_fcff"] / (wacc - growth)
                                  - value["terminal_nwc_transition"] / (1 + wacc))
    direct_ev += terminal_usd / (1 + wacc)**len(periods)
    at_spot = value["ev"] * spot
    direct_equity = direct_ev + (local_equity - value["ev"]) * spot
    cells.update(B52=wacc, B53=growth, B54=direct_ev, B55=at_spot, B56=direct_ev - at_spot,
                 B57=direct_equity / bridge["diluted_shares_m"])
    return cells


def sensitivity_checks(case, services, price_scale, wacc_delta):
    software, service_source = case["segments"]
    bridge = case["bridge"]
    multiple = service_source["params"]["exit_multiple"]
    service_periods, service_value = services
    service_time = sum(period["period_fraction"] for period in service_source["forecast"])
    one_turn_pv = service_periods[-1]["ebitda"] / (1 + service_value["wacc"])**service_time
    bridge_value = bridge["cash"] + bridge["non_operating_assets"] - bridge["debt"] - bridge["nci"]
    columns = tuple(zip("BCD", SENSITIVITY_STEPS, strict=True))
    cells = {f"{col}52": multiple + step for col, step in columns}
    for row, step in enumerate(SENSITIVITY_STEPS, 53):
        spread = wacc_delta + step / 100
        wacc = base_wacc(software["params"]) + spread
        cells[f"A{row}"] = wacc
        if wacc <= software["params"]["terminal_growth"]:
            cells.update({f"{col}{row}": "#N/A" for col, _ in columns})
            continue
        _, software_value = segment_value(software, case["discount_timing"], price_scale, spread)
        for col, mult_step in columns:
            ev = software_value["ev"] + service_value["ev"] + one_turn_pv * mult_step
            cells[f"{col}{row}"] = (ev + bridge_value) / bridge["diluted_shares_m"]
    return cells
