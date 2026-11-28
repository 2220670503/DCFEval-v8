"""Verify a blind run against the published candidate pack and collect scores."""

import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
from statistics import mean
from zipfile import ZipFile

from qa.collect_runs import extract

ROOT = Path(__file__).resolve().parents[1]
TASKS = ROOT / "challenges/v7/DCFEval"
ORACLE = ROOT / "results/v7/validation.json"
ISOLATION_CHECKS = (
    "host_exam_answers_and_tests_blocked",
    "candidate_container_csv_only_asserted",
    "shell_apps_memories_web_and_delegation_disabled",
    "fresh_cli_home_only_preseeded_with_authentication",
)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def candidate_prompt_hashes(path, tasks_root=TASKS):
    with ZipFile(path) as pack:
        names = pack.namelist()
        tasks = {name.split("/", 1)[0] for name in names}
        matched = set()
        hashes = {}
        for task in sorted(tasks):
            inputs = tasks_root / task / "environment/data" / task
            mappings = {f"{task}/instruction.md": tasks_root / task / "instruction.md"}
            mappings.update({f"{task}/data/{file.name}": file for file in sorted(inputs.glob("*.csv"))})
            chunks = []
            for name, source in mappings.items():
                value = pack.read(name)
                if source.read_bytes() != value:
                    raise ValueError(f"Published candidate input differs from the Harbor task: {name}")
                matched.add(name)
                chunks.append(value if source.name == "instruction.md" else f"\n--- {source.name} ---\n".encode() + value)
            raw_instruction, *csv_chunks = chunks
            prompt = raw_instruction + b"\n\n## Case inputs\n" + b"".join(csv_chunks)
            hashes[task] = sha256(prompt).hexdigest()
        if len(names) != len(matched) or set(names) != matched:
            raise ValueError("Unexpected or duplicate files in the candidate pack")
    return hashes


def validate_trial(trial, oracle, prompt_hash, model="gpt-6.2-sol"):
    result = read_json(trial / "result.json")
    task = result["task_name"]
    request = read_json(trial / "agent" / "sol-request.json")
    if result["task_checksum"] != oracle["task_checksum"]:
        raise ValueError(f"{task}: Oracle task checksum differs")
    if result["verifier_environment_mode"] != "separate" or not all(request.get(key) for key in ISOLATION_CHECKS):
        raise ValueError(f"{task}: missing environment isolation evidence")
    if request["task_prompt_sha256"] != prompt_hash:
        raise ValueError(f"{task}: request content differs from the published candidate inputs")
    if (request["requested_model"], request["reasoning_effort"]) != (model, "high"):
        raise ValueError(f"{task}: unexpected model or reasoning effort")
    if request.get("exit_code") != 0 or not request.get("usage") or request.get("tool_events") != []:
        raise ValueError(f"{task}: no valid completed tool-free model turn")
    messages = request["errors"] + request["cli_diagnostics"]
    if any("rerout" in message.lower() for message in messages) or any(
        not re.fullmatch(r"Reconnecting\.\.\. \d+/\d+ \(stream disconnected before completion: tls handshake eof\)", issue)
        for issue in request["errors"]
    ):
        raise ValueError(f"{task}: CLI reported an error or a model reroute")
    diagnostic = read_json(trial / "verifier" / "diagnostics.json")
    if not result["reward_valid"] or result["verifier_result"]["rewards"]["reward"] != diagnostic["reward"]:
        raise ValueError(f"{task}: no valid matching Harbor reward")
    session = request.pop("thread_id", None)
    if not session:
        raise ValueError(f"{task}: no model session identifier")
    request["session_id_sha256"] = sha256(session.encode()).hexdigest()
    request["cli_diagnostics"] = [
        re.sub(r"/private/var/folders/\S+?/codex-home/config\.toml", "<isolated-cli-home>/config.toml", message)
        for message in request["cli_diagnostics"]
    ]
    return request, diagnostic


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate-pack", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("jobs", type=Path, nargs="+")
    parser.add_argument("--tasks", type=Path, default=TASKS)
    parser.add_argument("--oracle-record", type=Path, default=ORACLE)
    parser.add_argument("--model", choices=("gpt-6.2-sol", "gpt-6.2-astra"), default="gpt-6.2-sol")
    args = parser.parse_args()
    score_column = args.model.rsplit("-", 1)[-1] + "_score_100"
    prompt_hashes = candidate_prompt_hashes(args.candidate_pack, args.tasks)
    validation = read_json(args.oracle_record)
    baseline = validation.get("harbor_oracle") or validation["oracle"]
    oracle = {entry["task"]: entry for entry in baseline["trials"]}
    trials = {}
    for job in args.jobs:
        for path in sorted(job.glob("*/result.json")):
            task = read_json(path)["task_name"]
            if task in trials:
                raise ValueError(f"Duplicate model trial: {task}")
            trials[task] = path.parent
    if not trials.keys() == oracle.keys() == prompt_hashes.keys():
        raise ValueError("The model trials, Oracle results, and candidate pack must cover the same task IDs")
    verification = {task: validate_trial(trial, oracle[task], prompt_hashes[task], args.model) for task, trial in trials.items()}
    if len({req["session_id_sha256"] for req, _ in verification.values()}) != len(trials):
        raise ValueError("Two trials shared a model session")

    out = args.output
    out.mkdir(parents=True, exist_ok=False)
    records = {}
    for job in args.jobs:
        records.update(extract(job, out))
    (out / "trials.json").write_text(json.dumps([records[task] for task in sorted(records)], indent=2) + "\n")
    for folder in ("requests", "answers", "execution"):
        (out / folder).mkdir()
    scores = []
    for task, (request, diagnostic) in sorted(verification.items()):
        trial = trials[task]
        (out / "requests" / f"{task}.json").write_text(json.dumps(request, indent=2) + "\n")
        shutil.copyfile(trial / "agent/sol-answer.txt", out / "answers" / f"{task}.txt")
        execution = trial / "agent/sol-execution.txt"
        if execution.is_file():
            shutil.copyfile(execution, out / "execution" / f"{task}.txt")
        critical = set(read_json(args.tasks / task / "tests/expected.json")["key_cells"])
        scores.append({
            "task": task,
            "oracle_score_100": oracle[task]["reward"] * 100,
            score_column: round(diagnostic["reward"] * 100, 6),
            "raw_score_100": round(diagnostic["raw_reward"] * 100, 6) if "raw_reward" in diagnostic else None,
            "status": diagnostic["status"],
            "workbook": "workbook_sha256" in records[task],
            "critical_failures": sum(item.get("cell") in critical for item in diagnostic["failures"]),
            "checkpoints_passed": sum(group["passed"] for group in diagnostic.get("groups", {}).values()),
            "checkpoints_total": sum(group["total"] for group in diagnostic.get("groups", {}).values()),
            "exception_type": records[task]["exception_type"],
            "agent_seconds": records[task]["agent_seconds"],
        })
    with (out / "scores.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(scores[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(scores)
    graded = [item for item in scores if item["status"] == "graded"]
    summary = {
        "model": args.model,
        "reasoning_effort": "high",
        "tasks": len(scores),
        "independent_completed_sessions": len(verification),
        "submitted_workbooks": sum(item["workbook"] for item in scores),
        "graded_workbooks": len(graded),
        "full_scores": sum(item[score_column] == 100 for item in scores),
        "oracle_full_scores": sum(item["oracle_score_100"] == 100 for item in scores),
        "mean_score_100": round(mean(item[score_column] for item in scores), 6),
        "mean_graded_score_100": round(mean(item[score_column] for item in graded), 6) if graded else None,
        "mean_graded_raw_score_100": round(mean(item["raw_score_100"] for item in graded), 6) if graded else None,
        "checkpoints_passed": sum(item["checkpoints_passed"] for item in scores),
        "checkpoints_total": sum(item["checkpoints_total"] for item in scores),
        "candidate_pack_sha256": sha256(args.candidate_pack.read_bytes()).hexdigest(),
        "jobs": [job.name for job in args.jobs],
        "cli_usage": {field: sum(req["usage"].get(field, 0) or 0 for req, _ in verification.values())
                      for field in sorted({field for req, _ in verification.values() for field in req["usage"]})},
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
