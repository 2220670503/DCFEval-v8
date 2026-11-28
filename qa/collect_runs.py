"""Extract auditable trial records from Harbor jobs without copying credentials or agent logs."""

import argparse
import csv
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import shutil


def duration(phase):
    if not phase or not phase.get("started_at") or not phase.get("finished_at"):
        return None
    start, end = (datetime.fromisoformat(phase[key]) for key in ("started_at", "finished_at"))
    return round((end - start).total_seconds(), 3)


def extract(job, destination):
    results = {}
    (destination / "diagnostics").mkdir(parents=True, exist_ok=True)
    for result_file in sorted(job.glob("*/result.json")):
        raw = json.loads(result_file.read_text())
        task = raw["task_name"]
        if task in results:
            raise ValueError(f"{job}: multiple trials for {task}")
        trial = result_file.parent
        grade = raw.get("verifier_result") or {}
        exception = raw.get("exception_info") or {}
        agent = raw.get("agent_result") or {}
        record = {
            "task": task, "trial": raw["trial_name"], "task_checksum": raw["task_checksum"],
            "started_at": raw.get("started_at"), "finished_at": raw.get("finished_at"),
            "agent": raw["agent_info"], "verifier_environment_mode": raw.get("verifier_environment_mode"),
            "reward": (grade.get("rewards") or {}).get("reward"),
            "reward_valid": raw.get("reward_valid", False),
            "exception_type": exception.get("exception_type"),
            "agent_seconds": duration(raw.get("agent_execution")),
            "verifier_seconds": duration(raw.get("verifier")),
            "input_tokens": agent.get("n_input_tokens"),
            "output_tokens": agent.get("n_output_tokens"),
        }
        diagnostics = trial / "verifier" / "diagnostics.json"
        if diagnostics.is_file():
            if json.loads(diagnostics.read_text())["reward"] != record["reward"]:
                raise ValueError(f"{trial}: verifier and Harbor rewards differ")
            shutil.copyfile(diagnostics, destination / "diagnostics" / f"{task}.json")
        workbook = trial / "artifacts" / "output.xlsx"
        if workbook.is_file():
            record["workbook_sha256"] = sha256(workbook.read_bytes()).hexdigest()
            if raw["agent_info"]["name"] != "oracle":
                folder = destination / "workbooks"
                folder.mkdir(exist_ok=True)
                shutil.copyfile(workbook, folder / f"{task}.xlsx")
        results[task] = record
    (destination / "trials.json").write_text(json.dumps(list(results.values()), indent=2) + "\n")
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--oracle", type=Path, required=True)
    parser.add_argument("--frontier", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("results"))
    args = parser.parse_args()
    oracle = extract(args.oracle, args.output / "oracle")
    frontier = extract(args.frontier, args.output / "frontier")
    if oracle.keys() != frontier.keys():
        raise ValueError("Oracle and frontier must cover the same task IDs")
    fields = ("task", "oracle", "frontier", "agent_seconds", "input_tokens", "output_tokens", "exception_type")
    with (args.output / "scores.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for name in sorted(oracle):
            baseline, model = oracle[name], frontier[name]
            if baseline["task_checksum"] != model["task_checksum"]:
                raise ValueError(f"Task revision mismatches between runs: {name}")
            writer.writerow({
                "task": name, "oracle": baseline["reward"], "frontier": model["reward"],
                **{field: model[field] for field in fields[3:]},
            })
    print(f"Collected {len(oracle)} Oracle and {len(frontier)} frontier trial records")


if __name__ == "__main__":
    main()
