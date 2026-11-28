"""Build the v6 challenge suite from five seeded financial mechanisms."""

import argparse
import json
import math
from hashlib import sha256
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from .challenge import apv, claims, fx, option, tax
from .challenge.common import CONTROL_CELLS, NA, columns_for, make_case
from .generate import TEMPLATES, csv_file, portable_export, write_json

FAMILIES = (
    ("apv", apv, ("Alder Components", "Marlowe Logistics", "Rowan Services")),
    ("option", option, ("Maris Renewables", "Taylor Coatings", "Juniper Facilities")),
    ("fx", fx, ("Banyan Instruments", "Meadow Textiles", "Cairn Foods")),
    ("claims", claims, ("Kestrel Networks", "Orchard Circuits", "Birch Automation")),
    ("tax", tax, ("Cinder Materials", "Granite Specialty", "Linden Diagnostics")),
)
REWARD_WEIGHTS = {
    "operations": 0.10,
    "cash_flow": 0.16,
    "valuation": 0.22,
    "control_1": 0.065,
    "control_2": 0.065,
    "control_3": 0.065,
    "control_4": 0.065,
    "joint_a": 0.05,
    "joint_b": 0.04,
    "tight_case": 0.04,
    "wide_case": 0.04,
    "invalid_rate": 0.03,
    "link_audit": 0.04,
    "peer_audit": 0.02,
}
KEY_CELLS = (
    ("B31", "B32", "B33", "B53", "D15"),
    ("B31", "B32", "B33", "B53", "B54", "C14"),
    ("B31", "B32", "B33", "B53", "B54", "B55"),
    ("B31", "B32", "B33", "B54", "B59"),
    ("B31", "B32", "B33", "B53", "C8", "D9"),
)
MARKER = ".dcfeval-challenge-v6"


def catalog(batch, seed_offset):
    for family_index, (slug, family, names) in enumerate(FAMILIES):
        for position, name in enumerate(names):
            order = 3 * family_index + position + 1
            key = f"{order:02d}-{slug}"
            if batch:
                key += f"-variant-{batch + 1:03d}"
            seed = 21300 + order + seed_offset + 10000 * batch
            yield make_case(key, name, seed, family), family, KEY_CELLS[family_index]


def contract(case, family, baseline):
    cells_by_row = {}
    for cell in baseline:
        cells_by_row.setdefault(int(cell[1:]), []).append(cell)
    outputs = []
    health = []
    for row, (label, _) in sorted(family.METRICS.items()):
        cells = cells_by_row[row]
        if len(cells) > 1:
            outputs.append((f"{cells[0]}:{cells[-1]}", label))
        else:
            health.append((cells[0], label))
    inputs = "\n".join(
        f"- `Controls!{address} = {value}` ({label})."
        for address, label, value in zip(
            CONTROL_CELLS, family.CONTROLS, case.base, strict=True
        )
    )
    format_rows = lambda rows: "\n".join(
        f"| {cell} | {label} |" for cell, label in rows
    )
    return f"""# {case.name} advanced DCF

Create a self-contained, formula-driven Excel workbook from a blank workbook. Use the original CSV files in
`/app/data` as the sole case input. Submit one workbook at `/app/output.xlsx`. You choose all supporting
sheets and their layout. There is no supplied workbook or formula skeleton. Files forecast.csv and
assumptions.csv contain the supplied values. Work entirely offline.

## Valuation conventions
{family.DESCRIPTION.strip()}

## Grading interface

{inputs}

The verifier changes these controls alone and in combination, including between distinct economic regimes.
Use live Excel formulas for every mapped numeric result. Numeric year labels belong in Results!B5:F5.
Keep full numerical precision. The evaluator may replace Results!B51 and B52 to check that B31 depends on
these reported components. Place any independent valuation path on its own calculation chain. Use actual
Excel `#N/A` for the specified invalid discount case. Styles and supporting schedules are your choice.
A material error in a key valuation or required reconciliation limits the score to 0.80.

| Results cells | Series in order |
|---|---|
{format_rows(outputs)}

| Results cell | Value |
|---|---|
{format_rows(health)}
"""


def score_spec(case, family, key_cells):
    base = family.calculate(case, case.base)
    cells = {}
    for cell in base:
        label, group = family.METRICS[int(cell[1:])]
        cells[cell] = dict(label=label, group=group, absolute=2e-6, relative=2e-7)

    def entry(controls, values, overrides=None):
        assert set(values) <= set(cells)
        assert all(value == NA or math.isfinite(value) for value in values.values())
        data = dict(inputs=list(controls), values=values, check=list(values))
        if overrides:
            data["result_overrides"] = overrides
        return data

    scenarios = {"base": entry(case.base, base)}
    for i, shock in enumerate(case.shocks):
        values = list(case.base)
        values[i] = shock
        scenarios[f"control_{i + 1}"] = entry(values, family.calculate(case, values))
    combinations = {
        "joint_a": case.shocks,
        "joint_b": (
            case.stresses[1][0],
            case.shocks[1],
            case.stresses[0][2],
            case.shocks[3],
        ),
        "tight_case": case.stresses[0],
        "wide_case": case.stresses[1],
    }
    for scenario, controls in combinations.items():
        scenarios[scenario] = entry(controls, family.calculate(case, controls))
    for name, scenario in scenarios.items():
        if name != "base":
            assert any(
                abs(value - base[cell]) > 1e-5
                for cell, value in scenario["values"].items()
            ), (case.slug, name)
    scenarios["invalid_rate"] = entry(
        family.invalid_controls(case), dict.fromkeys(("B31", "B32", "B33"), NA)
    )
    scenarios["link_audit"] = entry(
        case.base,
        {"B31": base["B31"] + 3.25},
        {"B51": base["B51"] + 5.75, "B52": base["B52"] - 2.5},
    )
    weights = dict(REWARD_WEIGHTS)
    if hasattr(family, "peer_audit"):
        overrides, verification = family.peer_audit(case, base)
        scenarios["peer_audit"] = entry(case.base, verification, overrides)
    else:
        weights["link_audit"] += weights.pop("peer_audit")
    return {
        "task": case.slug,
        "version": 6,
        "cells": cells,
        "scenarios": scenarios,
        "forecast_years": {
            f"{col}5": row["year"]
            for col, row in zip(columns_for(), case.annual, strict=True)
        },
        "segment_labels": {},
        "control_cells": CONTROL_CELLS,
        "weights": weights,
        "key_cells": key_cells,
    }


def create_task(root, case, family, key_cells):
    directory = root / case.slug
    source_root = directory / "environment" / "data" / case.slug
    source_root.mkdir(parents=True)
    solution = directory / "solution"
    tests = directory / "tests"
    solution.mkdir()
    tests.mkdir()
    spec = score_spec(case, family, key_cells)
    (directory / "instruction.md").write_text(
        contract(case, family, spec["scenarios"]["base"]["values"]), encoding="utf-8"
    )
    config = (
        (TEMPLATES / "task.toml")
        .read_text()
        .replace("timeout_sec = 185", "timeout_sec = 265")
    )
    metadata = f"\ncompany = {json.dumps(case.name)}\nseed = {case.seed}\nbenchmark_revision = 6\n"
    (directory / "task.toml").write_text(
        config.replace("\n[agent]", metadata + "\n[agent]")
    )
    csv_file(source_root / "forecast.csv", case.annual)
    csv_file(source_root / "assumptions.csv", [case.parameters])
    for name, rows in case.extras.items():
        csv_file(source_root / f"{name}.csv", rows)
    manifest = "".join(
        f"{sha256(p.read_bytes()).hexdigest()}  {p.name}\n"
        for p in sorted(source_root.glob("*.csv"))
    )
    (source_root / ".checksums.sha256").write_text(manifest, encoding="ascii")
    dockerfile = (TEMPLATES / "Dockerfile").read_text()
    (directory / "environment" / "Dockerfile").write_text(
        dockerfile.replace("@TASK_ID@", case.slug).replace(
            "@MANIFEST_SHA256@", sha256(manifest.encode()).hexdigest()
        )
    )
    shutil.copyfile(
        TEMPLATES / ".dockerignore", directory / "environment" / ".dockerignore"
    )
    shutil.copyfile(TEMPLATES / "verify.py", tests / "verify.py")
    shutil.copyfile(
        Path(__file__).parent / "challenge" / "verifier.py",
        tests / "challenge_verifier.py",
    )
    shutil.copyfile(TEMPLATES / "solve.sh", solution / "solve.sh")
    (solution / "solve.sh").chmod(0o755)
    (tests / "test.sh").write_text(
        "#!/bin/bash\nset -euo pipefail\npython /tests/challenge_verifier.py\n"
    )
    (tests / "test.sh").chmod(0o755)
    write_json(tests / "expected.json", spec)
    portable_export(
        dict(
            path=str(solution / "reference.xlsx"),
            sheets=family.workbook(case),
            expected=spec["scenarios"]["base"]["values"],
        )
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--batches", type=int, default=1)
    parser.add_argument("--seed-offset", type=int, default=0)
    args = parser.parse_args()
    root = args.output.resolve()
    if args.batches < 1 or root.exists():
        parser.error("Use a positive batch count and a new output directory")
    root.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".challenge-v6-", dir=root.parent) as scratch:
        stage = Path(scratch) / "tasks"
        stage.mkdir()
        for batch in range(args.batches):
            for case, family, key in catalog(batch, args.seed_offset):
                create_task(stage, case, family, key)
        (stage / MARKER).write_text("dcfeval-v6\n")
        stage.rename(root)
    print(f"Generated {15 * args.batches} v6 Harbor tasks at {root}")


if __name__ == "__main__":
    main()
