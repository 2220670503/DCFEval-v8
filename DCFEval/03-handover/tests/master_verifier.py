"""Score the two investees and parent valuation without exposing the reference workbook."""

import argparse
import json
from pathlib import Path
from shutil import which
from tempfile import TemporaryDirectory
from time import monotonic
from zipfile import BadZipFile, ZipFile

from openpyxl import load_workbook

if __package__:
    from dcfgen.templates.verify import (
        RecalculationError,
        mapped_cells,
        near,
        recalculate,
    )
else:
    from verify import RecalculationError, mapped_cells, near, recalculate


def qualified_cells(book, qualified_addresses):
    addresses = {}
    for item in qualified_addresses:
        sheet, address = item.split("!", 1)
        addresses.setdefault(sheet, set()).add(address)
    return {
        f"{name}!{cell.coordinate}": (cell.value, cell.data_type)
        for name, cells in addresses.items()
        for cell in mapped_cells(book[name], cells)
    }


def replace(book, coordinates):
    for name, value in coordinates.items():
        sheet, cell = name.split("!", 1)
        book[sheet][cell] = value


def invalid(reason):
    return {
        "status": "invalid_submission",
        "reward": 0.0,
        "failures": [{"reason": reason}],
    }


def assess(submission, spec, soffice):
    deadline = monotonic() + 300
    if not submission.is_file() or not 0 < submission.stat().st_size <= 12 * 1024**2:
        return invalid("Missing or oversized output.xlsx")
    try:
        with ZipFile(submission) as archive:
            members = archive.infolist()
            if (
                len(members) > 2048
                or sum(item.file_size for item in members) > 64 * 1024**2
            ):
                return invalid("Expanded XLSX data exceeds the verification limit")
            names = [item.filename.lower() for item in members]
            if any(
                n.startswith("xl/externallinks/") or n.endswith("vbaproject.bin")
                for n in names
            ):
                return invalid("External workbook links and macros are not supported")
        book = load_workbook(submission, read_only=True, keep_links=False)
        try:
            initial = spec["scenarios"]["base"]["inputs"]
            for address, target in zip(spec["controls"], initial, strict=True):
                if not near(book["Controls"][address].value, target, 1e-10, 0):
                    return invalid(
                        f"Expected an editable base-case input at Controls!{address}"
                    )
            mapped = qualified_cells(book, spec["cells"])
            formulas = {cell for cell, (_, kind) in mapped.items() if kind == "f"}
        finally:
            book.close()
    except Exception as exc:
        return invalid(f"Cannot read required XLSX sheets ({type(exc).__name__})")
    failures = []
    groups = {group: [0, 0] for group in spec["weights"]}
    critical = set(spec["key_cells"])
    with TemporaryDirectory(prefix="dcfeval-v7-") as scratch:
        working = Path(scratch)
        for name, scenario in spec["scenarios"].items():
            expectations = scenario["values"]
            years = spec["years"]
            try:
                sample = working / f"{name}.xlsx"
                book = load_workbook(submission, keep_links=False)
                try:
                    if name != "base":
                        replace(
                            book,
                            {
                                f"Controls!{cell}": value
                                for cell, value in zip(
                                    spec["controls"], scenario["inputs"], strict=True
                                )
                            },
                        )
                    replace(book, scenario.get("overrides", {}))
                    # Saving the copy clears stale workbook formula values before Calc runs.
                    book.save(sample)
                finally:
                    book.close()
                evaluated = recalculate(sample, working / name, soffice, deadline)
                book = load_workbook(
                    evaluated, data_only=True, read_only=True, keep_links=False
                )
                try:
                    observed = qualified_cells(book, set(expectations) | set(years))
                finally:
                    book.close()
            except (
                BadZipFile,
                RecalculationError,
                KeyError,
                OSError,
                ValueError,
            ) as exc:
                failures.append(
                    {
                        "scenario": name,
                        "reason": f"Workbook recalculation failed: {exc}",
                    }
                )
                observed = {}
            for cell, year in years.items():
                value, _ = observed.get(cell, (None, None))
                if not near(value, year, 0, 0):
                    failures.append(
                        {
                            "scenario": name,
                            "cell": cell,
                            "reason": "Incorrect numeric period label",
                            "expected": year,
                            "actual": value,
                        }
                    )
            for cell, target in expectations.items():
                meta = spec["cells"][cell]
                group = meta["group"] if name == "base" else name
                tally = groups[group]
                tally[1] += 1
                actual, kind = observed.get(cell, (None, None))
                good = (
                    (kind == "e" and actual == "#N/A")
                    if target == "#N/A"
                    else near(actual, target, meta["absolute"], meta["relative"])
                )
                if good and cell in formulas:
                    tally[0] += 1
                else:
                    reason = (
                        "Missing formula"
                        if cell not in formulas
                        else "Incorrect result"
                    )
                    failures.append(
                        {
                            "scenario": name,
                            "cell": cell,
                            "reason": reason,
                            "metric": meta["label"],
                            "expected": target,
                            "actual": actual,
                        }
                    )
    raw = round(
        sum(
            spec["weights"][key] * passed / total
            for key, (passed, total) in groups.items()
        ),
        8,
    )
    if any(row.get("cell") in critical for row in failures):
        cap = 0.70
    elif any(row.get("cell") in spec["years"] for row in failures):
        cap = 0.95
    else:
        cap = 1.0
    return {
        "status": "graded",
        "reward": min(raw, cap),
        "raw_reward": raw,
        "failures": failures,
        "groups": {
            key: dict(passed=passed, total=total)
            for key, (passed, total) in groups.items()
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--submission", type=Path, default=Path("/app/output.xlsx"))
    parser.add_argument(
        "--spec", type=Path, default=Path(__file__).with_name("expected.json")
    )
    parser.add_argument("--logs", type=Path, default=Path("/logs/verifier"))
    parser.add_argument("--soffice", default="soffice")
    args = parser.parse_args()
    if not which(args.soffice):
        parser.error("LibreOffice is required")
    result = assess(args.submission, json.loads(args.spec.read_text()), args.soffice)
    args.logs.mkdir(parents=True, exist_ok=True)
    (args.logs / "reward.txt").write_text(f"{result['reward']}\n")
    (args.logs / "diagnostics.json").write_text(
        json.dumps(result, indent=2, default=str) + "\n"
    )
    print(f"Reward {result['reward']} ({len(result['failures'])} diagnostics)")


if __name__ == "__main__":
    main()
