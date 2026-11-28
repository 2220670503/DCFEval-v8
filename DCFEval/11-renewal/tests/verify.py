"""Grade one submitted DCF workbook with deterministic, side-effect-free checks."""

import argparse
import json
import math
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic
from zipfile import ZipFile

from openpyxl import load_workbook
from openpyxl.utils.cell import coordinate_to_tuple


WEIGHTS = {"operations": .15, "cash_flow": .21, "valuation": .26, "price_up": .065,
           "discount_up": .065, "driver_change": .085, "later_driver_change": .075,
           "combined": .06, "invalid_wacc": .03}
CONTROL_CELLS = ("B2", "B3", "B4", "B5")
KEY_VALUATION_CELLS = {"B31", "B32", "B33"}
TOTAL_VERIFICATION_SEC = 145
PER_SCENARIO_SEC = 18


class RecalculationError(Exception):
    pass


def near(actual, target, absolute, relative):
    return (type(actual) in (int, float) and math.isfinite(actual)
            and math.isclose(actual, target, rel_tol=relative, abs_tol=absolute))


def recalculate(source, directory, soffice, deadline):
    timeout = min(PER_SCENARIO_SEC, deadline - monotonic())
    if timeout <= 0:
        raise RecalculationError("Workbook verification time budget exhausted")
    directory.mkdir()
    profile = (directory / "profile").as_uri()
    command = [soffice, f"-env:UserInstallation={profile}", "--headless", "--norestore",
               "--convert-to", "xlsx:Calc MS Excel 2007 XML", "--outdir", str(directory), str(source)]
    try:
        run = subprocess.run(command, timeout=timeout, capture_output=True, text=True, check=False)
    except subprocess.TimeoutExpired as exc:
        raise RecalculationError(f"LibreOffice exceeded its {timeout:.1f}-second scenario budget") from exc
    converted = directory / source.name
    if run.returncode or not converted.is_file() or not converted.stat().st_size:
        detail = (run.stderr or run.stdout).strip()[-500:]
        raise RecalculationError(f"LibreOffice produced no workbook ({run.returncode}): {detail}")
    return converted


def mapped_cells(results, addresses):
    rows, cols = zip(*(coordinate_to_tuple(address) for address in addresses))
    for row in results.iter_rows(min_row=min(rows), max_row=max(rows), min_col=min(cols), max_col=max(cols)):
        for cell in row:
            if getattr(cell, "coordinate", None) in addresses:
                yield cell


def read_results(path, addresses):
    workbook = load_workbook(path, data_only=True, read_only=True, keep_links=False)
    try:
        results = workbook["Results"]
        return {cell.coordinate: (cell.value, cell.data_type)
                for cell in mapped_cells(results, addresses)}
    finally:
        workbook.close()


def assess(submission, spec, soffice):
    deadline = monotonic() + TOTAL_VERIFICATION_SEC
    weights = dict(WEIGHTS)
    if "case_driver_change" in spec["scenarios"]:
        weights["case_driver_change"] = .04
        weights["valuation"] -= .04
    if "reconciliation_links" in spec["scenarios"]:
        weights["reconciliation_links"] = .03
        weights["valuation"] -= .03
    groups = {group: {"passed": 0, "total": 0} for group in weights}
    control_cells = spec.get("control_cells", CONTROL_CELLS)
    failures, year_failures, segment_failures, critical_failures = [], [], [], []
    if not submission.is_file() or submission.stat().st_size > 12 * 1024**2:
        return {"status": "invalid_submission", "reward": 0.0, "failures": [{"reason": "Missing or oversized output.xlsx"}]}

    try:
        with ZipFile(submission) as archive:
            members = archive.infolist()
            if len(members) > 2048 or sum(member.file_size for member in members) > 64 * 1024**2:
                return {"status": "invalid_submission", "reward": 0.0,
                        "failures": [{"reason": "Expanded XLSX data exceeds the verification limit"}]}
        original = load_workbook(submission, read_only=True, keep_links=False)
        try:
            controls = original["Controls"]
            results = original["Results"]
            for address, initial in zip(control_cells, spec["scenarios"]["base"]["inputs"], strict=True):
                if not near(controls[address].value, initial, 1e-10, 0):
                    return {"status": "invalid_submission", "reward": 0.0,
                            "failures": [{"cell": f"Controls!{address}", "reason": "Expected an editable base-case input"}]}
            addresses = set(spec["cells"])
            labels = spec["segment_labels"]
            has_formula = {cell.coordinate for cell in mapped_cells(results, addresses) if cell.data_type == "f"}
        finally:
            original.close()
    except Exception as exc:
        return {"status": "invalid_submission", "reward": 0.0,
                "failures": [{"reason": f"Cannot read the required XLSX sheets ({type(exc).__name__})"}]}

    with TemporaryDirectory(prefix="dcf-verifier-") as tmp:
        working = Path(tmp)
        source = working / "original.xlsx"
        shutil.copyfile(submission, source)
        for name, scenario in spec["scenarios"].items():
            group_cells = spec["cells"] if name == "base" else {
                cell: spec["cells"][cell] for cell in scenario["check"]
            }
            try:
                if monotonic() >= deadline:
                    raise RecalculationError("Workbook verification time budget exhausted")
                scenario_path = working / f"{name}.xlsx"
                original = load_workbook(source, keep_links=False)
                try:
                    if name != "base":
                        for cell, value in zip(control_cells, scenario["inputs"], strict=True):
                            original["Controls"][cell] = value
                    for cell, value in scenario.get("result_overrides", {}).items():
                        original["Results"][cell] = value
                    # Rewriting strips saved formula caches before Calc imports the copy.
                    # Some XLSX producers initialize every formula cache to zero.
                    original.save(scenario_path)
                finally:
                    original.close()
                converted = recalculate(scenario_path, working / name, soffice, deadline)
                values = read_results(converted, addresses | set(spec["forecast_years"]) | set(labels))
            except (RecalculationError, KeyError, OSError, ValueError) as exc:
                values = {}
                failures.append({"scenario": name, "reason": f"Workbook recalculation failed: {exc}"})

            for cell, year in spec["forecast_years"].items():
                actual, _ = values.get(cell, (None, None))
                if not near(actual, year, 0, 0):
                    year_failures.append({"scenario": name, "cell": f"Results!{cell}",
                                          "reason": "Incorrect or missing numeric forecast year",
                                          "expected": year, "actual": actual if type(actual) in (int, float, str) else None})

            for cell, label in labels.items():
                actual, _ = values.get(cell, (None, None))
                if not isinstance(actual, str) or actual.strip().casefold() != label.casefold():
                    segment_failures.append({"scenario": name, "cell": f"Results!{cell}",
                                             "reason": "Incorrect or missing segment name",
                                             "expected": label, "actual": actual})

            for cell, meta in group_cells.items():
                group = meta["group"] if name == "base" else name
                target = scenario["values"][cell]
                actual, cell_type = values.get(cell, (None, None))
                groups[group]["total"] += 1
                matches = (cell_type == "e" and actual == target if target == "#N/A"
                           else near(actual, target, meta["absolute"], meta["relative"]))
                if cell in has_formula and matches:
                    groups[group]["passed"] += 1
                else:
                    failure = {
                        "scenario": name, "cell": f"Results!{cell}", "metric": meta["label"],
                        "reason": ("Expected an Excel #N/A error" if target == "#N/A" else "Incorrect or missing value")
                        if cell in has_formula else "Missing live formula",
                        "expected": target, "actual": actual if type(actual) in (str, int, float, bool) else None,
                    }
                    failures.append(failure)
                    if cell in KEY_VALUATION_CELLS:
                        critical_failures.append(failure)

    raw_reward = round(sum(weights[g] * v["passed"] / v["total"] for g, v in groups.items()), 8)
    max_reward = .80 if critical_failures else .95 if year_failures or segment_failures else 1.0
    return {"status": "graded", "reward": min(raw_reward, max_reward), "raw_reward": raw_reward,
            "critical_valuation_pass": not critical_failures, "forecast_years_pass": not year_failures,
            "segment_labels_pass": not segment_failures,
            "groups": groups, "failures": year_failures + segment_failures + failures}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--submission", type=Path, default=Path("/app/output.xlsx"))
    parser.add_argument("--spec", type=Path, default=Path(__file__).with_name("expected.json"))
    parser.add_argument("--logs", type=Path, default=Path("/logs/verifier"))
    parser.add_argument("--soffice", default="soffice")
    args = parser.parse_args()
    if not shutil.which(args.soffice):
        raise SystemExit("Verifier setup error: soffice is unavailable")
    spec = json.loads(args.spec.read_text())
    result = assess(args.submission, spec, args.soffice)
    args.logs.mkdir(parents=True, exist_ok=True)
    (args.logs / "diagnostics.json").write_text(json.dumps(result, indent=2, default=str) + "\n")
    (args.logs / "reward.txt").write_text(f"{result['reward']}\n")
    print(f"Reward {result['reward']} ({len(result['failures'])} diagnostics)")


if __name__ == "__main__":
    main()
