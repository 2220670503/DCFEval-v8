"""Versioned, seeded fictional business inputs for the frozen benchmark."""

from random import Random

FAMILIES = {
    "subscription": ("Subscription", "Recurring contracts"),
    "retail": ("Retail", "Store network"),
    "capacity": ("Capacity", "Industrial production"),
    "turnaround": ("Turnaround", "Industrial services"),
    "growth": ("Growth", "Revenue growth"),
}

# Explicit seeds and business-rule variants form the frozen release.
CASES = (
    ("01-orbitdesk-subscription", "OrbitDesk", 8101, 5, 1.0, "end", ("subscription",), ("perpetuity",)),
    ("02-cedarcloud-retention", "CedarCloud", 8102, 5, 1.0, "mid", ("subscription",), ("multiple",)),
    ("03-emberpantry-expansion", "Ember Pantry", 8103, 5, 1.0, "end", ("retail",), ("perpetuity",)),
    ("04-linden-market-closures", "Linden Market", 8104, 6, 1.0, "mid", ("retail",), ("multiple",)),
    ("05-aurora-components-capacity", "Aurora Components", 8105, 5, 1.0, "end", ("capacity",), ("perpetuity",)),
    ("06-keelworks-vintages", "KeelWorks", 8106, 6, 1.0, "mid", ("capacity",), ("multiple",)),
    ("07-northline-tax-losses", "Northline Services", 8107, 5, 1.0, "end", ("turnaround",), ("perpetuity",)),
    ("08-harborfield-loss-cap", "Harborfield Services", 8108, 6, 1.0, "mid", ("turnaround",), ("multiple",)),
    ("09-verdan-sotp-stub", "Verdan Group", 8109, 5, 0.5, "mid", ("growth", "growth"), ("perpetuity", "multiple")),
    ("10-meridian-sotp-stub", "Meridian Works", 8110, 6, 0.75, "end", ("growth", "growth"), ("multiple", "perpetuity")),
    ("11-summit-roic-reinvestment", "Summit Grid", 8111, 5, 1.0, "end", ("growth",), ("perpetuity",)),
    ("12-willow-associate-cash", "Willow Precision", 8112, 6, 1.0, "mid", ("growth",), ("multiple",)),
    ("13-cascade-equity-cash-flow", "Cascade Logistics", 8113, 5, 1.0, "end", ("growth",), ("perpetuity",)),
    ("14-redwood-terminal-fade", "Redwood Thermal", 8114, 5, 1.0, "end", ("growth",), ("perpetuity",)),
    ("15-laguna-currency-dcf", "Laguna Packaging", 8115, 6, 1.0, "end", ("growth",), ("perpetuity",)),
)

DRIVERS = {
    "subscription": ("new_accounts", "churn_rate", "annual_price"),
    "retail": ("openings", "closures", "annual_sales_per_store", "first_year_factor"),
    "capacity": ("demand", "capacity_additions", "utilization", "unit_price", "expansion_capex"),
    "turnaround": ("growth", "variable_cost_rate", "fixed_opex"),
    "growth": ("growth",),
}


def inputs_for(spec, seed_offset=0):
    task_id, name, seed, years, stub, timing, families, methods = spec
    seed += seed_offset
    rng = Random(seed)
    case_number = int(task_id[:2])
    bridge = {
        "cash": rng.randint(26, 56),
        "debt": rng.randint(52, 123),
        "non_operating_assets": rng.randint(5, 19),
        "nci": rng.randint(3, 12),
        "diluted_shares_m": rng.randint(30, 66),
    }

    def draw(low, high):
        return round(rng.uniform(low, high), 4)

    if case_number == 12:
        bridge.update(operating_cash_required=draw(8, 11), customer_cash_held=draw(5, 7),
                      associate_equity_value_100pct=draw(94, 113), associate_ownership=draw(.23, .32))
    if case_number == 13:
        bridge.update(cash=0, debt=0, non_operating_assets=0, nci=0)

    segments = []
    for index, (family, method) in enumerate(zip(families, methods, strict=True), 1):
        p = {
            "tax_rate": draw(.22, .28), "risk_free": draw(.034, .044),
            "erp": draw(.047, .060), "beta": draw(.92 + .17 * index, 1.10 + .23 * index),
            "pretax_debt_cost": draw(.05, .069), "debt_weight": draw(.16, .30),
            "terminal_growth": draw(.017, .027), "terminal_margin": draw(.22, .31),
            "terminal_da_rate": draw(.027, .039), "terminal_capex_rate": draw(.043, .060),
            "terminal_nwc_rate": draw(.07, .14),
        }
        if method == "multiple":
            p["exit_multiple"] = draw(7.5, 12.0)
        if case_number in (11, 14):
            del p["terminal_capex_rate"]
            p["terminal_roic"] = draw(.11, .155)
        if case_number == 14:
            p.update(fade_growth_year_1=draw(.125, .15), fade_growth_year_2=draw(.055, .068),
                     fade_roic_year_1=draw(.20, .26), fade_roic_year_2=draw(.16, .19))
        if case_number == 15:
            p.update(risk_free=draw(.074, .086), pretax_debt_cost=draw(.097, .12), terminal_growth=draw(.051, .059),
                     inflation_local=draw(.061, .073), inflation_usd=draw(.024, .031), spot_usd_per_lcr=draw(.31, .43))
        if family == "capacity":
            p["expansion_life"] = 3 if case_number == 5 else 4
        if family == "turnaround":
            p["opening_nol"] = rng.randint(21, 38)
            p["nol_cap"] = .80 if case_number == 7 else .45
        opening_units = {"subscription": 10000, "retail": 38, "capacity": 500000}.get(family, 0)
        if opening_units:
            opening_units = round(opening_units * draw(.9, 1.1))
        base_sales = rng.randint(95, 150)
        history = [
            {"year": year, "revenue_run_rate": round(base_sales * multiplier, 4),
             "operating_nwc": round(base_sales * multiplier * draw(.075, .105), 4),
             **({"closing_units": round(opening_units * unit_factor)} if opening_units else {})}
            for year, multiplier, unit_factor in ((2024, .91, .93), (2025, 1, 1))
        ]
        rows = []
        for i in range(years):
            row = {
                "year": 2026 + i, "period_fraction": stub if i == 0 else 1.0,
                "da_rate": draw(.022, .035), "maintenance_capex_rate": draw(.033, .051),
                "nwc_rate": draw(.077, .122),
            }
            if family != "turnaround":
                row["ebitda_margin"] = draw(.195, .281)
            if family == "subscription":
                row.update(new_accounts=rng.randint(1300, 2150), churn_rate=draw(.06, .11),
                           annual_price=round(base_sales * 1_000_000 / opening_units
                                              * (1 + .025 * (i + 1)), 2))
            elif family == "retail":
                row.update(openings=rng.randint(4, 9), closures=rng.randint(1, 4) if case_number == 4 else 0,
                           annual_sales_per_store=round(base_sales / opening_units * (1 + .03 * (i + 1)), 4),
                           first_year_factor=draw(.46, .64) if case_number == 3 else draw(.27, .49))
            elif family == "capacity":
                expansion = {1: 90000, 3: 130000} if case_number == 5 else {0: 80000, 2: 135000, 4: 95000}
                new_capacity = expansion.get(i, 0)
                demand_factors = (1.05, .91, 1.29, 1.42, 1.18, 1.63)
                row.update(demand=round(opening_units * demand_factors[i]), capacity_additions=new_capacity,
                           utilization=draw(.85, .94),
                           unit_price=round(base_sales * 1_000_000 / opening_units * (1 + .022 * i), 2),
                           expansion_capex=round(new_capacity * draw(138, 196) / 1_000_000, 4))
            elif family == "turnaround":
                row.update(growth=draw(.09, .15), variable_cost_rate=draw(.50, .56),
                           fixed_opex=round(base_sales * (0.59 - .032 * i), 4))
            else:
                growth_low, growth_high = ((.062, .115) if index == 1 else (.027, .071))
                row["growth"] = draw(growth_low, growth_high)
            if case_number == 12:
                row["associate_income"] = draw(3.5, 6.5)
            rows.append(row)
        if stub != 1:
            # Simulated opening balance at the actual valuation date, in USD millions.
            p["opening_nwc_at_valuation"] = round(history[-1]["operating_nwc"] * (1.07 if index == 1 else 1.04), 4)
        if case_number in (13, 14):
            p["terminal_nwc_rate"] = rows[-1]["nwc_rate"]
        segments.append({
            "name": ("Infrastructure Software", "Aftermarket Services")[index - 1] if len(families) == 2
                    else FAMILIES[family][1],
            "family": family, "method": method, "params": p,
            "history": history, "forecast": rows,
        })

    case = {"id": task_id, "company": name, "seed": seed, "discount_timing": timing,
            "valuation_date": {1.0: "2025-12-31", 0.5: "2026-06-30", 0.75: "2026-03-31"}[stub],
            "bridge": bridge, "segments": segments}
    if case_number == 12:
        case["notes"] = willow_disclosures(case)
    return case


def willow_disclosures(case):
    """Prepare fictional approved and superseded extracts in their original units."""
    valuation_key = int(case["valuation_date"].replace("-", ""))
    dates = (valuation_key, valuation_key, 20241231)
    bridge = case["bridge"]
    treasury = [
        {"as_of": date, "status": status, "item": item, "usd_thousands": round(amount * 1000, 1)}
        for date, status, adjustment in zip(dates, ("draft", "approved", "approved"), (.12, 0, -.09), strict=True)
        for item, amount in (
            ("reported_cash", bridge["cash"] * (1 + adjustment)),
            ("required_operating_cash", bridge["operating_cash_required"] * (1 - adjustment)),
            ("custodial_customer_cash", bridge["customer_cash_held"] * (1 + adjustment)),
        )
    ]
    investment = [
        {"as_of": date, "status": status, "total_equity_fair_value_usd_thousands": round(value * 1000, 1),
         "carrying_value_usd_thousands": round(value * ownership * 720, 1), "ownership_basis_points": round(ownership * 10000)}
        for date, status, value, ownership in (
            (dates[0], "draft", bridge["associate_equity_value_100pct"] * .91, bridge["associate_ownership"] + .023),
            (dates[2], "approved", bridge["associate_equity_value_100pct"] * .85, bridge["associate_ownership"] - .03),
            (dates[1], "approved", bridge["associate_equity_value_100pct"], bridge["associate_ownership"]),
        )
    ]
    earnings = [
        {"year": row["year"], "status": status, "equity_income_usd_thousands": round(row["associate_income"] * scale * 1000, 1)}
        for status, scale in (("draft", .86), ("approved", 1))
        for row in case["segments"][0]["forecast"]
    ]
    return {"treasury_note": treasury, "associate_ownership_note": investment, "associate_earnings_note": earnings}
