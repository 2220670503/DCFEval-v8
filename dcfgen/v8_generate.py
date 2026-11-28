"""Generate original as-of, path-dependent DCF evaluation tasks in Harbor format."""

import argparse
import shutil
from hashlib import sha256
from math import isfinite
from pathlib import Path
from tempfile import TemporaryDirectory

from dcfgen.generate import TEMPLATES, artifact_export, csv_file, portable_export, write_json
from dcfgen.v8.economics import AS_OF, BASE, CONTROLS, MODES, NA, calculate, make_case, select_terms
from dcfgen.v8.workbook import HEADLINE, PATH_LABELS, workbook


HERE = Path(__file__).with_name("v8")
SECTORS = (
    ("Eastmarsh Toll Road", "Linthwaite Quay", "Orchard Bay Freight", "Aster Ridge Car Park", "Strand Ferry Terminal"),
    ("Westford Waste Heat", "Summit Fibre Network", "Milldam Biomass", "Redfern Water Works", "Kestrel District Cooling"),
    ("Riverbend Car Ferry", "Lakeshore Recycling", "Northbelt Bus Depot", "Grove Quarry Logistics", "Pine Junction Airfreight"),
)
TERMINAL = {
    "handover": (
        "At close 3 the concession must end. Sell for the state's terminal_bid times the approved "
        "terminal_bid_scale, applying the same restoration, basis and NWC treatment as surrender. "
        "There is no activity or cash flow after close 3."
    ),
    "merchant": (
        "A surviving operator automatically moves into an ongoing merchant regime at close 3. "
        "There is no disposal or NWC release at close 3. Concession-era losses expire at conversion. "
        "The supplied normalized_ebit is the first post-concession year's baseline EBIT, before the "
        "revenue control and expansion uplift. Apply both proportionate adjustments to it. It is already "
        "normalized for the stable business, so do not apply the explicit-period expansion opex or D&A again. "
        "Apply full tax, then fund all recurring reinvestment using stable growth divided by stable ROIC. "
        "The terminal value at close 3 is the growing perpetuity of the resulting first-year FCFF. "
        "Apply the parallel shift to the approved stable WACC. Stable WACC must exceed stable growth, "
        "and ROIC must be positive and exceed growth. If any of these conditions fails, the DCF is unavailable."
    ),
    "renewal": (
        "At close 3 a surviving operator chooses handover or a two-year run-off renewal after observing "
        "the third state. Handover disposes for terminal_bid times approved terminal_bid_scale under "
        "ordinary disposal rules. Renewal uses ordinary close-3 operating cash and tax with no disposal. "
        "Pay the approved renewal_fee at close 3. The fee is non-deductible. The fixed supplied run-off "
        "FCFF at closes 4 and 5 is already after tax and reinvestment. The old tax basis and losses "
        "entirely lapse at the handoff. The close-3 NWC remains committed and is recovered once together "
        "with renewal_end_receipt at close 5. There is no additional activity or tax at that settlement. "
        "Discount from closes 4 and 5 to close 3 using the approved annual renewal rate plus the parallel "
        "shift. A nonpositive compounding base makes the DCF unavailable. Choose the greater total "
        "close-3 value, including trading cash and tax. Handover on a tie."
    ),
}


def catalog(batch, seed_offset):
    for family, mode in enumerate(MODES):
        for position, sector in enumerate(SECTORS[family]):
            order = family * 5 + position + 1
            suffix = f"-variant-{batch+1:03d}" if batch else ""
            seed = 85239 + order + seed_offset + 10000 * batch
            yield make_case(order - 1, mode, sector, seed, f"{order:02d}-{mode}{suffix}")


def spec_for(case):
    baseline = calculate(case)
    cells = {}
    for row, key in enumerate(case.terms, 6):
        cells[f"Evidence!B{row}"] = (f"{key} record ID", "evidence")
        cells[f"Evidence!C{row}"] = (f"{key} normalized amount", "evidence")
    for row, label in enumerate(HEADLINE, 6):
        cells[f"Results!B{row}"] = (label, "valuation" if row <= 13 else "operations" if row <= 20 else "policy")
    for row in range(6, 14):
        for col, label in zip("BCDEFGHIJKLMNOPQ", PATH_LABELS, strict=True):
            group = "tax" if col in "IJKLM" else "policy" if col in "CDEPQ" else "operations"
            cells[f"Paths!{col}{row}"] = (label, group)
    assert baseline.keys() == cells.keys()
    metrics = {
        addr: dict(label=label, group=group, absolute=0 if (addr.startswith("Evidence!B") or addr.startswith(("Paths!C", "Paths!D", "Paths!E"))) else 1e-6,
                   relative=0 if (addr.startswith("Evidence!B") or addr.startswith(("Paths!C", "Paths!D", "Paths!E"))) else 2e-7,
                   binary=addr.startswith(("Paths!C", "Paths!D", "Paths!E")))
        for addr, (label, group) in cells.items()
    }
    weights = dict(evidence=.14, tax=.12, policy=.15, valuation=.17, operations=.06,
                   earlier_notice=.04, interim_notice=.035, restatement=.035, demand=.04, joint=.045,
                   curve=.035, surrender=.035, boundary_probability=.02,
                   invalid_discount=.02, missing_authority=.025, independent_forward=.03)
    assert abs(sum(weights.values()) - 1) < 1e-10
    scenarios = {}

    def add(name, inputs, values, overrides=None):
        assert values.keys() <= cells.keys()
        assert all(value == NA or isfinite(value) for value in values.values())
        scenarios[name] = dict(inputs=inputs, values=values)
        if overrides:
            scenarios[name]["overrides"] = overrides

    add("base", BASE, baseline)
    tax_record = baseline["Evidence!B6"]
    just_before_tax_notice = next(row["published"] for row in case.notices if row["record_id"] == tax_record) - 1
    for name, inputs in {
        "earlier_notice": (*BASE[:5], 20260820),
        "interim_notice": (*BASE[:5], just_before_tax_notice),
        "restatement": (*BASE[:5], 20261130),
        "demand": (.76, 0, 1, 0, 1, AS_OF),
        "joint": (1.15, .011, .85, -.135, 1.28, 20260820),
        "curve": (1, .039, 1, 0, 1, AS_OF),
        "surrender": (1, 0, 1.62, .06, .66, AS_OF),
        "boundary_probability": (1, 0, .82, -1, 1, AS_OF),
    }.items():
        altered = calculate(case, inputs)
        assert abs(altered["Results!B6"] - baseline["Results!B6"]) > 1e-6, (case.slug, name)
        add(name, inputs, altered)
    shift = -.095 if case.mode == "merchant" else -1.2
    errors = dict.fromkeys(("Results!B6", "Results!B9", "Results!B13"), NA)
    evidence = {cell: value for cell, value in baseline.items() if cell.startswith("Evidence!")}
    add("invalid_discount", (1, shift, 1, 0, 1, AS_OF), errors | evidence)
    early_cutoff = min(row["published"] for row in case.notices if row["term"] == "tax_rate") - 1
    eligible = select_terms(case, early_cutoff)
    missing_evidence = {}
    for row, key in enumerate(case.terms, 6):
        missing_evidence[f"Evidence!B{row}"], missing_evidence[f"Evidence!C{row}"] = eligible.get(key, (NA, NA))
    add("missing_authority", (*BASE[:5], early_cutoff), errors | missing_evidence)
    overrides = {f"Results!B{i}": baseline[f"Results!B{i}"] + change
                 for i, change in enumerate((3.75, -4.25, 6.5), 14)}
    updated_pv = sum(value * baseline[f"Results!B{row}"] for row, value in enumerate(overrides.values(), 18))
    add("independent_forward", BASE, {
        "Results!B6": baseline["Results!B6"], "Results!B7": baseline["Results!B7"],
        "Results!B9": updated_pv, "Results!B10": baseline["Results!B6"] - updated_pv,
        "Results!B13": baseline["Results!B13"],
    }, overrides)
    keys = [f"Results!B{row}" for row in range(6, 14)]
    keys += [f"Evidence!B{row}" for row in range(6, 6 + len(case.terms))]
    keys += [f"Paths!{col}{row}" for col in "CDE" for row in range(6, 14) if col != "E" or case.mode == "renewal"]
    return dict(task=case.slug, version=8, controls=[x[0] for x in CONTROLS], cells=metrics,
                weights=weights, scenarios=scenarios, key_cells=keys)


def table(header, entries):
    return "\n".join((f"| {header[0]} | {header[1]} |", "|---|---|",
                      *(f"| {address} | {label} |" for address, label in entries)))


def create(root, case):
    target = root / case.slug
    environment = target / "environment"
    raw = environment / "data" / case.slug
    raw.mkdir(parents=True)
    solution, tests = (target / folder for folder in ("solution", "tests"))
    solution.mkdir()
    tests.mkdir()
    spec = spec_for(case)
    prompt = (HERE / "instruction.md").read_text().format(
        sector=case.sector, terminal=TERMINAL[case.mode],
        controls=table(("Control", "Description"), ((f"`Controls!{cell} = {val}`", name) for cell, name, val in CONTROLS)),
        evidence=table(("Row", "Term"), enumerate(case.terms, 6)),
        results=table(("Cell", "Measure"), ((f"B{row}", name) for row, name in enumerate(HEADLINE, 6))),
        paths=table(("Column", "Measure"), zip("BCDEFGHIJKLMNOPQ", PATH_LABELS, strict=True)),
    )
    (target / "instruction.md").write_text(prompt)
    settings = (TEMPLATES / "task.toml").read_text().replace("timeout_sec = 185", "timeout_sec = 345")
    (target / "task.toml").write_text(settings.replace("\n[agent]", f"\nbenchmark_revision = 8\nseed = {case.seed}\n\n[agent]"))
    csv_file(raw / "case.csv", [case.facts])
    csv_file(raw / "tape.csv", list(case.states))
    csv_file(raw / "notices.csv", list(case.notices))
    manifest = "".join(f"{sha256(file.read_bytes()).hexdigest()}  {file.name}\n" for file in sorted(raw.glob("*.csv")))
    (raw / ".checksums.sha256").write_text(manifest)
    docker = (TEMPLATES / "Dockerfile").read_text().replace("@TASK_ID@", case.slug)
    (environment / "Dockerfile").write_text(docker.replace("@MANIFEST_SHA256@", sha256(manifest.encode()).hexdigest()))
    shutil.copyfile(TEMPLATES / ".dockerignore", environment / ".dockerignore")
    shutil.copyfile(TEMPLATES / "verify.py", tests / "verify.py")
    shutil.copyfile(HERE.parent / "master/verifier.py", tests / "master_verifier.py")
    shutil.copyfile(HERE / "verifier.py", tests / "verifier.py")
    shutil.copyfile(TEMPLATES / "solve.sh", solution / "solve.sh")
    (solution / "solve.sh").chmod(0o755)
    (tests / "test.sh").write_text("#!/bin/bash\nset -euo pipefail\npython /tests/verifier.py\n")
    (tests / "test.sh").chmod(0o755)
    write_json(tests / "expected.json", spec)
    baseline = {cell.split("!")[1]: val for cell, val in spec["scenarios"]["base"]["values"].items()
                if cell.startswith("Results!")}
    return dict(id=case.slug, path=str(solution / "reference.xlsx"), sheets=workbook(case),
                expected=baseline, layout="concession")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--batches", default=1, type=int)
    parser.add_argument("--seed-offset", default=0, type=int)
    parser.add_argument("--only", action="append", help="Exact task ID, repeatable")
    parser.add_argument("--artifact-modules", type=Path)
    parser.add_argument("--node", default="node")
    parser.add_argument("--preview-dir", type=Path)
    args = parser.parse_args()
    final = args.output.resolve()
    if args.batches < 1 or final.exists():
        parser.error("Choose a positive batch count and a new output directory")
    final.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".dcfeval-v8-", dir=final.parent) as scratch:
        stage = Path(scratch) / "tasks"
        stage.mkdir()
        count = 0
        for batch in range(args.batches):
            jobs = []
            for case in catalog(batch, args.seed_offset):
                if args.only and case.slug not in args.only:
                    continue
                job = create(stage, case)
                count += 1
                if args.artifact_modules:
                    jobs.append(job)
                else:
                    portable_export(job)
            if jobs:
                artifact_export(jobs, args.artifact_modules, args.node, args.preview_dir)
                for job in jobs:
                    Path(job["path"] + ".inspect.ndjson").unlink(missing_ok=True)
        if not count or (args.only and count != len(set(args.only))):
            parser.error("An --only task ID did not match the selected batches")
        (stage / ".dcfeval-v8").write_text("dcfeval-v8\n")
        stage.rename(final)
    print(f"Generated {count} v8 tasks at {final}")


if __name__ == "__main__":
    main()
