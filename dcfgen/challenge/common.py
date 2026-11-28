"""Shared file contracts for the challenge case families."""

from dataclasses import dataclass, field
from random import Random

COLUMNS = "BCDEFGHIJKLMNOP"
N = 5
CONTROL_CELLS = ("B2", "B3", "B4", "B5")
NA = "#N/A"
COMMON = {
    31: ("Operating enterprise value", "valuation"),
    32: ("Common equity value", "valuation"),
    33: ("Value per existing common share", "valuation"),
    51: ("PV of explicit operating flows", "valuation"),
    52: ("PV of remaining operating value", "valuation"),
}


@dataclass
class Case:
    slug: str
    name: str
    seed: int
    annual: list
    parameters: dict
    base: tuple
    shocks: tuple
    stresses: tuple
    extras: dict = field(default_factory=dict)


def draw(rng, low, high):
    return round(rng.uniform(low, high), 4)


def make_case(slug, name, seed, family):
    return family.make(slug, name, seed, Random(seed))


def columns_for(periods=N):
    return COLUMNS[:periods]


def sheet_sources(case, controls):
    inputs = {"A2": "Case inputs"}
    settings = {"A1": "Editable assumptions"}
    scalar = {}
    for row, (name, value) in enumerate(case.parameters.items(), 22):
        inputs[f"A{row}"] = name
        inputs[f"B{row}"] = value
        scalar[name] = f"Inputs!$B${row}"
    yearly = {}
    for row, name in enumerate(case.annual[0], 4):
        inputs[f"A{row}"] = name
        for col, period in zip(COLUMNS, case.annual):
            inputs[f"{col}{row}"] = period[name]
        yearly[name] = row
    for address, name, value in zip(CONTROL_CELLS, controls, case.base, strict=True):
        settings[address] = value
        settings["A" + address[1:]] = name
    return inputs, settings, scalar, yearly


def input_row(rows, name, column):
    return f"Inputs!{column}{rows[name]}"


def template(case, controls, metrics):
    inputs, settings, params, fields = sheet_sources(case, controls)
    results = {"A2": case.name}
    for row, (label, _) in metrics.items():
        results[f"A{row}"] = label
    for column, period in zip(COLUMNS, case.annual):
        results[f"{column}5"] = period["year"]
    branches = {"Inputs": inputs, "Controls": settings, "Results": results}
    return branches, results, params, fields


def safe(condition, expression):
    return f"IF({condition},NA(),{expression})"
