"""Score live formulas in independently recalculated scenario workbooks."""

import argparse
import json
import re
from pathlib import Path
from shutil import which
from tempfile import TemporaryDirectory
from time import monotonic
from zipfile import ZipFile

from openpyxl import load_workbook

if __package__:
    from dcfgen.master.verifier import invalid, qualified_cells, replace
    from dcfgen.templates.verify import near, recalculate
else:
    from master_verifier import invalid, qualified_cells, replace
    from verify import near, recalculate


def control_number(cell):
    if cell.data_type == "f" and re.fullmatch(r"=[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?", cell.value):
        return float(cell.value[1:])
    return cell.value


def valid(value, dtype, target, metric):
    if target == "#N/A":
        return value == target and dtype == "e"
    if metric.get("binary") and type(value) is bool:
        value = int(value)
    return near(value, target, metric["absolute"], metric["relative"])


def assess(submission, spec, soffice):
    if not submission.is_file() or not 0 < submission.stat().st_size <= 12 * 1024**2:
        return invalid("Missing or oversized output.xlsx")
    try:
        with ZipFile(submission) as archive:
            members = archive.infolist()
            if len(members) > 2048 or sum(item.file_size for item in members) > 64 * 1024**2:
                return invalid("Expanded XLSX data exceeds the verification limit")
            if any(file.filename.lower().startswith("xl/externallinks/")
                   or file.filename.lower().endswith("vbaproject.bin") for file in members):
                return invalid("External workbook links and macros are not supported")
        book = load_workbook(submission, keep_links=False)
    except Exception as exc:
        return invalid(f"Cannot read XLSX ({type(exc).__name__})")
    metrics = spec["cells"]
    deadline = monotonic() + 300
    groups = {name: dict(passed=0, total=0) for name in spec["weights"]}
    failures = []
    try:
        if any(name not in book.sheetnames for name in ("Controls", "Results", "Evidence", "Paths")):
            return invalid("A prescribed sheet is missing")
        control_sheet = book["Controls"]
        base = spec["scenarios"]["base"]["inputs"]
        for cell, value in zip(spec["controls"], base, strict=True):
            if not near(control_number(control_sheet[cell]), value, 1e-10, 0):
                return invalid(f"Incorrect or non-constant base-case input at Controls!{cell}")
        formulas = {cell for cell, (_, dtype) in qualified_cells(book, metrics).items() if dtype == "f"}
        with TemporaryDirectory(prefix="dcfeval-v8-") as scratch:
            root = Path(scratch)
            for name, scene in spec["scenarios"].items():
                expected = scene["values"]
                changes = ({f"Controls!{cell}": value for cell, value in zip(spec["controls"], scene["inputs"], strict=True)}
                           if name != "base" else {})
                changes.update(scene.get("overrides", {}))
                previous = {cell: book[cell.split("!", 1)[0]][cell.split("!", 1)[1]].value for cell in changes}
                sample = root / f"{name}.xlsx"
                try:
                    replace(book, changes)
                    book.save(sample)  # Openpyxl drops all stale formula caches.
                    evaluated = recalculate(sample, root / name, soffice, deadline)
                    observed = load_workbook(evaluated, read_only=True, data_only=True, keep_links=False)
                    try:
                        values = qualified_cells(observed, expected)
                    finally:
                        observed.close()
                except Exception as exc:
                    values = {}
                    failures.append(dict(scenario=name, reason=f"Recalculation failed ({type(exc).__name__}): {exc}"))
                finally:
                    replace(book, previous)
                for address, target in expected.items():
                    metric = metrics[address]
                    group = groups[metric["group"] if name == "base" else name]
                    group["total"] += 1
                    value, dtype = values.get(address, (None, None))
                    if address in formulas and valid(value, dtype, target, metric):
                        group["passed"] += 1
                    else:
                        failures.append(dict(
                            scenario=name, cell=address, metric=metric["label"],
                            reason="Missing formula" if address not in formulas else "Incorrect result",
                            expected=target, actual=value,
                        ))
    finally:
        book.close()
    raw = round(sum(spec["weights"][name] * score["passed"] / score["total"]
                    for name, score in groups.items()), 8)
    critical = set(spec["key_cells"])
    cap = .70 if any(f.get("cell") in critical for f in failures) else 1.0
    return dict(status="graded", reward=min(raw, cap), raw_reward=raw, failures=failures, groups=groups)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--submission", type=Path, default=Path("/app/output.xlsx"))
    parser.add_argument("--spec", type=Path, default=Path(__file__).with_name("expected.json"))
    parser.add_argument("--logs", type=Path, default=Path("/logs/verifier"))
    parser.add_argument("--soffice", default="soffice")
    args = parser.parse_args()
    if not which(args.soffice):
        parser.error("LibreOffice is required")
    result = assess(args.submission, json.loads(args.spec.read_text()), args.soffice)
    args.logs.mkdir(parents=True, exist_ok=True)
    (args.logs / "reward.txt").write_text(f'{result["reward"]}\n')
    (args.logs / "diagnostics.json").write_text(json.dumps(result, indent=2, default=str) + "\n")
    print(f"Reward {result['reward']} ({len(result['failures'])} diagnostics)")


if __name__ == "__main__":
    main()
