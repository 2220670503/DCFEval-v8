"""Offline regressions for v8 financial traps and spreadsheet interoperability."""

import argparse
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from shutil import which
from tempfile import TemporaryDirectory

from openpyxl import load_workbook

from dcfgen.v8.verifier import assess


def stale_sources(book):
    for row in book["Notices"].iter_rows(min_row=5, min_col=8, max_col=8):
        cell, = row
        r = cell.row
        cell.value = f"=IF(D{r}<=Controls!B7,D{r}*1000+A{r},0)"


def discount_stub_as_full_year(book):
    for period in (1, 2, 3):
        cell = book["Results"][f"B{17 + period}"]
        cell.value = re.sub(r"Inputs!B\d+\+\d", str(period), cell.value)


def probability_without_conditioning(book):
    for row in (6, 8):
        book["Tape"][f"D{row}"] = book["Tape"][f"D{row-1}"].value


def overlook_expand_basis(book):
    for row in book["Ledger"].iter_rows(min_row=6, min_col=6, max_col=6):
        cell, = row
        cell.value = re.sub(r"-Evidence!C\d+\*Controls!B6\*\(1-\(.*\)\)$", "", cell.value)


def shorten_tax_loss_limit_to_trading(book):
    for row in book["Ledger"].iter_rows(min_row=6, min_col=14, max_col=18):
        for cell in row:
            cell.value = cell.value.replace(f"H{cell.row}", f"E{cell.row}")


def zero_option_reinvestment(book):
    for cell, in book["Terminal"].iter_rows(min_row=6, min_col=5, max_col=5):
        cell.value = re.sub(r"\*\(1-Evidence!C\d+/Evidence!C\d+\)", "", cell.value)


def release_nwc_twice(book):
    for label, settlement in zip(book["Ledger"]["A"][5:], book["Ledger"]["G"][5:], strict=True):
        if label.value.endswith(" exit"):
            settlement.value += f"+D{settlement.row}"


def clone_forward_value(book):
    book["Results"]["B9"] = "=B6"


def hide_decision_change(book):
    for row in range(6, 14):
        book["Paths"][f"C{row}"] = "=1"


def use_future_state_for_surrender(book):
    page = book["Decisions"]
    factor = "Results!B20/Results!B19"
    for row in range(6, 14):
        first, second = re.findall(r"Terminal!G\d+", page[f"E{row}"].value)
        page[f"G{row}"] = (f"=(1-D{row})*MAX(C{row},B{row}+{factor}*{first})"
                           f"+D{row}*MAX(C{row},B{row}+{factor}*{second})")


def excel_equivalent_types(book):
    book["Controls"]["B2"] = "=1"
    book["Controls"]["B3"] = "=-0.0"
    for row in range(6, 14):
        for col in "CDE":
            cell = book["Paths"][f"{col}{row}"]
            cell.value = f"=({cell.value[1:]})=1"


MUTANTS = (
    ("used_newest_record_irrespective_of_authority", "01-handover", stale_sources, False),
    ("treated_first_stub_as_full_year", "01-handover", discount_stub_as_full_year, False),
    ("used_unconditional_transitions", "06-merchant", probability_without_conditioning, False),
    ("forgot_unrecovered_expansion_basis_on_sale", "01-handover", overlook_expand_basis, False),
    ("capped_losses_on_trading_income_before_disposal", "11-renewal", shorten_tax_loss_limit_to_trading, False),
    ("omitted_stable_reinvestment", "06-merchant", zero_option_reinvestment, False),
    ("released_working_capital_twice", "11-renewal", release_nwc_twice, False),
    ("copied_backward_valuation_into_reconciliation", "11-renewal", clone_forward_value, False),
    ("used_static_expansion_flag", "06-merchant", hide_decision_change, False),
    ("used_unobservable_period3_state_for_surrender", "06-merchant", use_future_state_for_surrender, False),
    ("equivalent_excel_flag_and_control_types", "11-renewal", excel_equivalent_types, True),
)


def check(tasks, workers, soffice):
    def run(entry):
        label, case, mutate, should_pass = entry
        task = tasks / case
        spec = json.loads((task / "tests/expected.json").read_text())
        with TemporaryDirectory(prefix="dcfeval-v8-mutant-") as scratch:
            source = task / "solution/reference.xlsx"
            book = load_workbook(source)
            mutate(book)
            sample = Path(scratch) / "mutant.xlsx"
            book.save(sample)
            book.close()
            result = assess(sample, spec, soffice)
        assert result["status"] == "graded", (label, result)
        assert all("Recalculation failed" not in failure["reason"] for failure in result["failures"]), label
        if should_pass:
            assert result["reward"] == 1, (label, result["failures"][:5])
        else:
            assert result["reward"] < 1, (label, result["reward"])
        return dict(case=case, mutation=label, score=result["reward"], raw=result["raw_reward"],
                    checks_failed=len(result["failures"]), examples=result["failures"][:2])

    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(run, MUTANTS))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tasks", type=Path)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--soffice", default=which("soffice"))
    args = parser.parse_args()
    assert args.soffice
    print(json.dumps(check(args.tasks, args.workers, args.soffice), indent=2))


if __name__ == "__main__":
    main()
