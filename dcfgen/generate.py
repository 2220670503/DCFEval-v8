"""Generate self-contained Harbor tasks from the original case catalog."""

import argparse
import csv
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from .cases import CASES
from .cases import inputs_for
from .instructions import render
from .valuation import (ANNUAL, COLS, SEGMENT, TOTAL, UPGRADE_CHECKS, case_control, expected,
                        invalid_wacc_scenario, operating_drivers, scenario_inputs, upgrade)
from .workbook import spec_for

TEMPLATES = Path(__file__).with_name("templates")


def csv_file(path, rows):
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")


def score_spec(case):
    baseline = expected(case)
    cells = {}
    added = UPGRADE_CHECKS.get(upgrade(case), {})
    for cell in baseline:
        row = int(cell[1:])
        if cell in added:
            label, group = added[cell], "valuation"
        else:
            _, label, group = (ANNUAL | SEGMENT | TOTAL)[row]
        rate = row == 21 or label in ("Software WACC", "USD WACC", "USD stable growth", "Cost of equity", "Year-end USD per LCR")
        absolute = 2e-7 if rate else 2e-5 if row == 33 else 2e-4
        cells[cell] = {"label": label, "group": group, "absolute": absolute, "relative": 2e-7}
    scenarios = {}
    for name, *inputs in scenario_inputs(case):
        values = expected(case, *inputs)
        assert name == "base" or any(abs(value - baseline[cell]) > 10 * cells[cell]["absolute"]
                                     for cell, value in values.items())
        scenarios[name] = {"inputs": inputs, "values": values, "check": list(values)}
    scenarios["invalid_wacc"] = invalid_wacc_scenario(case)
    audit = reconciliation_audit(case, baseline)
    if audit:
        overrides, values = audit
        scenarios["reconciliation_links"] = {
            "inputs": scenarios["base"]["inputs"], "result_overrides": overrides, "values": values, "check": list(values)
        }
    years = {f"{COLS[i]}5": row["year"] for i, row in enumerate(case["segments"][0]["forecast"])}
    labels = {f"{COLS[i]}20": segment["name"] for i, segment in enumerate(case["segments"])}
    revision = 5 if upgrade(case) in ("13", "14", "15") else 4 if added else 3
    spec = {"task": case["id"], "version": revision, "cells": cells, "scenarios": scenarios,
            "forecast_years": years, "segment_labels": labels, "drivers": operating_drivers(case)}
    if case_control(case):
        spec["control_cells"] = ["B2", "B3", "B4", "B5", "B6"]
    return spec


def reconciliation_audit(case, base):
    """Distinguish a live second valuation from a direct copy of the matching first valuation."""
    code = upgrade(case)
    source = case["segments"][0]
    years = sum(row["period_fraction"] for row in source["forecast"])
    stable_growth = source["params"]["terminal_growth"]
    unchanged = {cell: base[cell] for cell in ("B27", "B31", "B32", "B33")}
    if code == "11":
        overrides = {"B53": base["B53"] + 7.3, "B54": base["B54"] - 2.1}
        alternate = base["B27"] + sum(overrides.values()) / (1 + base["B21"])**(years + 1)
        return overrides, unchanged | {"B55": alternate, "B56": alternate - base["B31"]}
    if code == "13":
        cost_equity = base["B57"]
        change = 4.9 / (1 + cost_equity) - 1.7 / (cost_equity - stable_growth) / (1 + cost_equity)**years
        alternate = base["B54"] + change
        return {"B53": base["B53"] + 4.9, "B56": base["B56"] - 1.7}, unchanged | {
            "B54": alternate, "B55": alternate - base["B32"]}
    if code == "15":
        p = source["params"]
        q = (1 + p["inflation_usd"]) / (1 + p["inflation_local"])
        stable_fx = p["spot_usd_per_lcr"] * q**(years + 1)
        wacc, growth = base["B52"], base["B53"]
        new_growth = growth + .004
        change = (3.2 / (1 + wacc)
                  + base["B24"] * stable_fx * (1 / (wacc - new_growth) - 1 / (wacc - growth)) / (1 + wacc)**years)
        alternate = base["B54"] + change
        return {"B59": base["B59"] + 3.2, "B53": new_growth}, unchanged | {
            "B54": alternate, "B55": base["B55"], "B56": alternate - base["B55"],
            "B57": base["B57"] + change / case["bridge"]["diluted_shares_m"]}
    return None


def create_task(root, case):
    task = root / case["id"]
    for folder in (f"environment/data/{case['id']}", "solution", "tests"):
        (task / folder).mkdir(parents=True, exist_ok=True)
    (task / "instruction.md").write_text(render(case), encoding="utf-8")
    config = (TEMPLATES / "task.toml").read_text()
    tags = {
        "company": case["company"], "seed": case["seed"],
        "forecasts": len(case["segments"][0]["forecast"]),
        "discount_timing": case["discount_timing"],
        "drivers": [s["family"] for s in case["segments"]],
        "terminal_methods": [s["method"] for s in case["segments"]],
    }
    extras = "\n".join(f"{key} = {json.dumps(value)}" for key, value in tags.items())
    (task / "task.toml").write_text(config.replace("\n[agent]", f"\n{extras}\n\n[agent]"), encoding="utf-8")
    for source, dest in ((".dockerignore", "environment"),
                         ("verify.py", "tests"), ("test.sh", "tests"), ("solve.sh", "solution")):
        out = task / dest / source
        shutil.copyfile(TEMPLATES / source, out)
        if source.endswith(".sh"):
            out.chmod(0o755)
    folder = task / "environment" / "data" / case["id"]
    bridge = case["bridge"]
    if "notes" in case:
        bridge = {key: bridge[key] for key in ("debt", "non_operating_assets", "nci", "diluted_shares_m")}
        for name, rows in case["notes"].items():
            csv_file(folder / f"{name}.csv", rows)
    if upgrade(case) == "13":
        bridge = {key: value for key, value in bridge.items() if key != "debt"}
    csv_file(folder / "bridge.csv", [bridge])
    for number, segment in enumerate(case["segments"], 1):
        prefix = f"segment_{number}"
        csv_file(folder / f"{prefix}_historical.csv", segment["history"])
        forecast = segment["forecast"]
        if "notes" in case:
            forecast = [{key: value for key, value in row.items() if key != "associate_income"} for row in forecast]
        csv_file(folder / f"{prefix}_forecast.csv", forecast)
        csv_file(folder / f"{prefix}_valuation.csv", [segment["params"]])
    manifest = "".join(f"{sha256(file.read_bytes()).hexdigest()}  {file.name}\n" for file in sorted(folder.glob("*.csv")))
    (folder / ".checksums.sha256").write_text(manifest, encoding="ascii")
    dockerfile = (TEMPLATES / "Dockerfile").read_text()
    dockerfile = dockerfile.replace("@TASK_ID@", case["id"])
    dockerfile = dockerfile.replace("@MANIFEST_SHA256@", sha256(manifest.encode("ascii")).hexdigest())
    (task / "environment" / "Dockerfile").write_text(dockerfile)
    checks = score_spec(case)
    write_json(task / "tests" / "expected.json", checks)
    return {"id": case["id"], "sheets": spec_for(case), "expected": checks["scenarios"]["base"]["values"],
            "path": str(task / "solution" / "reference.xlsx")}


def portable_export(job):
    import xlsxwriter

    with xlsxwriter.Workbook(job["path"]) as book:
        # Identical seeds and formulas should produce identical workbook files.
        book.set_properties({"created": datetime(2000, 1, 1)})
        section = book.add_format({"bold": True, "font_color": "#FFFFFF", "bg_color": "#183451"})
        currency = book.add_format({"num_format": "#,##0.00"})
        integer = book.add_format({"num_format": "0"})
        rate = book.add_format({"num_format": "0.00%"})
        title = book.add_format({"font_size": 14, "bold": True, "font_color": "#172D47"})
        input_format = book.add_format({"bg_color": "#FBF1D3", "font_color": "#214C99", "num_format": "0.0000"})
        for name, cells in job["sheets"].items():
            sheet = book.add_worksheet(name)
            sheet.hide_gridlines(2)
            sheet.set_column("A:A", 36)
            sheet.set_column("B:O", 22 if name == "Results" else 17)
            for cell, value in cells.items():
                row = int(cell[1:])
                style = None
                if cell == "A2" and name != "Controls":
                    style = title
                elif name == "Results" and row in (5, 20, 30, 41) and (cell[0] == "A" or row == 20):
                    style = section
                elif cell[0] != "A":
                    style = (input_format if name == "Controls" and row in (2, 3, 4, 5)
                             else rate if (name == "Results" and row in (21, 47)) or (name.startswith("Segment") and row == 28)
                             else integer if row == 5 and (name == "Results" or name.startswith("Segment"))
                             else currency)
                if isinstance(value, str) and value.startswith("="):
                    cached = job["expected"].get(cell, 0) if name == "Results" else 0
                    sheet.write_formula(cell, value, style, cached)
                else:
                    sheet.write(cell, value, style)


def artifact_export(jobs, modules, node, preview_dir):
    with TemporaryDirectory(prefix="dcfeval-artifact-") as tmp:
        scratch = Path(tmp)
        manifest = scratch / "manifest.json"
        write_json(manifest, jobs)
        (scratch / "node_modules").symlink_to(modules, target_is_directory=True)
        renderer = scratch / "render_reference.mjs"
        shutil.copyfile(Path(__file__).with_name(renderer.name), renderer)
        command = [node, str(renderer), str(manifest)]
        if preview_dir:
            preview_dir.mkdir(parents=True, exist_ok=True)
            command.append(str(preview_dir))
        subprocess.run(command, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("DCFEval"))
    parser.add_argument("--seed-offset", type=int, default=0)
    parser.add_argument("--batches", type=int, default=1, help="Number of seeded catalog variants")
    parser.add_argument("--only", action="append", choices=[case[0] for case in CASES])
    parser.add_argument("--artifact-modules", type=Path)
    parser.add_argument("--node", default="node")
    parser.add_argument("--preview-dir", type=Path)
    parser.add_argument("--replace", action="store_true", help="Replace an output generated by this tool")
    args = parser.parse_args()
    if args.batches < 1:
        parser.error("--batches must be positive")
    root = args.output.resolve()
    marker = root / ".dcfeval-generated"
    if root.exists() and (not args.replace or not marker.is_file()):
        parser.error("Choose a new output or use --replace on a previously generated output.")
    root.parent.mkdir(parents=True, exist_ok=True)
    specs = [spec for spec in CASES if not args.only or spec[0] in args.only]
    with TemporaryDirectory(prefix=".dcfeval-build-", dir=root.parent) as tmp:
        stage = Path(tmp) / "tasks"
        jobs = []
        for batch in range(args.batches):
            for spec in specs:
                case = inputs_for(spec, args.seed_offset + 10000 * batch)
                if batch:
                    case["id"] += f"-variant-{batch + 1:03d}"
                job = create_task(stage, case)
                if args.artifact_modules:
                    jobs.append(job)
                else:
                    portable_export(job)
        if args.artifact_modules:
            artifact_export(jobs, args.artifact_modules.resolve(), args.node,
                            args.preview_dir.resolve() if args.preview_dir else None)
            for job in jobs:
                Path(job["path"] + ".inspect.ndjson").unlink(missing_ok=True)
        # Metadata lives at repository level. Harbor scans only task directories here.
        (stage / marker.name).write_text("dcfeval-v5\n", encoding="utf-8")
        if root.exists():
            backup = Path(tmp) / "previous"
            root.rename(backup)
            try:
                stage.rename(root)
            except OSError:
                backup.rename(root)
                raise
        else:
            stage.rename(root)
    print(f"Generated {len(specs) * args.batches} Harbor tasks at {root}")


if __name__ == "__main__":
    main()
