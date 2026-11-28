"""Build the v7 portfolio challenge as self-contained Harbor tasks."""

import argparse
from dataclasses import dataclass
from hashlib import sha256
from itertools import combinations
from math import isfinite
from pathlib import Path
from random import Random
import re
import shutil
from tempfile import TemporaryDirectory

from .challenge import claims
from .challenge.common import NA, columns_for, draw, make_case
from .challenge_generate import FAMILIES, KEY_CELLS
from .generate import TEMPLATES, csv_file, portable_export, write_json
from .master import overlay

PAIRINGS = (
    *combinations(range(5), 2),
    *((i, (i + 2) % 5) for i in range(5)),
)
CONTROLS = tuple(f"B{i}" for i in range(2, 12))
WEIGHTS = {
    "operations": 0.07,
    "cash_flow": 0.14,
    "valuation": 0.17,
    "alpha_moved": 0.045,
    "beta_moved": 0.045,
    "dual_shock": 0.055,
    "risk_off": 0.060,
    "risk_on": 0.060,
    "lower_coupling": 0.040,
    "upper_coupling": 0.040,
    "tight_caps": 0.040,
    "wide_caps": 0.035,
    "invalid_alpha": 0.020,
    "invalid_beta": 0.020,
    "invalid_coupling": 0.020,
    "audit_stakes": 0.050,
    "audit_alternate": 0.050,
    "peer_alpha": 0.020,
    "peer_beta": 0.020,
}
MAIN_KEYS = tuple(
    f"Results!B{row}" for row in (27, 28, 30, 31, 32, 33, 37, 38, 39, 51, 52)
)


@dataclass
class Portfolio:
    slug: str
    seed: int
    alpha: object
    beta: object
    parent: dict
    probabilities: list
    marks: list
    coupling: float


@dataclass
class Investee:
    role: str
    case: object
    family: object
    family_index: int

    @property
    def connector(self):
        return "B53" if self.family is claims else "B32"


def catalog(batch, offset):
    for i, pair in enumerate(PAIRINGS, 1):
        slug = f"{i:02d}-{'-'.join(FAMILIES[f][0] for f in pair)}"
        if batch:
            slug += f"-variant-{batch + 1:03d}"
        seed = 37700 + 17 * i + 10000 * batch + offset
        a, b = (
            Investee(
                role,
                make_case(
                    slug + f"-{role.lower()}", role, seed + j * 139, FAMILIES[index][1]
                ),
                FAMILIES[index][1],
                index,
            )
            for j, (role, index) in enumerate(
                zip(("Alpha", "Beta"), pair, strict=True), 1
            )
        )
        first = a.family.calculate(a.case, a.case.base)[a.connector]
        second = b.family.calculate(b.case, b.case.base)[b.connector]
        rng = Random(seed)
        parent, probs, marks = overlay.fixture(rng, first, second)
        yield Portfolio(slug, seed, a, b, parent, probs, marks, draw(rng, 0.33, 0.66))


def qualified(sheet, values):
    return {f"{sheet}!{cell}": value for cell, value in values.items()}


def regular(case, controls):
    a = case.alpha.family.calculate(case.alpha.case, controls[:4])
    b = case.beta.family.calculate(case.beta.case, controls[4:8])
    parent = overlay.calculate(
        case.parent,
        case.probabilities,
        case.marks,
        a[case.alpha.connector],
        b[case.beta.connector],
        *controls[8:],
    )
    return qualified("Alpha", a) | qualified("Beta", b) | qualified("Results", parent)


def spec_for(case):
    a, b = case.alpha, case.beta
    base = (*a.case.base, *b.case.base, case.coupling, 1)
    cells = regular(case, base)
    weights = dict(WEIGHTS)
    measures = {}
    for qualified_address in cells:
        sheet, address = qualified_address.split("!", 1)
        if sheet == "Results":
            metrics = overlay.ROWS
        else:
            metrics = a.family.METRICS if sheet == "Alpha" else b.family.METRICS
        label, group = metrics[int(address[1:])]
        measures[qualified_address] = dict(
            label=label, group=group, absolute=2e-6, relative=2e-7
        )

    scenarios = {}

    def store(name, controls, expected, overrides=None):
        assert set(expected) <= set(cells), (
            case.slug,
            name,
            set(expected) - set(cells),
        )
        assert all(v == NA or isfinite(v) for v in expected.values()), (case.slug, name)
        entry = dict(inputs=list(controls), values=expected)
        if overrides:
            entry["overrides"] = overrides
        scenarios[name] = entry

    store("base", base, cells)
    regular_scenarios = {
        "alpha_moved": (*a.case.shocks, *b.case.base, *base[8:]),
        "beta_moved": (*a.case.base, *b.case.shocks, *base[8:]),
        "dual_shock": (*a.case.shocks, *b.case.shocks, 0.72, 1.18),
        "risk_off": (*a.case.stresses[0], *b.case.stresses[0], 0.26, 0.78),
        "risk_on": (*a.case.stresses[1], *b.case.stresses[1], 0.84, 1.35),
        "lower_coupling": (*base[:8], 0, base[9]),
        "upper_coupling": (*base[:8], 1, base[9]),
        "tight_caps": (*base[:9], 0.21),
        "wide_caps": (*base[:9], 2.25),
    }
    for name, controls in regular_scenarios.items():
        results = regular(case, controls)
        assert any(abs(results[cell] - cells[cell]) > 1e-5 for cell in cells), (
            case.slug,
            name,
        )
        store(name, controls, results)

    parent_errors = qualified(
        "Results", dict.fromkeys(("B30", "B31", "B32", "B33", "B37", "B38"), NA)
    )
    for investee, peer, selected, index in (
        (a, b, "invalid_alpha", 0),
        (b, a, "invalid_beta", 4),
    ):
        controls = list(base)
        controls[index : index + 4] = investee.family.invalid_controls(investee.case)
        group = qualified(investee.role, dict.fromkeys(("B31", "B32", "B33"), NA))
        group.update(
            {
                f"{peer.role}!{cell}": cells[f"{peer.role}!{cell}"]
                for cell in ("B31", "B32", "B33")
            }
        )
        group.update(parent_errors)
        store(selected, controls, group)
    controls = (*base[:8], 1.12, base[9])
    isolated = {
        key: cells[key]
        for key in (
            "Alpha!B31",
            "Alpha!B32",
            "Alpha!B33",
            "Beta!B31",
            "Beta!B32",
            "Beta!B33",
            "Results!B27",
            "Results!B28",
            "Results!B34",
        )
    }
    store("invalid_coupling", controls, isolated | parent_errors | {"Results!B39": NA})
    alpha_key, beta_key = f"Alpha!{a.connector}", f"Beta!{b.connector}"
    override = {
        alpha_key: max(0, cells[alpha_key]) * 0.76 + 21,
        beta_key: cells[beta_key] * 1.17 + 11,
    }
    checks = overlay.calculate(
        case.parent, case.probabilities, case.marks, *override.values(), *base[8:]
    )
    store("audit_stakes", base, qualified("Results", checks), override)

    expected_cash_1 = cells["Results!B40"] + 4.65
    expected_cash_2 = cells["Results!B41"] - 3.82
    alternate = (
        expected_cash_1 + expected_cash_2 / (1 + case.parent["second_rate"])
    ) / (1 + case.parent["first_rate"])
    link_audit = {
        f"Results!{cell}": cells[f"Results!{cell}"] for cell in ("B31", "B32")
    }
    link_audit.update(
        qualified("Results", dict(B37=alternate, B38=cells["Results!B32"] - alternate))
    )
    store(
        "audit_alternate",
        base,
        link_audit,
        qualified("Results", dict(B40=expected_cash_1, B41=expected_cash_2)),
    )

    for item in (a, b):
        scenario = f"peer_{item.role.lower()}"
        if hasattr(item.family, "peer_audit"):
            local = item.family.calculate(item.case, item.case.base)
            changes, check = item.family.peer_audit(item.case, local)
            store(
                scenario,
                base,
                qualified(item.role, check),
                qualified(item.role, changes),
            )
        else:
            weights["audit_stakes"] += weights.pop(scenario)
    key = (
        *MAIN_KEYS,
        *(f"{a.role}!{cell}" for cell in KEY_CELLS[a.family_index]),
        *(f"{b.role}!{cell}" for cell in KEY_CELLS[b.family_index]),
    )
    return dict(
        task=case.slug,
        version=7,
        controls=CONTROLS,
        cells=measures,
        weights=weights,
        scenarios=scenarios,
        key_cells=key,
        years={
            f"{item.role}!{col}5": p["year"]
            for item in (a, b)
            for col, p in zip(columns_for(), item.case.annual, strict=True)
        },
    )


PARENT_INSTRUCTIONS = """
# Holding-company DCF with a two-date portfolio contract

Build a self-contained, formula-driven Excel workbook from a blank workbook. The original CSV inputs
are in /app/data. Submit /app/output.xlsx. Choose your own supporting schedules and layout. The only
prescribed sheets are Controls, Alpha, Beta and Results for the grading coordinates below. Work offline.
No Excel macros or external workbook links. All parent values are USD millions except per-share amounts.

## Parent stakes and settlement dates

Value the two investees independently with the two sets of assumptions below. Each stake is in existing
common shares. When a case allocates claims, use the USD value allocated to existing common shares
(B53 on that investee's sheet). For other cases use the USD common equity value (B32). In both cases
floor this standalone equity at zero before multiplying by the supplied stake fraction. A negative
signed standalone DCF equity therefore has zero value as a parent holding. Keep any investee debt, tax
or currency hedge inside the appropriate investee model.

The parent and both investees share one valuation date, time 0. Each investee's fiscal closes are
measured from that date using its own period lengths. Year labels are fiscal reporting labels. The
first close of a fractional-period investee does not coincide with another investee's first full-year close.

The parent's only other items are the cash, debt and an already contracted two-date cash-settled
position with an external counterparty. The contract does not alter any investee operating or
financing cash flows. There are no fees, taxes or counterparty default on this separate contract.
The two settlement dates are exactly one and two years from the valuation date. Discount date 1 at
its annual USD factor and date 2 at the product of both annual factors. The supplied probability
rows are illustrative market pricing inputs under that discounting convention. Use them directly.

## Two-date joint distribution

Use the joint states in this order in every output: both up, Alpha-only up, Beta-only up, both down.
The row marked initial in transition.csv gives date-1 marginal up probabilities. Each numbered row gives
date-2 marginals conditional on its date-1 state, in the same order with state numbers 1–4.
For any row with supplied marginal probabilities p and q, let L = max(0, p + q - 1) and H = min(p, q).
P(both up) is L + coupling × (H - L). Derive the other three probabilities from p, q and that intersection.
Use the same coupling control for each row. Do not interpret coupling as a Pearson correlation. A path
probability is the date-1 state's probability times the selected conditional date-2 probability.
Do not replace the conditional table with a single unconditional row. When coupling is outside [0,1],
the contract and resulting parent valuation must show actual Excel #N/A. The two investees still value
independently. An invalid investee valuation likewise makes parent valuation dependent on it #N/A
while the other investee remains independently valued.

## Cash settlement and parent valuation

On each date, the reference mark is the sum of the two valuation-date USD stake values multiplied
by their own up or down multiplier for that date. The mark is a contractual reference index and is
not a second valuation of the shares. Year-specific mark multipliers are in marks.csv. Contract
parameters, parent cash, debt and shares are in parent.csv. Multiply each aggregate contract cap by
the same cap scale control. The participation rate applies only to receipts.

Gross receipt for a date is participation × max(0, mark minus that date's strike). Gross payout is
max(0, that date's floor minus mark). A payout is money paid by the parent. At date 1 pay and receive
the respective gross amounts up to their separate aggregate caps. At date 2 the incoming leg is a
high-water top-up. Take the amount by which the date-2 gross receipt exceeds what was received at
date 1, floored at zero, and limit it to the remaining receipt cap. The outgoing leg is a new payout
up to the remaining payout cap, with no high-water adjustment. Track both remaining caps separately
for every path. Never net the two legs before applying their caps.

For B51 and B52, calculate path-weighted discounted receipts and payouts separately. B32 is B51 minus
B52. Independently calculate the conditional expected date-2 net settlement for each date-1 state
and use it to compute unconditional B41. Compute B40 from the date-1 state probabilities and
settlements. Discount these two reported amounts to form B37. B38 is B32 minus B37. The evaluator
may replace B40 and B41 to test that B37 recalculates and B32 is unaffected. It may also replace an
investee's reported standalone common equity to test the parent stakes and both legs. Parent signed
NAV B30 sums the two stake values, cash, and net contract PV less parent debt. For this marked-NAV
exercise, report B31 as max(0, B30). Divide B31 by parent shares for B33.

## Grading interface

All mapped numeric outputs require live Excel formulas except the numeric year headers. All original
scenario and audit tests use the same grading interface. Core financial or reconciliation errors cap
the score at 0.70. The numeric forecast years belong in B5:F5 on both investee sheets.

### Controls
"""


def output_rows(sheet, metrics, baseline):
    labels = []
    for row, (metric, _) in sorted(metrics.items()):
        group = [
            address
            for address in baseline
            if re.fullmatch(r"[A-Z]+" + str(row), address)
        ]
        assert group, (sheet, row)
        addr = group[0] if len(group) == 1 else f"{group[0]}:{group[-1]}"
        labels.append(f"| {addr} | {metric} |")
    return "\n".join(
        (f"### {sheet} cells", "", "| Cells | Measure |", "|---|---|", *labels)
    )


def instruction(case, spec):
    text = [PARENT_INSTRUCTIONS.strip()]
    labels = (
        *(f"Alpha: {item}" for item in case.alpha.family.CONTROLS),
        *(f"Beta: {item}" for item in case.beta.family.CONTROLS),
        "Joint probability coupling",
        "Caps multiplier",
    )
    text.append(
        "\n".join(
            f"- `Controls!{cell} = {value}` ({label})."
            for cell, value, label in zip(
                CONTROLS, spec["scenarios"]["base"]["inputs"], labels, strict=True
            )
        )
    )
    for investee in (case.alpha, case.beta):
        role = investee.role
        prefix = role.lower()
        desc = investee.family.DESCRIPTION.strip().replace(
            "opening_losses.csv", f"{prefix}_opening_losses.csv"
        )
        baseline = investee.family.calculate(investee.case, investee.case.base)
        text.append(
            (
                f"## {role} standalone valuation\n\nUse {prefix}_forecast.csv and {prefix}_assumptions.csv. "
                f"In the following contract all listed cell coordinates refer to the {role} sheet alone. "
                "Its controls are listed above. Use only the inputs for this investee.\n\n"
                + desc
            )
        )
        text.append(output_rows(role, investee.family.METRICS, baseline))
    parent = overlay.calculate(
        case.parent, case.probabilities, case.marks, 1, 1, case.coupling, 1
    )
    text.append(
        "For Results matrices B60:E63, B65:E68 and B70:E73, rows are date-1 states and columns "
        "are date-2 states in the order specified above. In rows 81 through 85, columns B:E "
        "are date-1 states. In row 86, columns B:E are date-2 states."
    )
    text.append(output_rows("Results", overlay.ROWS, parent))
    return "\n\n".join(text) + "\n"


def component_workbook(investee):
    source = investee.family.workbook(investee.case)
    name = investee.role
    mapping = {
        sheet: (name if sheet == "Results" else f"{name}_{sheet}")
        for sheet in source
        if sheet != "Controls"
    }
    control_shift = 0 if name == "Alpha" else 4

    def formula(value):
        if not isinstance(value, str) or not value.startswith("="):
            return value
        value = re.sub(
            r"(Controls!\$?B\$?)([2-5])(?!\d)",
            lambda m: m[1] + str(int(m[2]) + control_shift),
            value,
        )
        return re.sub(
            r"\b([A-Za-z][A-Za-z0-9_]*)!",
            lambda m: mapping.get(m[1], m[1]) + "!",
            value,
        )

    return {
        mapping[sheet]: {
            address: formula(content) for address, content in cells.items()
        }
        for sheet, cells in source.items()
        if sheet != "Controls"
    }


def workbook(case, spec):
    sheets = overlay.workbook(
        case.parent,
        case.probabilities,
        case.marks,
        f"Alpha!{case.alpha.connector}",
        f"Beta!{case.beta.connector}",
    )
    controls = {"A1": "Portfolio controls"}
    labels = (
        *case.alpha.family.CONTROLS,
        *case.beta.family.CONTROLS,
        "Joint probability coupling",
        "Caps multiplier",
    )
    for address, label, value in zip(
        CONTROLS, labels, spec["scenarios"]["base"]["inputs"], strict=True
    ):
        controls[address] = value
        controls["A" + address[1:]] = label
    sheets["Controls"] = controls
    for investee in (case.alpha, case.beta):
        sheets.update(component_workbook(investee))
    return sheets


def create(root, case):
    target = root / case.slug
    environment = target / "environment"
    raw = environment / "data" / case.slug
    raw.mkdir(parents=True)
    tests = target / "tests"
    solution = target / "solution"
    tests.mkdir()
    solution.mkdir()
    spec = spec_for(case)
    (target / "instruction.md").write_text(instruction(case, spec), encoding="utf-8")
    config = (
        (TEMPLATES / "task.toml")
        .read_text()
        .replace("timeout_sec = 185", "timeout_sec = 345")
    )
    (target / "task.toml").write_text(
        config.replace(
            "\n[agent]", f"\nbenchmark_revision = 7\nseed = {case.seed}\n\n[agent]"
        )
    )
    for item in (case.alpha, case.beta):
        prefix = item.role.lower()
        csv_file(raw / f"{prefix}_forecast.csv", item.case.annual)
        csv_file(raw / f"{prefix}_assumptions.csv", [item.case.parameters])
        for label, rows in item.case.extras.items():
            csv_file(raw / f"{prefix}_{label}.csv", rows)
    csv_file(raw / "parent.csv", [case.parent])
    csv_file(raw / "transition.csv", case.probabilities)
    csv_file(raw / "marks.csv", case.marks)
    manifest = "".join(
        f"{sha256(f.read_bytes()).hexdigest()}  {f.name}\n"
        for f in sorted(raw.glob("*.csv"))
    )
    (raw / ".checksums.sha256").write_text(manifest, encoding="ascii")
    docker = (TEMPLATES / "Dockerfile").read_text().replace("@TASK_ID@", case.slug)
    (environment / "Dockerfile").write_text(
        docker.replace("@MANIFEST_SHA256@", sha256(manifest.encode()).hexdigest())
    )
    shutil.copyfile(TEMPLATES / ".dockerignore", environment / ".dockerignore")
    shutil.copyfile(TEMPLATES / "verify.py", tests / "verify.py")
    shutil.copyfile(
        Path(__file__).parent / "master" / "verifier.py", tests / "master_verifier.py"
    )
    shutil.copyfile(TEMPLATES / "solve.sh", solution / "solve.sh")
    (solution / "solve.sh").chmod(0o755)
    (tests / "test.sh").write_text(
        "#!/bin/bash\nset -euo pipefail\npython /tests/master_verifier.py\n"
    )
    (tests / "test.sh").chmod(0o755)
    write_json(tests / "expected.json", spec)
    parent_baseline = {
        cell.split("!", 1)[1]: value
        for cell, value in spec["scenarios"]["base"]["values"].items()
        if cell.startswith("Results!")
    }
    portable_export(
        dict(
            path=str(solution / "reference.xlsx"),
            sheets=workbook(case, spec),
            expected=parent_baseline,
        )
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--batches", type=int, default=1)
    parser.add_argument("--seed-offset", type=int, default=0)
    args = parser.parse_args()
    path = args.output.resolve()
    if args.batches < 1 or path.exists():
        parser.error("Use a positive batch count and a new output directory")
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".dcfeval-v7-", dir=path.parent) as scratch:
        stage = Path(scratch) / "tasks"
        stage.mkdir()
        for batch in range(args.batches):
            for case in catalog(batch, args.seed_offset):
                create(stage, case)
        (stage / ".dcfeval-master-v7").write_text("dcfeval-v7\n")
        stage.rename(path)
    print(f"Generated {len(PAIRINGS) * args.batches} v7 Harbor tasks at {path}")


if __name__ == "__main__":
    main()
